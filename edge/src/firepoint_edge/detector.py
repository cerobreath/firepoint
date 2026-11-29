from __future__ import annotations

from dataclasses import dataclass, field
from typing import cast

import cv2
import numpy as np
from numpy.typing import NDArray

from .stability import estimate_motion


@dataclass(frozen=True)
class DetectorParams:
    ref_alpha: float = 0.02
    bg_alpha: float = 0.03
    bg_warmup: int = 15
    scene_baseline_frames: int = 15
    z_static: float = 3.5
    tophat_k: int = 31
    tophat_z: float = 2.5
    z_grow: float = 2.5
    z_motion: float = 4.0
    min_area: int = 40
    max_area_frac: float = 0.25
    open_k: int = 3
    close_k: int = 7
    contain_frac: float = 0.6
    agc_jump: float = 0.2
    cam_shift_px: float = 3.0
    cam_tile_support: float = 0.6
    merge_gap_px: int = 12
    proc_scale: float = 0.5


@dataclass
class Blob:
    x: int
    y: int
    w: int
    h: int
    area: int
    peak_z: float
    mean_z: float
    motion_frac: float
    label: str
    scene_baseline: bool = False

    @property
    def bbox(self) -> tuple[int, int, int, int]:
        return (self.x, self.y, self.w, self.h)


@dataclass
class FrameResult:
    blobs: list[Blob]
    gain: float
    offset: float
    agc_shock: bool
    stats: dict = field(default_factory=dict)
    camera_shift: float = 0.0
    camera_dxdy: tuple[float, float] = (0.0, 0.0)
    camera_unstable: bool = False
    camera_transform: np.ndarray | None = None


class ThermalDetector:
    def __init__(self, params: DetectorParams = DetectorParams()):
        self.p = params
        self._ref: np.ndarray | None = None
        self._mu: np.ndarray | None = None
        self._var: np.ndarray | None = None
        self._n = 0
        self._prev: np.ndarray | None = None
        self._fg: np.ndarray | None = None
        self._last_gain: float | None = None
        self._agc_jump = False
        self._frame_shape: tuple[int, int] | None = None
        self._baseline: np.ndarray | None = None
        self._baseline_n = 0
        sc = params.proc_scale
        odd = lambda k: max(3, round(k * sc) | 1)
        self._k_open = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (odd(params.open_k), odd(params.open_k)))
        self._k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (odd(params.close_k), odd(params.close_k)))
        self._k_top = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (odd(params.tophat_k), odd(params.tophat_k)))
        self._min_area = max(4, int(params.min_area * sc * sc))

    def reset_background(self) -> None:
        self._mu = self._var = None
        self._fg = None
        self._n = 0
        self._baseline = None
        self._baseline_n = 0

    def extend_scene_baseline(self) -> None:
        self._baseline_n = 0

    def reset(self) -> None:
        self._ref = self._mu = self._var = None
        self._prev = self._fg = None
        self._last_gain = None
        self._agc_jump = False
        self._frame_shape = None
        self._n = 0
        self._baseline = None
        self._baseline_n = 0

    def _compensate(self, f: np.ndarray) -> tuple[np.ndarray, float, float]:
        sub = cv2.GaussianBlur(f, (0, 0), 1.5)[::4, ::4]
        ok = (sub > 2) & (sub < 253)
        if self._fg is not None and self._fg.shape == f.shape:
            ok &= ~self._fg[::4, ::4]
        sample = sub[ok] if ok.sum() > 200 else sub.ravel()
        cur = np.percentile(sample, (10, 50, 90)).astype(np.float64)
        if self._ref is None:
            self._ref = cur.copy()
        a, b = np.polyfit(cur, self._ref, 1) if np.ptp(cur) > 1e-3 else (1.0, float(self._ref[1] - cur[1]))
        a = float(np.clip(a, 0.25, 4.0))
        self._agc_jump = self._last_gain is not None and abs(a / self._last_gain - 1.0) > self.p.agc_jump
        self._last_gain = a
        comp = f.astype(np.float32) * a + float(b)
        self._ref = (1 - self.p.ref_alpha) * self._ref + self.p.ref_alpha * cur
        return comp, a, float(b)

    def process(self, frame: np.ndarray) -> FrameResult:
        if frame.ndim == 3:
            frame = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        if self._frame_shape is not None and self._frame_shape != frame.shape:
            self.reset()
        self._frame_shape = frame.shape
        sc = self.p.proc_scale
        if sc != 1.0:
            frame = cv2.resize(frame, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA)
        cur = frame.astype(np.float32)
        cam_shift = 0.0
        cam_dxdy = (0.0, 0.0)
        motion = None
        if self._prev is not None:
            motion = estimate_motion(self._prev, cur, sc, self.p.cam_shift_px, self.p.cam_tile_support, self._fg)
            cam_shift = motion.displacement
            if motion.transform is not None:
                cam_dxdy = float(motion.transform[0, 2]), float(motion.transform[1, 2])
                matrix = motion.transform.copy()
                matrix[:, 2] *= sc
                if self._baseline is not None:
                    self._baseline = cv2.warpAffine(self._baseline, matrix, cur.shape[::-1], borderMode=cv2.BORDER_CONSTANT)
                if cam_shift < 32:
                    for name in ("_mu", "_var"):
                        model = getattr(self, name)
                        if model is not None:
                            setattr(self, name, cv2.warpAffine(model, matrix, cur.shape[::-1], borderMode=cv2.BORDER_REPLICATE))
                    if self._fg is not None:
                        self._fg = cv2.warpAffine(self._fg.astype(np.uint8), matrix, cur.shape[::-1], flags=cv2.INTER_NEAREST).astype(bool)
        self._prev = cur
        comp, gain, offset = self._compensate(frame)

        med = float(np.median(comp[::2, ::2]))
        mad = float(np.median(np.abs(comp[::2, ::2] - med))) * 1.4826 + 1e-3
        z_frame = (comp - med) / mad

        tophat = cv2.morphologyEx(comp, cv2.MORPH_TOPHAT, self._k_top)
        static, z_scene, scene_regions = self._static_hotspots(comp, z_frame, tophat, mad)
        if self._baseline is None:
            self._baseline = np.zeros_like(comp)
        if self._baseline_n < self.p.scene_baseline_frames:
            self._baseline = np.maximum(self._baseline, np.where(static, z_scene, 0))
            self._baseline_n += 1

        if self._mu is None:
            self._mu, self._var = comp.copy(), np.full_like(comp, mad * mad)
        assert self._var is not None
        z_bg = (comp - self._mu) / np.sqrt(self._var + 1e-3)
        moving = (z_bg > self.p.z_motion) & (z_scene > 1.0) if self._n >= self.p.bg_warmup else np.zeros_like(static)

        mask = (static | moving).astype(np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, self._k_open)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, self._k_close)

        shock = bool(mask.mean() > self.p.max_area_frac or self._agc_jump)
        blobs: list[Blob] = []
        if not shock:
            blobs = self._blobs(mask, z_scene, moving, sc)

        blobs = merge_blobs(blobs, self.p.contain_frac, self.p.merge_gap_px)

        a = self.p.bg_alpha
        upd = (mask == 0) | shock
        d = comp - self._mu
        self._mu = np.where(upd, self._mu + a * d, self._mu)
        self._var = np.where(upd, (1 - a) * self._var + a * d * d, self._var)
        self._n += 1
        self._fg = cv2.dilate(mask, self._k_close) > 0 if not shock else self._fg
        stats = {"median": med, "mad": mad, "fg_frac": float(mask.mean()), "scene_regions": scene_regions}
        stats["background_changed_fraction"] = float(np.mean(np.abs(d) > max(5.0, 2 * mad)))
        if motion is not None:
            stats.update(motion.stats)
            if motion.transform is None:
                motion.unstable |= stats["background_changed_fraction"] > 0.6 and stats["changed_fraction"] > 0.4 and stats["changed_tiles"] >= 0.5
        self._last_unstable = motion.unstable if motion else False
        return FrameResult(
            blobs, gain, offset, bool(shock), stats, cam_shift, cam_dxdy, motion.unstable if motion else False, motion.transform if motion else None
        )

    def _blobs(self, mask: np.ndarray, z_scene: np.ndarray, moving: np.ndarray, sc: float) -> list[Blob]:
        n, lab, st, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        keep = np.flatnonzero(st[:, cv2.CC_STAT_AREA] >= self._min_area)
        keep = keep[keep > 0]
        if keep.size == 0:
            return []
        inside = lab > 0
        ids = cast(NDArray[np.int32], lab)[inside]
        z = z_scene[inside]
        assert self._baseline is not None
        base = self._baseline[inside]
        area = np.maximum(st[:, cv2.CC_STAT_AREA], 1).astype(np.float64)
        peak = np.full(n, -np.inf)
        np.maximum.at(peak, ids, z)
        mean_z = np.bincount(ids, weights=z, minlength=n) / area
        motion_frac = np.bincount(ids, weights=moving[inside], minlength=n) / area
        covered = np.bincount(ids, weights=base > 0, minlength=n)
        base_mean = np.bincount(ids, weights=base, minlength=n) / np.maximum(covered, 1)
        baseline = (covered / area > 0.7) & (mean_z <= 1.25 * base_mean)
        inv = 1.0 / sc
        return [
            Blob(
                int(st[i, 0] * inv),
                int(st[i, 1] * inv),
                round(st[i, 2] * inv),
                round(st[i, 3] * inv),
                int(st[i, 4] * inv * inv),
                float(peak[i]),
                float(mean_z[i]),
                float(motion_frac[i]),
                "warm_moving" if motion_frac[i] > 0.3 else "hotspot",
                bool(baseline[i]),
            )
            for i in keep
        ]

    def _static_hotspots(self, comp: np.ndarray, z_frame: np.ndarray, tophat: np.ndarray, mad: float) -> tuple[np.ndarray, np.ndarray, int]:
        p = self.p
        seed = (z_frame > p.z_static) & (tophat / mad > p.tophat_z)
        if not seed.any():
            return np.zeros_like(seed), z_frame, 0
        labels, kept, areas = _seeded_components(z_frame > p.z_grow, seed)
        max_area = p.max_area_frac * seed.size
        static = np.isin(labels, kept[areas <= max_area])
        scenes = kept[areas > max_area]
        if scenes.size == 0:
            return static, z_frame, 0
        z_scene = z_frame.copy()
        for scene_id in scenes:
            region = labels == scene_id
            values = comp[region]
            med_r = float(np.median(values))
            mad_r = max(float(np.median(np.abs(values - med_r))) * 1.4826, mad)
            z_scene[region] = (values - med_r) / mad_r
            seed_r = region & (z_scene > p.z_static) & (tophat / mad_r > p.tophat_z)
            if seed_r.any():
                labels_r, kept_r, _ = _seeded_components(region & (z_scene > p.z_grow), seed_r)
                static |= np.isin(labels_r, kept_r)
        return static, z_scene, int(scenes.size)


def _seeded_components(grow: np.ndarray, seed: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    _, labels, stats, _ = cv2.connectedComponentsWithStats(grow.astype(np.uint8), connectivity=8)
    kept = np.unique(labels[seed & grow])
    kept = kept[kept > 0]
    return labels, kept, stats[kept, cv2.CC_STAT_AREA]


def merge_blobs(blobs: list[Blob], contain_frac: float, gap_px: int) -> list[Blob]:
    items = list(blobs)
    while len(items) > 1:
        box = np.array([(b.x, b.y, b.x + b.w, b.y + b.h) for b in items], dtype=np.int64)
        x0, y0, x1, y1 = (box[:, k] for k in range(4))
        dx = np.maximum(0, np.maximum(x0[:, None], x0[None]) - np.minimum(x1[:, None], x1[None]))
        dy = np.maximum(0, np.maximum(y0[:, None], y0[None]) - np.minimum(y1[:, None], y1[None]))
        ix = np.maximum(0, np.minimum(x1[:, None], x1[None]) - np.maximum(x0[:, None], x0[None]))
        iy = np.maximum(0, np.minimum(y1[:, None], y1[None]) - np.maximum(y0[:, None], y0[None]))
        area = (x1 - x0) * (y1 - y0)
        nested = ix * iy / np.maximum(np.minimum(area[:, None], area[None]), 1) >= contain_frac
        linked = np.triu((np.maximum(dx, dy) <= gap_px) | nested, 1)
        if not linked.any():
            break
        root = list(range(len(items)))
        for i, j in zip(*np.nonzero(linked), strict=True):
            a, b = _find(root, int(i)), _find(root, int(j))
            if a != b:
                root[max(a, b)] = min(a, b)
        groups: dict[int, list[Blob]] = {}
        for index, blob in enumerate(items):
            groups.setdefault(_find(root, index), []).append(blob)
        items = [_union(group) for _, group in sorted(groups.items())]
    return items


def _find(root: list[int], i: int) -> int:
    while root[i] != i:
        root[i] = root[root[i]]
        i = root[i]
    return i


def _union(group: list[Blob]) -> Blob:
    if len(group) == 1:
        return group[0]
    x0, y0 = min(b.x for b in group), min(b.y for b in group)
    x1, y1 = max(b.x + b.w for b in group), max(b.y + b.h for b in group)
    area = sum(b.area for b in group)
    mf = sum(b.motion_frac * b.area for b in group) / max(area, 1)
    return Blob(
        x0,
        y0,
        x1 - x0,
        y1 - y0,
        area,
        max(b.peak_z for b in group),
        sum(b.mean_z * b.area for b in group) / max(area, 1),
        mf,
        "warm_moving" if mf > 0.3 else "hotspot",
        all(b.scene_baseline for b in group),
    )
