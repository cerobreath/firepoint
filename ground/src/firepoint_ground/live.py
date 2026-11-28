from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import re
import threading
import time
import uuid
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime

from prometheus_client import Counter, Gauge

log = logging.getLogger(__name__)

FRAME_SUBJECT_PREFIX = "firepoint.device.frame."
WATCHERS_SUBJECT_PREFIX = "firepoint.device.watchers."
MAX_FRAME_BYTES = 256 * 1024
JPEG_SOI = b"\xff\xd8\xff"
JPEG_EOI = b"\xff\xd9"
RECENT_WINDOW_S = 5.0
KEEPALIVE_S = 5.0
BOUNDARY = "fpframe"
PRESENCE_INTERVAL_S = 5.0
PRESENCE_TTL_S = 3 * PRESENCE_INTERVAL_S
_SUBJECT_SAFE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")

FRAMES_RECEIVED = Counter("fp_live_frames_received_total", "Live frames accepted", ["origin"])
FRAME_BYTES = Counter("fp_live_frame_bytes_total", "Bytes of live frames accepted", ["origin"])
FRAMES_REJECTED = Counter("fp_live_frames_rejected_total", "Live frame uploads refused", ["reason"])
FRAMES_DROPPED = Counter("fp_live_frames_dropped_total", "Live frames a viewer skipped because it was still sending the previous one")
VIEWERS = Gauge("fp_live_viewers", "Live viewers connected to this replica")
VIEWERS_REFUSED = Counter("fp_live_viewers_refused_total", "Live viewers refused at the per-device cap")


class TooManyViewers(Exception):
    pass


@dataclass(frozen=True)
class Frame:
    device_id: str
    jpeg: bytes
    captured_at: datetime
    seq: int | None
    received_mono: float


@dataclass(eq=False)
class Viewer:
    device_id: str
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    frame: Frame | None = None
    unsent: bool = False

    def offer(self, frame: Frame) -> None:
        if self.unsent:
            FRAMES_DROPPED.inc()
        self.frame, self.unsent = frame, True
        self.wake.set()

    def take(self) -> Frame | None:
        self.wake.clear()
        self.unsent = False
        return self.frame


Publisher = Callable[[str, bytes, dict[str, str]], Awaitable[None]]


def subject_token(device_id: str) -> str:
    if _SUBJECT_SAFE.match(device_id):
        return device_id
    return "h" + hashlib.sha256(device_id.encode()).hexdigest()[:40]


def looks_like_jpeg(data: bytes) -> bool:
    return data.startswith(JPEG_SOI) and data.rstrip(b"\0\r\n ").endswith(JPEG_EOI)


class LiveRelay:
    def __init__(self, live_fps: float, max_viewers: int, replica: str | None = None, clock: Callable[[], float] = time.monotonic):
        self.live_fps = live_fps
        self.max_viewers = max_viewers
        self.replica = replica or uuid.uuid4().hex
        self.clock = clock
        self.publisher: Publisher | None = None
        self._lock = threading.Lock()
        self._latest: dict[str, Frame] = {}
        self._viewers: dict[str, set[Viewer]] = {}
        self._remote: dict[tuple[str, str], tuple[int, float]] = {}
        self._recent: dict[str, deque[float]] = {}
        self._pending: set[asyncio.Task] = set()

    def local_watchers(self, device_id: str) -> int:
        with self._lock:
            return len(self._viewers.get(device_id, ()))

    def watchers(self, device_id: str) -> int:
        now = self.clock()
        with self._lock:
            remote = sum(n for (dev, _), (n, exp) in self._remote.items() if dev == device_id and exp > now)
            return len(self._viewers.get(device_id, ())) + remote

    def requested_fps(self, device_id: str) -> float:
        return self.live_fps if self.watchers(device_id) > 0 else 0.0

    def register(self, device_id: str) -> Viewer:
        viewer = Viewer(device_id)
        with self._lock:
            viewers = self._viewers.setdefault(device_id, set())
            if len(viewers) >= self.max_viewers:
                VIEWERS_REFUSED.inc()
                raise TooManyViewers(device_id)
            viewers.add(viewer)
            latest = self._latest.get(device_id)
        if latest is not None:
            viewer.offer(latest)
        VIEWERS.inc()
        return viewer

    def unregister(self, viewer: Viewer) -> None:
        with self._lock:
            viewers = self._viewers.get(viewer.device_id)
            if viewers is None or viewer not in viewers:
                return
            viewers.discard(viewer)
            if not viewers:
                del self._viewers[viewer.device_id]
        VIEWERS.dec()

    def latest(self, device_id: str) -> Frame | None:
        with self._lock:
            return self._latest.get(device_id)

    def accept(self, frame: Frame, origin: str = "device") -> None:
        with self._lock:
            current = self._latest.get(frame.device_id)
            if current is not None and frame.captured_at < current.captured_at:
                return
            self._latest[frame.device_id] = frame
            recent = self._recent.setdefault(frame.device_id, deque(maxlen=256))
            recent.append(frame.received_mono)
            viewers = list(self._viewers.get(frame.device_id, ()))
        FRAMES_RECEIVED.labels(origin).inc()
        FRAME_BYTES.labels(origin).inc(len(frame.jpeg))
        for viewer in viewers:
            viewer.offer(frame)

    def frames_per_s_recent(self, device_id: str) -> float:
        cutoff = self.clock() - RECENT_WINDOW_S
        with self._lock:
            recent = self._recent.get(device_id)
            n = sum(1 for t in recent if t >= cutoff) if recent else 0
        return round(n / RECENT_WINDOW_S, 2)

    def status(self, device_id: str) -> dict:
        frame = self.latest(device_id)
        return {
            "device_id": device_id,
            "watchers": self.watchers(device_id),
            "requested_fps": self.requested_fps(device_id),
            "last_frame_at": frame.captured_at.isoformat() if frame else None,
            "last_frame_seq": frame.seq if frame else None,
            "frames_per_s_recent": self.frames_per_s_recent(device_id),
        }

    async def share_frame(self, frame: Frame) -> None:
        if self.publisher is None:
            return
        headers = {"Fp-Device": frame.device_id, "Fp-Replica": self.replica, "Fp-Captured-At": frame.captured_at.isoformat()}
        if frame.seq is not None:
            headers["Fp-Seq"] = str(frame.seq)
        try:
            await self.publisher(FRAME_SUBJECT_PREFIX + subject_token(frame.device_id), frame.jpeg, headers)
        except Exception:
            log.warning("live frame not shared with other replicas", exc_info=True)

    async def announce(self, device_id: str) -> None:
        if self.publisher is None:
            return
        body = json.dumps({"device_id": device_id, "replica": self.replica, "watchers": self.local_watchers(device_id)}).encode()
        try:
            await self.publisher(WATCHERS_SUBJECT_PREFIX + subject_token(device_id), body, {})
        except Exception:
            log.warning("live watcher count not shared with other replicas", exc_info=True)

    def announce_soon(self, device_id: str) -> None:
        if self.publisher is None:
            return
        task = asyncio.get_running_loop().create_task(self.announce(device_id))
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)

    def on_bus_frame(self, data: bytes, headers: dict[str, str] | None) -> None:
        h = headers or {}
        if h.get("Fp-Replica") == self.replica or "Fp-Device" not in h:
            return
        try:
            captured_at = datetime.fromisoformat(h["Fp-Captured-At"])
            seq = int(h["Fp-Seq"]) if "Fp-Seq" in h else None
        except (KeyError, ValueError):
            return
        if len(data) > MAX_FRAME_BYTES or not looks_like_jpeg(data):
            return
        self.accept(Frame(h["Fp-Device"], data, captured_at, seq, self.clock()), origin="bus")

    def on_bus_watchers(self, data: bytes) -> None:
        try:
            msg = json.loads(data)
            device_id, replica, n = str(msg["device_id"]), str(msg["replica"]), int(msg["watchers"])
        except (ValueError, KeyError, TypeError):
            return
        if replica == self.replica:
            return
        with self._lock:
            if n > 0:
                self._remote[(device_id, replica)] = (n, self.clock() + PRESENCE_TTL_S)
            else:
                self._remote.pop((device_id, replica), None)

    def watched_devices(self) -> list[str]:
        with self._lock:
            return list(self._viewers)

    def expire_remote(self) -> None:
        now = self.clock()
        with self._lock:
            for key in [k for k, (_, exp) in self._remote.items() if exp <= now]:
                del self._remote[key]

    async def run_presence(self, interval_s: float = PRESENCE_INTERVAL_S) -> None:
        while True:
            self.expire_remote()
            for device_id in self.watched_devices():
                await self.announce(device_id)
            await asyncio.sleep(interval_s)


async def attach_bus(relay: LiveRelay, nc) -> list:
    async def publish(subject: str, data: bytes, headers: dict[str, str]) -> None:
        await nc.publish(subject, data, headers=headers or None)

    async def on_frame(msg) -> None:
        relay.on_bus_frame(msg.data, msg.headers)

    async def on_watchers(msg) -> None:
        relay.on_bus_watchers(msg.data)

    relay.publisher = publish
    return [
        await nc.subscribe(FRAME_SUBJECT_PREFIX + "*", cb=on_frame),
        await nc.subscribe(WATCHERS_SUBJECT_PREFIX + "*", cb=on_watchers),
    ]


async def detach_bus(relay: LiveRelay, subs: list) -> None:
    relay.publisher = None
    for sub in subs:
        with contextlib.suppress(Exception):
            await sub.unsubscribe()


def multipart_part(frame: Frame, boundary: str) -> bytes:
    head = [
        f"--{boundary}",
        "Content-Type: image/jpeg",
        f"Content-Length: {len(frame.jpeg)}",
        f"X-Captured-At: {frame.captured_at.isoformat()}",
    ]
    if frame.seq is not None:
        head.append(f"X-Frame-Seq: {frame.seq}")
    return ("\r\n".join(head) + "\r\n\r\n").encode() + frame.jpeg + b"\r\n"
