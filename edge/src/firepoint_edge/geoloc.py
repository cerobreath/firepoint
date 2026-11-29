from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

_WGS84_A = 6378137.0
_WGS84_E2 = 6.69437999014e-3
_R95_2D = math.sqrt(-2.0 * math.log(0.05))
_MIN_UNCERTAINTY_M = 3.0

_CAM_TO_BODY0 = np.array([[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])


def _rx(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])


def _ry(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


def _rz(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def euler_zyx(roll_deg: float, pitch_deg: float, yaw_deg: float) -> np.ndarray:
    return _rz(math.radians(yaw_deg)) @ _ry(math.radians(pitch_deg)) @ _rx(math.radians(roll_deg))


def quat_to_euler_deg(w: float, x: float, y: float, z: float) -> tuple[float, float, float]:
    roll = math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))
    pitch = math.asin(max(-1.0, min(1.0, 2 * (w * y - z * x))))
    yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
    return math.degrees(roll), math.degrees(pitch), math.degrees(yaw)


def offset_to_latlon(lat: float, lon: float, north_m: float, east_m: float) -> tuple[float, float]:
    s = math.sin(math.radians(lat))
    w = math.sqrt(1.0 - _WGS84_E2 * s * s)
    m = _WGS84_A * (1.0 - _WGS84_E2) / w**3
    n = _WGS84_A / w
    return lat + math.degrees(north_m / m), lon + math.degrees(east_m / (n * math.cos(math.radians(lat))))


@dataclass(frozen=True)
class Pose:
    t: float
    lat: float
    lon: float
    alt_agl_m: float
    roll_deg: float
    pitch_deg: float
    yaw_deg: float
    vn: float = 0.0
    ve: float = 0.0
    h_acc_m: float | None = None
    gimbal_body: tuple[float, float, float] | None = None
    gimbal_earth: tuple[float, float, float] | None = None
    source: str = "mavlink"


@dataclass(frozen=True)
class Mount:
    roll_deg: float = 0.0
    pitch_deg: float = -90.0
    yaw_deg: float = 0.0


@dataclass(frozen=True)
class ErrorModel:
    h_pos_m: float = 2.5
    alt_m: float = 3.0
    att_deg: float = 1.0
    yaw_deg: float = 3.0
    mount_deg: float = 1.0
    time_s: float = 0.05


@dataclass(frozen=True)
class GroundFix:
    lat: float
    lon: float
    uncertainty_m: float
    sigma_major_m: float
    sigma_minor_m: float
    major_azimuth_deg: float
    slant_range_m: float
    depression_deg: float
    footprint: dict | None


class Geolocator:
    def __init__(self, hfov_deg: float, vfov_deg: float | None, mount: Mount, errors: ErrorModel, min_depression_deg: float = 5.0, max_range_m: float = 1500.0):
        if not 1.0 <= hfov_deg <= 179.0:
            raise ValueError("hfov_deg must be within 1..179")
        if vfov_deg is not None and not 1.0 <= vfov_deg <= 179.0:
            raise ValueError("vfov_deg must be within 1..179")
        self.hfov, self.vfov = hfov_deg, vfov_deg
        self.mount, self.err = mount, errors
        self.min_dep = math.radians(min_depression_deg)
        self.max_range = max_range_m

    def _intrinsics(self, w: int, h: int) -> tuple[float, float, float, float]:
        fx = (w / 2.0) / math.tan(math.radians(self.hfov) / 2.0)
        fy = (h / 2.0) / math.tan(math.radians(self.vfov) / 2.0) if self.vfov else fx
        return fx, fy, w / 2.0, h / 2.0

    def _params(self, pose: Pose) -> tuple[np.ndarray, bool]:
        if pose.gimbal_earth is not None:
            m, earth = pose.gimbal_earth, True
        elif pose.gimbal_body is not None:
            m, earth = pose.gimbal_body, False
        else:
            m, earth = (self.mount.roll_deg, self.mount.pitch_deg, self.mount.yaw_deg), False
        return np.array([pose.alt_agl_m, pose.roll_deg, pose.pitch_deg, pose.yaw_deg, *m], dtype=float), earth

    def _ground(self, p: np.ndarray, earth: bool, ray_cam: np.ndarray) -> tuple[float, float, float] | None:
        r_cam = euler_zyx(*p[4:7]) @ _CAM_TO_BODY0
        r = r_cam if earth else euler_zyx(*p[1:4]) @ r_cam
        d = r @ ray_cam
        h = p[0]
        if h <= 0 or d[2] <= math.sin(self.min_dep):
            return None
        t = h / d[2]
        if t > self.max_range:
            return None
        return float(t * d[0]), float(t * d[1]), float(t)

    def _ray(self, u: float, v: float, w: int, h: int) -> np.ndarray:
        fx, fy, cx, cy = self._intrinsics(w, h)
        ray = np.array([(u - cx) / fx, (v - cy) / fy, 1.0])
        return ray / np.linalg.norm(ray)

    def locate(self, pose: Pose, bbox_xywh: tuple[int, int, int, int], frame_wh: tuple[int, int]) -> GroundFix | None:
        w, h = frame_wh
        x, y, bw, bh = bbox_xywh
        p, earth = self._params(pose)
        ray = self._ray(x + bw / 2.0, y + bh / 2.0, w, h)
        hit = self._ground(p, earth, ray)
        if hit is None:
            return None
        n0, e0, rng = hit

        e = self.err
        sig = np.array([e.alt_m, e.att_deg, e.att_deg, e.yaw_deg, e.mount_deg, e.mount_deg, e.mount_deg])
        if earth:
            sig[1:4] = 0.0
        cov = np.zeros((2, 2))
        for k, s in enumerate(sig):
            if s == 0:
                continue
            dp = np.zeros_like(p)
            dp[k] = s
            a, b = self._ground(p + dp, earth, ray), self._ground(p - dp, earth, ray)
            if a is None or b is None:
                return None
            col = np.array([(a[0] - b[0]) / 2.0, (a[1] - b[1]) / 2.0])
            cov += np.outer(col, col)
        sh = pose.h_acc_m if pose.h_acc_m is not None else e.h_pos_m
        cov += np.eye(2) * sh * sh
        vel = np.array([pose.vn, pose.ve])
        cov += np.outer(vel, vel) * e.time_s * e.time_s

        evals, evecs = np.linalg.eigh(cov)
        lmin, lmax = max(float(evals[0]), 0.0), max(float(evals[1]), 0.0)
        major = evecs[:, 1]
        az = (math.degrees(math.atan2(major[1], major[0])) + 360.0) % 180.0

        lat, lon = offset_to_latlon(pose.lat, pose.lon, n0, e0)
        corners: list[list[float]] = []
        for cu, cv in ((x, y), (x + bw, y), (x + bw, y + bh), (x, y + bh)):
            c = self._ground(p, earth, self._ray(cu, cv, w, h))
            if c is None:
                corners = []
                break
            clat, clon = offset_to_latlon(pose.lat, pose.lon, c[0], c[1])
            corners.append([round(clon, 7), round(clat, 7)])
        footprint = {"type": "Polygon", "coordinates": [[*corners, corners[0]]]} if corners else None

        return GroundFix(
            lat=round(lat, 7),
            lon=round(lon, 7),
            uncertainty_m=round(max(_R95_2D * math.sqrt(lmax), _MIN_UNCERTAINTY_M), 1),
            sigma_major_m=round(math.sqrt(lmax), 2),
            sigma_minor_m=round(math.sqrt(lmin), 2),
            major_azimuth_deg=round(az, 1),
            slant_range_m=round(rng, 1),
            depression_deg=round(math.degrees(math.asin(min(1.0, p[0] / rng))), 1),
            footprint=footprint,
        )
