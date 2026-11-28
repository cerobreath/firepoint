from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Status = Literal["pending_review", "confirmed", "rejected"]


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


class DeviceOut(BaseModel):
    device_id: str
    label: str | None
    created_at: datetime
    revoked_at: datetime | None
    last_seen_at: datetime | None
    evidence_24h: int
