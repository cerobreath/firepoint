import json
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import pytest

from firepoint_edge.config import EdgeConfig, SiteConfig
from firepoint_edge.detector import DetectorParams, ThermalDetector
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
    assert ob.counts() == {"total": 1, "pending": 1}
    ob.mark_synced(["a"])
    assert ob.counts() == {"total": 1, "pending": 0}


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
    cfg = EdgeConfig(device_id="t", source="none", site=SiteConfig(50.0, 30.0), data_dir=tmp_path, server=f"http://127.0.0.1:{port}")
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
    frames = []
    for i in range(120):
        f = scene(rng, hot=(300, 200, 30))
        f[350:420, 100:180] = 150
        if 40 <= i < 55:
            f = np.roll(f, 4 * (i - 39), axis=1)
        elif i >= 55:
            f = np.roll(f, 4 * 16, axis=1)
        frames.append(f)
    node, alerts = _run_node(tmp_path, frames)
    assert node.camera_moves == 1
    times = [datetime.fromisoformat(a.observed_at) for a in alerts]
    assert len(alerts) >= 2, "hotspot alerted before the pan and again in the new view"
    assert all(a.attrs["verified"] != "moving" for a in alerts), "a pan must not create moving-object alerts"
    assert times == sorted(times)
