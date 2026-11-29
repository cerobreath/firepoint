from collections import deque
from dataclasses import replace
from datetime import UTC, datetime

import cv2
import numpy as np
import pytest
from test_edge import H, W, _blob, _moving_alerts, _person, _run_node, scene

from firepoint_edge.config import EdgeConfig, SiteConfig
from firepoint_edge.detector import FrameResult
from firepoint_edge.locate import Placement
from firepoint_edge.node import EdgeNode
from firepoint_edge.tracker import Observation, Track


@pytest.mark.parametrize("second_value", [210, 240])
def test_different_intruder_in_same_region_gets_a_moving_alert(tmp_path, second_value):
    rng = np.random.default_rng(110)
    frames = []
    for i in range(150):
        frame = scene(rng)
        if i < 35:
            _person(frame, 60 + 5 * i, 150, 210)
        elif i >= 90:
            _person(frame, 60 + 5 * (i - 90), 150, second_value)
        frames.append(frame)
    _, alerts = _run_node(tmp_path, frames)
    assert len(_moving_alerts(alerts)) == 2
    assert len({ev.attrs["track_id"] for ev in alerts}) == 2


def test_person_walking_during_camera_settle_keeps_alerted_identity(tmp_path):
    rng = np.random.default_rng(111)
    texture = cv2.GaussianBlur(rng.normal(0, 150, (H, W)).astype(np.float32), (0, 0), 4)
    frames = []
    for i in range(120):
        frame = np.clip(scene(rng).astype(np.float32) + texture, 0, 255).astype(np.uint8)
        _person(frame, 40 + 4 * i, 200, 235)
        if i >= 35:
            frame = np.roll(frame, 6 * min(i - 34, 2), axis=1)
        frames.append(frame)
    node, alerts = _run_node(tmp_path, frames)
    assert node.camera_moves == 1
    assert len(_moving_alerts(alerts)) == 1, [(ev.attrs["track_id"], ev.attrs["bbox_xywh"]) for ev in alerts]


def track(tid=1, box=(100, 100, 30, 80), z=12, t=10.0):
    tr = Track(tid, box, "hotspot", t - 1, t, confirmed=True, hits=10, peak_z=z, peak_bbox=box, peak_t=t)
    tr.hist = deque([Observation(t - 0.1, z * 0.8, box[0] + box[2] / 2, box[1] + box[3] / 2, z)])
    return tr


def test_evidence_bbox_crop_and_projection_use_the_decision_frame(tmp_path, monkeypatch):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(0, 0), data_dir=tmp_path))
    tr = track()
    tr.bbox = (150, 100, 30, 80)
    tr.last_t = 12.0
    seen = []
    original_place = node.locator.place

    def place(box, shape, t):
        seen.append((box, shape, t))
        return original_place(box, shape, t)

    monkeypatch.setattr(node.locator, "place", place)
    try:
        ev = node._alert(tr, np.zeros((H, W), np.uint8), datetime.now(UTC), 12.0, "moving")[0]
        assert ev.attrs["bbox_xywh"] == list(tr.bbox)
        assert ev.attrs["peak_bbox_xywh"] == list(tr.peak_bbox)
        assert seen == [(tr.bbox, (W, H), tr.last_t)]
    finally:
        node.outbox.close()


def test_pending_track_cannot_alert_on_a_frame_where_it_was_not_seen(tmp_path, monkeypatch):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(0, 0), data_dir=tmp_path))
    frame = np.zeros((H, W), np.uint8)
    try:
        for i in range(40):
            blobs = [_blob(100, 100, 30, 40, 10)] if i < 25 else []
            monkeypatch.setattr(node.det, "process", lambda f, blobs=blobs: FrameResult(blobs, 1, 0, False))
            assert node.step(frame, datetime.now(UTC), i / 10, keep_preview=False) == []
    finally:
        node.outbox.close()


@pytest.mark.parametrize(
    ("first_kind", "second_kind", "first_z", "second_z", "merged", "expected"),
    [
        ("moving", "static", 10, 20, False, 1),
        ("static", "moving", 20, 10, False, 1),
        ("moving", "moving", 10, 10, False, 1),
        ("static", "static", 10, 10, True, 1),
        ("moving", "static", 10, 10, False, 0),
        ("static", "moving", 10, 10, False, 0),
        ("static", "static", 10, 10, False, 0),
    ],
)
def test_ground_dedup_uses_kind_contrast_and_identity(tmp_path, monkeypatch, first_kind, second_kind, first_z, second_z, merged, expected):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(0, 0), data_dir=tmp_path))
    p = Placement({"type": "Point", "coordinates": [0, 0]}, (0, 0), 5, "drone-projected", True)
    monkeypatch.setattr(node.locator, "place", lambda *a: p)
    try:
        gray = np.zeros((H, W), np.uint8)
        assert len(node._alert(track(z=first_z), gray, datetime.now(UTC), 10, first_kind)) == 1
        node.regions.clear()
        if merged:
            node.grown_from[2] = {1}
        alerts = node._alert(track(tid=2, box=(300, 100, 30, 80), z=second_z, t=20), gray, datetime.now(UTC), 20, second_kind)
        assert len(alerts) == expected
    finally:
        node.outbox.close()


@pytest.mark.parametrize("growth", ["area", "contrast"])
def test_alerted_static_track_realerts_once_for_sustained_growth(tmp_path, growth):
    rng = np.random.default_rng(112)
    frames = []
    for i in range(180):
        frame = scene(rng)
        width = 40 + min(24, max(0, i - 60)) if growth == "area" else 40
        value = 180 + min(60, max(0, i - 60)) if growth == "contrast" else 230
        frame[200:240, 300 : 300 + width] = value
        frames.append(frame)
    _, alerts = _run_node(tmp_path, frames)
    assert len(alerts) == 2, [(ev.attrs["track_id"], ev.attrs["bbox_xywh"], ev.magnitude) for ev in alerts]
    assert len({ev.attrs["track_id"] for ev in alerts}) == 1
    assert all(ev.attrs["verified"].startswith("static") for ev in alerts)


def test_brief_static_growth_does_not_realert(tmp_path):
    rng = np.random.default_rng(113)
    frames = []
    for i in range(140):
        frame = scene(rng)
        width = 64 if 60 <= i < 65 or 80 <= i < 85 else 40
        frame[200:240, 300 : 300 + width] = 230
        frames.append(frame)
    _, alerts = _run_node(tmp_path, frames)
    assert len(alerts) == 1


def test_track_ids_are_not_reused_after_view_reset(tmp_path):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(0, 0), data_dir=tmp_path))
    try:
        node.trk.update([_blob(100, 100, 30, 80, 10)], 1)
        first = next(iter(node.trk.tracks))
        node._reset_view()
        node.trk.update([_blob(100, 100, 30, 80, 10)], 2)
        assert next(iter(node.trk.tracks)) != first
    finally:
        node.outbox.close()


def test_sustained_static_growth_bypasses_image_and_ground_cooldowns(tmp_path, monkeypatch):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(0, 0), data_dir=tmp_path))
    node.det.p = replace(node.det.p, scene_baseline_frames=0)
    node.cfg = replace(node.cfg, detector=node.det.p)
    p = Placement({"type": "Point", "coordinates": [0, 0]}, (0, 0), 5, "drone-projected", True)
    monkeypatch.setattr(node.locator, "place", lambda *a: p)
    frame = np.zeros((H, W), np.uint8)
    alerts = []
    try:
        for i in range(140):
            width = 20 + min(12, max(0, i - 60))
            blob = _blob(100, 100, width, 20, 10)
            monkeypatch.setattr(node.det, "process", lambda f, blob=blob: FrameResult([blob], 1, 0, False))
            alerts += node.step(frame, datetime.now(UTC), i / 10, keep_preview=False)
        assert len(alerts) == 2 and node.suppressed_ground == 0
        assert len({ev.attrs["track_id"] for ev in alerts}) == 1
    finally:
        node.outbox.close()
