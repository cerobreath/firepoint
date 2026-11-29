import base64
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import cv2
import numpy as np
import pytest
from firepoint_eo.contract import Evidence, EvidenceKind, Sensor

from firepoint_edge.config import ConfigError, CorridorConfig, EdgeConfig, ObstructionParams, SiteConfig, load
from firepoint_edge.detector import DetectorParams, FrameResult
from firepoint_edge.node import EdgeNode, annotate
from firepoint_edge.obstruction import ObstructionDetector

H, W = 96, 128
CAPTURED = datetime(2026, 11, 28, tzinfo=UTC)


def corridor(**changes):
    return replace(
        CorridorConfig(
            id="gate-north",
            name="North gate driveway",
            site_name="Aid point A",
            polygon_px=((20, 20), (100, 20), (100, 80), (20, 80)),
            lat=50.1,
            lon=30.2,
            position_uncertainty_m=12,
            min_area_px=40,
            position_source="fixed-site",
        ),
        **changes,
    )


def scene(box=None, contrast=65, gain=1.0, offset=0.0):
    yy, xx = np.mgrid[:H, :W]
    frame = 100 + 13 * np.sin(xx / 9) + 10 * np.cos(yy / 7)
    if box is not None:
        x, y, w, h = box
        frame[y : y + h, x : x + w] += contrast
    return np.clip(frame * gain + offset, 0, 255).astype(np.uint8)


BOX = (45, 40, 18, 16)


def detector(**changes):
    return ObstructionDetector((corridor(**changes),))


def process(det, frame, t, **kwargs):
    events = det.process(frame, t, **kwargs)
    for event in events:
        det.acknowledge(event.event_id)
    return events


def warmup(det, fps=10):
    for i in range(8 * fps):
        assert process(det, scene(), i / fps) == []
    return 8.0


@pytest.mark.parametrize("fps", [5, 10])
@pytest.mark.parametrize("contrast", [-55, 65])
def test_placed_object_alarms_after_static_assimilation_at_both_frame_rates(fps, contrast):
    det = detector()
    onset = warmup(det, fps)
    events = []
    for i in range(50 * fps):
        t = onset + i / fps
        events += [(t, e) for e in process(det, scene(BOX, contrast), t)]
    assert len(events) == 1
    t, event = events[0]
    assert 30 <= t - onset <= 42
    assert event.persistence_s == pytest.approx(event.detected_t - event.first_seen_t)
    assert 0 <= event.first_seen_t - onset <= 1 / det.p.process_hz
    assert event.bbox == BOX and event.area_px == BOX[2] * BOX[3]
    assert 0 <= event.confidence <= 1


def test_variable_frame_periods_use_elapsed_seconds():
    det = detector()
    onset = warmup(det)
    t = onset
    events = []
    for i in range(300):
        events += [(t, e) for e in process(det, scene(BOX), t)]
        t += (0.1, 0.2, 0.15)[i % 3]
    assert len(events) == 1
    assert 30 <= events[0][0] - onset <= 42


def test_person_walking_through_never_alarms():
    det = detector()
    onset = warmup(det)
    events = []
    for i in range(900):
        x = (i * 2) % (W - 10)
        events += process(det, scene((x, 40, 10, 24)), onset + i / 10)
    assert events == [] and det.active == []


def test_object_outside_corridor_never_alarms():
    det = detector()
    onset = warmup(det)
    assert not any(process(det, scene((105, 30, 18, 30)), onset + i / 10) for i in range(650))


def test_global_agc_gain_and_offset_jump_does_not_alarm():
    det = detector()
    onset = warmup(det)
    assert not any(process(det, scene(gain=0.65, offset=40), onset + i / 10) for i in range(650))


def test_agc_compensation_excludes_a_new_foreground_object():
    det = detector()
    onset = warmup(det)
    events = []
    for i in range(400):
        events += process(det, scene(BOX, gain=0.7, offset=25), onset + i / 10)
    assert len(events) == 1 and events[0].bbox == BOX


def test_cooling_to_background_clears_and_allows_a_new_event():
    det = detector()
    onset = warmup(det)
    events = []
    for i in range(1650):
        contrast = 65 if i < 350 else max(0, 65 - (i - 350) * 0.1)
        if i >= 1100:
            contrast = 65
        events += process(det, scene(BOX, contrast), onset + i / 10)
        if i == 900:
            assert len(det.active) == 1
        if i == 1099:
            assert det.active == []
    assert len(events) == 2 and len(det.active) == 1


@pytest.mark.parametrize("contrast", [-12, 12, 65])
def test_removal_then_new_object_rearms_after_clear_time(contrast):
    det = detector(clear_s=3)
    onset = warmup(det)
    first = []
    for i in range(500):
        first += process(det, scene(BOX, contrast), onset + i / 10)
    assert len(first) == 1
    for i in range(50):
        process(det, scene(), onset + 50 + i / 10)
    assert det.active == []
    second = []
    for i in range(500):
        second += process(det, scene(BOX, contrast), onset + 55 + i / 10)
    assert len(second) == 1 and first[0].event_id != second[0].event_id


def test_short_removal_does_not_rearm():
    det = detector(clear_s=3)
    onset = warmup(det)
    events = []
    for i in range(1100):
        events += process(det, scene(None if 500 <= i < 520 else BOX), onset + i / 10)
    assert len(events) == 1 and len(det.active) == 1


def test_two_components_raise_separate_obstructions():
    det = detector()
    onset = warmup(det)
    frame = scene(BOX)
    frame[65:75, 80:90] += 60
    events = []
    for i in range(600):
        events += process(det, frame, onset + i / 10)
    assert len(events) == 2 and sorted(e.area_px for e in events) == [100, 288]


def test_polygon_clips_components_and_minimum_area():
    det = ObstructionDetector((corridor(polygon_px=((20, 20), (100, 20), (20, 80))),))
    onset = warmup(det)
    events = []
    frame = scene((20, 20, 6, 6))
    frame[60:70, 90:100] += 60
    for i in range(600):
        events += process(det, frame, onset + i / 10)
    assert events == []


def test_agc_pause_preserves_pending_evidence():
    det = detector()
    onset = warmup(det)
    for i in range(250):
        assert process(det, scene(BOX), onset + i / 10) == []
    before = [e.copy() for e in det._evidence]
    process(det, scene(BOX), onset + 25, paused=True)
    assert all(np.array_equal(a, b) for a, b in zip(before, det._evidence, strict=True))
    events = []
    for i in range(1, 210):
        t = onset + 25 + i / 10
        events += [(t, e) for e in process(det, scene(BOX), t)]
    assert len(events) == 1 and events[0][0] < onset + 50


def test_no_corridors_leaves_node_behaviour_identical(tmp_path):
    cfg = EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path / "a")
    first = EdgeNode(cfg)
    second = EdgeNode(replace(cfg, data_dir=tmp_path / "b", corridors=()))
    try:
        assert first.obstruction is None and second.obstruction is None
        for i in range(100):
            frame = scene(BOX)
            t = CAPTURED + timedelta(seconds=i / 10)
            a = first.step(frame, t, i / 10, keep_preview=False)
            b = second.step(frame, t, i / 10, keep_preview=False)
            assert [replace(e, attrs={k: v for k, v in e.attrs.items() if k != "crop"}) for e in a] == [
                replace(e, attrs={k: v for k, v in e.attrs.items() if k != "crop"}) for e in b
            ]
        assert first.outbox.counts() == second.outbox.counts()
    finally:
        first.outbox.close()
        second.outbox.close()


def test_obstruction_evidence_outbox_frame_and_sync(tmp_path, monkeypatch):
    cfg = EdgeConfig(
        "test",
        "none",
        SiteConfig(50, 30, source="gnss"),
        data_dir=tmp_path,
        corridors=(corridor(position_source=None),),
        detector=DetectorParams(z_static=999, z_motion=999),
    )
    node = EdgeNode(cfg)
    events = []
    try:
        for i in range(600):
            frame = np.tile(scene(BOX if i >= 80 else None), (6, 5))[:512, :640]
            events += node.step(frame, CAPTURED + timedelta(seconds=i / 10), i / 10, keep_preview=False)
        assert len(events) == 1
        event = events[0]
        assert event.kind == EvidenceKind.ACCESS_OBSTRUCTION and event.sensor == Sensor.THERMAL_GROUND
        assert event.geometry == {"type": "Point", "coordinates": [30.2, 50.1]}
        assert event.position_uncertainty_m == 12 and event.magnitude_unit == "s"
        assert event.magnitude == pytest.approx(event.attrs["persistence_s"]) and event.magnitude > 30
        assert (
            event.attrs.items()
            >= {
                "corridor_id": "gate-north",
                "corridor_name": "North gate driveway",
                "site_name": "Aid point A",
                "position_source": "gnss",
                "relative_only": True,
                "area_px": 288,
                "method": "dual-foreground (Porikli 2008)",
                "latched": True,
                "note": "non-radiometric camera; cold objects (debris, parked vehicles) may fade",
            }.items()
        )
        assert Evidence.from_dict(event.to_dict()) == event
        eid, payload, crop_path = node.outbox.pending()[0]
        assert payload == event.to_dict() and eid == event.evidence_id
        image = cv2.imread(crop_path)
        assert image.shape[:2] == (512, 640)
        requests = []

        def post(link, path, body):
            requests.append((path, json.loads(body)))
            return {"accepted": [eid]}

        monkeypatch.setattr(type(node.syncer.link), "post", post)
        assert node.syncer.flush_once() == 1 and node.outbox.counts()["pending"] == 0
        path, body = requests[0]
        assert path == "/api/v1/evidence:batch" and body["items"][0]["kind"] == "access_obstruction"
        assert base64.b64decode(body["items"][0]["crop_jpeg_b64"]) == Path(crop_path).read_bytes()
    finally:
        node.outbox.close()


def test_node_reuses_motion_settle_and_agc_signals(tmp_path, monkeypatch):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path, corridors=(corridor(),)))
    try:
        warmup(node.obstruction)
        for i in range(200):
            node.obstruction.process(scene(BOX), 8 + i / 10)
        monkeypatch.setattr(node.det, "process", lambda frame: FrameResult([], 1, 0, True))
        assert node.step(scene(BOX), CAPTURED, 28, keep_preview=False) == []
        assert any(a.any() for a in node.obstruction._evidence)
        monkeypatch.setattr(node.det, "process", lambda frame: FrameResult([], 1, 0, False, camera_shift=5, camera_dxdy=(5, 0)))
        node.step(scene(BOX), CAPTURED, 28.1, keep_preview=False)
        assert node.obstruction._long is not None and node.settle_until == pytest.approx(30.1)
    finally:
        node.outbox.close()


def test_preview_draws_polygons_and_latched_obstruction():
    det = detector()
    onset = warmup(det)
    for i in range(500):
        process(det, scene(BOX), onset + i / 10)
    plain = annotate(scene(BOX), [], 10, 1, "none")
    overlay = annotate(scene(BOX), [], 10, 1, "none", corridors=det.corridors, obstructions=det.active, mode="debug")
    assert not np.array_equal(plain[78:82, 20:100], overlay[78:82, 20:100])
    assert not np.array_equal(plain[40:56, 43:47], overlay[40:56, 43:47])


def test_corridor_config_inherits_source_and_object_size(tmp_path):
    path = tmp_path / "edge.toml"
    path.write_text("""device_id = "test"
source = "none"
[site]
lat = 50.0
lon = 30.0
source = "galileo-osnma"
[detector]
min_area = 72
[[corridor]]
id = "gate-north"
name = "North gate driveway"
site_name = "Aid point A"
polygon_px = [[20,20], [100,20], [100,80], [20,80]]
lat = 50.1
lon = 30.2
position_uncertainty_m = 12
""")
    cfg = load(path)
    c = cfg.corridors[0]
    assert c.min_area_px == 72 and c.position_source == "galileo-osnma"
    assert c.alarm_s == 30 and c.clear_s == 10
    assert cfg.obstruction.short_term_s * 30 == pytest.approx(cfg.obstruction.long_term_s)
    path.write_text(path.read_text() + 'position_source = "fixed-site"\nmin_area_px = 41\n')
    c = load(path).corridors[0]
    assert c.position_source == "fixed-site" and c.min_area_px == 41


@pytest.mark.parametrize(
    "changes",
    [
        {"polygon_px": ((0, 0), (1, 1))},
        {"polygon_px": ((0, 0), (1, 1), (2, 2))},
        {"polygon_px": ((-1, 0), (1, 1), (2, 0))},
        {"min_area_px": 0},
        {"alarm_s": 0},
        {"clear_s": -1},
        {"position_uncertainty_m": float("nan")},
        {"lat": 91},
        {"id": ""},
    ],
)
def test_invalid_corridor_parameters_are_rejected(changes):
    with pytest.raises(ConfigError):
        corridor(**changes)


def test_duplicate_corridor_ids_are_rejected():
    with pytest.raises(ConfigError, match="unique"):
        EdgeConfig("test", "none", SiteConfig(50, 30), corridors=(corridor(), corridor()))


def test_invalid_time_constant_is_rejected():
    with pytest.raises(ConfigError, match="long_term_s"):
        ObstructionParams(long_term_s=0)
