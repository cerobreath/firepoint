from __future__ import annotations

from datetime import datetime
from typing import Literal

import asyncpg

from .schemas import Heartbeat, HeartbeatReply

DeviceState = Literal["online", "degraded", "offline", "revoked"]

HEARTBEAT_INTERVAL_S = 10.0
DEGRADED_AFTER_S = 3 * HEARTBEAT_INTERVAL_S
OFFLINE_AFTER_S = 5 * HEARTBEAT_INTERVAL_S
MAX_HEARTBEAT_BYTES = 4096


def liveness(heartbeat_age_s: float | None, revoked: bool) -> DeviceState:
    if revoked:
        return "revoked"
    if heartbeat_age_s is None or heartbeat_age_s >= OFFLINE_AFTER_S:
        return "offline"
    if heartbeat_age_s >= DEGRADED_AFTER_S:
        return "degraded"
    return "online"


async def record_heartbeat(conn: asyncpg.Connection, beat: Heartbeat, client_ip: str | None, stream_fps: float = 0.0) -> HeartbeatReply:
    received_at: datetime = await conn.fetchval(
        "UPDATE devices SET last_heartbeat_at = now(), status = $2, last_ip = $3::inet WHERE device_id = $1 RETURNING last_heartbeat_at",
        beat.device_id,
        beat.model_dump(),
        client_ip,
    )
    return HeartbeatReply(device_id=beat.device_id, received_at=received_at, interval_s=HEARTBEAT_INTERVAL_S, stream_fps=stream_fps)
