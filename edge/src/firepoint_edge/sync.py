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
from pathlib import Path

from .store import Outbox

log = logging.getLogger(__name__)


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
            raise RuntimeError(f"HTTP {e.code}: {e.read()[:200]!r}") from e


def backoff_delay(failures: int, interval_s: float, max_backoff_s: float) -> float:
    return random.uniform(0, min(max_backoff_s, interval_s * 2 ** min(failures, 6)))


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
        self._stop = threading.Event()
        self._failures = 0
        self.state = {"online": None, "last_ok": None, "last_error": None, "offline_since": None, "sent": 0}

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        if not self.server:
            log.info("no server configured: store-only mode")
            return
        while not self._stop.is_set():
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
                self.state.update(online=False, last_error=f"{type(exc).__name__}: {exc}"[:300])
                log.warning("sync failed (%s), retry in %.1fs", exc, delay)
            self._stop.wait(delay)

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
        body = json.dumps({"device_id": self.device_id, "items": items}).encode()
        try:
            reply = self.link.post("/api/v1/evidence:batch", body)
        except Exception as exc:
            self.outbox.mark_failed([r[0] for r in rows], str(exc))
            raise
        accepted = [i for i in reply.get("accepted", []) if i in {r[0] for r in rows}]
        self.outbox.mark_synced(accepted)
        self._ok()
        self.state["sent"] += len(accepted)
        return len(accepted)

    def _probe(self) -> None:
        self.link.get("/healthz")
        self._ok()

    def _ok(self) -> None:
        self._failures = 0
        self.state.update(online=True, last_ok=datetime.now(UTC).isoformat(), last_error=None, offline_since=None)


def wait_for(predicate, timeout_s: float = 5.0, step: float = 0.05) -> bool:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout_s:
        if predicate():
            return True
        time.sleep(step)
    return False
