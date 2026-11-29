from __future__ import annotations

import json
import logging
import math
import signal
import sqlite3
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import NamedTuple

import cv2
import numpy as np
from firepoint_eo.contract import Evidence, EvidenceKind, Sensor

from . import __version__
from .config import EdgeConfig
from .detector import ThermalDetector
from .heartbeat import HeartbeatSender
from .live import FramePusher, PreviewFrame, preview_url
from .locate import Locator, Placement
from .obstruction import Obstruction, ObstructionDetector, annotate_obstructions
from .overlay import OverlayItem, alert_items, draw_items
from .pose import MavlinkPoseSource, PoseBuffer, PoseLog, load_pose_log
from .store import Outbox
from .sync import Syncer
from .tracker import Track, Tracker, overlap_of_smaller, shift_box

log = logging.getLogger(__name__)


@dataclass
class AlertRegion:
    bbox: tuple[int, int, int, int]
    last_seen: float
    moving: bool
    peak_z: float
    track_id: int


@dataclass
class GroundAlert:
    centroid: tuple[float, float]
    uncertainty_m: float
    last_seen: float
    region: AlertRegion


@dataclass
class StaticAlert:
    area: int
    peak_z: float
    mean_z: float
    growth_since: float | None = None
    rearmed: bool = False
    warming_until: float = -math.inf


@dataclass
class BaselineRegion:
    bbox: tuple[int, int, int, int]
    peak_z: float
    area: int


class Occupancy(NamedTuple):
    bbox: tuple[int, int, int, int]
    t: float
    peak_z: float


def _overlap(a, b) -> float:
    ix = max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    return ix * iy / max(a[2] * a[3], 1)


def _near(a, b) -> bool:
    ca = (a[0] + a[2] / 2, a[1] + a[3] / 2)
    cb = (b[0] + b[2] / 2, b[1] + b[3] / 2)
    r = max(a[2], a[3], b[2], b[3]) * 0.75
    return (ca[0] - cb[0]) ** 2 + (ca[1] - cb[1]) ** 2 <= r * r or _overlap(a, b) > 0.3


def confidence(tr: Track) -> float:
    z = 1.0 - np.exp(-max(tr.peak_z - 3.0, 0.0) / 3.0)
    persist = min(1.0, tr.hits / 10.0) ** 0.5
    return float(round(np.clip(0.2 + 0.7 * z * persist, 0.2, 0.9), 3))


def area_growth(tr: Track, window_s: float) -> float:
    t_end = tr.hist[-1].t
    areas = [h.area for h in tr.hist if t_end - h.t <= window_s and h.area > 0]
    if len(areas) < 5:
        return 1.0
    head, tail = areas[: max(1, len(areas) // 4)], areas[-max(1, len(areas) // 4) :]
    return float(np.median(tail) / max(np.median(head), 1))


def cooling_trend(tr: Track, window_s: float) -> float | None:
    t_end = tr.hist[-1][0]
    pts = [(h[0], h[1]) for h in tr.hist if t_end - h[0] <= window_s and h[1] > 0]
    if len(pts) < 5:
        return None
    t, z = np.array(pts).T
    slope = np.polyfit(t - t[0], np.log(z), 1)[0]
    return float(np.expm1(slope * window_s))


MIRRORED_MARGIN = 0.2


def motion_coupling(a: Track, b: Track, window_s: float = 3.0) -> tuple[float, float]:
    ta = {round(h[0], 2): (h[2], h[3]) for h in a.hist}
    tb = {round(h[0], 2): (h[2], h[3]) for h in b.hist}
    common = sorted(t for t in ta if t in tb and t >= max(ta) - window_s)
    if len(common) < 6:
        return 0.0, 0.0
    va = np.diff(np.array([ta[t] for t in common]), axis=0)
    vb = np.diff(np.array([tb[t] for t in common]), axis=0)
    speed_a, speed_b = np.linalg.norm(va, axis=1).mean(), np.linalg.norm(vb, axis=1).mean()
    if speed_a < 0.5 or speed_b < 0.5:
        return 0.0, 0.0
    total = np.linalg.norm(va, axis=1).sum() + np.linalg.norm(vb, axis=1).sum()
    coupling = {(sx, sy): 1.0 - np.linalg.norm(va - vb * np.array([sx, sy]), axis=1).sum() / total for sx in (1, -1) for sy in (1, -1)}
    same = coupling.pop((1, 1))
    return float(same), float(max(coupling.values()))


def _ground_distance_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat0 = math.radians((a[1] + b[1]) / 2)
    dn = math.radians(b[1] - a[1]) * 6_371_000.0
    de = math.radians(b[0] - a[0]) * 6_371_000.0 * math.cos(lat0)
    return math.hypot(dn, de)


EVIDENCE_FRAME_MAX_WIDTH = 640
EVIDENCE_FRAME_MAX_BYTES = 60_000
EVIDENCE_FRAME_MIN_WIDTH = 240
EVIDENCE_FRAME_QUALITIES = (85, 75, 65, 55, 45, 35)
EVIDENCE_BOX_BGR = (195, 220, 230)


def evidence_frame_jpeg(gray: np.ndarray, bbox: tuple[int, int, int, int], label: str) -> bytes | None:
    if gray.size == 0:
        return None
    img = cv2.applyColorMap(gray, cv2.COLORMAP_INFERNO) if gray.ndim == 2 else gray.copy()
    scale = min(1.0, EVIDENCE_FRAME_MAX_WIDTH / img.shape[1])
    if scale < 1.0:
        img = cv2.resize(img, (round(img.shape[1] * scale), round(img.shape[0] * scale)), interpolation=cv2.INTER_AREA)
    x, y, w, h = (round(v * scale) for v in bbox)
    draw_items(img, [OverlayItem((x, y, w, h), label)])
    while img.shape[1] >= EVIDENCE_FRAME_MIN_WIDTH:
        for quality in EVIDENCE_FRAME_QUALITIES:
            ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
            if ok and len(jpg) <= EVIDENCE_FRAME_MAX_BYTES:
                return jpg.tobytes()
        img = cv2.resize(img, (img.shape[1] * 3 // 4, img.shape[0] * 3 // 4), interpolation=cv2.INTER_AREA)
    return None


def make_evidence(
    tr: Track, cfg: EdgeConfig, frame_shape: tuple[int, int], t_utc: datetime, crop_path: str | None, verified: str = "", placement: Placement | None = None
) -> Evidence:
    s = cfg.site
    pl = placement or Placement({"type": "Point", "coordinates": [s.lon, s.lat]}, (s.lon, s.lat), s.uncertainty_m, s.source, False, {})
    return Evidence(
        kind=EvidenceKind.THERMAL_ANOMALY,
        sensor=Sensor.THERMAL_GROUND,
        observed_at=t_utc.isoformat(),
        geometry=pl.geometry,
        centroid=pl.centroid,
        position_uncertainty_m=pl.uncertainty_m,
        confidence=confidence(tr),
        magnitude=round(tr.peak_z, 2),
        magnitude_unit="z",
        scene_ids=(f"{cfg.device_id}/track/{tr.track_id}/{int(tr.first_t * 1000)}",),
        attrs={
            "device_id": cfg.device_id,
            "track_id": tr.track_id,
            "label": tr.label,
            "bbox_xywh": list(tr.bbox),
            "peak_bbox_xywh": list(tr.peak_bbox),
            "frame_wh": [frame_shape[1], frame_shape[0]],
            "hits": tr.hits,
            "duration_s": round(tr.duration_s, 2),
            "position_source": pl.source,
            "platform": cfg.platform.kind,
            "geo": pl.attrs,
            "site_name": s.name,
            "heading_deg": s.heading_deg,
            "relative_only": True,
            "note": "non-radiometric camera: z = contrast above scene, not temperature",
            "detector": f"firepoint-edge {__version__} classic-agc",
            "verified": verified,
            "revived": tr.revived,
            "crop": Path(crop_path).name if crop_path else None,
        },
    )


def make_obstruction_evidence(event: Obstruction, cfg: EdgeConfig, frame_shape: tuple[int, int], t_utc: datetime, crop_path: str | None) -> Evidence:
    corridor = event.corridor
    return Evidence(
        kind=EvidenceKind.ACCESS_OBSTRUCTION,
        sensor=Sensor.THERMAL_GROUND,
        observed_at=t_utc.isoformat(),
        geometry={"type": "Point", "coordinates": [corridor.lon, corridor.lat]},
        centroid=(corridor.lon, corridor.lat),
        position_uncertainty_m=corridor.position_uncertainty_m,
        confidence=event.confidence,
        magnitude=round(event.persistence_s, 3),
        magnitude_unit="s",
        scene_ids=(f"{cfg.device_id}/corridor/{corridor.id}/{event.event_id}",),
        attrs={
            "device_id": cfg.device_id,
            "corridor_id": corridor.id,
            "corridor_name": corridor.name,
            "site_name": corridor.site_name,
            "position_source": corridor.position_source,
            "relative_only": True,
            "bbox_xywh": list(event.bbox),
            "frame_wh": [frame_shape[1], frame_shape[0]],
            "area_px": event.area_px,
            "persistence_s": round(event.persistence_s, 3),
            "truncated": event.truncated,
            "first_seen": (t_utc - timedelta(seconds=event.detected_t - event.first_seen_t)).astimezone(UTC).isoformat(),
            "method": "dual-foreground (Porikli 2008)",
            "latched": True,
            "note": "non-radiometric camera; cold objects (debris, parked vehicles) may fade",
            "crop": Path(crop_path).name if crop_path else None,
        },
    )


def annotate(
    frame: np.ndarray,
    tracks: list[Track],
    fps: float,
    lat_ms: float,
    link: str,
    banner: str | None = None,
    corridors: tuple = (),
    obstructions: list[Obstruction] | None = None,
    mode: str = "alerts",
    raised: set[int] | None = None,
    pending: set[int] | None = None,
) -> np.ndarray:
    img = cv2.applyColorMap(frame, cv2.COLORMAP_INFERNO) if frame.ndim == 2 else frame.copy()
    if mode == "debug":
        for tr in tracks:
            x, y, w, h = tr.bbox
            col = (0, 255, 0) if tr.confirmed else (0, 200, 255)
            cv2.rectangle(img, (x, y), (x + w, y + h), col, 2)
            cv2.putText(img, f"#{tr.track_id} {tr.label} z{tr.peak_z:.1f}", (x, max(12, y - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, col, 1, cv2.LINE_AA)
        annotate_obstructions(img, corridors, obstructions or [])
    elif not banner:
        draw_items(img, alert_items(tracks, raised or set(), pending or set(), obstructions or []))
    status_line = f"{fps:.0f} fps | {link}"
    if mode == "debug":
        status_line = f"{fps:4.1f} fps  {lat_ms:5.1f} ms  link:{link}  RELATIVE, not degC"
    cv2.putText(img, status_line, (6, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
    if banner:
        cv2.rectangle(img, (0, img.shape[0] // 2 - 22), (img.shape[1], img.shape[0] // 2 + 12), (0, 0, 0), -1)
        text_width = cv2.getTextSize(banner, cv2.FONT_HERSHEY_SIMPLEX, 0.7, 2)[0][0]
        font_scale = 0.7 * min(1.0, (img.shape[1] - 24) / max(1, text_width))
        cv2.putText(img, banner, (12, img.shape[0] // 2), cv2.FONT_HERSHEY_SIMPLEX, font_scale, (0, 220, 255), 2, cv2.LINE_AA)
    return img


class Source:
    def __init__(self, uri: str, loop_file: bool):
        self.uri, self.loop = uri, loop_file
        self.is_file = not (uri.startswith(("rtsp://", "http://", "/dev/")) or uri.isdigit())
        self.cap: cv2.VideoCapture | None = None
        self._backoff = 0.5
        self.reconnects = 0
        self._file_period = 1.0 / 25.0
        self._next_frame_t: float | None = None

    def _open(self) -> None:
        src = int(self.uri) if self.uri.isdigit() else self.uri
        self.cap = cv2.VideoCapture(src, cv2.CAP_FFMPEG) if self.uri.startswith("rtsp://") else cv2.VideoCapture(src)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        if self.is_file:
            fps = self.cap.get(cv2.CAP_PROP_FPS)
            self._file_period = 1.0 / fps if 0 < fps < math.inf else 1.0 / 25.0
            self._next_frame_t = None

    def read(self, stop: threading.Event) -> np.ndarray | None:
        rewound = False
        while not stop.is_set():
            if self.cap is None or not self.cap.isOpened():
                self._open()
            assert self.cap is not None
            ok, frame = self.cap.read()
            if ok:
                self._backoff = 0.5
                if self.is_file:
                    now = time.monotonic()
                    deadline = self._next_frame_t if self._next_frame_t is not None else now
                    if deadline > now and stop.wait(deadline - now):
                        return None
                    self._next_frame_t = max(deadline + self._file_period, time.monotonic())
                return frame
            if self.is_file and self.loop and not rewound and self.cap.isOpened():
                self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                rewound = True
                continue
            if self.is_file and not self.loop:
                return None
            self.cap.release()
            self.cap = None
            self.reconnects += 1
            log.warning("source lost, reconnect in %.1fs", self._backoff)
            stop.wait(self._backoff)
            self._backoff = min(self._backoff * 2, 10.0)
        return None


class EdgeNode:
    def __init__(self, cfg: EdgeConfig):
        self.cfg = cfg
        self.stop = threading.Event()
        self.det = ThermalDetector(cfg.detector)
        self.trk = Tracker(cfg.tracker)
        (cfg.data_dir / "crops").mkdir(parents=True, exist_ok=True)
        self.outbox = Outbox(cfg.data_dir / "outbox.sqlite")
        self.obstruction = ObstructionDetector(cfg.corridors, cfg.obstruction, cfg.ignore_zones, self.outbox.corridor_references()) if cfg.corridors else None
        self._obstruction_pending: dict[int, tuple[Evidence, str | None]] = {}
        self.syncer = Syncer(self.outbox, cfg.server, cfg.device_id, cfg.token)
        self.pusher = FramePusher(self.preview_frame, self.syncer.link)
        self.heartbeat = HeartbeatSender(self.status, cfg.server, cfg.device_id, cfg.token, on_reply=self._on_heartbeat_reply)
        self.preview_url = preview_url(cfg.preview_url, cfg.http_bind, cfg.http_port, cfg.server)
        self.lat: deque[float] = deque(maxlen=200)
        self.frames = 0
        self.processed = 0
        self.confirmed = 0
        self.last_frame_t = 0.0
        self.fps = 0.0
        self._preview: bytes | None = None
        self._preview_seq = 0
        self._preview_at: datetime | None = None
        self._frame_utc: datetime | None = None
        self._frame_shape: tuple[int, int] | None = None
        self._plock = threading.Lock()
        self.source = Source(cfg.source, cfg.loop_file)
        self.regions: list[AlertRegion] = []
        self.suppressed = 0
        self.suppressed_residual = 0
        self.suppressed_weak = 0
        self.suppressed_reflection = 0
        self.suppressed_continuation = 0
        self.mover_identities: dict[int, int] = {}
        self.merged_movers: set[int] = set()
        self.grown_from: dict[int, set[int]] = {}
        self.occupancy: list[Occupancy] = []
        self.dropped_transient = 0
        self.pending: dict[int, tuple[Track, float]] = {}
        self.weak_watch: dict[int, Track] = {}
        self.static_alerts: dict[int, StaticAlert] = {}
        self.growth_realerts: set[int] = set()
        self.settle_until = 0.0
        self.camera_moves = 0
        self.camera_unstable = False
        self.camera_unstable_frames = 0
        self.camera_unstable_s = 0.0
        self.camera_motion_stats: dict = {}
        self._camera_unstable_since: float | None = None
        self._camera_blind_notified = False
        self._stability_t: float | None = None
        self._camera_transform = np.eye(3)
        self._view_residual = (0.0, 0.0)
        self._view_reset_in_motion = False
        self.monitoring_reset = self.outbox.monitoring_reset()
        self._reset_note_pending = False
        self._reset_note_retry_t = -math.inf
        if self.obstruction is not None and self.monitoring_reset.get("requires_recommissioning"):
            self.obstruction._use_commissioned = False
        self.suppressed_baseline = 0
        self._baseline_until: float | None = None
        self._startup_until: float | None = None
        self.baseline_regions: list[BaselineRegion] = []
        self.startup_notices = 0
        self.raised_track_ids: set[int] = set()
        self.scene_baseline_ids: set[int] = set()
        self.camera_travel: tuple[float, float] | None = None
        drone = cfg.platform.kind == "drone"
        self.poses = PoseBuffer(max_gap_s=cfg.platform.max_pose_gap_s) if drone else None
        self.locator = Locator(cfg, self.poses)
        self.pose_src: MavlinkPoseSource | None = None
        self.pose_log: PoseLog | None = None
        self.ground_alerts: list[GroundAlert] = []
        self.suppressed_ground = 0

    def start_pose_source(self, t0_mono: float | None = None) -> None:
        pl = self.cfg.platform
        if self.poses is None:
            return
        if pl.replay_pose:
            poses = load_pose_log(Path(pl.replay_pose), time.monotonic() if t0_mono is None else t0_mono)
            self.poses.horizon_s = math.inf
            for p in poses:
                self.poses.push(p)
            log.info("pose replay: %d poses from %s", len(poses), pl.replay_pose)
            return
        if pl.pose_log:
            self.pose_log = PoseLog(self.cfg.data_dir / "poses" / f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}.jsonl")
        self.pose_src = MavlinkPoseSource(pl.mavlink, self.poses, use_gimbal=pl.gimbal == "mavlink", pose_log=self.pose_log)
        self.pose_src.start()

    def run(self) -> None:
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_: self.stop.set())
        self.syncer.start()
        self.pusher.start()
        self.heartbeat.start()
        self.start_pose_source()
        http = ThreadingHTTPServer((self.cfg.http_bind, self.cfg.http_port), self._handler())
        threading.Thread(target=http.serve_forever, daemon=True, name="http").start()
        log.info("edge node %s up: source=%s http=:%d server=%s", self.cfg.device_id, self.cfg.source, self.cfg.http_port, self.cfg.server)
        period = 1.0 / self.cfg.target_fps
        next_t = None
        fps_win: deque[float] = deque(maxlen=30)
        try:
            while not self.stop.is_set():
                frame = self.source.read(self.stop)
                if frame is None:
                    break
                self.frames += 1
                now = time.monotonic()
                self.last_frame_t = now
                if next_t is None:
                    next_t = now
                if now + 1e-9 < next_t:
                    continue
                next_t = max(next_t + period, now)
                self.step(frame, datetime.now(UTC), now)
                fps_win.append(now)
                if len(fps_win) > 1:
                    self.fps = (len(fps_win) - 1) / (fps_win[-1] - fps_win[0])
        finally:
            self.syncer.stop()
            self.heartbeat.stop()
            self.pusher.stop()
            if self.pose_src is not None:
                self.pose_src.stop_evt.set()
            if self.pose_log is not None:
                self.pose_log.close()
            http.shutdown()
            http.server_close()
            if self.source.cap is not None:
                self.source.cap.release()
            self.outbox.close()
            log.info("edge node stopped: frames=%d processed=%d confirmed=%d", self.frames, self.processed, self.confirmed)

    def step(self, frame: np.ndarray, t_utc: datetime, t_mono: float, keep_preview: bool = True) -> list[Evidence]:
        t0 = time.perf_counter()
        self._frame_utc = t_utc
        self._flush_reset_note(t_mono)
        baseline_s = self.cfg.detector.scene_baseline_frames / self.cfg.target_fps
        if self._baseline_until is None:
            self._baseline_until = t_mono + baseline_s if baseline_s else -math.inf
            self._startup_until = self._baseline_until
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
        if self._frame_shape is not None and self._frame_shape != gray.shape:
            if (
                self.obstruction is not None
                and not self.obstruction.accept_shape(gray.shape, t_mono)
                and len(self.obstruction.disabled) < len(self.obstruction.corridors)
            ):
                self._finish(gray, t0, keep_preview, "Unexpected frame size - frame skipped")
                return []
            self.det.reset()
            self._reset_view()
            self.camera_travel = None
            self.settle_until = 0.0
            self._baseline_until = t_mono + baseline_s if baseline_s else -math.inf
        self._frame_shape = gray.shape
        if self.obstruction is not None:
            self.obstruction.accept_shape(gray.shape, t_mono)
        res = self.det.process(gray)
        was_unstable = self.camera_unstable
        moving_camera = res.camera_unstable or res.camera_shift > self.cfg.detector.cam_shift_px
        self.camera_motion_stats = res.stats
        transform = res.camera_transform
        if transform is not None:
            self._register_view(res.camera_dxdy)
            if self.obstruction is not None and not moving_camera and not self._view_reset_in_motion:
                self.obstruction.register(transform)
        if moving_camera:
            if not was_unstable:
                self.camera_moves += 1
                self._camera_transform = np.eye(3)
                self._view_reset_in_motion = False
                log.info("camera unstable (%.1f px): alerts paused", res.camera_shift)
            self.settle_until = t_mono + self.cfg.settle_s
            if t_mono <= self._baseline_until:
                self._extend_open_baseline(t_mono + self.cfg.settle_s + baseline_s)
            tx, ty = self.camera_travel or (0.0, 0.0)
            self.camera_travel = (tx, ty) if transform is None else (tx + res.camera_dxdy[0], ty + res.camera_dxdy[1])
            if transform is not None:
                self._camera_transform = np.vstack([transform, [0, 0, 1]]) @ self._camera_transform
            corners = np.array([[[0, 0], [gray.shape[1], 0], [0, gray.shape[0]], [gray.shape[1], gray.shape[0]]]], dtype=np.float32)
            travel = np.linalg.norm(cv2.transform(corners, self._camera_transform[:2])[0] - corners[0], axis=1).max()
            if transform is not None and travel > self.cfg.camera_reset_px and not self._view_reset_in_motion:
                self._view_reset_in_motion = True
                self.monitoring_reset = {
                    "count": self.monitoring_reset["count"] + 1,
                    "at": t_utc.isoformat(),
                    "requires_recommissioning": True,
                    "note": "monitoring reset: camera view changed; verify corridor calibration",
                }
                if self.obstruction is not None:
                    self.obstruction.reset_monitoring()
                for evidence, _ in self._obstruction_pending.values():
                    evidence.attrs["monitoring_reset"] = dict(self.monitoring_reset)
                self._reset_note_pending = True
                self._flush_reset_note(t_mono)
            if self.obstruction is not None and transform is not None and not self._view_reset_in_motion:
                self.obstruction.register(transform)
        paused = t_mono < self.settle_until
        self.camera_unstable = paused
        if self._stability_t is not None and was_unstable:
            self.camera_unstable_s += max(0, t_mono - self._stability_t)
        self._stability_t = t_mono
        self.camera_unstable_frames += int(paused)
        if paused and self._camera_unstable_since is None:
            self._camera_unstable_since = t_mono
        if not paused:
            self._camera_unstable_since = None
            self._camera_blind_notified = False
        if self._camera_blind() and not self._camera_blind_notified:
            self._camera_blind_notified = True
            log.warning("camera remains unstable: thermal and obstruction alerts paused for %.1fs", self._camera_unstable_duration())
        if self.camera_travel is not None and not paused:
            self._settle_camera_move(t_mono + baseline_s if baseline_s else -math.inf)
        blobs = [b for b in res.blobs if not any(_overlap(b.bbox, z) > 0.5 for z in self.cfg.ignore_zones)]
        confirmed, _ended = self.trk.update(blobs, t_mono)
        self._inherit_mover_identities(t_mono)
        self._record_merges(t_mono)
        for tr in confirmed:
            self.pending[tr.track_id] = (tr, t_mono)
        for tr in self.trk.tracks.values():
            if tr.confirmed and tr.last_t == t_mono:
                for r in self.regions:
                    if tr.track_id == r.track_id and _near(tr.bbox, r.bbox):
                        r.last_seen = t_mono
        self.regions = [r for r in self.regions if t_mono - r.last_seen <= self.cfg.alert_cooldown_s]
        out = [] if paused else self._obstruction_alerts(gray, t_utc, t_mono, False)
        for tr in self.trk.tracks.values():
            if tr.confirmed and tr.last_t == t_mono and tr.displacement() > self.cfg.static_px:
                self.occupancy.append(Occupancy(tr.bbox, t_mono, tr.hist[-1].peak_z))
        self.occupancy = [o for o in self.occupancy if t_mono - o.t <= self.cfg.provenance_s]
        if paused:
            if self._view_reset_in_motion:
                self.det.reset_background()
            if self.obstruction is not None:
                self.obstruction.pause()
            for state in self.static_alerts.values():
                state.growth_since = None
            self.pending = {tid: (tr, t_mono) for tid, (tr, _) in self.pending.items()}
            self._finish(gray, t0, keep_preview, "CAMERA UNSTABLE - alerts paused")
            return []
        self._rearm_strengthened(t_mono)
        self._rearm_growing_static(t_mono)
        for tid, (tr, since) in list(self.pending.items()):
            if tid not in self.trk.tracks:
                if not self.trk.is_revivable(tid):
                    del self.pending[tid]
                    self.dropped_transient += 1
                continue
            if tr.last_t != t_mono:
                continue
            baseline_region = self._baseline_region(tr)
            from_baseline = tr.scene_baseline or tr.first_t <= self._baseline_until or baseline_region is not None
            moving = tr.displacement() > self.cfg.static_px
            if moving and (not from_baseline or tr.motion_frac > 0.3):
                if self.mover_identities.get(tid):
                    del self.pending[tid]
                    self.suppressed_continuation += 1
                    log.info("track=%d continues an already alerted mover after a merge or split", tid)
                    continue
                verdict = self._reflection_verdict(tr, t_mono, since)
                if verdict == "wait":
                    continue
                del self.pending[tid]
                if verdict == "reflection":
                    continue
                out += self._alert(tr, gray, t_utc, t_mono, "moving")
                continue
            if t_mono - since < self.cfg.verify_s:
                continue
            del self.pending[tid]
            if from_baseline and tid not in self.growth_realerts:
                self.suppressed_baseline += 1
                self.scene_baseline_ids.add(tid)
                self.static_alerts.setdefault(tid, StaticAlert(tr.bbox[2] * tr.bbox[3], tr.peak_z, tr.hist[-1].mean_z))
                if baseline_region is None:
                    self.baseline_regions.append(BaselineRegion(tr.bbox, tr.peak_z, tr.bbox[2] * tr.bbox[3]))
                    assert self._startup_until is not None
                    if tr.first_t <= self._startup_until:
                        out += self._startup_notice(tr, gray, t_utc)
                continue
            trend = cooling_trend(tr, self.cfg.verify_s)
            if self._is_alerted_mover_standing_still(tr, trend):
                self.suppressed_continuation += 1
                log.info("track=%d is an already alerted mover standing still after a merge", tid)
                continue
            imprint_candidate = any(
                _overlap(tr.peak_bbox, o.bbox) > 0.3 and o.t <= tr.first_t + 0.5 and tr.peak_z < self.cfg.imprint_max_contrast_ratio * o.peak_z
                for o in self.occupancy
            )
            if trend is not None and (trend < -self.cfg.cooling_frac or (imprint_candidate and trend < self.cfg.cooling_frac)):
                self.suppressed_residual += 1
                log.info("residual heat suppressed track=%d trend=%+.2f provenance=%s", tr.track_id, trend, imprint_candidate)
                continue
            warming = (trend is not None and trend >= self.cfg.cooling_frac) or area_growth(tr, self.cfg.verify_s) >= self.cfg.area_growth_warming_ratio
            out += self._alert(tr, gray, t_utc, t_mono, f"static-stable({trend:+.2f})" if trend is not None else "static", warming)
        self._finish(gray, t0, keep_preview, None)
        return out

    def _flush_reset_note(self, t_mono: float) -> None:
        if not self._reset_note_pending or t_mono < self._reset_note_retry_t:
            return
        try:
            self.outbox.note_monitoring_reset(self.monitoring_reset)
            self._reset_note_pending = False
        except (sqlite3.Error, OSError):
            self._reset_note_retry_t = t_mono + 5
            log.exception("monitoring reset note retained for outbox retry")

    def _camera_unstable_duration(self) -> float:
        if self._camera_unstable_since is None or self._stability_t is None:
            return 0.0
        return max(0.0, self._stability_t - self._camera_unstable_since)

    def _camera_blind(self) -> bool:
        return self.camera_unstable and self._camera_unstable_duration() > self.cfg.camera_unstable_warning_s

    def _obstruction_alerts(self, gray: np.ndarray, t_utc: datetime, t_mono: float, paused: bool) -> list[Evidence]:
        if self.obstruction is None:
            return []
        out = []
        for event in self.obstruction.process(gray, t_mono, paused=paused):
            if event.event_id in self._obstruction_pending:
                continue
            try:
                label = f"Obstruction {event.persistence_s:.0f} s"
                crop = self._save_evidence_frame(gray, event.bbox, label, f"obstruction-{event.event_id}")
                evidence = make_obstruction_evidence(event, self.cfg, gray.shape, t_utc, crop)
                if self.monitoring_reset["count"]:
                    evidence.attrs["monitoring_reset"] = dict(self.monitoring_reset)
                self._obstruction_pending[event.event_id] = (evidence, crop)
            except OSError:
                log.exception("obstruction image write failed; event %d retained for retry", event.event_id)
        for event_id, (evidence, crop) in list(self._obstruction_pending.items()):
            try:
                inserted = self.outbox.put(evidence.to_dict(), crop)
                stored = inserted or self.outbox.contains(evidence.evidence_id)
            except (sqlite3.Error, OSError):
                log.exception("obstruction outbox write failed; event %d retained for retry", event_id)
                continue
            if stored:
                self.obstruction.acknowledge(event_id)
                self._obstruction_pending.pop(event_id)
            if inserted:
                self.confirmed += 1
                out.append(evidence)
                log.info(
                    "ACCESS OBSTRUCTION corridor=%s area=%d persistence=%.1fs id=%s",
                    evidence.attrs["corridor_id"],
                    evidence.attrs["area_px"],
                    evidence.magnitude,
                    evidence.evidence_id,
                )
        return out

    def clear_obstructions(self, corridor_id: str | None = None) -> int:
        return self.obstruction.clear(corridor_id) if self.obstruction is not None else 0

    def _finish(self, gray: np.ndarray, t0: float, keep_preview: bool, banner: str | None) -> None:
        self.lat.append((time.perf_counter() - t0) * 1000)
        self.processed += 1
        if keep_preview:
            img = annotate(
                gray,
                list(self.trk.tracks.values()),
                self.fps,
                self.lat[-1],
                self._link(),
                banner,
                self.cfg.corridors,
                self.obstruction.active if self.obstruction is not None else [],
                mode=self.cfg.preview_overlay,
                raised=self.raised_track_ids,
                pending={tid for tid, (tr, _) in self.pending.items() if tr.peak_z >= self.cfg.min_alert_z and not tr.scene_baseline},
            )
            ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])
            if ok:
                with self._plock:
                    self._preview = jpg.tobytes()
                    self._preview_seq += 1
                    self._preview_at = self._frame_utc or datetime.now(UTC)

    def preview_frame(self) -> PreviewFrame | None:
        with self._plock:
            if self._preview is None or self._preview_at is None:
                return None
            return PreviewFrame(self._preview, self._preview_at, self._preview_seq)

    def _on_heartbeat_reply(self, reply: dict) -> None:
        self.pusher.set_fps(reply.get("stream_fps", 0))

    def _settle_camera_move(self, new_view_baseline_until: float) -> None:
        assert self.camera_travel is not None
        dx, dy = self.camera_travel
        self.camera_travel = None
        travel = math.hypot(dx, dy)
        if self._view_reset_in_motion:
            self._view_reset_in_motion = False
            log.info("camera settled %.0f px away: new view, tracks and alert regions reset", travel)
            self._reset_view()
            self.det.reset_background()
            self._baseline_until = new_view_baseline_until
            return
        log.info("camera settled %.0f px away: tracked identities and alert regions kept", travel)
        self.trk.forget_positions()

    def _reset_view(self) -> None:
        self.trk.reset()
        self.pending.clear()
        self.weak_watch.clear()
        self.static_alerts.clear()
        self.growth_realerts.clear()
        self.mover_identities.clear()
        self.merged_movers.clear()
        self.grown_from.clear()
        self.regions.clear()
        self.occupancy.clear()
        self.raised_track_ids.clear()
        self.scene_baseline_ids.clear()
        self.baseline_regions.clear()

    def _extend_open_baseline(self, until: float) -> None:
        if self._startup_until == self._baseline_until:
            self._startup_until = until
        self._baseline_until = until
        self.det.extend_scene_baseline()

    def _register_view(self, dxdy: tuple[float, float]) -> None:
        x, y = self._view_residual[0] + dxdy[0], self._view_residual[1] + dxdy[1]
        dx, dy = round(x), round(y)
        self._view_residual = (x - dx, y - dy)
        if dx or dy:
            self._shift_view(dx, dy)

    def _shift_view(self, dx: int, dy: int) -> None:
        self.trk.shift(dx, dy)
        for region in self.regions:
            region.bbox = shift_box(region.bbox, dx, dy)
        for baseline in self.baseline_regions:
            baseline.bbox = shift_box(baseline.bbox, dx, dy)
        self.occupancy = [o._replace(bbox=shift_box(o.bbox, dx, dy)) for o in self.occupancy]

    def _record_merges(self, t_mono: float) -> None:
        known = self.trk.tracks.keys()
        self.grown_from = {tid: parents for tid, parents in self.grown_from.items() if tid in known or self.trk.is_revivable(tid)}
        for child in self.trk.tracks.values():
            if child.first_t != t_mono or not child.parents:
                continue
            area = child.bbox[2] * child.bbox[3]
            for pid in child.parents:
                parent = self.trk.tracks.get(pid)
                if parent is None or area <= parent.bbox[2] * parent.bbox[3] or t_mono - parent.last_t >= self.cfg.settle_s:
                    continue
                bloated_into_background = child.hist[0].mean_z < 0.6 * parent.hist[-1].mean_z
                if not bloated_into_background:
                    self.grown_from.setdefault(child.track_id, set()).add(pid)

    def _inherit_mover_identities(self, t_mono: float) -> None:
        self.mover_identities = {tid: n for tid, n in self.mover_identities.items() if n and (tid in self.trk.tracks or self.trk.is_revivable(tid))}
        self.merged_movers &= self.mover_identities.keys()
        born = [tr for tr in self.trk.tracks.values() if tr.first_t == t_mono and tr.parents]
        for child in sorted(born, key=lambda tr: tr.bbox[2] * tr.bbox[3], reverse=True):
            area = child.bbox[2] * child.bbox[3]
            for pid in child.parents:
                parent, available = self.trk.tracks.get(pid), self.mover_identities.get(pid, 0)
                if parent is None or not available:
                    continue
                merged = area > parent.bbox[2] * parent.bbox[3]
                taken = available if merged else 1
                if merged:
                    self.merged_movers.add(child.track_id)
                self.mover_identities[pid] = available - taken
                self.mover_identities[child.track_id] = self.mover_identities.get(child.track_id, 0) + taken

    def _is_alerted_mover_standing_still(self, tr: Track, trend: float | None) -> bool:
        warming = trend is not None and trend >= self.cfg.cooling_frac
        if tr.track_id not in self.merged_movers or warming:
            return False
        limit = self.cfg.standing_mover_max_contrast_ratio
        return any(overlap_of_smaller(tr.peak_bbox, o.bbox) > 0.3 and tr.peak_z < limit * o.peak_z for o in self.occupancy)

    def _rearm_strengthened(self, t_mono: float) -> None:
        for tid, tr in list(self.weak_watch.items()):
            if tid not in self.trk.tracks:
                if not self.trk.is_revivable(tid):
                    del self.weak_watch[tid]
                continue
            recent = tr.median_peak_z(self.cfg.weak_rearm_s)
            if recent is not None and recent >= self.cfg.min_alert_z:
                del self.weak_watch[tid]
                self.pending[tid] = (tr, t_mono)
                log.info("weak track=%d strengthened to z=%.1f: verifying again", tid, recent)

    def _rearm_growing_static(self, t_mono: float) -> None:
        for tid, state in list(self.static_alerts.items()):
            tr = self.trk.tracks.get(tid)
            if tr is None:
                if not self.trk.is_revivable(tid):
                    del self.static_alerts[tid]
                state.growth_since = None
                continue
            if (
                tid in self.scene_baseline_ids
                and tid not in self.pending
                and tid not in self.raised_track_ids
                and tr.last_t == t_mono
                and tr.motion_frac > 0.3
                and tr.displacement() > self.cfg.static_px
            ):
                self.pending[tid] = (tr, t_mono)
            if state.rearmed:
                continue
            if t_mono < state.warming_until:
                if tr.last_t == t_mono:
                    state.area = max(state.area, tr.bbox[2] * tr.bbox[3])
                    state.peak_z = max(state.peak_z, tr.hist[-1].peak_z)
                continue
            area_grew = tr.bbox[2] * tr.bbox[3] >= state.area * self.cfg.static_growth_ratio
            contrast_rose = tr.hist[-1].peak_z >= state.peak_z * self.cfg.static_contrast_rise_ratio
            sustained_hot_object = tr.hist[-1].mean_z >= 0.6 * state.mean_z
            if tr.last_t != t_mono or tr.displacement() > self.cfg.static_px or not sustained_hot_object or not (area_grew or contrast_rose):
                state.growth_since = None
                continue
            if state.growth_since is None:
                state.growth_since = t_mono
            if t_mono - state.growth_since >= self.cfg.verify_s:
                state.rearmed = True
                self.growth_realerts.add(tid)
                self.pending[tid] = (tr, state.growth_since)

    def _reflection_verdict(self, tr: Track, t_mono: float, since: float) -> str:
        waiting = False
        for other in self.trk.tracks.values():
            if other is tr or other.peak_z <= tr.peak_z or tr.peak_z > self.cfg.reflection_ratio * other.peak_z:
                continue
            if min(len(tr.hist), len(other.hist)) < 10:
                waiting = True
                continue
            same, mirrored = motion_coupling(tr, other)
            mirrored_copy = mirrored >= self.cfg.reflection_corr and mirrored >= same + MIRRORED_MARGIN
            faint_same_direction_copy = same >= self.cfg.reflection_corr and tr.peak_z <= self.cfg.reflection_ratio_same_direction * other.peak_z
            if mirrored_copy or faint_same_direction_copy:
                self.suppressed_reflection += 1
                log.info("reflection suppressed track=%d of track=%d coupling same=%.2f mirrored=%.2f", tr.track_id, other.track_id, same, mirrored)
                return "reflection"
        if waiting and t_mono - since < self.cfg.reflection_wait_s:
            return "wait"
        return "real"

    def _baseline_region(self, tr: Track) -> BaselineRegion | None:
        return next(
            (
                region
                for region in self.baseline_regions
                if overlap_of_smaller(tr.bbox, region.bbox) > 0.5
                and tr.peak_z < self.cfg.static_contrast_rise_ratio * region.peak_z
                and tr.bbox[2] * tr.bbox[3] < self.cfg.static_growth_ratio**2 * region.area
            ),
            None,
        )

    def _startup_notice(self, tr: Track, gray: np.ndarray, t_utc: datetime) -> list[Evidence]:
        if tr.peak_z < self.cfg.min_alert_z:
            return []
        crop_path = self._save_crop(gray, tr)
        placement = self.locator.place(tr.bbox, (gray.shape[1], gray.shape[0]), tr.last_t)
        ev = make_evidence(tr, self.cfg, gray.shape, t_utc, crop_path, "present-at-startup", placement)
        ev.attrs["priority"] = "low"
        ev.attrs["note"] = "hot source already present when monitoring started; not verified as new"
        if self.monitoring_reset["count"]:
            ev.attrs["monitoring_reset"] = dict(self.monitoring_reset)
        if not self.outbox.put(ev.to_dict(), crop_path):
            return []
        self.startup_notices += 1
        log.info("startup hot source track=%d z=%.1f reported once at low priority id=%s", tr.track_id, tr.peak_z, ev.evidence_id)
        return [ev]

    def _alert(self, tr: Track, gray: np.ndarray, t_utc: datetime, t_mono: float, verified: str, warming: bool = False) -> list[Evidence]:
        if tr.peak_z < self.cfg.min_alert_z:
            self.suppressed_weak += 1
            self.weak_watch[tr.track_id] = tr
            return []
        if verified == "moving":
            self.mover_identities[tr.track_id] = max(self.mover_identities.get(tr.track_id, 0), 1)
        moving = verified == "moving"
        growth = tr.track_id in self.growth_realerts
        self.growth_realerts.discard(tr.track_id)
        hit = next((r for r in self.regions if _near(tr.bbox, r.bbox) and self._same_alerted_object(r, tr, moving, growth)), None)
        if hit is not None:
            hit.last_seen = t_mono
            self.suppressed += 1
            return []
        region = AlertRegion(tr.bbox, t_mono, moving, tr.peak_z, tr.track_id)
        self.regions.append(region)
        placement = self.locator.place(tr.bbox, (gray.shape[1], gray.shape[0]), tr.last_t)
        if placement.precise and self._ground_repeat(placement, t_mono, region, tr, growth):
            self.suppressed_ground += 1
            return []
        crop_path = self._save_crop(gray, tr)
        ev = make_evidence(tr, self.cfg, gray.shape, t_utc, crop_path, verified, placement)
        if self.monitoring_reset["count"]:
            ev.attrs["monitoring_reset"] = dict(self.monitoring_reset)
        if not self.outbox.put(ev.to_dict(), crop_path):
            return []
        self.raised_track_ids.add(tr.track_id)
        if not moving:
            state = self.static_alerts.setdefault(tr.track_id, StaticAlert(tr.bbox[2] * tr.bbox[3], tr.peak_z, tr.hist[-1].mean_z if tr.hist else tr.peak_z))
            if warming and not growth:
                state.warming_until = t_mono + self.cfg.alert_cooldown_s
        self.confirmed += 1
        log.info("ALERT track=%d label=%s %s z=%.1f conf=%.2f id=%s", tr.track_id, tr.label, verified, tr.peak_z, ev.confidence, ev.evidence_id)
        return [ev]

    def _ground_repeat(self, p: Placement, t_mono: float, region: AlertRegion, tr: Track, growth: bool = False) -> bool:
        cool = self.cfg.alert_cooldown_s
        self.ground_alerts = [g for g in self.ground_alerts if t_mono - g.last_seen <= cool]
        for g in self.ground_alerts:
            near = _ground_distance_m(g.centroid, p.centroid) <= max(self.cfg.platform.ground_dedup_m, g.uncertainty_m, p.uncertainty_m)
            if near and self._same_alerted_object(g.region, tr, region.moving, growth):
                g.last_seen = t_mono
                return True
        self.ground_alerts.append(GroundAlert(p.centroid, p.uncertainty_m, t_mono, region))
        return False

    def _same_alerted_object(self, region: AlertRegion, tr: Track, moving: bool, growth: bool = False) -> bool:
        limit = self.cfg.standing_mover_max_contrast_ratio
        similar_contrast = tr.peak_z <= limit * region.peak_z and region.peak_z <= limit * tr.peak_z
        if region.moving and moving:
            return region.track_id == tr.track_id and similar_contrast
        if not region.moving and not moving:
            return not growth and region.track_id not in self.grown_from.get(tr.track_id, ())
        return similar_contrast

    def _save_crop(self, gray: np.ndarray, tr: Track) -> str | None:
        kind = "Moving" if tr.label == "warm_moving" else "Hotspot"
        return self._save_evidence_frame(gray, tr.bbox, f"{kind} {tr.peak_z:.1f} sigma", str(tr.track_id))

    def _save_evidence_frame(self, gray: np.ndarray, bbox: tuple[int, int, int, int], label: str, frame_id: str) -> str | None:
        jpg = evidence_frame_jpeg(gray, bbox, label)
        if jpg is None:
            return None
        p = self.cfg.data_dir / "crops" / f"{self.cfg.device_id}-{frame_id}-{int(time.time() * 1000)}.jpg"
        p.write_bytes(jpg)
        return str(p)

    def _link(self) -> str:
        on = self.syncer.state["online"]
        return "none" if not self.cfg.server else ("up" if on else ("down" if on is False else "?"))

    def status(self) -> dict:
        lat = sorted(self.lat)
        q = self.outbox.counts()
        return {
            "device_id": self.cfg.device_id,
            "version": __version__,
            "fps": round(self.fps, 2),
            "latency_ms_p50": round(lat[len(lat) // 2], 2) if lat else None,
            "latency_ms_p95": round(lat[int(len(lat) * 0.95)], 2) if lat else None,
            "frames": self.frames,
            "processed": self.processed,
            "alerts": self.confirmed,
            "suppressed_repeats": self.suppressed,
            "suppressed_residual_heat": self.suppressed_residual,
            "suppressed_weak": self.suppressed_weak,
            "suppressed_reflection": self.suppressed_reflection,
            "suppressed_continuation": self.suppressed_continuation,
            "dropped_transient": self.dropped_transient,
            "pending_verification": len(self.pending),
            "weak_watch": len(self.weak_watch),
            "camera_moves": self.camera_moves,
            "camera_unstable": self.camera_unstable,
            "camera_unstable_frames": self.camera_unstable_frames,
            "camera_unstable_s": round(self.camera_unstable_s, 3),
            "camera_unstable_duration_s": round(self._camera_unstable_duration(), 3),
            "camera_blind": self._camera_blind(),
            "operator_notices": (
                [{"code": "camera_unstable", "priority": "low", "message": "Camera unstable; thermal and obstruction alerts paused"}]
                if self._camera_blind()
                else []
            ),
            "camera_motion": self.camera_motion_stats,
            "monitoring_reset": dict(self.monitoring_reset),
            "suppressed_scene_baseline": self.suppressed_baseline,
            "startup_notices": self.startup_notices,
            "obstruction_fit_failure_s": self.obstruction.fit_failure_s if self.obstruction is not None else 0,
            "obstruction_fit_failure_total_s": self.obstruction.fit_failure_total_s if self.obstruction is not None else 0,
            "obstruction_fit_recoveries": self.obstruction.fit_recoveries if self.obstruction is not None else 0,
            "obstruction_input_fps": self.obstruction.input_fps if self.obstruction is not None else None,
            "obstruction_undersampled": self.obstruction.undersampled if self.obstruction is not None else False,
            "obstruction_odd_frames": self.obstruction.odd_frames if self.obstruction is not None else 0,
            "obstruction_latched": self.obstruction.latched_counts if self.obstruction is not None else {},
            "obstruction_disabled": dict(self.obstruction.disabled) if self.obstruction is not None else {},
            "active_tracks": len(self.trk.tracks),
            "source_reconnects": self.source.reconnects,
            "last_frame_age_s": round(time.monotonic() - self.last_frame_t, 2) if self.last_frame_t else None,
            "queue": q,
            "link": self._link(),
            "sync": self.syncer.state,
            "heartbeat": self.heartbeat.state,
            "live": self.pusher.state,
            "preview_url": self.preview_url,
            "site": {"lat": self.cfg.site.lat, "lon": self.cfg.site.lon, "uncertainty_m": self.cfg.site.uncertainty_m, "source": self.cfg.site.source},
            "platform": self.cfg.platform.kind,
            "placements": dict(self.locator.counts),
            "suppressed_ground_repeats": self.suppressed_ground,
            "pose": None if self.poses is None else self.poses.status(time.monotonic()),
            "mavlink": None if self.pose_src is None else self.pose_src.status(),
        }

    def _handler(self):
        node = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def end_headers(self):
                origin = node.cfg.http_allowed_origin
                if origin:
                    self.send_header("Vary", "Origin")
                    if self.headers.get("Origin") == origin:
                        self.send_header("Access-Control-Allow-Origin", origin)
                super().end_headers()

            def _send(self, code: int, body: bytes, ctype: str) -> None:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                path = self.path.split("?")[0]
                if path == "/healthz":
                    age = time.monotonic() - node.last_frame_t if node.last_frame_t else 1e9
                    self._send(200 if age < 5 else 503, json.dumps({"ok": age < 5, "last_frame_age_s": round(age, 2)}).encode(), "application/json")
                elif path == "/api/v1/status":
                    self._send(200, json.dumps(node.status(), default=str).encode(), "application/json")
                elif path == "/api/v1/evidence":
                    self._send(200, json.dumps(node.outbox.recent(100), default=str).encode(), "application/json")
                elif path == "/metrics":
                    self._send(200, node.prometheus().encode(), "text/plain; version=0.0.4")
                elif path == "/preview.jpg":
                    with node._plock:
                        b = node._preview
                    self._send(200, b, "image/jpeg") if b else self._send(503, b"no frame", "text/plain")
                elif path == "/preview.mjpg":
                    self.send_response(200)
                    self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=f")
                    self.end_headers()
                    try:
                        while not node.stop.is_set():
                            with node._plock:
                                b = node._preview
                            if b:
                                self.wfile.write(b"--f\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(b)).encode() + b"\r\n\r\n" + b + b"\r\n")
                            time.sleep(1.0 / max(node.cfg.target_fps, 1))
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                else:
                    self._send(404, b"not found", "text/plain")

        return H

    def prometheus(self) -> str:
        s = self.status()
        q = s["queue"]
        lines = [
            f"firepoint_edge_fps {s['fps']}",
            f"firepoint_edge_latency_ms_p50 {s['latency_ms_p50'] or 0}",
            f"firepoint_edge_latency_ms_p95 {s['latency_ms_p95'] or 0}",
            f"firepoint_edge_frames_total {s['frames']}",
            f"firepoint_edge_alerts_total {s['alerts']}",
            f"firepoint_edge_camera_unstable {int(s['camera_unstable'])}",
            f"firepoint_edge_camera_unstable_periods_total {s['camera_moves']}",
            f"firepoint_edge_camera_unstable_frames_total {s['camera_unstable_frames']}",
            f"firepoint_edge_camera_unstable_seconds_total {s['camera_unstable_s']}",
            f"firepoint_edge_monitoring_resets_total {s['monitoring_reset']['count']}",
            f"firepoint_edge_obstruction_fit_failure_seconds {s['obstruction_fit_failure_s']}",
            f"firepoint_edge_obstruction_fit_failure_seconds_total {s['obstruction_fit_failure_total_s']}",
            f"firepoint_edge_obstruction_fit_recoveries_total {s['obstruction_fit_recoveries']}",
            f"firepoint_edge_obstruction_input_fps {s['obstruction_input_fps'] or 0}",
            f"firepoint_edge_obstruction_undersampled {int(s['obstruction_undersampled'])}",
            f"firepoint_edge_obstruction_odd_frames_total {s['obstruction_odd_frames']}",
            f"firepoint_edge_queue_pending {q['pending']}",
            f"firepoint_edge_queue_dead_letter {q['dead_letter']}",
            f"firepoint_edge_queue_total {q['total']}",
            f"firepoint_edge_link_up {1 if s['link'] == 'up' else 0}",
            f"firepoint_edge_source_reconnects_total {s['source_reconnects']}",
            f"firepoint_edge_suppressed_ground_repeats_total {s['suppressed_ground_repeats']}",
            f"firepoint_edge_live_requested_fps {s['live']['requested_fps']}",
            f"firepoint_edge_live_frames_sent_total {s['live']['sent']}",
            f"firepoint_edge_live_push_errors_total {s['live']['errors']}",
        ]
        lines += [f'firepoint_edge_placements_total{{source="{k}"}} {v}' for k, v in s["placements"].items()]
        lines += [f"firepoint_edge_obstruction_latched{{corridor_id={json.dumps(k)}}} {v}" for k, v in s["obstruction_latched"].items()]
        if s["pose"] is not None:
            age = s["pose"]["latest_age_s"]
            lines.append(f"firepoint_edge_pose_age_seconds {age if age is not None else 'NaN'}")
            lines.append(f"firepoint_edge_mavlink_connected {1 if (s['mavlink'] or {}).get('connected') else 0}")
        return "\n".join(lines) + "\n"
