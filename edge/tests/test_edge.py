import json
import threading
from dataclasses import replace
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import pytest

from firepoint_edge.config import EdgeConfig, SiteConfig
from firepoint_edge.detector import Blob, DetectorParams, ThermalDetector
from firepoint_edge.node import EdgeNode
from firepoint_edge.store import Outbox
from firepoint_edge.sync import Syncer, wait_for
from firepoint_edge.tracker import Tracker

H, W = 512, 640


def scene(rng, hot=None, mover=None, gain=1.0, offset=0.0):
    f = 90 + 10 * np.sin(np.linspace(0, 3, W))[None, :] + rng.normal(0, 3, (H, W))
    if hot:
        x, y, s = hot
        f[y : y + s, x : x + s] = 220
    if mover:
        x, y, s = mover
        f[y : y + s, x : x + s] = 170
    return np.clip(f * gain + offset, 0, 255).astype(np.uint8)


def run(det, frames):
    return [det.process(f) for f in frames]


def test_noise_only_gives_no_blobs():
    rng = np.random.default_rng(0)
    det = ThermalDetector()
    res = run(det, [scene(rng) for _ in range(40)])
    assert sum(len(r.blobs) for r in res[20:]) == 0


def test_static_hotspot_found_and_located():
    rng = np.random.default_rng(1)
    det = ThermalDetector()
    r = run(det, [scene(rng, hot=(300, 200, 24)) for _ in range(5)])[-1]
    assert len(r.blobs) == 1
    b = r.blobs[0]
    assert abs(b.x - 300) <= 4 and abs(b.y - 200) <= 4 and b.label == "hotspot"


def test_agc_jump_does_not_create_false_movers():
    rng = np.random.default_rng(2)
    det = ThermalDetector()
    run(det, [scene(rng) for _ in range(30)])
    res = run(det, [scene(rng, gain=0.7, offset=20) for _ in range(10)])
    assert all(len(r.blobs) == 0 for r in res), [len(r.blobs) for r in res]


def test_mover_detected_after_warmup():
    rng = np.random.default_rng(3)
    det = ThermalDetector(DetectorParams(z_static=99))
    run(det, [scene(rng) for _ in range(30)])
    res = run(det, [scene(rng, mover=(100 + 6 * i, 300, 30)) for i in range(5)])
    assert any(b.label == "warm_moving" for b in res[-1].blobs)


def test_tracker_confirms_once_and_ignores_flicker():
    rng = np.random.default_rng(4)
    det, trk = ThermalDetector(), Tracker()
    confirmed = []
    for i in range(30):
        hot = (300, 200, 24) if i % 1 == 0 else None
        flick = (50, 50, 20) if i == 7 else None
        f = scene(rng, hot=hot)
        if flick:
            f[50:70, 50:70] = 230
        c, _ = trk.update(det.process(f).blobs, float(i))
        confirmed += c
    assert len(confirmed) == 1 and confirmed[0].bbox[0] == pytest.approx(300, abs=4)


def test_outbox_is_idempotent(tmp_path):
    ob = Outbox(tmp_path / "o.sqlite")
    assert ob.put({"evidence_id": "a", "x": 1}) is True
    assert ob.put({"evidence_id": "a", "x": 2}) is False
    assert ob.counts() == {"total": 1, "pending": 1, "dead_letter": 0}
    ob.mark_synced(["a"])
    assert ob.counts() == {"total": 1, "pending": 0, "dead_letter": 0}


def test_node_end_to_end_offline_then_sync(tmp_path):
    rng = np.random.default_rng(5)
    received: dict[str, dict] = {}

    class Srv(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            for it in body["items"]:
                received[it["evidence_id"]] = it
            out = json.dumps({"accepted": [it["evidence_id"] for it in body["items"]]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Srv)
    port = srv.server_address[1]
    cfg = EdgeConfig(
        device_id="t",
        source="none",
        site=SiteConfig(50.0, 30.0),
        data_dir=tmp_path,
        server=f"http://127.0.0.1:{port}",
        detector=DetectorParams(scene_baseline_frames=0),
    )
    node = EdgeNode(cfg)
    node.syncer = Syncer(node.outbox, cfg.server, "t", interval_s=0.05, max_backoff_s=0.2, timeout_s=0.5)
    for i in range(12):
        node.step(scene(rng, hot=(300, 200, 24)), datetime.now(UTC), float(i), keep_preview=False)
    assert node.outbox.counts()["pending"] == 1
    ev = node.outbox.pending()[0][1]
    assert ev["sensor"] == "thermal-ground" and ev["kind"] == "thermal_anomaly"
    assert ev["attrs"]["position_source"] == "fixed-site" and ev["attrs"]["relative_only"] is True

    srv.server_close()
    node.syncer.start()
    assert wait_for(lambda: node.syncer.state["online"] is False, 3)
    assert node.outbox.counts()["pending"] == 1

    srv = ThreadingHTTPServer(("127.0.0.1", port), Srv)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        assert wait_for(lambda: node.outbox.counts()["pending"] == 0, 5)
        assert list(received) == [ev["evidence_id"]]
        assert node.syncer.state["online"] is True
    finally:
        node.syncer.stop()
        srv.shutdown()
        node.outbox.close()


def test_body_and_feet_become_one_object():
    rng = np.random.default_rng(10)
    det = ThermalDetector()
    f = scene(rng)
    f[100:300, 500:580] = 210
    f[306:330, 505:525] = 200
    f[306:330, 555:575] = 200
    r = det.process(f)
    assert len(r.blobs) == 1
    b = r.blobs[0]
    assert b.y <= 102 and b.y + b.h >= 326


def _run_node(tmp_path, frames, **cfg_kw):
    cfg = EdgeConfig(device_id="t", source="none", site=SiteConfig(50.0, 30.0), data_dir=tmp_path, **cfg_kw)
    cfg = replace(cfg, detector=replace(cfg.detector, scene_baseline_frames=0))
    node = EdgeNode(cfg)
    alerts = []
    for i, f in enumerate(frames):
        alerts += node.step(f, datetime.now(UTC), i * 0.1, keep_preview=False)
    node.outbox.close()
    return node, alerts


def test_cooling_imprint_is_suppressed_but_stable_heat_alerts(tmp_path):
    rng = np.random.default_rng(11)
    cooling = []
    for i in range(80):
        f = scene(rng)
        f[200:240, 300:360] = int(200 - 0.9 * i)
        cooling.append(f)
    node, alerts = _run_node(tmp_path / "a", cooling)
    assert alerts == [] and node.suppressed_residual == 1

    stable = []
    for _ in range(80):
        f = scene(rng)
        f[200:240, 300:360] = 200
        stable.append(f)
    node, alerts = _run_node(tmp_path / "b", stable)
    assert len(alerts) == 1 and alerts[0].attrs["verified"].startswith("static-stable")


def test_occluded_track_keeps_identity():
    rng = np.random.default_rng(12)
    det, trk = ThermalDetector(), Tracker()
    confirmed = []
    for i in range(60):
        hot = None if 20 <= i < 40 else (300, 200, 24)
        c, _ = trk.update(det.process(scene(rng, hot=hot)).blobs, i * 0.1)
        confirmed += c
    assert len(confirmed) == 1
    assert next(iter(trk.tracks.values())).revived == 1


def test_camera_motion_pauses_alerts_then_rebuilds_scene(tmp_path):
    rng = np.random.default_rng(13)
    import cv2

    texture = cv2.GaussianBlur(rng.normal(0, 350, (H, W)).astype(np.float32), (0, 0), 4)
    frames = []
    for i in range(120):
        f = np.clip(scene(rng, hot=(300, 200, 30)).astype(np.float32) + texture, 0, 255).astype(np.uint8)
        f[350:420, 100:180] = 150
        if 40 <= i < 55:
            f = np.roll(f, 4 * (i - 39), axis=1)
        elif i >= 55:
            f = np.roll(f, 4 * 16, axis=1)
        frames.append(f)
    node, alerts = _run_node(tmp_path, frames)
    assert node.camera_moves == 1
    times = [datetime.fromisoformat(a.observed_at) for a in alerts]
    assert len(alerts) >= 2, "startup baseline is disabled in this post-startup tracking fixture"
    assert all(a.attrs["verified"] != "moving" for a in alerts), "a pan must not create moving-object alerts"
    assert times == sorted(times)


def test_hot_body_entering_with_agc_reaction_gives_no_background_false_alarms():
    rng = np.random.default_rng(20)
    det = ThermalDetector()
    run(det, [scene(rng) for _ in range(30)])
    res = []
    for _ in range(10):
        f = scene(rng).astype(np.float32)
        f[50:250, 50:250] = 240
        f = np.clip(f * 0.8, 0, 255)
        res.append(det.process(f.astype(np.uint8)))
    for r in res[2:]:
        outside = [b for b in r.blobs if not (b.x >= 40 and b.y >= 40 and b.x + b.w <= 262 and b.y + b.h <= 262)]
        assert outside == [], outside


def _person(f, x, y, v=210):
    f[y : y + 80, x : x + 30] = v


def test_imprint_where_a_person_stood_is_suppressed_even_if_not_yet_cooling(tmp_path):
    rng = np.random.default_rng(21)
    frames = []
    for i in range(30):
        f = scene(rng)
        _person(f, 100 + 7 * i, 200)
        frames.append(f)
    for _ in range(30):
        f = scene(rng)
        _person(f, 310, 200)
        frames.append(f)
    for i in range(60):
        f = scene(rng)
        f[240:280, 312:338] = 165
        _person(f, 310 + 6 * (i + 1), 200)
        frames.append(f)
    node, alerts = _run_node(tmp_path, frames)
    imprint_alerts = [a for a in alerts if a.attrs["bbox_xywh"][0] in range(290, 340) and a.attrs["verified"] != "moving"]
    assert imprint_alerts == [] and node.suppressed_residual >= 1


def test_mirror_reflection_of_a_moving_person_is_suppressed(tmp_path):
    rng = np.random.default_rng(22)
    frames = []
    for i in range(50):
        f = scene(rng)
        x = 60 + 4 * i
        _person(f, x, 150, 215)
        _person(f, 600 - x, 150, 135)
        frames.append(f)
    node, alerts = _run_node(tmp_path, frames)
    assert node.suppressed_reflection >= 1
    assert all(a.magnitude > 10 for a in alerts), [(a.attrs["bbox_xywh"], a.magnitude) for a in alerts]


def test_hotspot_hidden_during_verification_still_alerts(tmp_path):
    rng = np.random.default_rng(30)
    frames = []
    for i in range(80):
        f = scene(rng)
        hidden_beyond_max_misses = 10 <= i < 28
        if not hidden_beyond_max_misses:
            f[200:240, 300:360] = 200
        frames.append(f)
    node, alerts = _run_node(tmp_path, frames)
    assert len(alerts) == 1 and alerts[0].attrs["revived"] == 1
    assert node.dropped_transient == 0


def test_weak_track_that_heats_up_alerts(tmp_path):
    rng = np.random.default_rng(31)
    weak, hot = 110, 200
    frames = []
    for i in range(140):
        f = scene(rng)
        f[200:240, 300:360] = weak if i < 60 else hot
        frames.append(f)
    node, alerts = _run_node(tmp_path, frames[:60])
    assert alerts == [] and node.suppressed_weak == 1
    node, alerts = _run_node(tmp_path / "full", frames)
    assert len(alerts) == 1 and alerts[0].magnitude > 20
    assert alerts[0].attrs["verified"].startswith("static-stable") and node.suppressed_weak == 1


def test_stable_weak_track_never_alerts(tmp_path):
    rng = np.random.default_rng(34)
    frames = []
    for _ in range(300):
        f = scene(rng)
        f[200:240, 300:360] = 110
        frames.append(f)
    node, alerts = _run_node(tmp_path, frames)
    assert alerts == [] and node.suppressed_weak == 1


def _sky_over_warm_ground(rng, fire=None):
    horizon = int(H * 0.65)
    f = np.empty((H, W))
    f[:horizon] = rng.normal(60, 1.5, (horizon, W))
    f[horizon:] = rng.normal(120, 4, (H - horizon, W))
    if fire:
        x, y, s = fire
        f[y : y + s, x : x + s] = 220
    return np.clip(f, 0, 255).astype(np.uint8)


def test_large_warm_region_does_not_blind_the_detector():
    rng = np.random.default_rng(32)
    det = ThermalDetector()
    res = run(det, [_sky_over_warm_ground(rng, fire=(300, 400, 20)) for _ in range(30)])
    for r in res:
        assert not r.agc_shock
        assert len(r.blobs) == 1, [b.bbox for b in r.blobs]
        b = r.blobs[0]
        assert abs(b.x - 300) <= 4 and abs(b.y - 400) <= 4 and b.w <= 30 and b.h <= 30


def test_large_warm_region_alone_is_scene_not_hotspot():
    rng = np.random.default_rng(35)
    det = ThermalDetector()
    res = run(det, [_sky_over_warm_ground(rng) for _ in range(30)])
    assert all(not r.agc_shock and r.blobs == [] for r in res), [(r.agc_shock, len(r.blobs)) for r in res]


def test_fire_near_where_a_person_vanished_alerts(tmp_path):
    rng = np.random.default_rng(33)
    frames = []
    for i in range(40):
        f = scene(rng)
        _person(f, 60 + 8 * i, 200)
        frames.append(f)
    frames += [scene(rng) for _ in range(20)]
    for _ in range(60):
        f = scene(rng)
        f[290:310, 380:400] = 220
        frames.append(f)
    _node, alerts = _run_node(tmp_path, frames)
    fire = [a for a in alerts if a.attrs["verified"] != "moving"]
    assert len(fire) == 1 and fire[0].attrs["revived"] == 0
    assert abs(fire[0].attrs["bbox_xywh"][0] - 380) <= 4 and abs(fire[0].attrs["bbox_xywh"][1] - 290) <= 4


def _blob(x, y, w, h, z):
    return Blob(x, y, w, h, w * h, z, 0.8 * z, 0.0, "hotspot")


def _tracker_with_ended_track(z=10.0):
    trk = Tracker()
    for i in range(10):
        trk.update([_blob(300, 200, 30, 80, z)], i * 0.1)
    for i in range(10, 27):
        trk.update([], i * 0.1)
    assert trk.tracks == {} and trk.is_revivable(1)
    return trk


@pytest.mark.parametrize(
    ("blob", "revived"),
    [
        (_blob(305, 210, 30, 80, 11.0), True),
        (_blob(310, 230, 12, 12, 10.0), False),
        (_blob(305, 210, 30, 80, 40.0), False),
    ],
    ids=["same-object", "much-smaller", "much-hotter"],
)
def test_reid_requires_similar_size_and_contrast(blob, revived):
    trk = _tracker_with_ended_track()
    trk.update([blob], 2.7)
    assert (1 in trk.tracks) is revived


def _moving_alerts(alerts):
    return [a for a in alerts if a.attrs["verified"] == "moving"]


def test_person_passing_a_warm_patch_alerts_once(tmp_path):
    rng = np.random.default_rng(40)
    frames = []
    for i in range(130):
        f = scene(rng)
        f[170:190, 330:362] = 110
        _person(f, 560 - 4 * i, 152)
        frames.append(f)
    _node, alerts = _run_node(tmp_path, frames)
    assert len(_moving_alerts(alerts)) == 1, [(a.attrs["track_id"], a.attrs["bbox_xywh"]) for a in alerts]


def test_two_people_separating_alert_once_each(tmp_path):
    rng = np.random.default_rng(41)
    frames = []
    for i in range(100):
        f = scene(rng)
        _person(f, 40 + 5 * i, 150)
        _person(f, 76 + 5 * i, 150 + max(0, 3 * (i - 40)) if i < 90 else 300)
        frames.append(f)
    _node, alerts = _run_node(tmp_path, frames)
    assert len(_moving_alerts(alerts)) == 2, [(a.attrs["track_id"], a.attrs["bbox_xywh"]) for a in alerts]


def test_fire_next_to_a_person_is_reported_and_the_person_alerts_once(tmp_path):
    rng = np.random.default_rng(42)
    fire_x = 40 + 6 * 45 + 34
    frames = []
    for i in range(125):
        f = scene(rng)
        _person(f, 40 + 6 * min(i, 45) - 6 * max(0, i - 75), 200)
        if i >= 55:
            f[240:280, fire_x : fire_x + 36] = min(240, 180 + (i - 55))
        frames.append(f)
    _node, alerts = _run_node(tmp_path, frames)
    fire = [a for a in alerts if a.attrs["verified"] != "moving"]
    assert len(_moving_alerts(alerts)) == 1, [(a.attrs["track_id"], a.attrs["bbox_xywh"]) for a in _moving_alerts(alerts)]
    assert len(fire) == 1
    x, _y, w, _h = fire[0].attrs["bbox_xywh"]
    assert x <= fire_x and x + w >= fire_x + 36


def _person_stands_then_leaves(rng, spot_painter):
    frames = []
    for i in range(30):
        f = scene(rng)
        _person(f, 100 + 7 * i, 200)
        frames.append(f)
    for _ in range(30):
        f = scene(rng)
        _person(f, 310, 200)
        frames.append(f)
    for i in range(60):
        f = scene(rng)
        spot_painter(f)
        _person(f, 310 + 6 * (i + 1), 200)
        frames.append(f)
    return frames


def test_saturated_fire_where_a_person_stood_is_not_an_imprint(tmp_path):
    rng = np.random.default_rng(43)

    def fire(f):
        f[230:280, 310:340] = 255

    node, alerts = _run_node(tmp_path, _person_stands_then_leaves(rng, fire))
    fire_alerts = [a for a in alerts if a.attrs["verified"] != "moving" and a.attrs["bbox_xywh"][0] in range(300, 330)]
    assert len(fire_alerts) == 1 and node.suppressed_residual == 0


def test_person_standing_next_to_a_warm_patch_alerts_once(tmp_path):
    rng = np.random.default_rng(44)
    frames = []
    for i in range(110):
        f = scene(rng)
        f[230:250, 334:366] = 110
        _person(f, 40 + 6 * min(i, 43), 200)
        frames.append(f)
    _node, alerts = _run_node(tmp_path, frames)
    assert len(alerts) == 1 and alerts[0].attrs["verified"] == "moving", [(a.attrs["verified"], a.attrs["bbox_xywh"]) for a in alerts]


def test_fire_left_when_the_person_exits_at_the_frame_edge_alerts(tmp_path):
    rng = np.random.default_rng(45)
    frames = []
    for i in range(150):
        f = scene(rng)
        x = 10 - 12 * max(0, i - 90) if i >= 40 else 10 + 5 * (40 - i)
        f[200:280, max(0, x) : max(0, x + 30)] = 210
        if i >= 50:
            f[220:280, 44:94] = 205
        frames.append(f)
    _node, alerts = _run_node(tmp_path, frames)
    fire = [a for a in alerts if a.attrs["verified"] != "moving"]
    assert len(fire) == 1, [(a.attrs["verified"], a.attrs["bbox_xywh"]) for a in alerts]
    x, _y, w, _h = fire[0].attrs["bbox_xywh"]
    assert x <= 44 and x + w >= 94


def test_person_positions_from_before_a_camera_pan_do_not_suppress_new_hotspots(tmp_path):
    import cv2

    rng = np.random.default_rng(46)
    texture = cv2.GaussianBlur(rng.normal(0, 150, (H, W)).astype(np.float32), (0, 0), 4)
    frames = []
    for i in range(140):
        f = np.clip(scene(rng).astype(np.float32) + texture, 0, 255).astype(np.uint8)
        if i < 40:
            _person(f, 100 + 8 * i, 200, 230)
        if 45 <= i < 60:
            f = np.roll(f, 4 * (i - 44), axis=1)
        elif i >= 60:
            f = np.roll(f, 4 * 16, axis=1)
        if i >= 100:
            f[220:260, 300:340] = 175
        frames.append(f)
    node, alerts = _run_node(tmp_path, frames)
    assert node.camera_moves == 1
    hotspot = [a for a in alerts if a.attrs["verified"] != "moving" and abs(a.attrs["bbox_xywh"][0] - 300) <= 6]
    assert len(hotspot) == 1, [(a.attrs["verified"], a.attrs["bbox_xywh"]) for a in alerts]


def test_camera_shakes_do_not_re_alert_a_static_hotspot(tmp_path):
    import cv2

    rng = np.random.default_rng(47)
    texture = cv2.GaussianBlur(rng.normal(0, 150, (H, W)).astype(np.float32), (0, 0), 4)
    shaken = {j + k for j in (60, 120, 180, 240) for k in range(3)}
    frames = []
    for i in range(300):
        f = np.clip(scene(rng).astype(np.float32) + texture, 0, 255).astype(np.uint8)
        f[200:230, 300:330] = 235
        if i in shaken:
            f = np.roll(f, 5, axis=1)
        frames.append(f)
    node, alerts = _run_node(tmp_path, frames)
    assert node.camera_moves >= 3
    locations = [(round(a.attrs["bbox_xywh"][0] / 20), round(a.attrs["bbox_xywh"][1] / 20)) for a in alerts]
    assert len(locations) == len(set(locations)), [(a.attrs["verified"], a.attrs["bbox_xywh"]) for a in alerts]
    assert (15, 10) in locations and all(a.attrs["verified"].startswith("static") for a in alerts)


def test_camera_bumped_to_a_new_rest_position_keeps_alert_regions(tmp_path):
    import cv2

    rng = np.random.default_rng(48)
    texture = cv2.GaussianBlur(rng.normal(0, 150, (H, W)).astype(np.float32), (0, 0), 4)
    frames = []
    for i in range(200):
        f = np.clip(scene(rng).astype(np.float32) + texture, 0, 255).astype(np.uint8)
        f[200:230, 300:330] = 235
        if i >= 80:
            f = np.roll(f, 6 * min(i - 79, 2), axis=1)
        frames.append(f)
    _node, before_bump = _run_node(tmp_path / "before", frames[:80])
    node, alerts = _run_node(tmp_path / "all", frames)
    assert node.camera_moves == 1 and before_bump
    assert len(alerts) == len(before_bump), [(a.attrs["verified"], a.attrs["bbox_xywh"]) for a in alerts]


def _pair_walking_right(rng, second_value, gap):
    frames = []
    for i in range(60):
        f = scene(rng)
        _person(f, 60 + 5 * i, 150, 215)
        _person(f, 60 + 5 * i, 150 + 80 + gap, second_value)
        frames.append(f)
    return frames


def test_two_people_walking_side_by_side_both_alert(tmp_path):
    rng = np.random.default_rng(49)
    node, alerts = _run_node(tmp_path, _pair_walking_right(rng, 155, 30))
    assert len(_moving_alerts(alerts)) == 2 and node.suppressed_reflection == 0, [(a.attrs["bbox_xywh"], a.magnitude) for a in alerts]


def test_faint_same_direction_reflection_is_suppressed(tmp_path):
    rng = np.random.default_rng(50)
    node, alerts = _run_node(tmp_path, _pair_walking_right(rng, 122, 30))
    assert len(_moving_alerts(alerts)) == 1 and node.suppressed_reflection == 1, [(a.attrs["bbox_xywh"], a.magnitude) for a in alerts]


def test_fire_started_where_an_intruder_was_alerted_still_alerts(tmp_path):
    rng = np.random.default_rng(51)
    frames = []
    for i in range(110):
        f = scene(rng)
        _person(f, 40 + 6 * i if i < 90 else 600, 200)
        if i >= 40:
            f[250:280, 70:100] = 250
        frames.append(f)
    _node, alerts = _run_node(tmp_path, frames)
    fire = [a for a in alerts if a.attrs["verified"] != "moving"]
    assert len(_moving_alerts(alerts)) == 1 and len(fire) == 1, [(a.attrs["verified"], a.attrs["bbox_xywh"]) for a in alerts]


def test_fire_merging_with_an_alerted_hotspot_alerts(tmp_path):
    rng = np.random.default_rng(52)
    frames = []
    for i in range(120):
        f = scene(rng)
        f[200:240, 300:340] = 230
        if i >= 60:
            f[200:240, 344:384] = 230
        frames.append(f)
    _node, alerts = _run_node(tmp_path, frames)
    assert len(alerts) == 2, [(a.attrs["verified"], a.attrs["bbox_xywh"]) for a in alerts]


def test_hotspot_re_tracked_after_a_long_occlusion_does_not_alert_again(tmp_path):
    rng = np.random.default_rng(53)
    frames = []
    for i in range(150):
        f = scene(rng)
        if not 50 <= i < 90:
            f[200:240, 300:340] = 230
        frames.append(f)
    _node, alerts = _run_node(tmp_path, frames)
    assert len(alerts) == 1, [(a.attrs["verified"], a.attrs["bbox_xywh"]) for a in alerts]


def test_evidence_frame_shows_the_whole_scene_with_the_detection_boxed():
    import cv2
    import numpy as np

    from firepoint_edge.node import EVIDENCE_FRAME_MAX_BYTES, evidence_frame_jpeg

    yy, xx = np.mgrid[0:512, 0:640]
    gray = ((np.sin(xx / 40) + np.cos(yy / 30)) * 50 + 120).astype(np.uint8)
    jpg = evidence_frame_jpeg(gray, (300, 200, 12, 18), "#7 hotspot z5.4")
    assert jpg is not None and len(jpg) <= EVIDENCE_FRAME_MAX_BYTES
    img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
    assert img.shape[:2] == (512, 640)


def test_evidence_frame_shrinks_until_noisy_scenes_fit_the_limit():
    import numpy as np

    from firepoint_edge.node import EVIDENCE_FRAME_MAX_BYTES, evidence_frame_jpeg

    noise = np.random.default_rng(3).integers(0, 255, (512, 640), dtype=np.uint8)
    jpg = evidence_frame_jpeg(noise, (300, 200, 12, 18), "#7 hotspot z5.4")
    assert jpg is not None and len(jpg) <= EVIDENCE_FRAME_MAX_BYTES


def test_evidence_frame_scales_wide_sources_down_to_640():
    import cv2
    import numpy as np

    from firepoint_edge.node import evidence_frame_jpeg

    gray = np.full((720, 1280), 90, dtype=np.uint8)
    img = cv2.imdecode(np.frombuffer(evidence_frame_jpeg(gray, (600, 300, 40, 40), "#1 hotspot z6.0"), np.uint8), cv2.IMREAD_COLOR)
    assert img.shape[1] == 640
