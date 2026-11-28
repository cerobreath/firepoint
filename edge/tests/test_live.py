import json
import threading
import time
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np
import pytest

from firepoint_edge.config import EdgeConfig, SiteConfig
from firepoint_edge.heartbeat import HeartbeatSender, heartbeat_payload
from firepoint_edge.live import MAX_WIDTH, FramePusher, PreviewFrame, clamp_fps, preview_url, retry_delay, shrink_jpeg
from firepoint_edge.node import EdgeNode
from firepoint_edge.sync import GroundLink, wait_for

CAPTURED = datetime(2026, 11, 28, 19, 22, 5, tzinfo=UTC)


def jpeg_of(width: int, height: int) -> bytes:
    img = np.random.default_rng(0).integers(0, 255, (height, width, 3), dtype=np.uint8)
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])[1].tobytes()


class Ground:
    def __init__(self) -> None:
        self.posts: list[tuple[str, dict, bytes, float]] = []
        self.status = 200
        self.requested_fps: float | None = None
        self.delay_s = 0.0
        ground = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                ground.posts.append((self.path, dict(self.headers), body, time.monotonic()))
                if ground.delay_s:
                    time.sleep(ground.delay_s)
                reply = {} if ground.requested_fps is None else {"requested_fps": ground.requested_fps}
                out = json.dumps(reply).encode()
                self.send_response(ground.status)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def close(self) -> None:
        self.server.shutdown()


@pytest.fixture
def ground():
    g = Ground()
    yield g
    g.close()


class Camera:
    def __init__(self, width: int = 320, height: int = 256) -> None:
        self.jpeg = jpeg_of(width, height)
        self.seq = 0
        self.lock = threading.Lock()

    def tick(self) -> None:
        with self.lock:
            self.seq += 1

    def latest(self) -> PreviewFrame | None:
        with self.lock:
            return PreviewFrame(self.jpeg, CAPTURED, self.seq) if self.seq else None


class AlwaysNewCamera(Camera):
    def latest(self) -> PreviewFrame | None:
        self.tick()
        return super().latest()


def pusher_for(ground: Ground, camera: Camera, **kwargs) -> FramePusher:
    link = GroundLink(ground.url, "fp-edge-01", "fpd_test-token", 2.0)
    return FramePusher(camera.latest, link, **kwargs)


def test_nothing_is_pushed_while_nobody_watches(ground):
    pusher = pusher_for(ground, AlwaysNewCamera())
    pusher.start()
    try:
        time.sleep(0.4)
        assert ground.posts == []
    finally:
        pusher.stop()
        pusher.join(1)
    assert not pusher.is_alive()


def test_pusher_respects_the_requested_rate(ground):
    pusher = pusher_for(ground, AlwaysNewCamera())
    pusher.start()
    try:
        pusher.set_fps(10)
        time.sleep(1.0)
        n = len(ground.posts)
    finally:
        pusher.stop()
    assert 6 <= n <= 12, n
    path, headers, body, _ = ground.posts[0]
    assert path == "/api/v1/devices/fp-edge-01/frames"
    assert headers["Content-Type"] == "image/jpeg" and headers["Authorization"] == "Bearer fpd_test-token" and headers["X-Device-Id"] == "fp-edge-01"
    assert headers["X-Captured-At"] == "2026-11-28T19:22:05+00:00" and int(headers["X-Frame-Seq"]) >= 1
    assert body.startswith(b"\xff\xd8\xff")


def test_pusher_stops_when_the_rate_returns_to_zero(ground):
    pusher = pusher_for(ground, AlwaysNewCamera())
    pusher.start()
    try:
        pusher.set_fps(20)
        assert wait_for(lambda: len(ground.posts) >= 2, 2)
        pusher.set_fps(0)
        time.sleep(0.1)
        settled = len(ground.posts)
        time.sleep(0.4)
        assert len(ground.posts) == settled
        pusher.set_fps(20)
        assert wait_for(lambda: len(ground.posts) > settled, 2)
    finally:
        pusher.stop()


def test_ground_reply_without_watchers_stops_the_push_before_the_next_heartbeat(ground):
    ground.requested_fps = 0.0
    pusher = pusher_for(ground, AlwaysNewCamera())
    pusher.start()
    try:
        pusher.set_fps(20)
        assert wait_for(lambda: pusher.fps == 0.0, 2)
        time.sleep(0.3)
        assert len(ground.posts) == 1
    finally:
        pusher.stop()


def test_the_same_frame_is_never_sent_twice(ground):
    camera = Camera()
    camera.tick()
    pusher = pusher_for(ground, camera)
    pusher.start()
    try:
        pusher.set_fps(20)
        assert wait_for(lambda: len(ground.posts) == 1, 2)
        time.sleep(0.3)
        assert len(ground.posts) == 1
        camera.tick()
        camera.tick()
        camera.tick()
        assert wait_for(lambda: len(ground.posts) == 2, 2)
    finally:
        pusher.stop()
    assert ground.posts[1][1]["X-Frame-Seq"] == "4"
    assert pusher.state["skipped"] == 2


def test_failures_back_off_and_recover(ground):
    ground.status = 503
    pusher = pusher_for(ground, AlwaysNewCamera(), base_backoff_s=0.05, max_backoff_s=0.4)
    pusher.start()
    try:
        pusher.set_fps(20)
        time.sleep(1.0)
        failed = len(ground.posts)
        assert 3 <= failed <= 8, failed
        gaps = [b[3] - a[3] for a, b in zip(ground.posts, ground.posts[1:], strict=False)]
        assert gaps[-1] > gaps[0]
        assert pusher.state["errors"] == failed and "503" in pusher.state["last_error"]
        ground.status = 200
        assert wait_for(lambda: pusher.state["sent"] >= 3, 3)
        assert pusher.state["last_error"] is None
    finally:
        pusher.stop()


def test_retry_delay_grows_and_is_capped():
    for failures, low in ((1, 0.5), (2, 1.0), (3, 2.0)):
        assert low <= retry_delay(failures, 0.5, 30) <= 2 * low
    assert retry_delay(50, 0.5, 30) <= 30


@pytest.mark.parametrize(("value", "fps"), [(4, 4.0), ("2.5", 2.5), (0, 0.0), (-1, 0.0), (None, 0.0), ("x", 0.0), (float("nan"), 0.0), (1000, 15.0)])
def test_requested_rate_is_sanitised(value, fps):
    assert clamp_fps(value) == fps


def test_wide_frames_are_scaled_to_640_and_narrow_ones_kept():
    small = jpeg_of(320, 256)
    assert shrink_jpeg(small) is small
    wide = cv2.imdecode(np.frombuffer(shrink_jpeg(jpeg_of(1280, 1024)), np.uint8), cv2.IMREAD_COLOR)
    assert wide.shape[:2] == (512, MAX_WIDTH)


def node_with(tmp_path, server: str, **cfg) -> EdgeNode:
    return EdgeNode(EdgeConfig(device_id="fp-edge-01", source="none", site=SiteConfig(50.0, 30.0), data_dir=tmp_path, server=server, **cfg))


def test_frame_loop_never_waits_for_a_slow_ground(tmp_path, ground):
    ground.delay_s = 1.5
    node = node_with(tmp_path, ground.url)
    rng = np.random.default_rng(3)
    frames = [np.clip(rng.normal(100, 3, (512, 640)), 0, 255).astype(np.uint8) for _ in range(25)]
    node.step(frames[0], datetime.now(UTC), time.monotonic())
    node.pusher.start()
    try:
        node.pusher.set_fps(15)
        assert wait_for(lambda: len(ground.posts) == 1, 2)
        t0 = time.perf_counter()
        for f in frames[1:]:
            node.step(f, datetime.now(UTC), time.monotonic())
        elapsed = time.perf_counter() - t0
        assert len(ground.posts) == 1
    finally:
        node.pusher.stop()
        node.outbox.close()
    assert elapsed < 1.0, elapsed
    assert node.preview_frame().seq == 25


def test_pushed_frame_is_the_annotated_preview_scaled_down(tmp_path, ground):
    node = node_with(tmp_path, ground.url)
    frame = np.clip(np.random.default_rng(4).normal(100, 3, (1024, 1280)), 0, 255).astype(np.uint8)
    t_utc = datetime(2026, 11, 28, 19, 22, 5, 250000, tzinfo=UTC)
    node.step(frame, t_utc, time.monotonic())
    preview = node.preview_frame()
    assert preview.captured_at == t_utc and preview.seq == 1
    node.pusher.push_once()
    node.outbox.close()
    _, headers, body, _ = ground.posts[0]
    assert headers["X-Captured-At"] == "2026-11-28T19:22:05.250000+00:00" and headers["X-Frame-Seq"] == "1"
    assert cv2.imdecode(np.frombuffer(body, np.uint8), cv2.IMREAD_COLOR).shape[1] == MAX_WIDTH


def test_heartbeat_reply_drives_the_pusher(tmp_path, ground):
    node = node_with(tmp_path, ground.url)
    try:
        node._on_heartbeat_reply({"stream_fps": 4})
        assert node.pusher.fps == 4.0 and node.status()["live"]["requested_fps"] == 4.0
        node._on_heartbeat_reply({"device_id": "fp-edge-01"})
        assert node.pusher.fps == 0.0
    finally:
        node.outbox.close()


def test_heartbeat_sender_hands_the_reply_over():
    replies: list[dict] = []

    class Reply(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            out = b'{"device_id": "fp-edge-01", "interval_s": 10, "stream_fps": 4}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Reply)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        sender = HeartbeatSender(dict, f"http://127.0.0.1:{srv.server_address[1]}", "fp-edge-01", on_reply=replies.append)
        sender.status = lambda: {
            "device_id": "fp-edge-01",
            "version": "0.1.0",
            "fps": 1.0,
            "latency_ms_p95": None,
            "link": "up",
            "queue": {"pending": 0},
            "camera_moves": 0,
            "active_tracks": 0,
            "last_frame_age_s": None,
            "sync": {"online": True},
            "site": None,
            "platform": "fixed",
            "suppressed_repeats": 0,
            "suppressed_residual_heat": 0,
            "suppressed_reflection": 0,
            "suppressed_weak": 0,
            "suppressed_ground_repeats": 0,
        }
        sender.beat_once()
    finally:
        srv.shutdown()
    assert replies == [{"device_id": "fp-edge-01", "interval_s": 10, "stream_fps": 4}]


def test_configured_preview_url_goes_into_the_heartbeat(tmp_path):
    node = node_with(tmp_path, "http://127.0.0.1:9", preview_url="http://10.20.30.21:8090/preview.mjpg")
    try:
        assert heartbeat_payload(node.status())["preview_url"] == "http://10.20.30.21:8090/preview.mjpg"
    finally:
        node.outbox.close()


def test_preview_url_from_the_bind_address_or_the_route_to_the_ground():
    assert preview_url(None, "192.168.1.40", 8090, None) == "http://192.168.1.40:8090/preview.mjpg"
    assert preview_url(None, "127.0.0.1", 8090, None) is None
    assert preview_url(None, "0.0.0.0", 8090, "http://127.0.0.1:8000") is None
    assert preview_url("http://cam.local:8090/preview.mjpg", "0.0.0.0", 8090, None) == "http://cam.local:8090/preview.mjpg"
