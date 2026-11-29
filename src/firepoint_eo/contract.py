from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from enum import StrEnum

SCHEMA_VERSION = "1.1"
_NS = uuid.UUID("6f1b8f0e-6c3e-4d38-9a0b-5f0c2f9e7a11")


class Sensor(StrEnum):
    S1 = "sentinel-1"
    S2 = "sentinel-2"
    S3 = "sentinel-3"
    THERMAL_GROUND = "thermal-ground"


class EvidenceKind(StrEnum):
    BACKSCATTER_CHANGE = "backscatter_change"
    BURN_SCAR = "burn_scar"
    ACTIVE_FIRE = "active_fire"
    FRP_HOTSPOT = "frp_hotspot"
    ROAD_SURFACE_CHANGE = "road_surface_change"
    THERMAL_ANOMALY = "thermal_anomaly"
    ACCESS_OBSTRUCTION = "access_obstruction"


class ReviewStatus(StrEnum):
    PENDING = "pending_review"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


def stable_id(*parts: object) -> str:
    return str(uuid.uuid5(_NS, "|".join(str(p) for p in parts)))


@dataclass(frozen=True)
class Evidence:
    kind: EvidenceKind
    sensor: Sensor
    observed_at: str
    geometry: dict
    centroid: tuple[float, float]
    position_uncertainty_m: float
    confidence: float
    magnitude: float
    magnitude_unit: str
    area_m2: float | None = None
    scene_ids: tuple[str, ...] = ()
    attrs: dict = field(default_factory=dict)
    evidence_id: str = ""

    def __post_init__(self):
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError(f"confidence must be in [0,1], got {self.confidence}")
        if self.position_uncertainty_m < 0:
            raise ValueError("position_uncertainty_m must be >= 0")
        if not self.evidence_id:
            object.__setattr__(
                self,
                "evidence_id",
                stable_id(self.kind, self.sensor, self.observed_at, round(self.centroid[0], 6), round(self.centroid[1], 6), self.scene_ids),
            )

    def to_dict(self) -> dict:
        d = asdict(self)
        d["kind"], d["sensor"] = str(self.kind), str(self.sensor)
        d["centroid"] = list(self.centroid)
        d["scene_ids"] = list(self.scene_ids)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> Evidence:
        return cls(
            kind=EvidenceKind(d["kind"]),
            sensor=Sensor(d["sensor"]),
            observed_at=d["observed_at"],
            geometry=d["geometry"],
            centroid=(float(d["centroid"][0]), float(d["centroid"][1])),
            position_uncertainty_m=float(d["position_uncertainty_m"]),
            confidence=float(d["confidence"]),
            magnitude=float(d["magnitude"]),
            magnitude_unit=d["magnitude_unit"],
            area_m2=None if d.get("area_m2") is None else float(d["area_m2"]),
            scene_ids=tuple(d.get("scene_ids") or ()),
            attrs=dict(d.get("attrs") or {}),
            evidence_id=d.get("evidence_id") or "",
        )


@dataclass
class InspectionCandidate:
    candidate_id: str
    centroid: tuple[float, float]
    geometry: dict
    position_uncertainty_m: float
    score: float
    confidence: float
    rank: int
    sensors: list[str]
    first_observed: str
    last_observed: str
    evidence: list[Evidence]
    nearest_site: dict | None = None
    status: ReviewStatus = ReviewStatus.PENDING
    rationale: list[str] = field(default_factory=list)
    access: dict | None = None
    camera_task: dict | None = None

    def to_feature(self) -> dict:
        props = {
            "schema_version": SCHEMA_VERSION,
            "candidate_id": self.candidate_id,
            "rank": self.rank,
            "score": self.score,
            "confidence": self.confidence,
            "sensors": self.sensors,
            "first_observed": self.first_observed,
            "last_observed": self.last_observed,
            "position_uncertainty_m": self.position_uncertainty_m,
            "centroid": list(self.centroid),
            "nearest_site": self.nearest_site,
            "status": str(self.status),
            "rationale": self.rationale,
            "evidence": [e.to_dict() for e in self.evidence],
        }
        if self.access:
            props["access"] = self.access
        if self.camera_task:
            props["camera_task"] = self.camera_task
        return {"type": "Feature", "id": self.candidate_id, "geometry": self.geometry, "properties": props}
