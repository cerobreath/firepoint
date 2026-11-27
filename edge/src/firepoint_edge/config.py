from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

from .detector import DetectorParams
from .tracker import TrackerParams


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class SiteConfig:
    lat: float
    lon: float
    uncertainty_m: float = 150.0
    source: str = "fixed-site"
    name: str = ""
    heading_deg: float | None = None


@dataclass(frozen=True)
class EdgeConfig:
    device_id: str
    source: str
    site: SiteConfig
    data_dir: Path = Path("/var/lib/firepoint-edge")
    server: str | None = None
    target_fps: float = 10.0
    http_port: int = 8090
    http_bind: str = "0.0.0.0"
    loop_file: bool = False
    alert_cooldown_s: float = 60.0
    verify_s: float = 3.0
    cooling_frac: float = 0.10
    static_px: float = 15.0
    provenance_s: float = 120.0
    reflection_ratio: float = 0.6
    reflection_corr: float = 0.8
    reflection_wait_s: float = 2.0
    settle_s: float = 2.0
    min_alert_z: float = 5.0
    ignore_zones: tuple = ()
    detector: DetectorParams = field(default_factory=DetectorParams)
    tracker: TrackerParams = field(default_factory=TrackerParams)

    @property
    def token(self) -> str | None:
        return os.environ.get("FIREPOINT_EDGE_TOKEN")


def _mk(cls, raw: dict | None, where: str):
    raw = raw or {}
    extra = set(raw) - {f.name for f in fields(cls)}
    if extra:
        raise ConfigError(f"[{where}] unknown keys: {sorted(extra)}")
    return cls(**raw)


def load(path: Path) -> EdgeConfig:
    raw = tomllib.loads(Path(path).read_text())
    top = {
        "device_id",
        "source",
        "data_dir",
        "server",
        "target_fps",
        "http_port",
        "http_bind",
        "loop_file",
        "alert_cooldown_s",
        "verify_s",
        "cooling_frac",
        "static_px",
        "min_alert_z",
        "settle_s",
        "provenance_s",
        "reflection_ratio",
        "reflection_corr",
        "reflection_wait_s",
        "ignore_zones",
        "site",
        "detector",
        "tracker",
    }
    if set(raw) - top:
        raise ConfigError(f"unknown keys: {sorted(set(raw) - top)}")
    for k in ("device_id", "source", "site"):
        if k not in raw:
            raise ConfigError(f"missing required key: {k}")
    return EdgeConfig(
        device_id=str(raw["device_id"]),
        source=str(raw["source"]),
        site=_mk(SiteConfig, raw["site"], "site"),
        data_dir=Path(raw.get("data_dir", "/var/lib/firepoint-edge")),
        server=raw.get("server") or None,
        target_fps=float(raw.get("target_fps", 10.0)),
        http_port=int(raw.get("http_port", 8090)),
        http_bind=str(raw.get("http_bind", "0.0.0.0")),
        loop_file=bool(raw.get("loop_file", False)),
        alert_cooldown_s=float(raw.get("alert_cooldown_s", 60.0)),
        verify_s=float(raw.get("verify_s", 3.0)),
        cooling_frac=float(raw.get("cooling_frac", 0.10)),
        static_px=float(raw.get("static_px", 15.0)),
        min_alert_z=float(raw.get("min_alert_z", 5.0)),
        settle_s=float(raw.get("settle_s", 2.0)),
        provenance_s=float(raw.get("provenance_s", 120.0)),
        reflection_ratio=float(raw.get("reflection_ratio", 0.6)),
        reflection_corr=float(raw.get("reflection_corr", 0.8)),
        reflection_wait_s=float(raw.get("reflection_wait_s", 2.0)),
        ignore_zones=tuple(tuple(int(v) for v in z) for z in raw.get("ignore_zones", [])),
        detector=_mk(DetectorParams, raw.get("detector"), "detector"),
        tracker=_mk(TrackerParams, raw.get("tracker"), "tracker"),
    )
