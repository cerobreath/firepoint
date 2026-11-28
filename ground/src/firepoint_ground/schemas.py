from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Status = Literal["pending_review", "confirmed", "rejected"]
Passability = Literal["passable", "passable_with_difficulties", "not_passable"]
NulFreeText = Annotated[str, Field(pattern=r"^[^\x00]*$")]


class EvidenceBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_id: str = Field(min_length=1, max_length=128)
    items: list[dict] = Field(max_length=10_000)


class BatchReply(BaseModel):
    accepted: list[str]
    new: int
    duplicates: int
    rejected: list[dict]


class ScreenImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_name: str = Field(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9._-]+$")
    candidates: dict
    manifest: dict | None = None
    sites: dict | None = None


class ImportReply(BaseModel):
    run_name: str
    digest: str
    artefact_prefix: str
    evidence_total: int
    evidence_new: int
    sites: int


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Status
    note: str | None = Field(default=None, max_length=2000)
    expected_revision: int = Field(ge=1)


class ReviewOut(BaseModel):
    candidate_key: str
    status: Status
    revision: int
    status_changed_at: datetime


class PassabilityIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    passability: Passability | None
    note: str | None = Field(default=None, max_length=2000)
    expected_revision: int = Field(ge=1)


class PassabilityOut(BaseModel):
    candidate_key: str
    passability: Passability | None
    revision: int
    passability_changed_at: datetime


class DeviceOut(BaseModel):
    device_id: str
    label: str | None
    created_at: datetime
    revoked_at: datetime | None
    last_seen_at: datetime | None
    evidence_24h: int


class HeartbeatSite(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    uncertainty_m: float = Field(ge=0, le=1_000_000)
    source: NulFreeText = Field(min_length=1, max_length=32)


class SuppressedCounts(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    repeats: int = Field(ge=0)
    residual_heat: int = Field(ge=0)
    reflection: int = Field(ge=0)
    weak: int = Field(ge=0)
    ground_repeats: int = Field(ge=0)


class Heartbeat(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    device_id: NulFreeText = Field(min_length=1, max_length=128)
    version: NulFreeText = Field(min_length=1, max_length=64)
    fps: float = Field(ge=0, le=1000)
    latency_ms_p95: float | None = Field(ge=0, le=600_000)
    link: Literal["up", "down", "none", "?"]
    queue_pending: int = Field(ge=0)
    camera_moves: int = Field(ge=0)
    active_tracks: int = Field(ge=0)
    last_frame_age_s: float | None = Field(ge=0)
    sync_online: bool | None
    site: HeartbeatSite | None = None
    platform: NulFreeText = Field(min_length=1, max_length=32)
    suppressed: SuppressedCounts
    preview_url: str | None = Field(default=None, max_length=256, pattern=r"^https?://[^\s\x00]+$")


class HeartbeatReply(BaseModel):
    device_id: str
    received_at: datetime
    interval_s: float
    stream_fps: float = 0.0
