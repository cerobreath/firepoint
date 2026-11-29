from __future__ import annotations

import math
from dataclasses import dataclass, field

from .config import EdgeConfig
from .geoloc import ErrorModel, Geolocator, Mount
from .pose import PoseBuffer

_LAST_POSE_MAX_AGE_S = 30.0


@dataclass(frozen=True)
class Placement:
    geometry: dict
    centroid: tuple[float, float]
    uncertainty_m: float
    source: str
    precise: bool
    attrs: dict = field(default_factory=dict)


def _point(lon: float, lat: float) -> dict:
    return {"type": "Point", "coordinates": [lon, lat]}


class Locator:
    def __init__(self, cfg: EdgeConfig, poses: PoseBuffer | None):
        self.cfg, self.poses = cfg, poses
        self.counts = {"drone-projected": 0, "drone-position": 0, "drone-last-pose": 0, "launch-site": 0, "fixed": 0}
        self.geo = None
        pl = cfg.platform
        if pl.kind == "drone":
            assert cfg.camera.hfov_deg is not None
            self.geo = Geolocator(
                cfg.camera.hfov_deg,
                cfg.camera.vfov_deg,
                Mount(pl.mount_roll_deg, pl.mount_pitch_deg, pl.mount_yaw_deg),
                ErrorModel(pl.sigma_h_m, pl.sigma_alt_m, pl.sigma_att_deg, pl.sigma_yaw_deg, pl.sigma_mount_deg, pl.sigma_time_s),
                pl.min_depression_deg,
                pl.max_range_m,
            )

    def _site(self, radius_floor: float, source: str | None = None) -> Placement:
        s = self.cfg.site
        return Placement(_point(s.lon, s.lat), (s.lon, s.lat), max(s.uncertainty_m, radius_floor), source or s.source, False, {"site_name": s.name})

    def place(self, bbox_xywh: tuple[int, int, int, int], frame_wh: tuple[int, int], t_peak_mono: float) -> Placement:
        if self.geo is None or self.poses is None:
            self.counts["fixed"] += 1
            return self._site(0.0)
        pl = self.cfg.platform
        t_exp = t_peak_mono - pl.frame_latency_ms / 1000.0
        pose = self.poses.at(t_exp)
        if pose is not None:
            fix = self.geo.locate(pose, bbox_xywh, frame_wh)
            vehicle = {"lat": round(pose.lat, 7), "lon": round(pose.lon, 7), "alt_agl_m": round(pose.alt_agl_m, 1), "yaw_deg": round(pose.yaw_deg, 1)}
            camera = "gimbal-earth" if pose.gimbal_earth is not None else ("gimbal-body" if pose.gimbal_body is not None else "fixed-mount")
            if fix is not None:
                self.counts["drone-projected"] += 1
                geom = fix.footprint or _point(fix.lon, fix.lat)
                return Placement(
                    geom,
                    (fix.lon, fix.lat),
                    fix.uncertainty_m,
                    "drone-projected",
                    True,
                    {
                        "vehicle": vehicle,
                        "camera_orientation": camera,
                        "slant_range_m": fix.slant_range_m,
                        "depression_deg": fix.depression_deg,
                        "sigma_major_m": fix.sigma_major_m,
                        "sigma_minor_m": fix.sigma_minor_m,
                        "major_azimuth_deg": fix.major_azimuth_deg,
                        "pose_source": pose.source,
                    },
                )
            self.counts["drone-position"] += 1
            return Placement(
                _point(pose.lon, pose.lat),
                (pose.lon, pose.lat),
                pl.max_range_m,
                "drone-position",
                False,
                {"vehicle": vehicle, "camera_orientation": camera, "reason": "ray misses usable ground (horizon, grazing or beyond max_range_m)"},
            )
        last = self.poses.latest()
        age = t_exp - last.t if last is not None else math.inf
        if last is not None and 0 <= age <= _LAST_POSE_MAX_AGE_S:
            self.counts["drone-last-pose"] += 1
            drift = math.hypot(last.vn, last.ve) * age
            return Placement(
                _point(last.lon, last.lat),
                (last.lon, last.lat),
                round(pl.max_range_m + drift, 1),
                "drone-last-pose",
                False,
                {"pose_age_s": round(age, 2), "reason": "no pose at the exposure time (telemetry gap)"},
            )
        self.counts["launch-site"] += 1
        p = self._site(pl.max_range_m, "launch-site")
        return Placement(p.geometry, p.centroid, p.uncertainty_m, p.source, False, {**p.attrs, "reason": "no vehicle pose available"})
