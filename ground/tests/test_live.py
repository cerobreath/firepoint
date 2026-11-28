import asyncio
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import httpx
import pytest
from fastapi import HTTPException, status
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY
from test_heartbeat import BEAT

from firepoint_ground import api, bus, live
from firepoint_ground.schemas import Heartbeat
from firepoint_ground.settings import Settings

JPEG = b"\xff\xd8\xff\xe0" + bytes(range(256)) * 4 + b"\xff\xd9"
TOKENS = {"fp-edge-01": "fpd_token-of-edge-01", "fp-edge-02": "fpd_token-of-edge-02"}
CAPTURED = "2026-11-28T19:22:05.250000+00:00"


class FakeDeviceAuth:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def verify(self, conn, device_id: str, token: str | None):
        self.calls.append(device_id)
        if token is None or TOKENS.get(device_id) != token:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid token")


class FakeConn:
    async def fetchval(self, *args):
        return datetime.now(UTC)


class FakePool:
    @asynccontextmanager
    async def acquire(self):
        yield FakeConn()


class FakeClock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def build_app(tmp_path, monkeypatch, **overrides):
    monkeypatch.setattr(api, "STATIC_DIR", tmp_path)
    app = api.create_app(Settings(_env_file=None, public_read=True, **overrides))
    app.state.pool = FakePool()
    app.state.device_auth = FakeDeviceAuth()
    return app


@pytest.fixture
def app(tmp_path, monkeypatch):
    return build_app(tmp_path, monkeypatch, live_idle_close_s=0.4)


@pytest.fixture
def client(app):
    return TestClient(app)


def frame_headers(device_id: str = "fp-edge-01", **extra) -> dict:
    headers = {"Authorization": f"Bearer {TOKENS[device_id]}", "X-Device-Id": device_id, "Content-Type": "image/jpeg", "X-Captured-At": CAPTURED}
    headers.update(extra)
    return headers


def sample(name: str, labels: dict | None = None) -> float:
    return REGISTRY.get_sample_value(name, labels or {}) or 0.0


def frame(device_id: str = "fp-edge-01", seq: int = 1, captured: str = CAPTURED) -> live.Frame:
    return live.Frame(device_id, JPEG, datetime.fromisoformat(captured), seq, 0.0)


def test_watcher_count_drives_the_requested_rate():
    relay = live.LiveRelay(4.0, 8)
    assert relay.requested_fps("fp-edge-01") == 0.0
    a, b = relay.register("fp-edge-01"), relay.register("fp-edge-01")
    assert relay.watchers("fp-edge-01") == 2 and relay.requested_fps("fp-edge-01") == 4.0
    assert relay.requested_fps("fp-edge-02") == 0.0
    relay.unregister(a)
    assert relay.requested_fps("fp-edge-01") == 4.0
    relay.unregister(b)
    relay.unregister(b)
    assert relay.watchers("fp-edge-01") == 0 and relay.requested_fps("fp-edge-01") == 0.0


def test_viewer_cap_per_device():
    relay = live.LiveRelay(4.0, 2)
    relay.register("fp-edge-01")
    relay.register("fp-edge-01")
    with pytest.raises(live.TooManyViewers):
        relay.register("fp-edge-01")
    relay.register("fp-edge-02")


def test_a_slow_viewer_skips_to_the_newest_frame_instead_of_queueing():
    relay = live.LiveRelay(4.0, 8)
    viewer = relay.register("fp-edge-01")
    dropped = sample("fp_live_frames_dropped_total")
    relay.accept(frame(seq=1, captured="2026-11-28T19:22:05+00:00"))
    relay.accept(frame(seq=2, captured="2026-11-28T19:22:06+00:00"))
    assert viewer.take().seq == 2
    assert sample("fp_live_frames_dropped_total") == dropped + 1
    assert not viewer.wake.is_set()


def test_an_older_frame_never_replaces_a_newer_one():
    relay = live.LiveRelay(4.0, 8)
    relay.accept(frame(seq=5, captured="2026-11-28T19:22:06+00:00"))
    relay.accept(frame(seq=4, captured="2026-11-28T19:22:05+00:00"))
    assert relay.latest("fp-edge-01").seq == 5


def test_recent_rate_counts_frames_in_the_last_five_seconds():
    clock = FakeClock()
    relay = live.LiveRelay(4.0, 8, clock=clock)
    for i in range(10):
        relay.accept(live.Frame("fp-edge-01", JPEG, datetime(2026, 11, 28, 19, 0, i, tzinfo=UTC), i, clock()))
    assert relay.frames_per_s_recent("fp-edge-01") == 2.0
    clock.t += 6
    assert relay.frames_per_s_recent("fp-edge-01") == 0.0


class FakeBus:
    def __init__(self) -> None:
        self.relays: list[live.LiveRelay] = []
        self.published: list[str] = []

    def join(self, relay: live.LiveRelay) -> None:
        self.relays.append(relay)

        async def publish(subject: str, data: bytes, headers: dict[str, str]) -> None:
            self.published.append(subject)
            for peer in self.relays:
                if subject.startswith(live.FRAME_SUBJECT_PREFIX):
                    peer.on_bus_frame(data, headers)
                else:
                    peer.on_bus_watchers(data)

        relay.publisher = publish


def test_any_replica_serves_viewers_and_counts_them_for_the_device():
    clock = FakeClock()
    wire = FakeBus()
    ingest, viewers = live.LiveRelay(4.0, 8, replica="a", clock=clock), live.LiveRelay(4.0, 8, replica="b", clock=clock)
    wire.join(ingest)
    wire.join(viewers)

    async def scenario():
        viewer = viewers.register("fp-edge-01")
        await viewers.announce("fp-edge-01")
        assert ingest.requested_fps("fp-edge-01") == 4.0
        f = frame(seq=9)
        ingest.accept(f)
        await ingest.share_frame(f)
        assert viewer.take().seq == 9 and viewers.latest("fp-edge-01").jpeg == JPEG
        viewers.unregister(viewer)
        await viewers.announce("fp-edge-01")
        assert ingest.requested_fps("fp-edge-01") == 0.0

    asyncio.run(scenario())
    assert wire.published[0] == "firepoint.device.watchers.fp-edge-01"
    assert "firepoint.device.frame.fp-edge-01" in wire.published


def test_a_silent_replica_stops_counting_after_the_presence_ttl():
    clock = FakeClock()
    relay = live.LiveRelay(4.0, 8, replica="a", clock=clock)
    relay.on_bus_watchers(json.dumps({"device_id": "fp-edge-01", "replica": "b", "watchers": 2}).encode())
    assert relay.watchers("fp-edge-01") == 2
    clock.t += live.PRESENCE_TTL_S + 0.1
    assert relay.requested_fps("fp-edge-01") == 0.0
    relay.expire_remote()
    assert relay._remote == {}


def test_bus_frames_must_still_be_jpeg_and_from_another_replica():
    relay = live.LiveRelay(4.0, 8, replica="a")
    relay.on_bus_frame(JPEG, {"Fp-Device": "fp-edge-01", "Fp-Replica": "a", "Fp-Captured-At": CAPTURED})
    relay.on_bus_frame(b"GIF89a", {"Fp-Device": "fp-edge-01", "Fp-Replica": "b", "Fp-Captured-At": CAPTURED})
    relay.on_bus_frame(JPEG, {"Fp-Device": "fp-edge-01", "Fp-Replica": "b", "Fp-Captured-At": "yesterday"})
    assert relay.latest("fp-edge-01") is None


def test_unsafe_device_ids_get_a_single_subject_token():
    assert live.subject_token("fp-edge-01") == "fp-edge-01"
    token = live.subject_token("site.a/cam *1")
    assert token.startswith("h") and "." not in token and "*" not in token


def test_live_subjects_stay_out_of_the_event_stream():
    families = {s.removesuffix(".>") for s in bus.EVENT_SUBJECTS}
    assert not any(live.FRAME_SUBJECT_PREFIX.startswith(f + ".") or live.WATCHERS_SUBJECT_PREFIX.startswith(f + ".") for f in families)
    assert f"{bus.SUBJECT_ROOT}.>" not in bus.EVENT_SUBJECTS
    assert {"firepoint.evidence.>", "firepoint.candidate.>", "firepoint.surface.>", "firepoint.mc.>"} == set(bus.EVENT_SUBJECTS)


def test_frame_push_is_stored_and_served_as_a_still(client):
    received = sample("fp_live_frames_received_total", {"origin": "device"})
    reply = client.post("/api/v1/devices/fp-edge-01/frames", content=JPEG, headers=frame_headers(**{"X-Frame-Seq": "42"}))
    assert reply.status_code == 200
    assert reply.json() == {"device_id": "fp-edge-01", "seq": 42, "watchers": 0, "requested_fps": 0.0}
    assert sample("fp_live_frames_received_total", {"origin": "device"}) == received + 1
    still = client.get("/api/v1/devices/fp-edge-01/frame")
    assert still.status_code == 200 and still.content == JPEG
    assert still.headers["content-type"] == "image/jpeg"
    assert still.headers["x-captured-at"] == CAPTURED and still.headers["x-frame-seq"] == "42"
    assert still.headers["cache-control"] == "no-store"


def test_an_accepted_frame_counts_no_rejection(client):
    before = sum(sample("fp_live_frames_rejected_total", {"reason": r}) for r in ("too_large", "content_type", "not_jpeg", "wrong_device"))
    assert client.post("/api/v1/devices/fp-edge-01/frames", content=JPEG, headers=frame_headers()).status_code == 200
    after = sum(sample("fp_live_frames_rejected_total", {"reason": r}) for r in ("too_large", "content_type", "not_jpeg", "wrong_device"))
    assert after == before


def test_frame_seq_is_optional_and_captured_at_is_normalised_to_utc(client):
    headers = frame_headers(**{"X-Captured-At": "2026-11-28T21:22:05+02:00"})
    assert client.post("/api/v1/devices/fp-edge-01/frames", content=JPEG, headers=headers).json()["seq"] is None
    still = client.get("/api/v1/devices/fp-edge-01/frame")
    assert still.headers["x-captured-at"] == "2026-11-28T19:22:05+00:00" and "x-frame-seq" not in still.headers


def test_still_is_404_before_the_first_frame(client):
    assert client.get("/api/v1/devices/fp-edge-01/frame").status_code == 404


def test_stream_status_shape(client, app):
    client.post("/api/v1/devices/fp-edge-01/frames", content=JPEG, headers=frame_headers(**{"X-Frame-Seq": "3"}))
    app.state.live.register("fp-edge-01")
    body = client.get("/api/v1/devices/fp-edge-01/stream-status").json()
    assert body == {
        "device_id": "fp-edge-01",
        "watchers": 1,
        "requested_fps": 4.0,
        "last_frame_at": CAPTURED,
        "last_frame_seq": 3,
        "frames_per_s_recent": 0.2,
    }


def test_declared_oversized_frame_is_refused_before_auth(client, app):
    reply = client.post("/api/v1/devices/fp-edge-01/frames", content=b"\xff" * (live.MAX_FRAME_BYTES + 1), headers={"Content-Type": "image/jpeg"})
    assert reply.status_code == 413
    assert app.state.device_auth.calls == []


def test_streamed_oversized_frame_is_cut_off_without_content_length(client):
    def chunks():
        for _ in range(live.MAX_FRAME_BYTES // 4096 + 2):
            yield b"\xff" * 4096

    reply = client.post("/api/v1/devices/fp-edge-01/frames", content=chunks(), headers=frame_headers())
    assert reply.status_code == 413
    assert client.get("/api/v1/devices/fp-edge-01/frame").status_code == 404


def test_frame_of_exactly_the_limit_is_accepted(client):
    body = JPEG[:-2] + b"\0" * (live.MAX_FRAME_BYTES - len(JPEG)) + b"\xff\xd9"
    assert len(body) == live.MAX_FRAME_BYTES
    assert client.post("/api/v1/devices/fp-edge-01/frames", content=body, headers=frame_headers()).status_code == 200


@pytest.mark.parametrize(
    ("content_type", "body"),
    [("image/png", JPEG), ("application/octet-stream", JPEG), ("image/jpeg", b"\x89PNG\r\n\x1a\n" + b"0" * 64), ("image/jpeg", JPEG[:-2]), ("image/jpeg", b"")],
)
def test_only_jpeg_frames_are_accepted(client, content_type, body):
    reply = client.post("/api/v1/devices/fp-edge-01/frames", content=body, headers=frame_headers(**{"Content-Type": content_type}))
    assert reply.status_code == 415


def test_token_of_another_device_is_forbidden(client):
    reply = client.post("/api/v1/devices/fp-edge-01/frames", content=JPEG, headers=frame_headers("fp-edge-02"))
    assert reply.status_code == 403
    assert client.get("/api/v1/devices/fp-edge-01/frame").status_code == 404


def test_token_not_matching_the_path_device_is_unauthorised(client):
    headers = frame_headers("fp-edge-02")
    del headers["X-Device-Id"]
    assert client.post("/api/v1/devices/fp-edge-01/frames", content=JPEG, headers=headers).status_code == 401
    headers["Authorization"] = ""
    assert client.post("/api/v1/devices/fp-edge-01/frames", content=JPEG, headers=headers).status_code == 401


@pytest.mark.parametrize(
    "headers",
    [
        {"X-Captured-At": ""},
        {"X-Captured-At": "yesterday"},
        {"X-Captured-At": "2026-11-28T19:22:05"},
        {"X-Frame-Seq": "-1"},
        {"X-Frame-Seq": "1e3"},
        {"X-Frame-Seq": "9" * 19},
    ],
)
def test_frame_headers_are_validated(client, headers):
    assert client.post("/api/v1/devices/fp-edge-01/frames", content=JPEG, headers=frame_headers(**headers)).status_code == 400


def test_heartbeat_reply_asks_for_frames_only_while_watched(client, app):
    reply = client.post("/api/v1/devices/heartbeat", json=BEAT, headers={"Authorization": f"Bearer {TOKENS['fp-edge-01']}"})
    assert reply.status_code == 200 and reply.json()["stream_fps"] == 0.0
    viewer = app.state.live.register("fp-edge-01")
    assert client.post("/api/v1/devices/heartbeat", json=BEAT, headers={"Authorization": f"Bearer {TOKENS['fp-edge-01']}"}).json()["stream_fps"] == 4.0
    app.state.live.unregister(viewer)
    assert client.post("/api/v1/devices/heartbeat", json=BEAT, headers={"Authorization": f"Bearer {TOKENS['fp-edge-01']}"}).json()["stream_fps"] == 0.0


def test_live_rate_is_configurable(tmp_path, monkeypatch):
    app = build_app(tmp_path, monkeypatch, live_stream_fps=2.5)
    app.state.live.register("fp-edge-01")
    reply = TestClient(app).post("/api/v1/devices/heartbeat", json=BEAT, headers={"Authorization": f"Bearer {TOKENS['fp-edge-01']}"})
    assert reply.json()["stream_fps"] == 2.5


def test_heartbeat_accepts_a_lan_preview_url():
    assert Heartbeat.model_validate({**BEAT, "preview_url": "http://192.168.1.40:8090/preview.mjpg"}).preview_url.endswith("/preview.mjpg")


@pytest.mark.parametrize("url", ["javascript:alert(1)", "ftp://192.168.1.40/x", "http://a b", "http://" + "a" * 260])
def test_heartbeat_rejects_a_preview_url_that_is_not_http(url):
    with pytest.raises(ValueError):
        Heartbeat.model_validate({**BEAT, "preview_url": url})


class Stream:
    def __init__(self, app, path: str):
        self.app, self.path = app, path
        self.messages: asyncio.Queue = asyncio.Queue()
        self.gone = asyncio.Event()
        self.task: asyncio.Task | None = None

    async def __aenter__(self):
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": self.path,
            "raw_path": self.path.encode(),
            "query_string": b"",
            "root_path": "",
            "headers": [(b"host", b"testserver")],
            "client": ("127.0.0.1", 50000),
            "server": ("testserver", 80),
        }
        self.task = asyncio.create_task(self.app(scope, self._receive, self.messages.put))
        start = await asyncio.wait_for(self.messages.get(), 2)
        assert start["type"] == "http.response.start"
        self.status = start["status"]
        self.headers = {k.decode(): v.decode() for k, v in start["headers"]}
        return self

    async def _receive(self):
        await self.gone.wait()
        return {"type": "http.disconnect"}

    async def chunk(self, timeout: float = 2.0) -> dict:
        while True:
            msg = await asyncio.wait_for(self.messages.get(), timeout)
            if msg.get("body") or not msg.get("more_body", False):
                return msg

    async def __aexit__(self, *exc):
        self.gone.set()
        await asyncio.wait_for(self.task, 2)


def parse_part(body: bytes) -> tuple[dict, bytes]:
    head, _, rest = body.partition(b"\r\n\r\n")
    lines = head.decode().split("\r\n")
    assert lines[0] == f"--{live.BOUNDARY}"
    headers = dict(line.split(": ", 1) for line in lines[1:])
    n = int(headers["Content-Length"])
    assert rest[n:] == b"\r\n"
    return headers, rest[:n]


async def push(app, device_id: str = "fp-edge-01", **extra) -> httpx.Response:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as http:
        return await http.post(f"/api/v1/devices/{device_id}/frames", content=JPEG, headers=frame_headers(device_id, **extra))


def test_frames_fan_out_to_every_viewer_as_multipart_jpeg(app):
    async def scenario():
        async with Stream(app, "/api/v1/devices/fp-edge-01/live.mjpg") as a, Stream(app, "/api/v1/devices/fp-edge-01/live.mjpg") as b:
            assert a.headers["content-type"] == f"multipart/x-mixed-replace; boundary={live.BOUNDARY}"
            assert a.headers["cache-control"] == "no-store"
            assert app.state.live.watchers("fp-edge-01") == 2
            assert (await push(app, **{"X-Frame-Seq": "7"})).json()["watchers"] == 2
            for stream in (a, b):
                headers, jpeg = parse_part((await stream.chunk())["body"])
                assert jpeg == JPEG
                assert headers == {"Content-Type": "image/jpeg", "Content-Length": str(len(JPEG)), "X-Captured-At": CAPTURED, "X-Frame-Seq": "7"}
        await asyncio.sleep(0)
        assert app.state.live.watchers("fp-edge-01") == 0

    asyncio.run(scenario())


def test_a_new_viewer_gets_the_latest_frame_at_once(app):
    async def scenario():
        await push(app, **{"X-Frame-Seq": "11"})
        async with Stream(app, "/api/v1/devices/fp-edge-01/live.mjpg") as s:
            headers, jpeg = parse_part((await s.chunk(0.2))["body"])
            assert headers["X-Frame-Seq"] == "11" and jpeg == JPEG

    asyncio.run(scenario())


def test_stream_closes_after_the_idle_timeout_and_releases_the_watcher(app):
    async def scenario():
        async with Stream(app, "/api/v1/devices/fp-edge-01/live.mjpg") as s:
            assert app.state.live.watchers("fp-edge-01") == 1
            last = await s.chunk(2.0)
            assert last["type"] == "http.response.body" and not last.get("more_body", False)
            assert app.state.live.watchers("fp-edge-01") == 0

    asyncio.run(scenario())


def test_viewer_disconnect_releases_the_watcher(tmp_path, monkeypatch):
    app = build_app(tmp_path, monkeypatch, live_idle_close_s=30)

    async def scenario():
        async with Stream(app, "/api/v1/devices/fp-edge-01/live.mjpg"):
            assert app.state.live.requested_fps("fp-edge-01") == 4.0
        assert app.state.live.requested_fps("fp-edge-01") == 0.0

    asyncio.run(scenario())


def test_viewers_beyond_the_cap_are_refused(tmp_path, monkeypatch):
    app = build_app(tmp_path, monkeypatch, live_max_viewers=1)
    app.state.live.register("fp-edge-01")
    reply = TestClient(app).get("/api/v1/devices/fp-edge-01/live.mjpg")
    assert reply.status_code == 429 and reply.headers["retry-after"] == "5"
    assert app.state.live.watchers("fp-edge-01") == 1


def test_live_endpoints_need_a_reader(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "STATIC_DIR", tmp_path)
    client = TestClient(api.create_app(Settings(_env_file=None)))
    for path in ("live.mjpg", "frame", "stream-status"):
        assert client.get(f"/api/v1/devices/fp-edge-01/{path}").status_code == 401
