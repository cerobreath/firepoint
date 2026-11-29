from __future__ import annotations

import base64
import json
import logging
import random
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path
from typing import TypedDict

from .store import Outbox

log = logging.getLogger(__name__)


class GroundHTTPError(RuntimeError):
    def __init__(self, status: int):
        self.status = status
        reason = HTTPStatus(status).phrase if status in HTTPStatus._value2member_map_ else "request rejected"
        super().__init__(f"HTTP {status}: {reason}")


@dataclass(frozen=True)
class GroundLink:
    server: str
    device_id: str
    token: str | None
    timeout_s: float

    def headers(self) -> dict:
        h = {"X-Device-Id": self.device_id, "Content-Type": "application/json"}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        return h

    def get(self, path: str) -> None:
        req = urllib.request.Request(self.server + path, headers=self.headers())
        with urllib.request.urlopen(req, timeout=self.timeout_s) as r:
            r.read()

    def post(self, path: str, body: bytes) -> dict:
        return self.post_bytes(path, body, {})

    def post_bytes(self, path: str, body: bytes, headers: dict[str, str]) -> dict:
        req = urllib.request.Request(self.server + path, data=body, headers={**self.headers(), **headers}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            e.close()
            raise GroundHTTPError(e.code) from e


def backoff_delay(failures: int, interval_s: float, max_backoff_s: float) -> float:
    return random.uniform(0, min(max_backoff_s, interval_s * 2 ** min(failures, 6)))


class DeliveryState(TypedDict):
    last_ok: str | None
    last_error: str | None
    sent: int


class SyncState(DeliveryState):
    online: bool | None
    offline_since: str | None


class Syncer(threading.Thread):
    def __init__(
        self,
        outbox: Outbox,
        server: str | None,
        device_id: str,
        token: str | None = None,
        interval_s: float = 2.0,
        batch: int = 25,
        max_backoff_s: float = 60.0,
        timeout_s: float = 10.0,
    ):
        super().__init__(daemon=True, name="syncer")
        self.outbox, self.server, self.device_id, self.token = outbox, (server or "").rstrip("/"), device_id, token
        self.interval_s, self.batch, self.max_backoff_s, self.timeout_s = interval_s, batch, max_backoff_s, timeout_s
        self.link = GroundLink(self.server, device_id, token, timeout_s)
        self._stopping = threading.Event()
        self._failures = 0
        self.state: SyncState = {"online": None, "last_ok": None, "last_error": None, "offline_since": None, "sent": 0}

    def stop(self) -> None:
        self._stopping.set()

    def run(self) -> None:
        if not self.server:
            log.info("no server configured: store-only mode")
            return
        while not self._stopping.is_set():
            delay = self.interval_s
            try:
                sent = self.flush_once()
                if sent:
                    delay = 0.1
            except Exception as exc:
                self._failures += 1
                delay = backoff_delay(self._failures, self.interval_s, self.max_backoff_s)
                if self.state["online"] is not False:
                    self.state["offline_since"] = datetime.now(UTC).isoformat()
                self.state.update({"online": False, "last_error": f"{type(exc).__name__}: {exc}"[:300]})
                log.warning("sync failed (%s), retry in %.1fs", exc, delay)
            self._stopping.wait(delay)

    def flush_once(self) -> int:
        rows = self.outbox.pending(self.batch)
        if not rows:
            self._probe()
            return 0
        items = []
        for _eid, payload, crop in rows:
            item = dict(payload)
            if crop and Path(crop).is_file() and Path(crop).stat().st_size <= 64_000:
                item["crop_jpeg_b64"] = base64.b64encode(Path(crop).read_bytes()).decode()
            items.append(item)
        sent = self._send_items(items)
        self._ok()
        return sent

    def _send_items(self, items: list[dict]) -> int:
        ids = {item["evidence_id"] for item in items}
        body = json.dumps({"device_id": self.device_id, "items": items}).encode()
        try:
            reply = self.link.post("/api/v1/evidence:batch", body)
        except GroundHTTPError as exc:
            if exc.status not in (400, 409, 413, 415, 422):
                self.outbox.mark_failed(list(ids), str(exc))
                raise
            if len(items) == 1:
                self.outbox.mark_dead_letter(list(ids), f"{exc}; individual item rejected by ground")
                return 0
            middle = len(items) // 2
            return self._send_items(items[:middle]) + self._send_items(items[middle:])
        except Exception as exc:
            self.outbox.mark_failed(list(ids), str(exc))
            raise
        rejected = {
            item["evidence_id"]: str(item.get("reason") or "ground rejected evidence")[:500]
            for item in reply.get("rejected", [])
            if isinstance(item, dict) and item.get("evidence_id") in ids
        }
        for eid, reason in rejected.items():
            self.outbox.mark_dead_letter([eid], reason)
        accepted = list(ids.intersection(reply.get("accepted", [])) - rejected.keys())
        self.outbox.mark_synced(accepted)
        self.state["sent"] += len(accepted)
        return len(accepted)

    def _probe(self) -> None:
        self.link.get("/healthz")
        self._ok()

    def _ok(self) -> None:
        self._failures = 0
        self.state.update({"online": True, "last_ok": datetime.now(UTC).isoformat(), "last_error": None, "offline_since": None})


def wait_for(predicate, timeout_s: float = 5.0, step: float = 0.05) -> bool:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout_s:
        if predicate():
            return True
        time.sleep(step)
    return False
