from __future__ import annotations

import math
import os
import tomllib
import urllib.parse
from dataclasses import dataclass, field, fields, replace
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
class CameraConfig:
    hfov_deg: float | None = None
    vfov_deg: float | None = None


@dataclass(frozen=True)
class CorridorConfig:
    id: str
    name: str
    site_name: str
    polygon_px: tuple[tuple[int, int], ...]
    lat: float
    lon: float
    position_uncertainty_m: float
    position_source: str | None = None
    min_area_px: int | None = None
    alarm_s: float = 30.0
    clear_s: float = 10.0

    def __post_init__(self):
        if not self.id or not self.name or not self.site_name:
            raise ConfigError("[corridor] id, name and site_name must be nonempty")
        points = self.polygon_px
        if (
            not isinstance(points, (tuple, list))
            or len(points) < 3
            or any(not isinstance(p, (tuple, list)) or len(p) != 2 or any(type(v) is not int or v < 0 for v in p) for p in points)
        ):
            raise ConfigError("[corridor] polygon_px needs at least three nonnegative integer [x,y] points")
        area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, (*points[1:], points[0]), strict=True))
        if area == 0:
            raise ConfigError("[corridor] polygon_px must have nonzero area")
        edges = list(zip(points, (*points[1:], points[0]), strict=True))
        for i, (a, b) in enumerate(edges):
            if a == b:
                raise ConfigError("[corridor] polygon_px has a repeated vertex")
            for j in range(i + 1, len(edges)):
                if j == i + 1 or (i == 0 and j == len(edges) - 1):
                    continue
                if _segments_intersect(a, b, *edges[j]):
                    raise ConfigError("[corridor] polygon_px must not self-intersect")
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in (self.lat, self.lon)):
            raise ConfigError("[corridor] lat/lon must be numeric WGS84 coordinates")
        if not -90 <= self.lat <= 90 or not -180 <= self.lon <= 180:
            raise ConfigError("[corridor] lat/lon must be valid WGS84 coordinates")
        for key in ("position_uncertainty_m", "alarm_s", "clear_s"):
            value = getattr(self, key)
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0 or (key != "position_uncertainty_m" and value == 0):
                raise ConfigError(f"[corridor] {key} must be finite and {'nonnegative' if key == 'position_uncertainty_m' else 'positive'}")
        if self.min_area_px is not None and (type(self.min_area_px) is not int or self.min_area_px < 1):
            raise ConfigError("[corridor] min_area_px must be a positive integer")
        if self.position_source is not None and not self.position_source:
            raise ConfigError("[corridor] position_source must be nonempty")


def _segments_intersect(a, b, c, d):
    def cross(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    def on_segment(p, q, r):
        return min(p[0], q[0]) <= r[0] <= max(p[0], q[0]) and min(p[1], q[1]) <= r[1] <= max(p[1], q[1])

    ab_c, ab_d, cd_a, cd_b = cross(a, b, c), cross(a, b, d), cross(c, d, a), cross(c, d, b)
    return (ab_c * ab_d < 0 and cd_a * cd_b < 0) or any(
        value == 0 and on_segment(p, q, r) for value, p, q, r in ((ab_c, a, b, c), (ab_d, a, b, d), (cd_a, c, d, a), (cd_b, c, d, b))
    )


@dataclass(frozen=True)
class ObstructionParams:
    long_term_s: float = 90.0
    noise_k: float = 4.0
    noise_floor: float = 0.75
    decay_rate: float = 2.0
    process_hz: float = 2.0
    warmup_s: float = 5.0
    max_gap_s: float = 1.0
    max_gain_jump: float = 0.2
    removal_hold_s: float = 2.0
    max_latch_age_s: float = 300.0
    roi_padding_px: int = 64
    reference_s: float = 3600.0
    fit_recovery_s: float = 10.0
    startup_window_s: float = 10.0
    size_change_s: float = 2.0

    def __post_init__(self):
        for key in (
            "long_term_s",
            "noise_k",
            "noise_floor",
            "decay_rate",
            "process_hz",
            "warmup_s",
            "max_gap_s",
            "max_gain_jump",
            "removal_hold_s",
            "max_latch_age_s",
            "reference_s",
            "fit_recovery_s",
            "startup_window_s",
            "size_change_s",
        ):
            value = getattr(self, key)
            if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                raise ConfigError(f"[obstruction] {key} must be finite and positive")
        if type(self.roi_padding_px) is not int or self.roi_padding_px < 1:
            raise ConfigError("[obstruction] roi_padding_px must be a positive integer")
        if self.max_gap_s < 1 / self.process_hz:
            raise ConfigError("[obstruction] max_gap_s must cover one processing period")

    @property
    def short_term_s(self) -> float:
        return self.long_term_s / 30.0


@dataclass(frozen=True)
class PlatformConfig:
    kind: str = "fixed"
    mavlink: str = "udpin:0.0.0.0:14550"
    gimbal: str = "fixed"
    mount_roll_deg: float = 0.0
    mount_pitch_deg: float = -90.0
    mount_yaw_deg: float = 0.0
    frame_latency_ms: float = 150.0
    max_pose_gap_s: float = 0.3
    min_depression_deg: float = 5.0
    max_range_m: float = 1500.0
    sigma_h_m: float = 2.5
    sigma_alt_m: float = 3.0
    sigma_att_deg: float = 1.0
    sigma_yaw_deg: float = 3.0
    sigma_mount_deg: float = 1.0
    sigma_time_s: float = 0.05
    ground_dedup_m: float = 10.0
    pose_log: bool = True
    replay_pose: str = ""

    def __post_init__(self):
        if self.kind not in ("fixed", "drone"):
            raise ConfigError(f"[platform] kind must be fixed|drone, got {self.kind!r}")
        if self.gimbal not in ("fixed", "mavlink"):
            raise ConfigError(f"[platform] gimbal must be fixed|mavlink, got {self.gimbal!r}")
        if not 0.0 < self.min_depression_deg < 90.0:
            raise ConfigError("[platform] min_depression_deg must be within (0, 90)")
        if self.max_range_m <= 0 or self.frame_latency_ms < 0:
            raise ConfigError("[platform] max_range_m must be > 0 and frame_latency_ms >= 0")


@dataclass(frozen=True)
class EdgeConfig:
    device_id: str
    source: str
    site: SiteConfig
    data_dir: Path = Path("/var/lib/firepoint-edge")
    server: str | None = None
    target_fps: float = 10.0
    http_port: int = 8090
    http_bind: str = "127.0.0.1"
    http_allowed_origin: str | None = None
    preview_url: str | None = None
    preview_overlay: str = "alerts"
    loop_file: bool = False
    alert_cooldown_s: float = 60.0
    verify_s: float = 3.0
    cooling_frac: float = 0.10
    static_px: float = 15.0
    provenance_s: float = 120.0
    imprint_max_contrast_ratio: float = 0.8
    standing_mover_max_contrast_ratio: float = 1.1
    reflection_ratio: float = 0.6
    reflection_ratio_same_direction: float = 0.35
    reflection_corr: float = 0.8
    reflection_wait_s: float = 2.0
    settle_s: float = 2.0
    camera_reset_px: float = 32.0
    camera_unstable_warning_s: float = 10.0
    min_alert_z: float = 5.0
    weak_rearm_s: float = 1.0
    static_growth_ratio: float = 1.5
    area_growth_warming_ratio: float = 1.2
    static_contrast_rise_ratio: float = 1.25
    ignore_zones: tuple = ()
    detector: DetectorParams = field(default_factory=DetectorParams)
    tracker: TrackerParams = field(default_factory=TrackerParams)
    platform: PlatformConfig = field(default_factory=PlatformConfig)
    camera: CameraConfig = field(default_factory=CameraConfig)
    corridors: tuple[CorridorConfig, ...] = ()
    obstruction: ObstructionParams = field(default_factory=ObstructionParams)

    def __post_init__(self):
        if self.preview_overlay not in ("alerts", "debug"):
            raise ConfigError('preview_overlay must be "alerts" or "debug"')
        if self.target_fps <= 0 or not self.target_fps < float("inf"):
            raise ConfigError("target_fps must be finite and > 0")
        if not 0 < self.camera_unstable_warning_s < float("inf"):
            raise ConfigError("camera_unstable_warning_s must be finite and > 0")
        if self.static_growth_ratio <= 1 or self.static_contrast_rise_ratio <= 1 or self.area_growth_warming_ratio <= 1:
            raise ConfigError("static growth and contrast rise ratios must be > 1")
        if self.http_allowed_origin is not None:
            try:
                origin = urllib.parse.urlsplit(self.http_allowed_origin)
                _ = origin.port
            except ValueError as exc:
                raise ConfigError("http_allowed_origin must be a valid HTTP(S) origin") from exc
            if (
                origin.scheme not in ("http", "https")
                or not origin.hostname
                or origin.username is not None
                or origin.password is not None
                or origin.path
                or origin.query
                or origin.fragment
                or self.http_allowed_origin != f"{origin.scheme}://{origin.netloc}"
                or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in self.http_allowed_origin)
            ):
                raise ConfigError("http_allowed_origin must be one HTTP(S) origin without credentials or a path")
        if self.platform.kind == "drone" and self.camera.hfov_deg is None:
            raise ConfigError('[camera] hfov_deg is required when [platform] kind = "drone"')
        if self.corridors and self.platform.kind != "fixed":
            raise ConfigError("[corridor] requires a fixed camera")
        if len({c.id for c in self.corridors}) != len(self.corridors):
            raise ConfigError("[corridor] ids must be unique")
        object.__setattr__(
            self,
            "corridors",
            tuple(
                replace(c, position_source=c.position_source or self.site.source, min_area_px=c.min_area_px or self.detector.min_area) for c in self.corridors
            ),
        )

    @property
    def token(self) -> str | None:
        return os.environ.get("FIREPOINT_EDGE_TOKEN")


def _mk(cls, raw: dict | None, where: str):
    raw = raw or {}
    extra = set(raw) - {f.name for f in fields(cls)}
    if extra:
        raise ConfigError(f"[{where}] unknown keys: {sorted(extra)}")
    try:
        return cls(**raw)
    except (TypeError, ValueError) as error:
        raise ConfigError(f"[{where}] {error}") from error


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
        "http_allowed_origin",
        "preview_url",
        "preview_overlay",
        "loop_file",
        "alert_cooldown_s",
        "verify_s",
        "cooling_frac",
        "static_px",
        "min_alert_z",
        "weak_rearm_s",
        "static_growth_ratio",
        "static_contrast_rise_ratio",
        "area_growth_warming_ratio",
        "settle_s",
        "camera_reset_px",
        "camera_unstable_warning_s",
        "provenance_s",
        "imprint_max_contrast_ratio",
        "standing_mover_max_contrast_ratio",
        "reflection_ratio",
        "reflection_ratio_same_direction",
        "reflection_corr",
        "reflection_wait_s",
        "ignore_zones",
        "site",
        "detector",
        "tracker",
        "platform",
        "camera",
        "corridor",
        "obstruction",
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
        http_bind=str(raw.get("http_bind", "127.0.0.1")),
        http_allowed_origin=raw.get("http_allowed_origin") or None,
        preview_url=raw.get("preview_url") or None,
        preview_overlay=raw.get("preview_overlay", "alerts"),
        loop_file=bool(raw.get("loop_file", False)),
        alert_cooldown_s=float(raw.get("alert_cooldown_s", 60.0)),
        verify_s=float(raw.get("verify_s", 3.0)),
        cooling_frac=float(raw.get("cooling_frac", 0.10)),
        static_px=float(raw.get("static_px", 15.0)),
        min_alert_z=float(raw.get("min_alert_z", 5.0)),
        weak_rearm_s=float(raw.get("weak_rearm_s", 1.0)),
        static_growth_ratio=float(raw.get("static_growth_ratio", 1.5)),
        static_contrast_rise_ratio=float(raw.get("static_contrast_rise_ratio", 1.25)),
        area_growth_warming_ratio=float(raw.get("area_growth_warming_ratio", 1.2)),
        settle_s=float(raw.get("settle_s", 2.0)),
        camera_reset_px=float(raw.get("camera_reset_px", 32.0)),
        camera_unstable_warning_s=float(raw.get("camera_unstable_warning_s", 10.0)),
        provenance_s=float(raw.get("provenance_s", 120.0)),
        imprint_max_contrast_ratio=float(raw.get("imprint_max_contrast_ratio", 0.8)),
        standing_mover_max_contrast_ratio=float(raw.get("standing_mover_max_contrast_ratio", 1.1)),
        reflection_ratio=float(raw.get("reflection_ratio", 0.6)),
        reflection_ratio_same_direction=float(raw.get("reflection_ratio_same_direction", 0.35)),
        reflection_corr=float(raw.get("reflection_corr", 0.8)),
        reflection_wait_s=float(raw.get("reflection_wait_s", 2.0)),
        ignore_zones=tuple(tuple(int(v) for v in z) for z in raw.get("ignore_zones", [])),
        detector=_mk(DetectorParams, raw.get("detector"), "detector"),
        tracker=_mk(TrackerParams, raw.get("tracker"), "tracker"),
        platform=_mk(PlatformConfig, raw.get("platform"), "platform"),
        camera=_mk(CameraConfig, raw.get("camera"), "camera"),
        corridors=tuple(_mk(CorridorConfig, c, "corridor") for c in raw.get("corridor", [])),
        obstruction=_mk(ObstructionParams, raw.get("obstruction"), "obstruction"),
    )
