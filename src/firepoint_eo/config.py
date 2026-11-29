from __future__ import annotations

import hashlib
import json
import math
import tomllib
from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, datetime
from pathlib import Path


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class S1Config:
    enabled: bool = True
    method: str = "pwtt"
    before_days: int = 90
    after_days: int = 12
    min_before: int = 3
    max_before: int = 15
    max_after: int = 2
    min_coverage: float = 0.95


@dataclass(frozen=True)
class S2Config:
    enabled: bool = True
    pre_days: int = 60
    post_days: int = 25
    fire_days_after: int = 3


@dataclass(frozen=True)
class S3Config:
    enabled: bool = True
    hours_before: int = 24
    days_after: int = 7


@dataclass(frozen=True)
class RoadsConfig:
    enabled: bool = True
    margin_m: float = 1500.0
    gateway_min_m: float = 1000.0
    max_routes: int = 4
    site_ring_m: float = 300.0
    max_sites: int = 8
    s1_sampling: bool = True
    s2_change: bool = True
    s2_pre_days: int = 60
    s2_post_days: int = 25


@dataclass(frozen=True)
class ValidationConfig:
    placebo_days: int = 0
    min_real_to_placebo: float = 2.0
    failed_weight: float = 0.5


@dataclass(frozen=True)
class ScreenConfig:
    name: str
    bbox: tuple[float, float, float, float]
    event: datetime
    out_dir: Path
    cache_dir: Path = Path("data/firepoint/cache")
    designated_sites: Path | None = None
    use_osm: bool = True
    s1: S1Config = field(default_factory=S1Config)
    s2: S2Config = field(default_factory=S2Config)
    s3: S3Config = field(default_factory=S3Config)
    roads: RoadsConfig = field(default_factory=RoadsConfig)
    validation: ValidationConfig = field(default_factory=ValidationConfig)

    def digest(self) -> str:
        d = asdict(self)
        return hashlib.sha256(json.dumps(d, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _section(cls, raw: dict | None, where: str):
    raw = raw or {}
    known = {f.name for f in fields(cls)}
    extra = set(raw) - known
    if extra:
        raise ConfigError(f"[{where}] unknown keys: {sorted(extra)}")
    return cls(**raw)


def bbox_from_center(lat: float, lon: float, radius_m: float) -> tuple[float, float, float, float]:
    dlat = radius_m / 111_320.0
    dlon = radius_m / (111_320.0 * math.cos(math.radians(lat)))
    return (lon - dlon, lat - dlat, lon + dlon, lat + dlat)


def load(path: Path) -> ScreenConfig:
    raw = tomllib.loads(Path(path).read_text())
    allowed = {"name", "aoi", "event", "output", "sites", "s1", "s2", "s3", "roads", "validation"}
    if set(raw) - allowed:
        raise ConfigError(f"unknown top-level keys: {sorted(set(raw) - allowed)}")
    aoi = raw.get("aoi") or {}
    if "bbox" in aoi:
        bbox = tuple(float(x) for x in aoi["bbox"])
    elif "center" in aoi:
        lat, lon = aoi["center"]
        bbox = bbox_from_center(float(lat), float(lon), float(aoi.get("radius_m", 1200)))
    else:
        raise ConfigError("[aoi] needs bbox = [min_lon,min_lat,max_lon,max_lat] or center = [lat,lon]")
    if len(bbox) != 4 or not (bbox[0] < bbox[2] and bbox[1] < bbox[3]):
        raise ConfigError(f"[aoi] invalid bbox {bbox}")
    ev = (raw.get("event") or {}).get("time")
    if not ev:
        raise ConfigError("[event] time is required (ISO 8601, UTC if no offset)")
    event = datetime.fromisoformat(str(ev))
    event = event if event.tzinfo else event.replace(tzinfo=UTC)
    out = raw.get("output") or {}
    sites = raw.get("sites") or {}
    name = str(raw.get("name") or Path(path).stem)
    return ScreenConfig(
        name=name,
        bbox=bbox,
        event=event,
        out_dir=Path(out.get("dir", f"data/firepoint/screen/{name}")),
        cache_dir=Path(out.get("cache_dir", "data/firepoint/cache")),
        designated_sites=Path(sites["designated"]) if sites.get("designated") else None,
        use_osm=bool(sites.get("osm", True)),
        s1=_section(S1Config, raw.get("s1"), "s1"),
        s2=_section(S2Config, raw.get("s2"), "s2"),
        s3=_section(S3Config, raw.get("s3"), "s3"),
        roads=_section(RoadsConfig, raw.get("roads"), "roads"),
        validation=_section(ValidationConfig, raw.get("validation"), "validation"),
    )
