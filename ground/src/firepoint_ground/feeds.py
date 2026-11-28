from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import asyncpg

from firepoint_eo.contract import Sensor

FeedState = Literal["ok", "overdue", "unknown"]
SATELLITE_SENSORS = (Sensor.S1, Sensor.S2, Sensor.S3)


@dataclass(frozen=True)
class FeedExpectation:
    expected_revisit_h: float
    timeliness_h: float

    @property
    def max_age_h(self) -> float:
        return self.expected_revisit_h + self.timeliness_h


def expectations_from(settings) -> dict[str, FeedExpectation]:
    return {
        str(Sensor.S1): FeedExpectation(settings.feed_s1_revisit_h, settings.feed_s1_timeliness_h),
        str(Sensor.S2): FeedExpectation(settings.feed_s2_revisit_h, settings.feed_s2_timeliness_h),
        str(Sensor.S3): FeedExpectation(settings.feed_s3_revisit_h, settings.feed_s3_timeliness_h),
    }


def feed_state(last_observed_at: datetime | None, now: datetime, expectation: FeedExpectation) -> FeedState:
    if last_observed_at is None:
        return "unknown"
    age_h = (now - last_observed_at).total_seconds() / 3600
    return "ok" if age_h <= expectation.max_age_h else "overdue"


def feed_items(rows: dict[str, dict], now: datetime, expectations: dict[str, FeedExpectation]) -> list[dict]:
    items = []
    for sensor in SATELLITE_SENSORS:
        row = rows.get(str(sensor), {})
        expectation = expectations[str(sensor)]
        last_observed_at, last_import_at = row.get("last_observed_at"), row.get("last_import_at")
        items.append(
            {
                "sensor": str(sensor),
                "last_observed_at": last_observed_at.isoformat() if last_observed_at else None,
                "observations_in_window": row.get("observations_in_window", 0),
                "last_import_at": last_import_at.isoformat() if last_import_at else None,
                "expected_revisit_h": expectation.expected_revisit_h,
                "timeliness_h": expectation.timeliness_h,
                "state": feed_state(last_observed_at, now, expectation),
            }
        )
    return items


async def list_feeds(pool: asyncpg.Pool, expectations: dict[str, FeedExpectation], window_days: int) -> list[dict]:
    async with pool.acquire() as conn:
        now = await conn.fetchval("SELECT now()")
        rows = await conn.fetch(
            """SELECT sensor, max(observed_at) AS last_observed_at, max(ingested_at) AS last_import_at,
                      count(*) FILTER (WHERE observed_at >= now() - make_interval(days => $2)) AS observations_in_window
               FROM evidence WHERE sensor = ANY($1::text[]) GROUP BY sensor""",
            [str(s) for s in SATELLITE_SENSORS],
            window_days,
        )
    return feed_items({r["sensor"]: dict(r) for r in rows}, now, expectations)
