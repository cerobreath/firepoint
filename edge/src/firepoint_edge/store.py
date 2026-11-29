from __future__ import annotations

import io
import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

SCHEMA = """
CREATE TABLE IF NOT EXISTS evidence (
  evidence_id  TEXT PRIMARY KEY,
  created_at   TEXT NOT NULL,
  payload      TEXT NOT NULL,
  crop_path    TEXT,
  synced_at    TEXT,
  attempts     INTEGER NOT NULL DEFAULT 0,
  last_error   TEXT,
  dead_letter_at TEXT
);
CREATE INDEX IF NOT EXISTS evidence_unsynced ON evidence(synced_at) WHERE synced_at IS NULL;
CREATE TABLE IF NOT EXISTS node_status (key TEXT PRIMARY KEY, payload TEXT NOT NULL);
"""


class Outbox:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.executescript(SCHEMA)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS corridor_reference "
            "(corridor_id TEXT PRIMARY KEY, polygon TEXT NOT NULL, image BLOB NOT NULL, valid INTEGER NOT NULL DEFAULT 1)"
        )
        columns = {row[1] for row in self._db.execute("PRAGMA table_info(evidence)")}
        if "dead_letter_at" not in columns:
            self._db.execute("ALTER TABLE evidence ADD COLUMN dead_letter_at TEXT")
        self._db.execute("CREATE INDEX IF NOT EXISTS evidence_pending ON evidence(created_at) WHERE synced_at IS NULL AND dead_letter_at IS NULL")

    def put(self, payload: dict, crop_path: str | None = None) -> bool:
        with self._lock:
            cur = self._db.execute(
                "INSERT OR IGNORE INTO evidence(evidence_id, created_at, payload, crop_path) VALUES (?,?,?,?)",
                (payload["evidence_id"], datetime.now(UTC).isoformat(), json.dumps(payload), crop_path),
            )
            return cur.rowcount == 1

    def contains(self, evidence_id: str) -> bool:
        with self._lock:
            return self._db.execute("SELECT 1 FROM evidence WHERE evidence_id=?", (evidence_id,)).fetchone() is not None

    def note_monitoring_reset(self, note: dict) -> int:
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO node_status(key, payload) VALUES ('monitoring_reset', ?)", (json.dumps(note),))
            rows = self._db.execute(
                "SELECT evidence_id, payload FROM evidence WHERE synced_at IS NULL AND dead_letter_at IS NULL ORDER BY created_at DESC LIMIT 1"
            ).fetchall()
            updates = []
            for evidence_id, raw in rows:
                payload = json.loads(raw)
                payload.setdefault("attrs", {})["monitoring_reset"] = note
                updates.append((json.dumps(payload), evidence_id))
            self._db.executemany("UPDATE evidence SET payload=? WHERE evidence_id=? AND synced_at IS NULL", updates)
            return len(updates)

    def monitoring_reset(self) -> dict:
        with self._lock:
            row = self._db.execute("SELECT payload FROM node_status WHERE key='monitoring_reset'").fetchone()
        return json.loads(row[0]) if row else {"count": 0}

    def save_corridor_reference(self, corridor_id: str, polygon: tuple, frame: np.ndarray) -> None:
        image = io.BytesIO()
        np.save(image, frame, allow_pickle=False)
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO corridor_reference (corridor_id, polygon, image) VALUES (?,?,?)",
                (corridor_id, json.dumps(polygon), image.getvalue()),
            )
            row = self._db.execute("SELECT payload FROM node_status WHERE key='monitoring_reset'").fetchone()
            if row:
                note = json.loads(row[0])
                note["requires_recommissioning"] = False
                note["recommissioned_at"] = datetime.now(UTC).isoformat()
                self._db.execute("UPDATE node_status SET payload=? WHERE key='monitoring_reset'", (json.dumps(note),))

    def invalidate_corridor_references(self) -> None:
        with self._lock:
            self._db.execute("UPDATE corridor_reference SET valid=0")

    def corridor_references(self) -> dict:
        with self._lock:
            rows = self._db.execute("SELECT corridor_id, polygon, image FROM corridor_reference WHERE valid=1").fetchall()
        return {key: (tuple(map(tuple, json.loads(polygon))), np.load(io.BytesIO(image), allow_pickle=False)) for key, polygon, image in rows}

    def pending(self, limit: int = 50) -> list[tuple[str, dict, str | None]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT evidence_id, payload, crop_path FROM evidence WHERE synced_at IS NULL AND dead_letter_at IS NULL ORDER BY created_at LIMIT ?", (limit,)
            ).fetchall()
        return [(r[0], json.loads(r[1]), r[2]) for r in rows]

    def mark_synced(self, ids: list[str]) -> None:
        if not ids:
            return
        now = datetime.now(UTC).isoformat()
        with self._lock:
            self._db.executemany("UPDATE evidence SET synced_at=?, last_error=NULL WHERE evidence_id=? AND dead_letter_at IS NULL", [(now, i) for i in ids])

    def mark_failed(self, ids: list[str], error: str) -> None:
        with self._lock:
            self._db.executemany("UPDATE evidence SET attempts=attempts+1, last_error=? WHERE evidence_id=?", [(error[:500], i) for i in ids])

    def recent(self, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT payload, synced_at, attempts, dead_letter_at, last_error FROM evidence ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [{**json.loads(p), "_synced_at": s, "_attempts": a, "_dead_letter_at": d, "_last_error": e} for p, s, a, d, e in rows]

    def mark_dead_letter(self, ids: list[str], reason: str) -> None:
        now = datetime.now(UTC).isoformat()
        with self._lock:
            self._db.executemany(
                "UPDATE evidence SET dead_letter_at=?, last_error=?, attempts=attempts+1 WHERE evidence_id=? AND synced_at IS NULL",
                [(now, reason[:500], eid) for eid in ids],
            )

    def counts(self) -> dict:
        with self._lock:
            total, pending, dead = self._db.execute(
                "SELECT COUNT(*), SUM(synced_at IS NULL AND dead_letter_at IS NULL), SUM(dead_letter_at IS NOT NULL) FROM evidence"
            ).fetchone()
        return {"total": total or 0, "pending": pending or 0, "dead_letter": dead or 0}

    def close(self) -> None:
        with self._lock:
            self._db.close()
