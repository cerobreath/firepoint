from __future__ import annotations

import bisect
import json
import logging
import math
import threading
import time
from collections import deque
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path

from .geoloc import Pose, offset_to_latlon, quat_to_euler_deg

log = logging.getLogger(__name__)

MSG_GPS_RAW_INT = 24
MSG_ATTITUDE = 30
MSG_GLOBAL_POSITION_INT = 33
MSG_GIMBAL_DEVICE_ATTITUDE_STATUS = 285
MAV_CMD_SET_MESSAGE_INTERVAL = 511
GIMBAL_DEVICE_FLAGS_YAW_LOCK = 16
GIMBAL_DEVICE_FLAGS_YAW_IN_EARTH_FRAME = 2048
GPS_FIX_TYPE_3D = 3


def _lerp_angle(a: float, b: float, f: float) -> float:
    d = (b - a + 180.0) % 360.0 - 180.0
    return (a + f * d + 180.0) % 360.0 - 180.0


def _lerp_triplet(a: tuple | None, b: tuple | None, f: float) -> tuple | None:
    if a is None or b is None:
        return a if f < 0.5 else b
    return tuple(_lerp_angle(x, y, f) for x, y in zip(a, b, strict=True))


def interpolate(a: Pose, b: Pose, t: float) -> Pose:
    f = 0.0 if b.t == a.t else (t - a.t) / (b.t - a.t)
    lin = lambda x, y: x + f * (y - x)
    return replace(
        a,
        t=t,
        lat=lin(a.lat, b.lat),
        lon=lin(a.lon, b.lon),
        alt_agl_m=lin(a.alt_agl_m, b.alt_agl_m),
        roll_deg=_lerp_angle(a.roll_deg, b.roll_deg, f),
        pitch_deg=_lerp_angle(a.pitch_deg, b.pitch_deg, f),
        yaw_deg=_lerp_angle(a.yaw_deg, b.yaw_deg, f),
        vn=lin(a.vn, b.vn),
        ve=lin(a.ve, b.ve),
        h_acc_m=b.h_acc_m if a.h_acc_m is None else (a.h_acc_m if b.h_acc_m is None else max(a.h_acc_m, b.h_acc_m)),
        gimbal_body=_lerp_triplet(a.gimbal_body, b.gimbal_body, f),
        gimbal_earth=_lerp_triplet(a.gimbal_earth, b.gimbal_earth, f),
    )


def _extrapolate(p: Pose, t: float) -> Pose:
    dt = t - p.t
    lat, lon = offset_to_latlon(p.lat, p.lon, p.vn * dt, p.ve * dt)
    return replace(p, t=t, lat=lat, lon=lon)


class PoseBuffer:
    def __init__(self, horizon_s: float = 60.0, max_gap_s: float = 0.3, max_extrapolate_s: float = 0.15):
        self._t: list[float] = []
        self._p: list[Pose] = []
        self._lock = threading.Lock()
        self.horizon_s, self.max_gap_s, self.max_extrapolate_s = horizon_s, max_gap_s, max_extrapolate_s
        self.pushed = 0
        self.out_of_order = 0
        self.misses = {"empty": 0, "before": 0, "gap": 0, "stale": 0}

    def push(self, p: Pose) -> None:
        with self._lock:
            if self._t and p.t <= self._t[-1]:
                self.out_of_order += 1
                return
            self._t.append(p.t)
            self._p.append(p)
            self.pushed += 1
            cut = bisect.bisect_left(self._t, p.t - self.horizon_s)
            if cut > 256:
                del self._t[:cut], self._p[:cut]

    def latest(self) -> Pose | None:
        with self._lock:
            return self._p[-1] if self._p else None

    def at(self, t: float) -> Pose | None:
        with self._lock:
            if not self._t:
                self.misses["empty"] += 1
                return None
            if t < self._t[0]:
                self.misses["before"] += 1
                return None
            if t >= self._t[-1]:
                last = self._p[-1]
                if t - last.t > self.max_extrapolate_s:
                    self.misses["stale"] += 1
                    return None
                return _extrapolate(last, t)
            i = bisect.bisect_right(self._t, t)
            a, b = self._p[i - 1], self._p[i]
        if b.t - a.t > self.max_gap_s:
            self.misses["gap"] += 1
            return None
        return interpolate(a, b, t)

    def status(self, now: float) -> dict:
        last = self.latest()
        return {
            "poses": self.pushed,
            "latest_age_s": round(now - last.t, 3) if last else None,
            "latest": None
            if last is None
            else {"lat": round(last.lat, 7), "lon": round(last.lon, 7), "alt_agl_m": round(last.alt_agl_m, 1), "yaw_deg": round(last.yaw_deg, 1)},
            "out_of_order": self.out_of_order,
            "misses": dict(self.misses),
        }


class ClockSync:
    def __init__(self, window_s: float = 30.0):
        self.window_s = window_s
        self._win: deque[tuple[float, float]] = deque()
        self._last_boot = -1.0
        self.resets = 0

    def observe(self, boot_s: float, recv_mono: float) -> None:
        if boot_s + 1.0 < self._last_boot:
            self._win.clear()
            self.resets += 1
        self._last_boot = boot_s
        cand = recv_mono - boot_s
        while self._win and self._win[-1][1] >= cand:
            self._win.pop()
        self._win.append((recv_mono, cand))
        while self._win and recv_mono - self._win[0][0] > self.window_s:
            self._win.popleft()

    @property
    def offset(self) -> float | None:
        return self._win[0][1] if self._win else None

    def to_mono(self, boot_s: float) -> float | None:
        off = self.offset
        return None if off is None else boot_s + off


class PoseLog:
    def __init__(self, path: Path, min_interval_s: float = 0.1, max_bytes: int = 512 * 1024 * 1024):
        self.path, self.min_interval_s, self.max_bytes = path, min_interval_s, max_bytes
        path.parent.mkdir(parents=True, exist_ok=True)
        self._f = path.open("a", buffering=1)
        self._last_t = -1e9
        self._full = False

    def write(self, p: Pose) -> None:
        if self._full or p.t - self._last_t < self.min_interval_s:
            return
        if self._f.tell() > self.max_bytes:
            self._full = True
            log.warning("pose log %s reached %d bytes: logging stopped", self.path, self.max_bytes)
            return
        self._last_t = p.t
        self._f.write(json.dumps({"utc": datetime.now(UTC).isoformat(timespec="milliseconds"), **asdict(p)}) + "\n")

    def close(self) -> None:
        self._f.close()


def load_pose_log(path: Path, offset_s: float = 0.0) -> list[Pose]:
    rows = [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
    if not rows:
        return []
    t0 = rows[0]["t"]
    names = set(Pose.__dataclass_fields__)
    out = []
    for r in rows:
        r = {k: v for k, v in r.items() if k in names}
        for k in ("gimbal_body", "gimbal_earth"):
            if r.get(k) is not None:
                r[k] = tuple(r[k])
        r["t"] = r["t"] - t0 + offset_s
        r["source"] = "replay"
        out.append(Pose(**r))
    return out


class MavlinkPoseSource(threading.Thread):
    def __init__(self, url: str, buf: PoseBuffer, use_gimbal: bool, pose_log: PoseLog | None = None, pos_max_age_s: float = 1.0):
        super().__init__(daemon=True, name="mavlink")
        self.url, self.buf, self.use_gimbal, self.pose_log = url, buf, use_gimbal, pose_log
        self.pos_max_age_s = pos_max_age_s
        self.clock = ClockSync()
        self.stop_evt = threading.Event()
        self._pos: dict | None = None
        self._gps: dict = {"fix": 0, "h_acc_m": None}
        self._gimbal: dict | None = None
        self.counts = {"attitude": 0, "position": 0, "gps": 0, "gimbal": 0, "no_fix": 0, "stale_position": 0}
        self.connected = False
        self.last_error: str | None = None

    def handle(self, msg, recv_mono: float) -> Pose | None:
        kind = msg.get_type()
        if hasattr(msg, "time_boot_ms"):
            self.clock.observe(msg.time_boot_ms / 1000.0, recv_mono)
        if kind == "GLOBAL_POSITION_INT":
            self.counts["position"] += 1
            self._pos = {
                "boot": msg.time_boot_ms / 1000.0,
                "lat": msg.lat / 1e7,
                "lon": msg.lon / 1e7,
                "alt": msg.relative_alt / 1000.0,
                "vn": msg.vx / 100.0,
                "ve": msg.vy / 100.0,
            }
        elif kind == "GPS_RAW_INT":
            self.counts["gps"] += 1
            h_acc = getattr(msg, "h_acc", 0) or 0
            self._gps = {"fix": msg.fix_type, "h_acc_m": h_acc / 1000.0 if h_acc > 0 else None}
        elif kind == "GIMBAL_DEVICE_ATTITUDE_STATUS" and self.use_gimbal:
            self.counts["gimbal"] += 1
            r, p, y = quat_to_euler_deg(*msg.q)
            earth_yaw = bool(msg.flags & (GIMBAL_DEVICE_FLAGS_YAW_IN_EARTH_FRAME | GIMBAL_DEVICE_FLAGS_YAW_LOCK))
            self._gimbal = {"rpy": (r, p, y), "earth_yaw": earth_yaw}
        elif kind == "MOUNT_ORIENTATION" and self.use_gimbal:
            self.counts["gimbal"] += 1
            yaw_abs = getattr(msg, "yaw_absolute", float("nan"))
            earth = not math.isnan(yaw_abs)
            self._gimbal = {"rpy": (msg.roll, msg.pitch, yaw_abs if earth else msg.yaw), "earth_yaw": earth}
        elif kind == "ATTITUDE":
            self.counts["attitude"] += 1
            return self._emit(msg)
        return None

    def _emit(self, att) -> Pose | None:
        if self._gps["fix"] < GPS_FIX_TYPE_3D:
            self.counts["no_fix"] += 1
            return None
        boot = att.time_boot_ms / 1000.0
        if self._pos is None or abs(boot - self._pos["boot"]) > self.pos_max_age_s:
            self.counts["stale_position"] += 1
            return None
        t = self.clock.to_mono(boot)
        if t is None:
            return None
        dt = boot - self._pos["boot"]
        lat, lon = offset_to_latlon(self._pos["lat"], self._pos["lon"], self._pos["vn"] * dt, self._pos["ve"] * dt)
        roll, pitch, yaw = math.degrees(att.roll), math.degrees(att.pitch), math.degrees(att.yaw)
        g_earth = None
        if self._gimbal is not None:
            gr, gp, gy = self._gimbal["rpy"]
            g_earth = (gr, gp, gy if self._gimbal["earth_yaw"] else yaw + gy)
        pose = Pose(
            t=t,
            lat=lat,
            lon=lon,
            alt_agl_m=self._pos["alt"],
            roll_deg=roll,
            pitch_deg=pitch,
            yaw_deg=yaw,
            vn=self._pos["vn"],
            ve=self._pos["ve"],
            h_acc_m=self._gps["h_acc_m"],
            gimbal_earth=g_earth,
            source="mavlink",
        )
        self.buf.push(pose)
        if self.pose_log is not None:
            self.pose_log.write(pose)
        return pose

    def _request_rates(self, conn) -> None:
        rates = {MSG_ATTITUDE: 25, MSG_GLOBAL_POSITION_INT: 10, MSG_GPS_RAW_INT: 5}
        if self.use_gimbal:
            rates[MSG_GIMBAL_DEVICE_ATTITUDE_STATUS] = 25
        for msg_id, hz in rates.items():
            conn.mav.command_long_send(conn.target_system, conn.target_component, MAV_CMD_SET_MESSAGE_INTERVAL, 0, msg_id, 1e6 / hz, 0, 0, 0, 0, 0)

    def run(self) -> None:
        try:
            from pymavlink import mavutil
        except ImportError:
            self.last_error = "pymavlink not installed (pip install 'firepoint-edge[mavlink]')"
            log.error(self.last_error)
            return
        backoff = 1.0
        while not self.stop_evt.is_set():
            try:
                conn = mavutil.mavlink_connection(self.url, source_system=1, source_component=191, autoreconnect=True)
                if conn.wait_heartbeat(timeout=10) is None:
                    raise TimeoutError("no heartbeat in 10 s")
                self._request_rates(conn)
                self.connected, self.last_error, backoff = True, None, 1.0
                log.info("mavlink up: %s sys=%s comp=%s", self.url, conn.target_system, conn.target_component)
                while not self.stop_evt.is_set():
                    msg = conn.recv_match(blocking=True, timeout=1.0)
                    if msg is None:
                        continue
                    if msg.get_type() == "BAD_DATA":
                        continue
                    self.handle(msg, time.monotonic())
            except Exception as e:
                self.connected, self.last_error = False, f"{type(e).__name__}: {e}"
                log.warning("mavlink %s: %s; retry in %.0fs", self.url, self.last_error, backoff)
                self.stop_evt.wait(backoff)
                backoff = min(backoff * 2, 15.0)

    def status(self) -> dict:
        return {
            "url": self.url,
            "connected": self.connected,
            "last_error": self.last_error,
            "gps_fix": self._gps["fix"],
            "h_acc_m": self._gps["h_acc_m"],
            "clock_offset_s": None if self.clock.offset is None else round(self.clock.offset, 4),
            "clock_resets": self.clock.resets,
            "counts": dict(self.counts),
        }
