import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from firepoint_edge.config import EdgeConfig, SiteConfig
from firepoint_edge.heartbeat import HEARTBEAT_INTERVAL_S, HEARTBEAT_PATH, HeartbeatSender, heartbeat_payload
from firepoint_edge.node import EdgeNode
from firepoint_edge.sync import wait_for

GROUND_FIELDS = {
    "device_id",
    "version",
    "fps",
    "latency_ms_p95",
    "link",
    "queue_pending",
    "camera_moves",
    "active_tracks",
    "last_frame_age_s",
    "sync_online",
    "site",
    "platform",
    "suppressed",
}


@pytest.fixture
def node(tmp_path):
    n = EdgeNode(EdgeConfig(device_id="fp-edge-01", source="none", site=SiteConfig(50.0, 30.0), data_dir=tmp_path, server="http://127.0.0.1:9"))
    yield n
    n.outbox.close()


def test_payload_is_exactly_the_subset_the_ground_accepts(node):
    payload = heartbeat_payload(node.status())
    assert set(payload) == GROUND_FIELDS
    assert set(payload["suppressed"]) == {"repeats", "residual_heat", "reflection", "weak", "ground_repeats"}
    assert set(payload["site"]) == {"lat", "lon", "uncertainty_m", "source"}
    assert json.loads(json.dumps(payload)) == payload


def test_payload_maps_status_counters(node):
    node.suppressed, node.suppressed_residual, node.suppressed_weak = 3, 2, 7
    node.camera_moves = 4
    payload = heartbeat_payload(node.status())
    assert payload["suppressed"]["repeats"] == 3 and payload["suppressed"]["residual_heat"] == 2 and payload["suppressed"]["weak"] == 7
    assert payload["camera_moves"] == 4 and payload["queue_pending"] == 0 and payload["platform"] == "fixed"


def test_heartbeat_interval_is_ten_seconds():
    assert HEARTBEAT_INTERVAL_S == 10.0


def test_sender_posts_status_with_device_auth():
    received: list[tuple[str, dict, dict]] = []

    class Ground(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            received.append((self.path, dict(self.headers), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            out = b'{"device_id": "fp-edge-01"}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Ground)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    status = {
        "device_id": "fp-edge-01",
        "version": "0.1.0",
        "fps": 9.5,
        "latency_ms_p95": 16.0,
        "link": "up",
        "queue": {"total": 3, "pending": 1},
        "camera_moves": 0,
        "active_tracks": 1,
        "last_frame_age_s": 0.1,
        "sync": {"online": True},
        "site": {"lat": 50.0, "lon": 30.0, "uncertainty_m": 150.0, "source": "fixed-site"},
        "platform": "fixed",
        "suppressed_repeats": 0,
        "suppressed_residual_heat": 0,
        "suppressed_reflection": 0,
        "suppressed_weak": 0,
        "suppressed_ground_repeats": 0,
    }
    sender = HeartbeatSender(lambda: status, f"http://127.0.0.1:{srv.server_address[1]}", "fp-edge-01", token="fpd_test-token", interval_s=0.05)
    sender.start()
    try:
        assert wait_for(lambda: sender.state["sent"] >= 2, 3)
    finally:
        sender.stop()
        srv.shutdown()
    path, headers, body = received[0]
    assert path == HEARTBEAT_PATH
    assert headers["Authorization"] == "Bearer fpd_test-token" and headers["X-Device-Id"] == "fp-edge-01"
    assert body["queue_pending"] == 1 and body["sync_online"] is True


def test_unreachable_ground_is_recorded_and_never_raises_into_the_caller(node):
    sender = HeartbeatSender(node.status, "http://127.0.0.1:9", "fp-edge-01", interval_s=0.05, max_backoff_s=0.1, timeout_s=0.2)
    sender.start()
    try:
        assert wait_for(lambda: sender.state["last_error"] is not None, 3)
        assert sender.is_alive()
    finally:
        sender.stop()
    assert sender.state["sent"] == 0


def test_without_server_the_sender_exits_immediately():
    sender = HeartbeatSender(dict, None, "fp-edge-01")
    sender.start()
    sender.join(1)
    assert not sender.is_alive()
