from datetime import timedelta

import cv2
import numpy as np
import pytest
from test_obstruction import CAPTURED

from firepoint_edge.config import CorridorConfig, EdgeConfig, SiteConfig
from firepoint_edge.detector import Blob, DetectorParams, FrameResult, ThermalDetector, merge_blobs
from firepoint_edge.node import EdgeNode
from firepoint_edge.stability import estimate_motion


@pytest.fixture(autouse=True)
def single_threaded_cv():
    previous = cv2.getNumThreads()
    cv2.setNumThreads(1)
    yield
    cv2.setNumThreads(previous)


def texture(seed=514, sigma=70, shape=(512, 640), blur=2):
    noise = np.random.default_rng(seed).normal(0, sigma, shape).astype(np.float32)
    return np.clip(100 + cv2.GaussianBlur(noise, (0, 0), blur), 0, 255).astype(np.uint8)


def translate(frame, dx):
    return cv2.warpAffine(frame, np.float32([[1, 0, dx], [0, 1, 0]]), frame.shape[::-1], borderMode=cv2.BORDER_REFLECT)


def step(node, frame, t):
    return node.step(frame, CAPTURED + timedelta(seconds=t), t, keep_preview=False)


def fire_with_bumps(node, bump_at=None, gusts=False):
    base = texture()
    events = []
    for i in range(240):
        t = i / 10
        frame = base.copy()
        if t >= 10:
            frame[200:230, 300:330] = 240
        if bump_at is not None and bump_at <= t < bump_at + 0.3:
            frame = translate(frame, 6)
        if gusts and i % 40 in (0, 1, 2):
            frame = translate(frame, 2)
        events.extend((t, event) for event in step(node, frame, t))
    return events


@pytest.mark.parametrize("size", [40, 120])
def test_sudden_fire_with_large_agc_rescale_restores_main_alert(tmp_path, size):
    rng = np.random.default_rng(3)
    raw = 20000 + cv2.GaussianBlur(rng.normal(0, 300, (512, 640)).astype(np.float32), (0, 0), 3)
    raw += 200 * np.sin(np.mgrid[:512, :640][1] / 40)
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path))
    events = []
    try:
        for i in range(220):
            t = i / 10
            frame = raw + rng.normal(0, 20, raw.shape)
            if t >= 10:
                height = int(size * min(1, (t - 10) / 0.5))
                frame[300 - height : 300, 250 : 250 + int(1.5 * height)] += 4000
            frame = np.clip((frame - frame.min()) / np.ptp(frame) * 255, 0, 255).astype(np.uint8)
            events.extend((t, event) for event in step(node, frame, t))
        fire = [(t, event) for t, event in events if t >= 10]
        assert fire, "main alerts on this fire; AGC must not make it a scene baseline"
        assert fire[0][0] <= 16
        assert node.monitoring_reset["count"] == 0
        assert not node.outbox.monitoring_reset().get("requires_recommissioning", False)
    finally:
        node.outbox.close()


@pytest.mark.parametrize("bump_at", [9.0, 11.5])
def test_fire_near_registered_small_bump_restores_main_alert(tmp_path, bump_at):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path))
    try:
        events = fire_with_bumps(node, bump_at=bump_at)
        fire = [(t, event) for t, event in events if t >= 10]
        assert fire, "main alerts; a registered small bump must not absorb a new fire into baseline"
        assert fire[0][0] <= 18
        assert node.monitoring_reset["count"] == 0
    finally:
        node.outbox.close()


def test_incoherent_change_pauses_without_rebaselining_or_recommissioning(tmp_path, monkeypatch):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path))
    try:
        base = texture()
        for i in range(20):
            step(node, base, i / 10)
        baseline = node.det._baseline.copy()
        monkeypatch.setattr(node.det, "process", lambda frame: FrameResult([], 1, 0, False, camera_unstable=True))
        for i in range(20, 60):
            step(node, base, i / 10)
        assert node.camera_unstable
        assert node.monitoring_reset["count"] == 0
        assert np.array_equal(node.det._baseline, baseline)
        assert node.outbox.monitoring_reset() == {"count": 0}
    finally:
        node.outbox.close()


@pytest.mark.parametrize("threshold,dx", [(3, 1.5), (5, 2.5), (10, 4)])
def test_configured_motion_threshold_allows_registered_subthreshold_shifts(threshold, dx):
    det = ThermalDetector(DetectorParams(cam_shift_px=threshold))
    base = texture()
    det.process(base)
    result = det.process(translate(base, dx))
    assert result.camera_transform is not None
    assert result.camera_shift == pytest.approx(dx, abs=0.6)
    assert not result.camera_unstable


def test_subthreshold_gusts_do_not_pause_or_restart_fire_verification(tmp_path):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path))
    try:
        events = fire_with_bumps(node, gusts=True)
        assert any(10 <= t <= 14.5 for t, _ in events)
        assert node.camera_unstable_frames == 0
        assert node.camera_unstable_s == 0
    finally:
        node.outbox.close()


def test_prolonged_instability_emits_low_priority_status_and_recovers(tmp_path, monkeypatch, caplog):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path))
    base = texture()
    monkeypatch.setattr(node.det, "process", lambda frame: FrameResult([], 1, 0, False, camera_unstable=True))
    try:
        for i in range(140):
            step(node, base, i / 10)
        status = node.status()
        assert status["camera_blind"]
        assert status["camera_unstable_duration_s"] >= 13
        assert len(status["operator_notices"]) == 1
        notice = status["operator_notices"][0]
        assert notice["code"] == "camera_unstable" and notice["priority"] == "low"
        assert sum("camera remains unstable" in record.message for record in caplog.records) == 1
        monkeypatch.setattr(node.det, "process", lambda frame: FrameResult([], 1, 0, False))
        step(node, base, 17)
        assert not node.status()["camera_blind"]
        assert node.status()["operator_notices"] == []
    finally:
        node.outbox.close()


def test_sustained_resolution_change_disables_corridors_once_and_keeps_thermal_alerts(tmp_path, caplog):
    corridor = CorridorConfig("gate", "Gate", "Site", ((60, 60), (300, 60), (300, 240), (60, 240)), 50, 30, 20, "fixed-site", 40, 30, 10)
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path, corridors=(corridor,)))
    base = texture()
    smaller = cv2.resize(base, (320, 256), interpolation=cv2.INTER_AREA)
    events = []
    try:
        for i in range(450):
            t = i / 10
            frame = base if t < 10 else smaller.copy()
            if t >= 30:
                frame[100:115, 150:165] = 250
            events.extend((t, event) for event in step(node, frame, t))
        assert any(t >= 30 for t, _ in events)
        assert node._frame_shape == smaller.shape
        assert node.obstruction.disabled
        assert sum("obstruction corridors disabled" in record.message for record in caplog.records) == 1
    finally:
        node.outbox.close()


@pytest.mark.parametrize("height,width", [(160, 200), (260, 300)])
def test_large_textured_foreground_is_not_ego_motion_or_monitoring_reset(tmp_path, height, width):
    base = texture(seed=1, sigma=6)
    truck = texture(seed=2, sigma=40, shape=(height, width), blur=1.5) + 50
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path))
    try:
        step(node, base, 0)
        for i in range(40):
            frame = base.copy()
            x = 5 + i * 8
            frame[250 : 250 + height, x : x + width] = truck
            step(node, frame, (i + 1) / 10)
            assert not node.camera_unstable
        assert node.monitoring_reset["count"] == 0
        assert node.outbox.monitoring_reset() == {"count": 0}
    finally:
        node.outbox.close()


def test_motion_window_is_cached_and_phase_input_is_downscaled(monkeypatch):
    base = texture().astype(np.float32)
    calls, sizes = [], []
    create_window, phase = cv2.createHanningWindow, cv2.phaseCorrelate

    def record_window(size, kind):
        calls.append(size)
        return create_window(size, kind)

    def record_phase(previous, current, window):
        sizes.append(current.shape)
        return phase(previous, current, window)

    monkeypatch.setattr(cv2, "createHanningWindow", record_window)
    monkeypatch.setattr(cv2, "phaseCorrelate", record_phase)
    for _ in range(6):
        assert not estimate_motion(base, base, 1, 3).unstable
    assert len(calls) <= 1
    assert sizes and all(height <= 128 and width <= 160 for height, width in sizes)


def test_hotspot_already_in_a_new_view_after_a_real_pan_is_baseline(tmp_path):
    world = texture(shape=(512, 960))
    world[200:230, 820:850] = 240
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path))
    events = []
    try:
        for i in range(260):
            t = i / 10
            x = int(np.clip((t - 3) * 30, 0, 300))
            events.extend((t, event) for event in step(node, world[:, x : x + 640].copy(), t))
        assert node.monitoring_reset["count"] == 1
        assert not events
        assert node.suppressed_baseline >= 1
    finally:
        node.outbox.close()


def run_scene(node, duration_s, draw):
    events = []
    for i in range(int(duration_s * 10)):
        t = i / 10
        events.extend((t, event) for event in step(node, draw(t), t))
    return events


def facade():
    frame = texture()
    frame[100:120, 500:520] = 230
    return frame


def shaken(frame, t, start, end=None, dx=6):
    end = start + 1.0 if end is None else end
    if start <= t < end:
        return translate(frame, dx if int(t * 10) % 2 else -dx)
    return frame


@pytest.mark.parametrize("placed_at", [12.0, 12.6, 13.2, 14.3])
def test_constant_object_placed_during_or_just_after_a_bump_alerts(tmp_path, placed_at):
    def draw(t):
        frame = facade()
        if t >= placed_at:
            frame[300:320, 200:220] = 235
        return shaken(frame, t, 12.0)

    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path))
    try:
        events = run_scene(node, 30, draw)
        late = [(t, event) for t, event in events if event.attrs["verified"] != "present-at-startup" and event.attrs["bbox_xywh"][0] < 300]
        assert late and late[0][0] <= max(placed_at, 15.0) + 5
    finally:
        node.outbox.close()


def test_static_track_in_verification_when_a_bump_starts_still_alerts(tmp_path):
    def draw(t):
        frame = facade()
        if t >= 10.0:
            frame[300:320, 200:220] = 235
        return shaken(frame, t, 11.5)

    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path))
    try:
        events = run_scene(node, 25, draw)
        assert any(event.attrs["bbox_xywh"][0] < 300 and event.attrs["verified"] != "present-at-startup" for _, event in events)
    finally:
        node.outbox.close()


def test_hot_source_present_at_startup_gets_one_low_priority_notice(tmp_path):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path))
    try:
        events = run_scene(node, 40, lambda t: facade())
        assert len(events) == 1
        t, notice = events[0]
        assert t <= 6
        assert notice.attrs["verified"] == "present-at-startup" and notice.attrs["priority"] == "low"
        assert node.status()["startup_notices"] == 1
    finally:
        node.outbox.close()


@pytest.mark.parametrize("disturbance", ["bump", "brightness"])
def test_reborn_track_on_a_baseline_hotspot_stays_baseline(tmp_path, disturbance):
    def draw(t):
        frame = facade()
        if disturbance == "brightness" and t >= 15:
            frame = cv2.add(frame, 12)
        if disturbance == "bump":
            frame = shaken(frame, t, 15.0, 15.6, dx=8)
        if 15.0 <= t < 15.6:
            frame[100:120, 500:520] = frame[130:150, 500:520]
        return frame

    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path))
    try:
        events = run_scene(node, 40, draw)
        assert [event.attrs["verified"] for _, event in events] == ["present-at-startup"]
    finally:
        node.outbox.close()


def test_growing_source_alerted_while_still_growing_is_not_realerted_within_cooldown(tmp_path):
    def draw(t):
        frame = texture()
        if t >= 8:
            radius = min(14, 5 + (t - 8) * 0.8)
            cv2.circle(frame, (320, 300), int(radius), 245, -1)
        return frame

    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(50, 30), data_dir=tmp_path))
    try:
        events = run_scene(node, 40, draw)
        fire = [event for _, event in events if abs(event.attrs["bbox_xywh"][0] - 310) < 30]
        assert len(fire) == 1, [(event.attrs["verified"], event.attrs["bbox_xywh"]) for event in fire]
        assert fire[0].attrs["verified"].startswith("static")
    finally:
        node.outbox.close()


def pairwise_merge(blobs, contain_frac, gap_px):
    items = list(blobs)
    merged = True
    while merged:
        merged = False
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a, b = items[i], items[j]
                gap = max(max(0, max(a.x, b.x) - min(a.x + a.w, b.x + b.w)), max(0, max(a.y, b.y) - min(a.y + a.h, b.y + b.h)))
                ix = max(0, min(a.x + a.w, b.x + b.w) - max(a.x, b.x))
                iy = max(0, min(a.y + a.h, b.y + b.h) - max(a.y, b.y))
                if gap <= gap_px or ix * iy / max(min(a.w * a.h, b.w * b.h), 1) >= contain_frac:
                    items[i] = _pair(a, b)
                    del items[j]
                    merged = True
                    break
            if merged:
                break
    return items


def _pair(a, b):
    x0, y0 = min(a.x, b.x), min(a.y, b.y)
    x1, y1 = max(a.x + a.w, b.x + b.w), max(a.y + a.h, b.y + b.h)
    area = a.area + b.area
    mf = (a.motion_frac * a.area + b.motion_frac * b.area) / max(area, 1)
    mean_z = (a.mean_z * a.area + b.mean_z * b.area) / max(area, 1)
    return Blob(
        x0, y0, x1 - x0, y1 - y0, area, max(a.peak_z, b.peak_z), mean_z, mf, "warm_moving" if mf > 0.3 else "hotspot", a.scene_baseline and b.scene_baseline
    )


def test_vectorised_blob_merge_matches_pairwise_merge():
    rng = np.random.default_rng(9)
    for _ in range(200):
        blobs = [
            Blob(
                *(int(v) for v in rng.integers((0, 0, 1, 1, 1), (600, 480, 60, 60, 900))),
                float(rng.random() * 9),
                float(rng.random() * 5),
                float(rng.random()),
                "hotspot",
                bool(rng.random() < 0.5),
            )
            for _ in range(int(rng.integers(1, 40)))
        ]
        key = lambda b: (b.bbox, b.area, round(b.peak_z, 9), round(b.mean_z, 6), round(b.motion_frac, 6), b.label, b.scene_baseline)
        assert [key(b) for b in merge_blobs(blobs, 0.6, 12)] == [key(b) for b in pairwise_merge(blobs, 0.6, 12)]
