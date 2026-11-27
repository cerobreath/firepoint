from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np


@dataclass(frozen=True)
class DetectorParams:
    ref_alpha: float = 0.02
    bg_alpha: float = 0.03
    bg_warmup: int = 15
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
    cam_shift_px: float = 3.0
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


class ThermalDetector:
    def __init__(self, params: DetectorParams = DetectorParams()):
        self.p = params
        self._ref: np.ndarray | None = None
        self._mu: np.ndarray | None = None
        self._var: np.ndarray | None = None
        self._n = 0
        self._prev: np.ndarray | None = None
        self._win: np.ndarray | None = None
        sc = params.proc_scale
        odd = lambda k: max(3, round(k * sc) | 1)
        self._k_open = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (odd(params.open_k), odd(params.open_k)))
        self._k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (odd(params.close_k), odd(params.close_k)))
        self._k_top = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (odd(params.tophat_k), odd(params.tophat_k)))
        self._min_area = max(4, int(params.min_area * sc * sc))

    def reset_background(self) -> None:
        self._mu = self._var = None
        self._n = 0

    def reset(self) -> None:
        self._ref = self._mu = self._var = None
        self._n = 0

    def _compensate(self, f: np.ndarray) -> tuple[np.ndarray, float, float]:
        sample = f[::4, ::4].ravel()
        cur = np.percentile(sample, (10, 50, 90)).astype(np.float64)
        if self._ref is None:
            self._ref = cur.copy()
        a, b = np.polyfit(cur, self._ref, 1) if np.ptp(cur) > 1e-3 else (1.0, float(self._ref[1] - cur[1]))
        a = float(np.clip(a, 0.25, 4.0))
        comp = f.astype(np.float32) * a + float(b)
        self._ref = (1 - self.p.ref_alpha) * self._ref + self.p.ref_alpha * cur
        return comp, a, float(b)

    def process(self, frame: np.ndarray) -> FrameResult:
        if frame.ndim == 3:
            frame = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        sc = self.p.proc_scale
        if sc != 1.0:
            frame = cv2.resize(frame, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA)
        cur = frame.astype(np.float32)
        if self._win is None or self._win.shape != cur.shape:
            self._win = cv2.createHanningWindow(cur.shape[::-1], cv2.CV_32F)
            self._prev = None
        cam_shift = 0.0
        if self._prev is not None:
            (dx, dy), _resp = cv2.phaseCorrelate(self._prev, cur, self._win)
            cam_shift = float(np.hypot(dx, dy)) / sc
        self._prev = cur
        comp, gain, offset = self._compensate(frame)

        med = float(np.median(comp[::2, ::2]))
        mad = float(np.median(np.abs(comp[::2, ::2] - med))) * 1.4826 + 1e-3
        z_frame = (comp - med) / mad

        top = cv2.morphologyEx(comp, cv2.MORPH_TOPHAT, self._k_top) / mad
        seed = (z_frame > self.p.z_static) & (top > self.p.tophat_z)
        static = np.zeros_like(seed)
        if seed.any():
            grow = (z_frame > self.p.z_grow).astype(np.uint8)
            _, glab = cv2.connectedComponents(grow, connectivity=8)
            keep = np.unique(glab[seed])
            static = np.isin(glab, keep[keep > 0])

        if self._mu is None:
            self._mu, self._var = comp.copy(), np.full_like(comp, mad * mad)
        z_bg = (comp - self._mu) / np.sqrt(self._var + 1e-3)
        moving = (z_bg > self.p.z_motion) & (z_frame > 1.0) if self._n >= self.p.bg_warmup else np.zeros_like(static)

        mask = (static | moving).astype(np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, self._k_open)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, self._k_close)

        shock = mask.mean() > self.p.max_area_frac
        blobs: list[Blob] = []
        if not shock:
            n, lab, st, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
            for i in range(1, n):
                x, y, w, h, area = (int(v) for v in st[i])
                if area < self._min_area:
                    continue
                sel = lab[y : y + h, x : x + w] == i
                zz = z_frame[y : y + h, x : x + w][sel]
                mf = float(moving[y : y + h, x : x + w][sel].mean())
                inv = 1.0 / sc
                blobs.append(
                    Blob(
                        int(x * inv),
                        int(y * inv),
                        round(w * inv),
                        round(h * inv),
                        int(area * inv * inv),
                        float(zz.max()),
                        float(zz.mean()),
                        mf,
                        "warm_moving" if mf > 0.3 else "hotspot",
                    )
                )

        blobs = merge_blobs(blobs, self.p.contain_frac, self.p.merge_gap_px)

        a = self.p.bg_alpha
        upd = (mask == 0) | shock
        d = comp - self._mu
        self._mu = np.where(upd, self._mu + a * d, self._mu)
        self._var = np.where(upd, (1 - a) * self._var + a * d * d, self._var)
        self._n += 1
        return FrameResult(blobs, gain, offset, bool(shock), {"median": med, "mad": mad, "fg_frac": float(mask.mean())}, cam_shift)


def _gap(a: Blob, b: Blob) -> float:
    dx = max(0, max(a.x, b.x) - min(a.x + a.w, b.x + b.w))
    dy = max(0, max(a.y, b.y) - min(a.y + a.h, b.y + b.h))
    return max(dx, dy)


def _inside_frac(a: Blob, b: Blob) -> float:
    ix = max(0, min(a.x + a.w, b.x + b.w) - max(a.x, b.x))
    iy = max(0, min(a.y + a.h, b.y + b.h) - max(a.y, b.y))
    return ix * iy / max(min(a.w * a.h, b.w * b.h), 1)


def merge_blobs(blobs: list[Blob], contain_frac: float, gap_px: int) -> list[Blob]:
    items = list(blobs)
    changed = True
    while changed and len(items) > 1:
        changed = False
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a, b = items[i], items[j]
                if _gap(a, b) <= gap_px or _inside_frac(a, b) >= contain_frac:
                    x0, y0 = min(a.x, b.x), min(a.y, b.y)
                    x1, y1 = max(a.x + a.w, b.x + b.w), max(a.y + a.h, b.y + b.h)
                    area = a.area + b.area
                    mf = (a.motion_frac * a.area + b.motion_frac * b.area) / max(area, 1)
                    items[i] = Blob(
                        x0,
                        y0,
                        x1 - x0,
                        y1 - y0,
                        area,
                        max(a.peak_z, b.peak_z),
                        (a.mean_z * a.area + b.mean_z * b.area) / max(area, 1),
                        mf,
                        "warm_moving" if mf > 0.3 else "hotspot",
                    )
                    del items[j]
                    changed = True
                    break
            if changed:
                break
    return items
