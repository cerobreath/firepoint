from __future__ import annotations

import ipaddress
import logging
import random
import socket
import threading
import time
import urllib.parse
from collections.abc import Callable
from datetime import UTC, datetime
from typing import NamedTuple

import cv2
import numpy as np

from .sync import DeliveryState, GroundLink

log = logging.getLogger(__name__)

FRAMES_PATH = "/api/v1/devices/{device_id}/frames"
MAX_WIDTH = 640
JPEG_QUALITY = 70
MAX_FRAME_BYTES = 256 * 1024
MAX_STREAM_FPS = 15.0


class PreviewFrame(NamedTuple):
    jpeg: bytes
    captured_at: datetime
    seq: int


def shrink_jpeg(jpeg: bytes, max_width: int = MAX_WIDTH, quality: int = JPEG_QUALITY) -> bytes:
    img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("preview is not a decodable JPEG")
    if img.shape[1] <= max_width:
        return jpeg
    height = max(1, round(img.shape[0] * max_width / img.shape[1]))
    small = cv2.resize(img, (max_width, height), interpolation=cv2.INTER_AREA)
    ok, out = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ValueError("JPEG encoding failed")
    return out.tobytes()


def retry_delay(failures: int, base_s: float, max_s: float) -> float:
    cap = min(max_s, base_s * 2 ** min(failures, 10))
    return cap / 2 + random.uniform(0, cap / 2)


def clamp_fps(value) -> float:
    try:
        fps = float(value)
    except (TypeError, ValueError):
        return 0.0
    if fps != fps or fps <= 0:
        return 0.0
    return min(fps, MAX_STREAM_FPS)


class FramePushState(DeliveryState):
    requested_fps: float
    skipped: int
    errors: int


class FramePusher(threading.Thread):
    def __init__(
        self,
        latest: Callable[[], PreviewFrame | None],
        link: GroundLink,
        encode: Callable[[bytes], bytes] = shrink_jpeg,
        base_backoff_s: float = 0.5,
        max_backoff_s: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ):
        super().__init__(daemon=True, name="frame-pusher")
        self.latest, self.link, self.encode, self.clock = latest, link, encode, clock
        self.base_backoff_s, self.max_backoff_s = base_backoff_s, max_backoff_s
        self.path = FRAMES_PATH.format(device_id=urllib.parse.quote(link.device_id, safe=""))
        self._fps = 0.0
        self._wake = threading.Event()
        self._stopping = threading.Event()
        self._failures = 0
        self._last_seq: int | None = None
        self.state: FramePushState = {"requested_fps": 0.0, "sent": 0, "skipped": 0, "errors": 0, "last_ok": None, "last_error": None}

    @property
    def fps(self) -> float:
        return self._fps

    def set_fps(self, value) -> None:
        fps = clamp_fps(value)
        changed = fps != self._fps
        self._fps = fps
        self.state["requested_fps"] = fps
        if changed:
            self._wake.set()

    def stop(self) -> None:
        self._stopping.set()
        self._wake.set()

    def run(self) -> None:
        if not self.link.server:
            return
        while not self._stopping.is_set():
            fps = self._fps
            if fps <= 0:
                self._wake.wait()
                self._wake.clear()
                continue
            started = self.clock()
            delay = 1.0 / fps
            try:
                self.push_once()
                self._failures = 0
            except Exception as exc:
                self._failures += 1
                delay = max(delay, retry_delay(self._failures, self.base_backoff_s, self.max_backoff_s))
                self.state["errors"] += 1
                self.state["last_error"] = f"{type(exc).__name__}: {exc}"[:300]
                log.warning("live frame push failed (%s), retry in %.1fs", exc, delay)
            remaining = delay - (self.clock() - started)
            if remaining > 0 and self._wake.wait(remaining):
                self._wake.clear()

    def push_once(self) -> bool:
        frame = self.latest()
        if frame is None or frame.seq == self._last_seq:
            return False
        if self._last_seq is not None and frame.seq > self._last_seq + 1:
            self.state["skipped"] += frame.seq - self._last_seq - 1
        jpeg = self.encode(frame.jpeg)
        if len(jpeg) > MAX_FRAME_BYTES:
            self._last_seq = frame.seq
            raise ValueError(f"frame of {len(jpeg)} bytes exceeds the {MAX_FRAME_BYTES} byte limit")
        headers = {"Content-Type": "image/jpeg", "X-Captured-At": frame.captured_at.astimezone(UTC).isoformat(), "X-Frame-Seq": str(frame.seq)}
        reply = self.link.post_bytes(self.path, jpeg, headers)
        self._last_seq = frame.seq
        self.state["sent"] += 1
        self.state["last_ok"] = datetime.now(UTC).isoformat()
        self.state["last_error"] = None
        if "requested_fps" in reply:
            self.set_fps(reply["requested_fps"])
        return True


def _ip_literal(host: str | None) -> str | None:
    if not host:
        return None
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return None


def lan_address(towards: str | None) -> str | None:
    target = _ip_literal(urllib.parse.urlsplit(towards).hostname if towards else None) or "192.0.2.1"
    family = socket.AF_INET6 if ":" in target else socket.AF_INET
    try:
        with socket.socket(family, socket.SOCK_DGRAM) as s:
            s.connect((target, 9))
            ip = s.getsockname()[0]
    except OSError:
        return None
    addr = ipaddress.ip_address(ip)
    return None if addr.is_loopback or addr.is_unspecified else ip


def preview_url(configured: str | None, bind: str, port: int, server: str | None) -> str | None:
    if configured:
        return configured
    host = lan_address(server) if bind in ("", "0.0.0.0", "::") else bind
    if host is None:
        return None
    literal = _ip_literal(host)
    if literal is not None and ipaddress.ip_address(literal).is_loopback:
        return None
    return f"http://[{host}]:{port}/preview.mjpg" if literal and ":" in literal else f"http://{host}:{port}/preview.mjpg"
