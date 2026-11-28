from __future__ import annotations

import hashlib
import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime

import asyncpg
from prometheus_client import Gauge

log = logging.getLogger(__name__)

AUDIT_CHAIN_SEQ = Gauge("fp_audit_chain_seq", "Sequence number of the newest audit chain entry seen by this process")

GENESIS_HASH = bytes(32)
EVENT_TYPE_REVIEW = "review"
EVENT_TYPE_PASSABILITY = "passability"
MAX_SAFE_INTEGER = 2**53 - 1
_AUDIT_LOCK = 0x46504155
_APPEND_ONLY_TRIGGER = "review_actions_append_only"

_JSON_SHORT_ESCAPES = {'"': '\\"', "\\": "\\\\", "\b": "\\b", "\t": "\\t", "\n": "\\n", "\f": "\\f", "\r": "\\r"}


def _jcs_string(value: str) -> str:
    escaped = []
    for char in value:
        if char in _JSON_SHORT_ESCAPES:
            escaped.append(_JSON_SHORT_ESCAPES[char])
        elif ord(char) < 0x20:
            escaped.append(f"\\u{ord(char):04x}")
        else:
            escaped.append(char)
    return '"' + "".join(escaped) + '"'


def _utf16_sort_key(name: str) -> bytes:
    return name.encode("utf-16-be", "surrogatepass")


def _jcs_value(value: object) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, int):
        if abs(value) > MAX_SAFE_INTEGER:
            raise ValueError(f"integer {value} is outside the I-JSON safe range")
        return str(value)
    if isinstance(value, str):
        return _jcs_string(value)
    if isinstance(value, list | tuple):
        return "[" + ",".join(_jcs_value(item) for item in value) + "]"
    if isinstance(value, dict):
        if not all(isinstance(key, str) for key in value):
            raise TypeError("object keys must be strings")
        members = sorted(value.items(), key=lambda item: _utf16_sort_key(item[0]))
        return "{" + ",".join(f"{_jcs_string(key)}:{_jcs_value(item)}" for key, item in members) + "}"
    raise TypeError(f"{type(value).__name__} is not part of the canonical audit record shape (strings, integers, booleans, null)")


def canonical_json(value: object) -> bytes:
    return _jcs_value(value).encode("utf-8")


def audit_timestamp(at: datetime) -> str:
    return at.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class ReviewRecord:
    seq: int
    candidate_key: str
    from_status: str
    to_status: str
    actor: str
    note: str | None
    at: datetime
    event_type: str = EVENT_TYPE_REVIEW

    def fields(self) -> dict:
        return {
            "seq": self.seq,
            "event_type": self.event_type,
            "candidate_key": self.candidate_key,
            "from_status": self.from_status,
            "to_status": self.to_status,
            "actor": self.actor,
            "note": self.note,
            "at": audit_timestamp(self.at),
        }


def chain_hash(prev_hash: bytes, record: ReviewRecord) -> bytes:
    return hashlib.sha256(prev_hash + canonical_json(record.fields())).digest()


@dataclass(frozen=True)
class ChainEntry:
    record: ReviewRecord
    prev_hash: bytes
    hash: bytes


@dataclass(frozen=True)
class ChainVerdict:
    ok: bool
    checked: int
    first_bad_seq: int | None


def link(prev_hash: bytes, record: ReviewRecord) -> ChainEntry:
    return ChainEntry(record, prev_hash, chain_hash(prev_hash, record))


@dataclass(frozen=True)
class Anchor:
    seq: int
    hash: bytes


class ChainReplay:
    def __init__(self, anchor: Anchor | None = None):
        self.anchor = anchor
        self.expected_prev, self.expected_seq, self.checked = GENESIS_HASH, 1, 0
        self.first_bad_seq: int | None = None

    def feed(self, entry: ChainEntry) -> bool:
        intact = (
            entry.record.seq == self.expected_seq
            and entry.prev_hash == self.expected_prev
            and entry.hash == chain_hash(self.expected_prev, entry.record)
            and not self._contradicts_anchor(entry)
        )
        if not intact:
            self.first_bad_seq = entry.record.seq
            return False
        self.checked += 1
        self.expected_prev, self.expected_seq = entry.hash, self.expected_seq + 1
        return True

    def _contradicts_anchor(self, entry: ChainEntry) -> bool:
        return self.anchor is not None and entry.record.seq == self.anchor.seq and entry.hash != self.anchor.hash

    def verdict(self) -> ChainVerdict:
        if self.first_bad_seq is not None:
            return ChainVerdict(False, self.checked, self.first_bad_seq)
        if self.anchor is not None and self.checked < self.anchor.seq:
            return ChainVerdict(False, self.checked, self.checked + 1)
        return ChainVerdict(True, self.checked, None)


def verify_chain(entries: Iterable[ChainEntry], anchor: Anchor | None = None) -> ChainVerdict:
    replay = ChainReplay(anchor)
    for entry in entries:
        if not replay.feed(entry):
            break
    return replay.verdict()


def _record_from_row(row: asyncpg.Record, seq: int | None = None) -> ReviewRecord:
    return ReviewRecord(
        seq=row["seq"] if seq is None else seq,
        candidate_key=str(row["candidate_key"]),
        from_status=row["from_status"],
        to_status=row["to_status"],
        actor=row["actor"],
        note=row["note"],
        at=row["at"],
        event_type=row.get("event_type", EVENT_TYPE_REVIEW),
    )


async def append_review(
    conn: asyncpg.Connection,
    *,
    candidate_key: str,
    from_status: str,
    to_status: str,
    actor: str,
    note: str | None,
    event_type: str = EVENT_TYPE_REVIEW,
) -> ChainEntry:
    await conn.execute("SELECT pg_advisory_xact_lock($1)", _AUDIT_LOCK)
    head = await conn.fetchrow("SELECT seq, hash FROM review_actions ORDER BY seq DESC LIMIT 1")
    at = await conn.fetchval("SELECT date_trunc('milliseconds', clock_timestamp())")
    record = ReviewRecord(
        seq=head["seq"] + 1 if head else 1,
        candidate_key=candidate_key,
        from_status=from_status,
        to_status=to_status,
        actor=actor,
        note=note,
        at=at,
        event_type=event_type,
    )
    entry = link(bytes(head["hash"]) if head else GENESIS_HASH, record)
    await conn.execute(
        """INSERT INTO review_actions(seq, candidate_key, from_status, to_status, actor, note, at, prev_hash, hash, event_type)
           VALUES ($1, $2::uuid, $3, $4, $5, $6, $7, $8, $9, $10)""",
        record.seq,
        record.candidate_key,
        record.from_status,
        record.to_status,
        record.actor,
        record.note,
        record.at,
        entry.prev_hash,
        entry.hash,
        record.event_type,
    )
    return entry


def announce_head(entry: ChainEntry) -> None:
    AUDIT_CHAIN_SEQ.set(entry.record.seq)
    log.info("audit chain head", extra={"seq": entry.record.seq, "hash": entry.hash.hex()})


async def head(conn: asyncpg.Connection) -> dict:
    row = await conn.fetchrow("SELECT seq, hash FROM review_actions ORDER BY seq DESC LIMIT 1")
    if row is None:
        return {"seq": 0, "hash": GENESIS_HASH.hex()}
    AUDIT_CHAIN_SEQ.set(row["seq"])
    return {"seq": row["seq"], "hash": bytes(row["hash"]).hex()}


async def verify(pool: asyncpg.Pool, anchor: Anchor | None = None) -> ChainVerdict:
    replay = ChainReplay(anchor)
    async with pool.acquire() as conn, conn.transaction(isolation="repeatable_read", readonly=True):
        rows = conn.cursor(
            "SELECT seq, candidate_key, from_status, to_status, actor, note, at, prev_hash, hash, event_type FROM review_actions ORDER BY seq", prefetch=500
        )
        async for r in rows:
            if not replay.feed(ChainEntry(_record_from_row(r), bytes(r["prev_hash"]), bytes(r["hash"]))):
                break
    return replay.verdict()


async def backfill_chain(conn: asyncpg.Connection) -> int:
    rows = await conn.fetch("SELECT id, candidate_key, from_status, to_status, actor, note, at FROM review_actions ORDER BY id")
    prev_hash = GENESIS_HASH
    updates = []
    for seq, row in enumerate(rows, start=1):
        entry = link(prev_hash, _record_from_row(row, seq))
        updates.append((row["id"], seq, entry.prev_hash, entry.hash))
        prev_hash = entry.hash
    await conn.execute(f"ALTER TABLE review_actions DISABLE TRIGGER {_APPEND_ONLY_TRIGGER}")
    await conn.executemany("UPDATE review_actions SET seq = $2, prev_hash = $3, hash = $4 WHERE id = $1", updates)
    await conn.execute(f"ALTER TABLE review_actions ENABLE TRIGGER {_APPEND_ONLY_TRIGGER}")
    await conn.execute("ALTER TABLE review_actions ALTER COLUMN seq SET NOT NULL, ALTER COLUMN prev_hash SET NOT NULL, ALTER COLUMN hash SET NOT NULL")
    return len(updates)


@dataclass(frozen=True)
class ReviewFilter:
    before: int | None = None
    actor: str | None = None
    candidate: str | None = None
    to_status: str | None = None
    event_type: str | None = None


def review_page_query(filters: ReviewFilter, limit: int) -> tuple[str, list]:
    where, args = [], []
    for condition, value, cast in (
        ("r.seq <", filters.before, ""),
        ("r.actor =", filters.actor, ""),
        ("r.candidate_key =", filters.candidate, "::uuid"),
        ("r.to_status =", filters.to_status, ""),
        ("r.event_type =", filters.event_type, ""),
    ):
        if value is not None:
            args.append(value)
            where.append(f"{condition} ${len(args)}{cast}")
    args.append(limit + 1)
    sql = f"""SELECT r.seq, r.at, r.actor, r.event_type, r.from_status, r.to_status, r.candidate_key::text AS candidate_key,
                     CASE WHEN c.active THEN c.rank END AS candidate_rank, r.note, r.hash
              FROM review_actions r LEFT JOIN candidates c USING (candidate_key)
              {"WHERE " + " AND ".join(where) if where else ""}
              ORDER BY r.seq DESC LIMIT ${len(args)}"""
    return sql, args


def paginate(rows: list[dict], limit: int) -> dict:
    page = rows[:limit]
    has_more = len(rows) > limit
    return {"items": page, "next_before": page[-1]["seq"] if has_more and page else None}


async def list_reviews(pool: asyncpg.Pool, filters: ReviewFilter, limit: int) -> dict:
    sql, args = review_page_query(filters, limit)
    async with pool.acquire() as conn:
        rows = await conn.fetch(sql, *args)
    items = [{**dict(r), "at": audit_timestamp(r["at"]), "hash": bytes(r["hash"]).hex()} for r in rows]
    return paginate(items, limit)
