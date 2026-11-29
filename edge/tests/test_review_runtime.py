import dataclasses
import threading
import time
from datetime import UTC, datetime
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from firepoint_edge import cli
from firepoint_edge.config import ConfigError, EdgeConfig, SiteConfig, load
from firepoint_edge.detector import ThermalDetector
from firepoint_edge.node import AlertRegion, EdgeNode, Source


class ReplayClock:
    def __init__(self):
        self.now = 100.0
        self.waits = []
        self.stopped = False

    def is_set(self):
        return self.stopped

    def wait(self, delay):
        self.waits.append(delay)
        self.now += delay
        return self.stopped


class FileCapture:
    def __init__(self, count=25, fps=25.0):
        self.count = count
        self.fps = fps
        self.index = 0
        self.reads = 0
        self.opened = True

    def isOpened(self):
        return self.opened

    def get(self, key):
        return self.fps if key == cv2.CAP_PROP_FPS else 0.0

    def set(self, key, value):
        if key == cv2.CAP_PROP_POS_FRAMES:
            self.index = int(value)
        return True

    def read(self):
        self.reads += 1
        assert self.reads < 200, "file replay spun without waiting"
        if self.index >= self.count:
            return False, None
        self.index += 1
        return True, np.zeros((48, 64, 3), np.uint8)

    def release(self):
        self.opened = False


def test_file_source_waits_at_native_rate_and_loops_without_speedup(monkeypatch):
    clock = ReplayClock()
    cap = FileCapture(count=2)
    monkeypatch.setattr(cv2, "VideoCapture", lambda *a: cap)
    monkeypatch.setattr("firepoint_edge.node.time.monotonic", lambda: clock.now)
    source = Source("demo.mp4", True)
    for _ in range(5):
        assert source.read(clock) is not None
    assert sum(clock.waits) == pytest.approx(4 / 25)


def test_unreadable_looping_file_backs_off_and_can_stop(monkeypatch):
    clock = ReplayClock()
    cap = FileCapture(count=0)
    monkeypatch.setattr(cv2, "VideoCapture", lambda *a: cap)

    def stop_after_wait(delay):
        clock.waits.append(delay)
        clock.stopped = True
        return True

    clock.wait = stop_after_wait
    assert Source("empty.mp4", True).read(clock) is None
    assert clock.waits and cap.reads <= 2


def test_offline_replay_samples_fractional_fps_ratio_without_time_compression(tmp_path, monkeypatch):
    cap = FileCapture(count=25, fps=25)
    monkeypatch.setattr(cv2, "VideoCapture", lambda *a: cap)
    observed = []
    monkeypatch.setattr(EdgeNode, "step", lambda self, frame, utc, mono, **kw: observed.append(mono) or [])
    cfg = EdgeConfig("test", "demo.mp4", SiteConfig(0, 0), data_dir=tmp_path, target_fps=10)
    assert cli.replay(cfg, None) == 0
    assert len(observed) == 10
    assert observed == pytest.approx([0.0, 0.12, 0.2, 0.32, 0.4, 0.52, 0.6, 0.72, 0.8, 0.92])


def test_run_file_processes_target_rate_without_decoding_the_whole_clip_immediately(tmp_path, monkeypatch):
    clock = ReplayClock()
    cap = FileCapture(count=25, fps=25)
    monkeypatch.setattr(cv2, "VideoCapture", lambda *a: cap)
    monkeypatch.setattr("firepoint_edge.node.time.monotonic", lambda: clock.now)
    monkeypatch.setattr("firepoint_edge.node.signal.signal", lambda *a: None)
    server = SimpleNamespace(serve_forever=lambda: None, shutdown=lambda: None, server_close=lambda: None)
    monkeypatch.setattr("firepoint_edge.node.ThreadingHTTPServer", lambda *a: server)
    node = EdgeNode(EdgeConfig("test", "demo.mp4", SiteConfig(0, 0), data_dir=tmp_path, target_fps=10))
    for sender in (node.syncer, node.heartbeat, node.pusher):
        monkeypatch.setattr(sender, "start", lambda: None)
    observed = []
    monkeypatch.setattr(node, "step", lambda frame, utc, mono: observed.append(mono - 100))
    node.stop = clock
    node.run()
    assert observed == pytest.approx([0.0, 0.12, 0.2, 0.32, 0.4, 0.52, 0.6, 0.72, 0.8, 0.92])
    assert clock.now == pytest.approx(100.96)


def write_config(tmp_path, extra=""):
    path = tmp_path / "edge.toml"
    path.write_text('device_id = "test"\nsource = "rtsp://127.0.0.1:8554/thermal"\n' + extra + "\n[site]\nlat = 0\nlon = 0\n")
    return path


def test_http_defaults_are_loopback_without_cors(tmp_path):
    cfg = load(write_config(tmp_path))
    assert cfg.http_bind == "127.0.0.1"
    assert cfg.http_allowed_origin is None


def test_http_lan_bind_and_exact_ground_origin_load_from_toml(tmp_path):
    cfg = load(write_config(tmp_path, 'http_bind = "192.0.2.10"\nhttp_allowed_origin = "https://ground.example.test:8443"\n'))
    assert cfg.http_bind == "192.0.2.10"
    assert cfg.http_allowed_origin == "https://ground.example.test:8443"


@pytest.mark.parametrize("origin", ["*", "null", "https://ground.example.test/path", "https://user:pass@ground.example.test", "https://a.test\r\nX-Foo: bar"])
def test_http_rejects_unsafe_allowed_origins(tmp_path, origin):
    with pytest.raises(ConfigError):
        dataclasses.replace(load(write_config(tmp_path)), http_allowed_origin=origin)


@pytest.mark.parametrize("allowed", [None, "https://ground.example.test"])
def test_http_only_grants_cors_to_configured_origin_and_rejects_writes(tmp_path, allowed):
    cfg = EdgeConfig("test", "none", SiteConfig(0, 0), data_dir=tmp_path, http_allowed_origin=allowed)
    node = EdgeNode(cfg)
    node.last_frame_t = time.monotonic()
    node._preview = b"preview"
    server = ThreadingHTTPServer((cfg.http_bind, 0), node._handler())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        before = node.outbox.counts()
        for origin in (None, "https://ground.example.test", "https://other.example.test"):
            for path in ("/healthz", "/api/v1/status", "/api/v1/evidence", "/metrics", "/preview.jpg", "/preview.mjpg"):
                conn = HTTPConnection(*server.server_address, timeout=2)
                conn.request("GET", path, headers={} if origin is None else {"Origin": origin})
                response = conn.getresponse()
                assert response.status == 200
                expected = origin if allowed and origin == allowed else None
                assert response.getheader("Access-Control-Allow-Origin") == expected
                if path != "/preview.mjpg":
                    response.read()
                conn.close()
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            for path in ("/api/v1/status", "/api/v1/evidence", "/api/v1/config", "/api/v1/ignore-zones"):
                conn = HTTPConnection(*server.server_address, timeout=2)
                conn.request(method, path, body=b"{}")
                response = conn.getresponse()
                assert response.status in (405, 501)
                response.read()
                conn.close()
        assert node.outbox.counts() == before
        assert node.cfg == cfg and node.regions == []
    finally:
        node.stop.set()
        server.shutdown()
        server.server_close()
        thread.join(2)
        node.outbox.close()


def test_systemd_preflight_enforces_rtsp_only_device_sandbox(tmp_path):
    unit = (Path(__file__).parents[1] / "deploy/firepoint-edge.service").read_text()
    assert "PrivateDevices=true" in unit
    assert "check-service-source" in unit
    path = write_config(tmp_path)
    assert cli.main(["check-service-source", str(path)]) == 0
    for source in ("/dev/video0", "0", "clip.mp4"):
        path.write_text(path.read_text().replace('source = "rtsp://127.0.0.1:8554/thermal"', f'source = "{source}"'))
        assert cli.main(["check-service-source", str(path)]) == 2
        path = write_config(tmp_path)


@pytest.mark.parametrize(("mavlink", "expected"), [("udpin:127.0.0.1:14550", 0), ("/dev/ttyAMA0,921600", 2)])
def test_systemd_preflight_requires_network_drone_telemetry(tmp_path, mavlink, expected):
    path = write_config(tmp_path)
    with path.open("a") as stream:
        stream.write(f'\n[platform]\nkind = "drone"\nmavlink = "{mavlink}"\n[camera]\nhfov_deg = 50\n')
    assert cli.main(["check-service-source", str(path)]) == expected


def test_detector_resets_all_size_dependent_state():
    det = ThermalDetector()
    rng = np.random.default_rng(100)
    det.process(rng.integers(80, 110, (128, 160), dtype=np.uint8))
    fresh = rng.integers(80, 110, (192, 256), dtype=np.uint8)
    expected = ThermalDetector().process(fresh)
    result = det.process(fresh)
    assert result.camera_shift == 0 and not result.agc_shock
    assert result.gain == expected.gain and result.stats == expected.stats
    assert det._mu.shape == det._var.shape == det._fg.shape == (96, 128)
    assert det._n == 1


def test_resolution_change_clears_tracks_regions_and_pending_decisions(tmp_path):
    node = EdgeNode(EdgeConfig("test", "none", SiteConfig(0, 0), data_dir=tmp_path))
    node.det.p = dataclasses.replace(node.det.p, scene_baseline_frames=0)
    node.cfg = dataclasses.replace(node.cfg, detector=node.det.p)
    rng = np.random.default_rng(101)
    try:
        for i in range(50):
            frame = rng.integers(80, 100, (128, 160), dtype=np.uint8)
            frame[40:64, 50:74] = 210
            node.step(frame, datetime.now(UTC), i / 10, keep_preview=False)
        assert node.confirmed == 1 and node.regions
        tr = next(iter(node.trk.tracks.values()))
        node.pending[tr.track_id] = (tr, 4.9)
        node.weak_watch[tr.track_id] = tr
        node.regions.append(AlertRegion((0, 0, 10, 10), 4.9, True, 10, 99))
        changed = rng.integers(80, 100, (192, 256), dtype=np.uint8)
        assert node.step(changed, datetime.now(UTC), 5.0, keep_preview=False) == []
        assert node.trk.tracks == {} and node.regions == []
        assert node.pending == {} and node.weak_watch == {} and node.occupancy == []
        assert node.camera_travel is None and node.settle_until == 0
        for i in range(51, 100):
            frame = rng.integers(80, 100, (192, 256), dtype=np.uint8)
            frame[70:94, 90:114] = 210
            node.step(frame, datetime.now(UTC), i / 10, keep_preview=False)
        assert node.confirmed == 2
    finally:
        node.outbox.close()
