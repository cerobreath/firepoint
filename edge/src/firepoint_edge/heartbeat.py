from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime

from .sync import DeliveryState, GroundLink, backoff_delay

log = logging.getLogger(__name__)

HEARTBEAT_INTERVAL_S = 10.0
HEARTBEAT_PATH = "/api/v1/devices/heartbeat"


def heartbeat_payload(status: dict) -> dict:
    lan = {"preview_url": status["preview_url"]} if status.get("preview_url") else {}
    return {
        "device_id": status["device_id"],
        "version": status["version"],
        "fps": status["fps"],
        "latency_ms_p95": status["latency_ms_p95"],
        "link": status["link"],
        "queue_pending": status["queue"]["pending"],
        "camera_moves": status["camera_moves"],
        "active_tracks": status["active_tracks"],
        "last_frame_age_s": status["last_frame_age_s"],
        "sync_online": status["sync"]["online"],
        "site": status["site"],
        "platform": status["platform"],
        "suppressed": {
            "repeats": status["suppressed_repeats"],
            "residual_heat": status["suppressed_residual_heat"],
            "reflection": status["suppressed_reflection"],
            "weak": status["suppressed_weak"],
            "ground_repeats": status["suppressed_ground_repeats"],
        },
        **lan,
    }


class HeartbeatSender(threading.Thread):
    def __init__(
        self,
        status: Callable[[], dict],
        server: str | None,
        device_id: str,
        token: str | None = None,
        interval_s: float = HEARTBEAT_INTERVAL_S,
        max_backoff_s: float = 60.0,
        timeout_s: float = 5.0,
        on_reply: Callable[[dict], None] | None = None,
    ):
        super().__init__(daemon=True, name="heartbeat")
        self.status, self.interval_s, self.max_backoff_s, self.on_reply = status, interval_s, max_backoff_s, on_reply
        self.link = GroundLink((server or "").rstrip("/"), device_id, token, timeout_s)
        self._stopping = threading.Event()
        self._failures = 0
        self.state: DeliveryState = {"last_ok": None, "last_error": None, "sent": 0}

    def stop(self) -> None:
        self._stopping.set()

    def run(self) -> None:
        if not self.link.server:
            return
        while not self._stopping.is_set():
            delay = self.interval_s
            try:
                self.beat_once()
            except Exception as exc:
                self._failures += 1
                delay = max(self.interval_s, backoff_delay(self._failures, self.interval_s, self.max_backoff_s))
                self.state["last_error"] = f"{type(exc).__name__}: {exc}"[:300]
                log.warning("heartbeat failed (%s), retry in %.1fs", exc, delay)
            self._stopping.wait(delay)

    def beat_once(self) -> None:
        body = json.dumps(heartbeat_payload(self.status()), default=str).encode()
        reply = self.link.post(HEARTBEAT_PATH, body)
        self._failures = 0
        self.state.update({"last_ok": datetime.now(UTC).isoformat(), "last_error": None, "sent": self.state["sent"] + 1})
        if self.on_reply is not None and isinstance(reply, dict):
            self.on_reply(reply)
