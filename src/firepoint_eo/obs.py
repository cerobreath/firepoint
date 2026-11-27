from __future__ import annotations

import json
import logging
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        d = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for k, v in record.__dict__.items():
            if k.startswith("ctx_"):
                d[k[4:]] = v
        if record.exc_info:
            d["exc"] = self.formatException(record.exc_info)
        return json.dumps(d, ensure_ascii=False, default=str)


def setup_logging(level: int = logging.INFO, fmt: str = "text") -> None:
    h = logging.StreamHandler()
    h.setFormatter(JsonFormatter() if fmt == "json" else logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [h]
    root.setLevel(level)
    for noisy in ("botocore", "boto3", "urllib3", "s3transfer", "matplotlib", "rasterio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


class Metrics:
    def __init__(self):
        self._lock = threading.Lock()
        self._c: dict[str, float] = {}

    def inc(self, name: str, value: float = 1.0) -> None:
        with self._lock:
            self._c[name] = self._c.get(name, 0.0) + value

    def snapshot(self) -> dict[str, float]:
        with self._lock:
            return {k: round(v, 3) for k, v in sorted(self._c.items())}

    def reset(self) -> None:
        with self._lock:
            self._c.clear()


METRICS = Metrics()


@contextmanager
def timed(name: str):
    t0 = time.monotonic()
    try:
        yield
    finally:
        METRICS.inc(f"time_s.{name}", time.monotonic() - t0)
