import sqlite3
from dataclasses import replace
from datetime import timedelta

import cv2
import numpy as np
import pytest
from test_obstruction import BOX, CAPTURED, H, W, corridor, scene
from test_obstruction_review import feed, run, warmed

from firepoint_edge.config import ConfigError, EdgeConfig, ObstructionParams, SiteConfig, load
from firepoint_edge.detector import Blob, FrameResult, ThermalDetector
from firepoint_edge.node import EdgeNode, annotate, make_obstruction_evidence
from firepoint_edge.obstruction import ObstructionDetector
from firepoint_edge.overlay import OverlayItem, alert_items, layout_labels, overlaps
from firepoint_edge.tracker import Track

PAN_60 = np.float64([[1, 0, 60], [0, 1, 0]])


def verified_alerts(events):
    return [event for event in events if event.attrs.get("verified") != "present-at-startup"]


def textured():
    rng = np.random.default_rng(514)
    return np.clip(100 + cv2.GaussianBlur(rng.normal(0, 70, (256, 320)).astype(np.float32), (0, 0), 1), 0, 255).astype(np.uint8)


@pytest.mark.parametrize(
    "angle,dx,scale,unstable", [(0, 8, 1, True), (4, 0, 1, True), (0, 0, 1.04, True), (-3, 7, 0.98, True), (0, 2, 1, False), (0, 4, 1, True)]
)
def test_distributed_translation_rotation_scale_are_registered_and_unstable_above_threshold(angle, dx, scale, unstable):
    det = ThermalDetector()
    frame = textured()
    det.process(frame)
    matrix = cv2.getRotationMatrix2D((160, 128), angle, scale)
    matrix[0, 2] += dx
    result = det.process(cv2.warpAffine(frame, matrix, (320, 256), borderMode=cv2.BORDER_REFLECT))
    assert result.camera_unstable == unstable
    assert result.camera_transform is not None
    assert result.stats["motion_tiles"] >= 0.375


def test_single_moving_person_does_not_make_camera_unstable():
    det = ThermalDetector()
    frame = textured()
    for i in range(50):
        current = frame.copy()
        current[90:160, 30 + i : 55 + i] = 230
        assert not det.process(current).camera_unstable


def test_incoherent_whole_scene_change_is_not_registered_as_camera_motion():
    det = ThermalDetector()
    frame = textured()
    det.process(frame)
    result = det.process(np.flip(frame, axis=0).copy())
    assert result.stats["changed_fraction"] > 0.65
    assert result.camera_transform is None and result.camera_shift == 0
    assert not result.camera_unstable


def test_camera_status_metrics_and_paused_alerts(tmp_path):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path))
    base = textured()
    try:
        events = []
        for i in range(100):
            angle = 0 if i < 20 else (i % 7 - 3) * 2
            frame = cv2.warpAffine(base, cv2.getRotationMatrix2D((160, 128), angle, 1), (320, 256))
            events.extend(node.step(frame, CAPTURED + timedelta(seconds=i / 10), i / 10, keep_preview=False))
        assert events == []
        status = node.status()
        assert status["camera_unstable"] and status["camera_unstable_s"] > 5
        assert status["camera_moves"] >= 1 and status["camera_unstable_frames"] > 50
        assert "firepoint_edge_camera_unstable 1" in node.prometheus()
    finally:
        node.outbox.close()


def test_startup_hotspots_are_baseline_but_new_and_strengthened_sources_alert(tmp_path):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path))
    base = textured()
    base[50:64, 70:84] = 180
    events = []
    try:
        for i in range(180):
            frame = base.copy()
            if i >= 60:
                frame[50:64, 180:194] = 230
            if i >= 120:
                frame[50:64, 70:84] = 240
            emitted = node.step(frame, CAPTURED + timedelta(seconds=i / 10), i / 10, keep_preview=False)
            if i < 60:
                assert emitted == []
            events.extend(emitted)
        assert len(events) == 2
        assert node.suppressed_baseline >= 1
    finally:
        node.outbox.close()


def test_alert_overlay_hides_weak_transient_suppressed_and_labels_only_raised():
    tracks = [Track(i, (30 + i * 5, 60, 20, 30), "hotspot", 0, 5, confirmed=i != 4, peak_z=8) for i in range(1, 6)]
    items = alert_items(tracks, {1}, {2}, [])
    assert [item.bbox for item in items] == [tracks[0].bbox, tracks[1].bbox]
    assert items[0].text == "Hotspot 8.0 sigma"
    assert items[1].text == "" and items[1].width == 1 and items[1].color == (150, 150, 150)
    tracks[0].misses = 1
    assert len(alert_items(tracks, {1}, {2}, [])) == 1


def test_label_layout_has_no_collisions_and_stays_in_frame():
    items = layout_labels([OverlayItem((200, 50, 30, 40), f"Hotspot {i}.0 sigma") for i in range(16)], (512, 640))
    boxes = [item.label_box for item in items if item.label_box is not None]
    assert boxes
    for index, box in enumerate(boxes):
        x, y, w, h = box
        assert 0 <= x < x + w <= 640 and 22 <= y < y + h <= 512
        assert not any(overlaps(box, other) for other in boxes[index + 1 :])


@pytest.mark.parametrize("bbox", [(200, 50, 30, 40), (600, 30, 36, 20), (0, 480, 40, 30), (300, 200, 20, 20)])
def test_labels_stay_attached_to_their_box_or_are_dropped(bbox):
    crowd = [OverlayItem(bbox, f"Hotspot {i}.0 sigma") for i in range(16)]
    for item in layout_labels(crowd, (512, 640)):
        if item.label_box is None:
            continue
        lx, ly, lw, lh = item.label_box
        x, y, w, h = bbox
        gap_x = max(0, max(lx, x) - min(lx + lw, x + w))
        gap_y = max(0, max(ly, y) - min(ly + lh, y + h))
        assert gap_x <= 2 and gap_y <= 2


def test_unstable_preview_has_only_banner_and_minimal_status():
    frame = np.zeros((256, 320), np.uint8)
    tr = Track(1, (50, 40, 30, 40), "hotspot", 0, 5, confirmed=True, peak_z=9)
    plain = annotate(frame, [], 10, 1, "up", banner="CAMERA UNSTABLE - alerts paused")
    with_tracks = annotate(frame, [tr], 10, 1, "up", banner="CAMERA UNSTABLE - alerts paused", raised={1})
    assert np.array_equal(plain, with_tracks)
    debug = annotate(frame, [tr], 10, 1, "up", mode="debug")
    assert not np.array_equal(debug, annotate(frame, [tr], 10, 1, "up"))


def test_overlay_config_validation_and_loading(tmp_path):
    with pytest.raises(ConfigError, match="preview_overlay"):
        EdgeConfig("test", "none", SiteConfig(50, 30), preview_overlay="everything")
    path = tmp_path / "overlay.toml"
    path.write_text('device_id="test"\nsource="none"\npreview_overlay="debug"\n[site]\nlat=50\nlon=30\n')
    assert load(path).preview_overlay == "debug"


@pytest.mark.parametrize("foreground_fraction,expected", [(0.0, 0), (0.8, 1)])
def test_scene_baseline_box_jitter_needs_foreground_motion_to_alert(tmp_path, monkeypatch, foreground_fraction, expected):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path))
    try:
        events = []
        for i in range(100):
            blob = Blob(50 + i // 2, 50, 60, 60, 3600, 9, 7, foreground_fraction, "hotspot", True)
            monkeypatch.setattr(node.det, "process", lambda frame, blob=blob: FrameResult([blob], 1, 0, False))
            events.extend(node.step(np.zeros((256, 320), np.uint8), CAPTURED + timedelta(seconds=i / 10), i / 10, keep_preview=False))
        assert len(verified_alerts(events)) == expected
    finally:
        node.outbox.close()


def test_person_present_at_startup_still_alerts_when_they_later_move(tmp_path, monkeypatch):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path))
    try:
        events = []
        for i in range(180):
            displacement = max(0, i - 70)
            blob = Blob(50 + displacement, 50, 60, 60, 3600, 9, 7, 0.8 if displacement else 0, "hotspot", True)
            monkeypatch.setattr(node.det, "process", lambda frame, blob=blob: FrameResult([blob], 1, 0, False))
            emitted = node.step(np.zeros((256, 320), np.uint8), CAPTURED + timedelta(seconds=i / 10), i / 10, keep_preview=False)
            if i <= 70:
                assert verified_alerts(emitted) == []
            events.extend(emitted)
        assert [event.attrs["verified"] for event in events] == ["present-at-startup", "moving"]
    finally:
        node.outbox.close()


def test_normal_road_drift_does_not_raise_noise_or_hide_contrast_30_car():
    det = warmed()
    for i in range(720):
        frame = scene().astype(float)
        frame[30:70, :] += min(15, i / 12)
        feed(det, frame.astype(np.uint8), 8 + i / 2)
    assert det.noise_threshold < 6
    events = []
    for i in range(130):
        frame = scene(BOX, contrast=30).astype(float)
        frame[30:70, :] += 15
        events.extend(feed(det, frame.astype(np.uint8), 368 + i / 2))
    assert any(event.bbox[0] <= BOX[0] < event.bbox[0] + event.bbox[2] for event in events)
    assert det.noise_threshold < 6


def test_reference_adapts_and_commissioned_image_is_not_a_noise_estimate():
    base = scene()
    saved = {corridor().id: (corridor().polygon_px, base)}
    det = ObstructionDetector((corridor(),), replace(ObstructionParams(), reference_s=10), references=saved)
    live = base.copy()
    live[10:35, :] += 12
    feed(det, live, 0)
    initial = det._reference.copy()
    assert det.noise_threshold == 3
    live = base.copy()
    live[10:35, :] += 1
    for i in range(240):
        feed(det, live, 0.5 + i / 2)
    assert det.references.keys() == saved.keys()
    assert det.noise_threshold < 6
    assert not np.array_equal(det._reference, initial)


def test_consecutive_fit_failures_recover_and_keep_latches(caplog):
    det = warmed()
    run(det, 50, start=8, box=BOX)
    assert len(det.active) == 1
    det._foreground.fill(255)
    det._previous = None
    feed(det, scene(BOX), 58)
    assert det._failure_since is not None
    for i in range(1, 22):
        det._foreground.fill(255)
        det._previous = None
        feed(det, scene(BOX), 58 + i / 2)
    assert det.fit_recoveries == 1 and det.fit_failure_total_s >= 10
    assert len(det.active) == 1
    assert "fit recovered" in caplog.text
    run(det, 20, start=69, box=BOX)
    assert det.fit_failure_s == 0 and len(det.active) == 1


@pytest.mark.parametrize("dx", [2, 4])
def test_registered_settled_shake_keeps_latches_and_does_not_make_thin_alarms(dx):
    det = warmed()
    run(det, 50, start=8, box=BOX)
    event_id = det.active[0].event_id
    det.register(np.float64([[1, 0, dx], [0, 1, 0]]))
    det.pause()
    events = []
    for i in range(150):
        events += feed(det, np.roll(scene(BOX), dx, axis=1), 58 + i / 2)
    assert events == [] and det.active[0].event_id == event_id
    assert det.active[0].bbox[0] == BOX[0] + dx


def test_large_view_change_retains_references_marks_reset_and_does_not_update_sql_each_pause(tmp_path, monkeypatch):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path, corridors=(corridor(),)))
    statements = []
    try:
        node.outbox.save_corridor_reference(corridor().id, corridor().polygon_px, scene())
        run(node.obstruction, 8)
        run(node.obstruction, 50, start=8, box=BOX)
        prior = make_obstruction_evidence(node.obstruction.active[0], node.cfg, (H, W), CAPTURED, None)
        node.outbox.put(prior.to_dict())
        node.outbox._db.set_trace_callback(statements.append)
        moved = FrameResult([], 1, 0, False, camera_shift=60, camera_dxdy=(60, 0), camera_unstable=True, camera_transform=PAN_60)
        monkeypatch.setattr(node.det, "process", lambda frame: moved)
        for i in range(30):
            node.step(scene(BOX), CAPTURED + timedelta(seconds=58 + i / 10), 58 + i / 10, keep_preview=False)
        assert node.obstruction.active == []
        assert corridor().id in node.outbox.corridor_references()
        assert node.status()["monitoring_reset"]["count"] == 1
        assert node.obstruction.monitoring_resets == 1
        assert sum("UPDATE" in statement for statement in statements) == 1
        assert node.outbox.pending()[0][1]["attrs"]["monitoring_reset"]["count"] == 1
        assert node.outbox.monitoring_reset()["requires_recommissioning"]
        monkeypatch.setattr(node.det, "process", lambda frame: FrameResult([], 1, 0, False))
        for i in range(100):
            node.step(scene(), CAPTURED + timedelta(seconds=64 + i / 10), 64 + i / 10, keep_preview=False)
        events = []
        for i in range(550):
            events += node._obstruction_alerts(scene(BOX), CAPTURED + timedelta(seconds=74 + i / 10), 74 + i / 10, False)
        assert len(events) == 1
        assert events[0].attrs["monitoring_reset"]["count"] == 1
        assert node.outbox.pending()[0][1]["attrs"]["monitoring_reset"]["count"] == 1
    finally:
        node.outbox.close()


def test_monitoring_reset_survives_restart_without_reusing_old_commissioned_view(tmp_path):
    cfg = EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path, corridors=(corridor(),))
    node = EdgeNode(cfg)
    node.outbox.save_corridor_reference(corridor().id, corridor().polygon_px, scene())
    node.outbox.note_monitoring_reset({"count": 1, "requires_recommissioning": True})
    node.outbox.close()
    restarted = EdgeNode(cfg)
    try:
        assert restarted.status()["monitoring_reset"]["count"] == 1
        assert restarted.obstruction.references
        assert not restarted.obstruction._use_commissioned
        restarted.outbox.save_corridor_reference(corridor().id, corridor().polygon_px, scene())
        assert not restarted.outbox.monitoring_reset()["requires_recommissioning"]
    finally:
        restarted.outbox.close()


def test_reset_note_disk_failure_retries_without_crashing_or_writing_every_frame(tmp_path, monkeypatch):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path))
    saved = node.outbox.note_monitoring_reset
    calls = []

    def full_disk(note):
        calls.append(note)
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(node.outbox, "note_monitoring_reset", full_disk)
    monkeypatch.setattr(
        node.det, "process", lambda frame: FrameResult([], 1, 0, False, camera_shift=60, camera_dxdy=(60, 0), camera_unstable=True, camera_transform=PAN_60)
    )
    try:
        for i in range(40):
            assert node.step(scene(), CAPTURED + timedelta(seconds=i / 10), i / 10, keep_preview=False) == []
        assert len(calls) == 1 and node._reset_note_pending
        monkeypatch.setattr(node.outbox, "note_monitoring_reset", saved)
        node.step(scene(), CAPTURED + timedelta(seconds=6), 6, keep_preview=False)
        assert not node._reset_note_pending
        assert node.outbox.monitoring_reset()["count"] == 1
    finally:
        node.outbox.close()


def test_cooling_present_object_keeps_latch_until_real_departure():
    det = warmed(clear_s=3)
    run(det, 50, start=8, box=BOX)
    identity = det.active[0].event_id
    for i in range(300):
        feed(det, scene(BOX, contrast=max(10, 65 - i * 0.2)), 58 + i / 2)
    assert len(det.active) == 1 and det.active[0].event_id == identity
    assert run(det, 8, start=208) == []
    assert det.active == []
    assert len(run(det, 50, start=216, box=BOX)) == 1


def test_latch_age_never_clears_present_cold_or_warm_object():
    det = warmed()
    run(det, 50, start=8, box=BOX)
    det.p = replace(det.p, max_latch_age_s=1)
    assert run(det, 60, start=58, box=BOX) == []
    assert len(det.active) == 1


def test_soft_object_has_fixed_core_and_capped_coverage():
    det = warmed()
    yy, xx = np.mgrid[:H, :W]
    blob = np.exp(-((xx - 55) ** 2 + (yy - 50) ** 2) / 90)
    for i in range(130):
        feed(det, np.clip(scene() + blob * 65, 0, 255).astype(np.uint8), 8 + i / 2)
    assert len(det.active) == 1
    original = det._latched[0].mask.copy()
    for i in range(600):
        feed(det, np.clip(scene() + blob * (30 + 2 * np.sin(i)), 0, 255).astype(np.uint8), 73 + i / 2)
    assert len(det.active) == 1
    region = det._latched[0]
    assert np.array_equal(region.mask, original)
    assert region.coverage is None or region.coverage.sum() <= 2 * original.sum()


def test_new_object_inside_a_latched_bounding_box_is_not_suppressed():
    det = warmed()
    frame = scene()
    frame[30:40, 30:90] += 65
    frame[40:70, 30:40] += 65
    frame[40:70, 80:90] += 65
    for i in range(100):
        feed(det, frame, 8 + i / 2)
    assert len(det.active) == 1
    frame[45:57, 55:67] += 65
    events = []
    for i in range(100):
        events += feed(det, frame, 58 + i / 2)
    assert len(events) == 1 and events[0].bbox == (55, 45, 12, 12)


def test_top_truncated_truck_is_reported_but_cut_ground_contact_is_rejected():
    params = replace(ObstructionParams(), roi_padding_px=4)
    det = ObstructionDetector((corridor(),), params)
    run(det, 8)
    events = run(det, 60, start=8, box=(45, 0, 25, 65))
    assert len(events) == 1 and events[0].truncated
    cut = ObstructionDetector((corridor(),), params)
    run(cut, 8)
    assert run(cut, 60, start=8, box=(45, 40, 25, 56)) == []


def test_startup_removal_heuristic_does_not_swallow_later_object_matching_surround():
    det = ObstructionDetector((corridor(),))
    run(det, 80, box=BOX)
    events = run(det, 55, start=80)
    assert len(events) == 1 and events[0].bbox == BOX


@pytest.mark.parametrize("periods", [(2.0,), (0.9, 1.1, 1.05, 0.95)])
def test_low_or_jittered_frame_rate_warms_and_uses_real_timestamps(periods, caplog):
    det = ObstructionDetector((corridor(),))
    t = 0.0
    for i in range(12):
        feed(det, scene(), t)
        t += periods[i % len(periods)]
    assert det._long is not None
    onset = t
    events = []
    for i in range(60):
        events += feed(det, scene(BOX), t)
        t += periods[i % len(periods)]
    assert len(events) == 1
    assert events[0].persistence_s == pytest.approx(events[0].detected_t - onset)
    assert events[0].persistence_s > events[0].corridor.alarm_s
    if periods == (2.0,):
        assert det.undersampled and "undersampled" in caplog.text


def test_isolated_wrong_size_frame_keeps_latches_and_sustained_change_disables():
    det = warmed()
    run(det, 50, start=8, box=BOX)
    identity = det.active[0].event_id
    odd = np.zeros((H * 2, W * 2), np.uint8)
    assert det.process(odd, 58) == [] and not det.disabled
    feed(det, scene(BOX), 58.5)
    assert det.active[0].event_id == identity
    for i in range(6):
        det.process(odd, 59 + i / 2)
    assert det.disabled and det.odd_frames >= 6
