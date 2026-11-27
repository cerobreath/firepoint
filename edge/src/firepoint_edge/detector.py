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
    z_motion: float = 4.0
    min_area: int = 40
    max_area_frac: float = 0.25
    open_k: int = 3
    close_k: int = 7
    contain_frac: float = 0.6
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


class ThermalDetector:
    def __init__(self, params: DetectorParams = DetectorParams()):
        self.p = params
        self._ref: np.ndarray | None = None
        self._mu: np.ndarray | None = None
        self._var: np.ndarray | None = None
        self._n = 0
        sc = params.proc_scale
        odd = lambda k: max(3, round(k * sc) | 1)
        self._k_open = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (odd(params.open_k), odd(params.open_k)))
        self._k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (odd(params.close_k), odd(params.close_k)))
        self._k_top = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (odd(params.tophat_k), odd(params.tophat_k)))
        self._min_area = max(4, int(params.min_area * sc * sc))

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
        comp, gain, offset = self._compensate(frame)

        med = float(np.median(comp[::2, ::2]))
        mad = float(np.median(np.abs(comp[::2, ::2] - med))) * 1.4826 + 1e-3
        z_frame = (comp - med) / mad

        top = cv2.morphologyEx(comp, cv2.MORPH_TOPHAT, self._k_top) / mad
        static = (z_frame > self.p.z_static) & (top > self.p.tophat_z)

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

        blobs = _drop_contained(blobs, self.p.contain_frac)

        a = self.p.bg_alpha
        upd = (mask == 0) | shock
        d = comp - self._mu
        self._mu = np.where(upd, self._mu + a * d, self._mu)
        self._var = np.where(upd, (1 - a) * self._var + a * d * d, self._var)
        self._n += 1
        return FrameResult(blobs, gain, offset, bool(shock), {"median": med, "mad": mad, "fg_frac": float(mask.mean())})


def _drop_contained(blobs: list[Blob], frac: float) -> list[Blob]:
    keep = []
    order = sorted(blobs, key=lambda b: -b.w * b.h)
    for b in order:
        inside = False
        for big in keep:
            ix = max(0, min(b.x + b.w, big.x + big.w) - max(b.x, big.x))
            iy = max(0, min(b.y + b.h, big.y + big.h) - max(b.y, big.y))
            if ix * iy >= frac * b.w * b.h:
                big.peak_z = max(big.peak_z, b.peak_z)
                big.motion_frac = max(big.motion_frac, b.motion_frac)
                inside = True
                break
        if not inside:
            keep.append(b)
    return keep
