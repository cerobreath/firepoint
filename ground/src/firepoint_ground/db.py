from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path

import asyncpg

from .audit import backfill_chain

log = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
_MIGRATION_LOCK = 0x46504D31

MigrationStep = Callable[[asyncpg.Connection], Awaitable[object]]
PYTHON_STEPS: dict[str, MigrationStep] = {"005_audit_chain.sql": backfill_chain}


async def _init_conn(conn: asyncpg.Connection) -> None:
    for typ in ("json", "jsonb"):
        await conn.set_type_codec(typ, encoder=json.dumps, decoder=json.loads, schema="pg_catalog")


async def create_pool(dsn: str, min_size: int = 2, max_size: int = 20) -> asyncpg.Pool:
    return await asyncpg.create_pool(dsn, min_size=min_size, max_size=max_size, init=_init_conn, command_timeout=30)


def _migration_files(directory: Path) -> list[Path]:
    files = sorted(directory.glob("*.sql"))
    if not files:
        raise RuntimeError(f"no migrations in {directory}")
    return files


def applied_after(version: str, applied: set[str]) -> list[str]:
    return sorted(v for v in applied if v > version)


async def migrate(dsn: str, directory: Path | None = None) -> list[str]:
    directory = directory or MIGRATIONS_DIR
    conn = await asyncpg.connect(dsn)
    applied_now: list[str] = []
    try:
        await conn.execute("SELECT pg_advisory_lock($1)", _MIGRATION_LOCK)
        await conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
        done = {r["version"] for r in await conn.fetch("SELECT version FROM schema_migrations")}
        for f in _migration_files(directory):
            if f.name in done:
                continue
            if newer := applied_after(f.name, done):
                log.warning("applying a migration that sorts before already applied ones", extra={"version": f.name, "applied_after": newer})
            async with conn.transaction():
                await conn.execute(f.read_text())
                if step := PYTHON_STEPS.get(f.name):
                    await step(conn)
                await conn.execute("INSERT INTO schema_migrations(version) VALUES ($1)", f.name)
            applied_now.append(f.name)
            log.info("migration applied", extra={"version": f.name})
    finally:
        await conn.execute("SELECT pg_advisory_unlock($1)", _MIGRATION_LOCK)
        await conn.close()
    return applied_now
