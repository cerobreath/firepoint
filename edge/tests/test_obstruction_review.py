import importlib.util
import sqlite3
import subprocess
import time
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import cv2
import numpy as np
import pytest
from firepoint_eo.contract import Evidence
from test_obstruction import BOX, CAPTURED, H, W, corridor, scene

from firepoint_edge.config import ConfigError, EdgeConfig, SiteConfig
from firepoint_edge.detector import FrameResult
from firepoint_edge.node import EdgeNode, make_obstruction_evidence
from firepoint_edge.obstruction import ObstructionDetector


def feed(det, frame, t):
    events = det.process(frame, t)
    for event in events:
        if hasattr(det, "acknowledge"):
            det.acknowledge(event.event_id)
    return events


def run(det, seconds, start=0, box=None, fps=10, sigma=0, seed=42):
    rng = np.random.default_rng(seed)
    events = []
    base = scene(box).astype(np.float32)
    for i in range(round(seconds * fps)):
        frame = np.clip(base + rng.normal(0, sigma, base.shape), 0, 255).astype(np.uint8) if sigma else base.astype(np.uint8)
        events.extend(feed(det, frame, start + i / fps))
    return events


def warmed(**kwargs):
    det = ObstructionDetector((corridor(**kwargs),))
    assert run(det, 8) == []
    return det


@pytest.mark.parametrize("sigma,fps", [(1, 10), (2, 30)])
def test_noise_does_not_attenuate_gain_or_lose_low_contrast_object(sigma, fps):
    det = ObstructionDetector((corridor(),))
    assert run(det, 180, fps=fps, sigma=sigma) == []
    events = []
    rng = np.random.default_rng(4)
    for i in range(55 * fps):
        frame = scene(BOX, contrast=12).astype(float) + rng.normal(0, sigma, (H, W))
        events.extend(feed(det, np.clip(frame, 0, 255).astype(np.uint8), 180 + i / fps))
    assert len(events) == 1
    assert 0.9 < det.gain < 1.1
    assert 2 < det.noise_threshold < 12


def test_models_compare_before_update_and_keep_real_time_constants():
    det = warmed()
    feed(det, scene(BOX), 8)
    assert max(e.max() for e in det._evidence) == 0
    assert 2 <= det.p.short_term_s <= 5
    assert det.p.long_term_s == 30 * det.p.short_term_s


def test_dense_slow_traffic_over_half_occupancy_never_alarms():
    det = warmed()
    events = []
    for i in range(2400):
        events.extend(feed(det, scene(BOX if i % 60 < 40 else None), 8 + i / 10))
    assert events == [] and det.active == []
    assert not np.array_equal(det._long, scene()[det.roi_slice].astype(np.float32))


def test_warmup_temporal_median_and_startup_removal_do_not_leave_ghosts():
    det = ObstructionDetector((corridor(),))
    assert run(det, 2, box=BOX) == []
    assert run(det, 6, start=2) == []
    assert run(det, 55, start=8) == []
    det = ObstructionDetector((corridor(),))
    assert run(det, 8, box=BOX) == []
    assert run(det, 55, start=8) == []
    assert len(run(det, 55, start=63, box=BOX)) == 1


def test_stream_gap_and_rejected_fit_preserve_but_do_not_add_evidence():
    det = warmed()
    run(det, 23, start=8, box=BOX)
    before = [e.copy() for e in det._evidence]
    assert feed(det, scene(BOX), 70) == []
    assert all(np.array_equal(a, b) for a, b in zip(before, det._evidence, strict=True))
    feed(det, np.zeros((H, W), np.uint8), 70.5)
    assert all(np.array_equal(a, b) for a, b in zip(before, det._evidence, strict=True))
    assert len(run(det, 25, start=71, box=BOX)) == 1


@pytest.mark.parametrize("departure_frames", [3, 10, 100])
def test_gradual_departure_and_fading_footprint_clear_and_rearm(departure_frames):
    det = warmed(clear_s=3)
    assert len(run(det, 50, start=8, box=BOX, sigma=1)) == 1
    for i in range(departure_frames):
        feed(det, scene(BOX, contrast=65 * (1 - (i + 1) / departure_frames)), 58 + i / 10)
    end = 58 + departure_frames / 10
    run(det, 8, start=end, sigma=1)
    assert det.active == []
    assert all(e.max() <= 30 for e in det._evidence)
    assert len(run(det, 50, start=end + 8, box=BOX, sigma=1)) == 1


def test_evidence_caps_and_operator_clear_rebases_the_whole_region(tmp_path):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path, corridors=(corridor(),)))
    try:
        run(node.obstruction, 8)
        run(node.obstruction, 100, start=8, box=BOX)
        assert max(e.max() for e in node.obstruction._evidence) <= 30
        assert node.clear_obstructions("gate-north") == 1
        assert node.obstruction.active == []
        assert run(node.obstruction, 45, start=108, box=BOX) == []
    finally:
        node.outbox.close()


def test_gain_jump_skips_one_frame_without_erasing_evidence():
    det = warmed()
    run(det, 23, start=8, box=BOX)
    before = [e.copy() for e in det._evidence]
    feed(det, scene(BOX, gain=0.65, offset=40), 31)
    assert all(np.array_equal(a, b) for a, b in zip(before, det._evidence, strict=True))
    events = []
    for i in range(1, 55):
        events.extend(feed(det, scene(BOX, gain=0.65, offset=40), 31 + i / 2))
    assert len(events) == 1


def test_large_object_does_not_bias_fit_or_pause_for_thermal_area(tmp_path, monkeypatch):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path, corridors=(corridor(),)))
    rng = np.random.default_rng(72)
    try:
        monkeypatch.setattr(node.det, "process", lambda frame: FrameResult([], 1, 0, True))
        events = []
        for i in range(600):
            frame = scene((22, 22, 72, 50) if i >= 80 else None).astype(float) + rng.normal(0, 1, (H, W))
            events += node.step(np.clip(frame, 0, 255).astype(np.uint8), CAPTURED + timedelta(seconds=i / 10), i / 10, keep_preview=False)
        assert len(events) == 1
        assert 0.9 < node.obstruction.gain < 1.1
        assert events[0].confidence == 0.5
    finally:
        node.outbox.close()


def test_large_camera_reset_drops_old_latches_and_rewarms_with_object_present(caplog):
    det = warmed()
    assert len(run(det, 50, start=8, box=BOX)) == 1
    det.reset_monitoring()
    assert det.active == [] and det._long is None
    assert run(det, 8, start=58.1, box=BOX) == []
    assert run(det, 55, start=66.1) == []
    assert "camera" in caplog.text.lower()


def test_size_change_disables_calibrated_corridors_and_bad_polygons_log(caplog):
    det = warmed()
    assert det.process(np.zeros((H * 2, W * 2), np.uint8), 8) == []
    assert not det.disabled
    assert det.process(np.zeros((H * 2, W * 2), np.uint8), 10.1) == []
    assert det.disabled
    outside = ObstructionDetector((corridor(polygon_px=((200, 200), (220, 200), (220, 220))),))
    assert run(outside, 8) == []
    assert outside.disabled
    assert "outside" in caplog.text and "size" in caplog.text


def test_failed_sqlite_write_does_not_latch_and_retries(tmp_path, monkeypatch):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path, corridors=(corridor(),)))
    try:
        run(node.obstruction, 8)
        put = node.outbox.put
        monkeypatch.setattr(node.outbox, "put", lambda *args: (_ for _ in ()).throw(sqlite3.OperationalError("disk full")))
        for i in range(500):
            node._obstruction_alerts(scene(BOX), CAPTURED + timedelta(seconds=8 + i / 10), 8 + i / 10, False)
        assert node.obstruction.active == []
        monkeypatch.setattr(node.outbox, "put", put)
        assert len(node._obstruction_alerts(scene(BOX), CAPTURED + timedelta(seconds=58), 58, False)) == 1
        assert len(node.obstruction.active) == 1 and node.outbox.counts()["pending"] == 1
    finally:
        node.outbox.close()


def test_full_component_bottom_centre_prevents_polygon_clipping_false_alarm():
    det = ObstructionDetector((corridor(polygon_px=((20, 20), (100, 20), (20, 80))),))
    run(det, 8)
    assert run(det, 55, start=8, box=(55, 25, 35, 45)) == []
    inside = warmed()
    events = run(inside, 55, start=8, box=(10, 10, 50, 50))
    assert len(events) == 1 and events[0].bbox == (10, 10, 50, 50)


def test_ignore_zones_are_removed_from_corridor_masks():
    det = ObstructionDetector((corridor(),), ignore_zones=(BOX,))
    run(det, 8)
    assert run(det, 55, start=8, box=BOX) == []
    assert not det._masks[0][40:56, 45:63].any()


@pytest.mark.parametrize(
    "changes",
    [
        {"polygon_px": None},
        {"polygon_px": [4, 5, 6]},
        {"lat": "north"},
        {"alarm_s": "soon"},
        {"polygon_px": ((20, 20), (90, 70), (20, 60), (90, 20), (50, 80))},
    ],
)
def test_malformed_and_self_intersecting_corridors_raise_config_error(changes):
    with pytest.raises(ConfigError):
        corridor(**changes)


def test_contract_first_seen_rounding_and_corridor_status_metrics(tmp_path):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path, corridors=(corridor(),)))
    try:
        run(node.obstruction, 8)
        event = run(node.obstruction, 55, start=8, box=BOX)[0]
        evidence = make_obstruction_evidence(event, node.cfg, (H, W), CAPTURED + timedelta(seconds=event.detected_t), None)
        try:
            from firepoint_ground.evidence import parse_evidence
        except ImportError:
            parse_evidence = Evidence.from_dict
        assert parse_evidence(evidence.to_dict()) == evidence
        assert evidence.attrs["first_seen"] == (CAPTURED + timedelta(seconds=8)).isoformat()
        assert evidence.magnitude == round(evidence.magnitude, 3) == evidence.attrs["persistence_s"]
        assert node.status()["obstruction_latched"] == {"gate-north": 1}
        assert 'firepoint_edge_obstruction_latched{corridor_id="gate-north"} 1' in node.prometheus()
    finally:
        node.outbox.close()


def test_commissioned_reference_survives_restart_and_cli(tmp_path):
    from firepoint_edge.cli import main

    config = tmp_path / "edge.toml"
    config.write_text(f'''device_id="test"
source="none"
data_dir="{tmp_path}"
[site]
lat=50
lon=30
[[corridor]]
id="gate-north"
name="North gate"
site_name="Test"
polygon_px=[[20,20],[100,20],[100,80],[20,80]]
lat=50
lon=30
position_uncertainty_m=10
''')
    image = tmp_path / "empty.png"
    cv2.imwrite(str(image), scene())
    assert main(["commission-corridors", str(config), str(image)]) == 0
    from firepoint_edge.config import load

    node = EdgeNode(load(config))
    try:
        assert len(run(node.obstruction, 55, box=BOX, sigma=1)) == 1
    finally:
        node.outbox.close()


def test_max_latch_age_rechecks_low_contrast_region():
    det = warmed()
    run(det, 50, start=8, box=BOX)
    det.p = replace(det.p, max_latch_age_s=4)
    region = det._latched[0]
    region.peak_contrast = 1
    run(det, 15, start=58)
    assert det.active == []


def test_no_corridor_node_matches_main(tmp_path):
    here = Path(__file__).resolve().parent
    root = Path(subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=here, capture_output=True, text=True, check=True).stdout.strip())
    node_path = (here.parent / "src" / "firepoint_edge" / "node.py").relative_to(root).as_posix()
    source = subprocess.run(["git", "show", f"main:{node_path}"], cwd=root, capture_output=True, text=True, check=True).stdout
    spec = importlib.util.spec_from_loader("firepoint_edge._main_node", loader=None)
    module = importlib.util.module_from_spec(spec)
    import sys

    sys.modules[spec.name] = module
    exec(compile(source, "main:node.py", "exec"), module.__dict__)
    cfg = EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path / "new")
    current, main = EdgeNode(cfg), module.EdgeNode(replace(cfg, data_dir=tmp_path / "main"))
    try:
        for i in range(160):
            frame = scene(BOX if 30 <= i < 120 else None)
            t = CAPTURED + timedelta(seconds=i / 10)
            a = current.step(frame, t, i / 10, keep_preview=False)
            b = main.step(frame, t, i / 10, keep_preview=False)
            assert [replace(e, attrs={k: v for k, v in e.attrs.items() if k != "crop"}) for e in a] == [
                replace(e, attrs={k: v for k, v in e.attrs.items() if k != "crop"}) for e in b
            ]
        assert current.outbox.counts() == main.outbox.counts()
    finally:
        current.outbox.close()
        main.outbox.close()


@pytest.mark.parametrize("specks", [False, True])
def test_three_corridor_p95_under_ten_ms_per_processed_frame(specks):
    corridors = tuple(corridor(id=f"c{i}", polygon_px=((30 + i * 180, 200), (170 + i * 180, 200), (170 + i * 180, 470), (30 + i * 180, 470))) for i in range(3))
    det = ObstructionDetector(corridors)
    yy, xx = np.mgrid[:512, :640]
    rng = np.random.default_rng(5)
    frames = [np.clip(100 + 13 * np.sin(xx / 9) + 10 * np.cos(yy / 7) + rng.normal(0, 1, xx.shape), 0, 255).astype(np.uint8) for _ in range(12)]
    for i in range(80):
        feed(det, frames[i % len(frames)], i / 10)
    occupied = [frame.copy() for frame in frames]
    for frame in occupied:
        for index in range(3):
            frame[300:350, 60 + index * 180 : 100 + index * 180] += 50
    sy, sx = np.meshgrid(np.arange(10, 490, 6), np.arange(10, 630, 6), indexing="ij")
    sy, sx = sy.ravel(), sx.ravel()
    appearances = np.arange(len(sy)) % 120
    timings = []
    for i in range(480):
        frame = occupied[i % len(frames)]
        if specks:
            frame = frame.copy()
            active = appearances <= i
            y, x = sy[active], sx[active]
            frame[y, x] += 60
            frame[y + 1, x] += 60
            frame[y, x + 1] += 60
            frame[y + 1, x + 1] += 60
        processed = det.processed
        started = time.perf_counter()
        feed(det, frame, 8 + i / 2)
        elapsed = (time.perf_counter() - started) * 1000
        assert det.processed == processed + 1
        timings.append(elapsed)
    p50, p95 = np.percentile(timings, [50, 95])
    print(f"three corridors, 640x512, specks={specks}: p50={p50:.3f} p95={p95:.3f} ms/processed frame")
    assert p95 < 10
    assert det.latched_counts == {"c0": 1, "c1": 1, "c2": 1}
    assert all(e.dtype == np.float32 for e in det._evidence)


def test_foreground_without_evidence_growth_is_eventually_absorbed():
    det = warmed()
    before = det._long.copy()
    events = []
    for i in range(480):
        events += feed(det, scene(BOX, contrast=40 if i % 2 else 80), 8 + i / 2)
    assert events == []
    x, y, w, h = BOX
    assert np.median(det._long[y : y + h, x : x + w] - before[y : y + h, x : x + w]) > 10


def test_clearing_grown_static_component_clears_its_evidence():
    det = warmed(clear_s=2)
    run(det, 50, start=8, box=BOX)
    run(det, 20, start=58, box=(45, 40, 30, 16))
    run(det, 10, start=78)
    assert det.active == []
    assert max(e.max() for e in det._evidence) == 0
    assert run(det, 20, start=88, box=(45, 40, 30, 16)) == []


def test_small_camera_move_keeps_persisted_reference_and_isolated_size_change_is_skipped(tmp_path, monkeypatch):
    cfg = EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path, corridors=(corridor(),))
    node = EdgeNode(cfg)
    try:
        node.outbox.save_corridor_reference("gate-north", corridor().polygon_px, scene())
        run(node.obstruction, 8)
        run(node.obstruction, 50, start=8, box=BOX)
        monkeypatch.setattr(node.det, "process", lambda frame: FrameResult([], 1, 0, False, camera_shift=5, camera_dxdy=(5, 0)))
        node.step(scene(BOX), CAPTURED + timedelta(seconds=58), 58, keep_preview=False)
        assert len(node.obstruction.active) == 1
        assert node.outbox.corridor_references().keys() == {"gate-north"}
        monkeypatch.setattr(node.det, "process", lambda frame: FrameResult([], 1, 0, False))
        node.step(np.zeros((H * 2, W * 2), np.uint8), CAPTURED + timedelta(seconds=61), 61, keep_preview=False)
        assert node.obstruction.disabled == {}
        node.step(np.zeros((H * 2, W * 2), np.uint8), CAPTURED + timedelta(seconds=63.1), 63.1, keep_preview=False)
        assert "gate-north" in node.obstruction.disabled
    finally:
        node.outbox.close()


def test_false_outbox_insert_does_not_acknowledge_missing_row(tmp_path, monkeypatch):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path, corridors=(corridor(),)))
    try:
        run(node.obstruction, 8)
        monkeypatch.setattr(node.outbox, "put", lambda *args: False)
        for i in range(500):
            assert node._obstruction_alerts(scene(BOX), CAPTURED + timedelta(seconds=i / 10), 8 + i / 10, False) == []
        assert node.obstruction.active == []
        assert len(node.obstruction._pending) == 1
    finally:
        node.outbox.close()


def test_empty_corridor_after_ignore_zone_is_disabled_with_error(caplog):
    det = ObstructionDetector((corridor(),), ignore_zones=((0, 0, W, H),))
    assert run(det, 8) == []
    assert det.disabled == {"gate-north": "empty polygon mask after ignore zones"}
    assert "empty polygon mask" in caplog.text


def test_undersized_static_foreground_at_evidence_cap_is_eventually_absorbed():
    det = warmed()
    before = det._long.copy()
    assert run(det, 300, start=8, box=(45, 40, 4, 4)) == []
    assert np.median(det._long[40:44, 45:49] - before[40:44, 45:49]) > 20


def test_evidence_contract_rounds_fractional_persistence():
    from firepoint_edge.obstruction import Obstruction

    event = Obstruction(corridor(), 1, BOX, 288, 30.1234567, 0.5)
    cfg = EdgeConfig("test", "none", SiteConfig(50, 30))
    evidence = make_obstruction_evidence(event, cfg, (H, W), CAPTURED, None)
    assert evidence.magnitude == evidence.attrs["persistence_s"] == 30.123


def test_example_configs_load_without_corridors_and_with_fixed_camera_corridor():
    from firepoint_edge.config import load

    deploy = Path(__file__).resolve().parents[1] / "deploy"
    cfg = load(deploy / "edge.example.toml")
    assert cfg.corridors == ()
    assert cfg.obstruction.short_term_s == 3

    corridor_cfg = load(deploy / "edge.corridor.example.toml")
    assert len(corridor_cfg.corridors) == 1
    gate = corridor_cfg.corridors[0]
    assert gate.id == "gate-north"
    assert gate.min_area_px == 120
    assert [list(point) for point in gate.polygon_px] == [[180, 250], [470, 250], [600, 511], [60, 511]]
    assert corridor_cfg.platform.kind == "fixed"


def test_outbox_retry_survives_camera_reset_without_latching_old_view(tmp_path, monkeypatch):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path, corridors=(corridor(),)))
    try:
        run(node.obstruction, 8)
        put = node.outbox.put
        monkeypatch.setattr(node.outbox, "put", lambda *args: False)
        for i in range(500):
            node._obstruction_alerts(scene(BOX), CAPTURED + timedelta(seconds=8 + i / 10), 8 + i / 10, False)
        pan = np.float64([[1, 0, 60], [0, 1, 0]])
        monkeypatch.setattr(node.det, "process", lambda frame: FrameResult([], 1, 0, False, camera_shift=60, camera_dxdy=(60, 0), camera_transform=pan))
        node.step(scene(BOX), CAPTURED + timedelta(seconds=58), 58, keep_preview=False)
        monkeypatch.setattr(node.det, "process", lambda frame: FrameResult([], 1, 0, False))
        monkeypatch.setattr(node.outbox, "put", put)
        events = node.step(scene(BOX), CAPTURED + timedelta(seconds=61), 61, keep_preview=False)
        assert len(events) == 1 and node.outbox.counts()["pending"] == 1
        assert node.obstruction.active == []
        assert events[0].observed_at < (CAPTURED + timedelta(seconds=58)).isoformat()
    finally:
        node.outbox.close()
