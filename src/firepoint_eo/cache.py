from __future__ import annotations

import contextlib
import hashlib
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from .obs import METRICS


class DiskCache:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def key(namespace: str, payload) -> str:
        canon = payload if isinstance(payload, str) else json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return f"{namespace}-{hashlib.sha256(canon.encode()).hexdigest()[:32]}"

    def _path(self, key: str) -> Path:
        return self.root / key

    def get_bytes(self, key: str) -> bytes | None:
        p = self._path(key)
        ns = key.split("-", 1)[0] if "-" in key else key
        if p.is_file():
            METRICS.inc(f"cache.hit.{ns}")
            return p.read_bytes()
        METRICS.inc(f"cache.miss.{ns}")
        return None

    def put_bytes(self, key: str, data: bytes, meta: dict | None = None) -> Path:
        p = self._path(key)
        _atomic_write(p, data)
        m = {"key": key, "bytes": len(data), "stored": datetime.now(UTC).isoformat(), **(meta or {})}
        _atomic_write(p.with_name(p.name + ".meta.json"), json.dumps(m, indent=2).encode())
        return p

    def get_json(self, key: str):
        raw = self.get_bytes(key)
        return None if raw is None else json.loads(raw)

    def put_json(self, key: str, obj, meta: dict | None = None) -> Path:
        return self.put_bytes(key, json.dumps(obj).encode(), meta)


def _atomic_write(path: Path, data: bytes) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise
