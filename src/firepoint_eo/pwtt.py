from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage, stats

from .change import lee_filter

EPS = 1e-6


@dataclass(frozen=True)
class PwttParams:
    lee_window: int = 3
    enl: float = 5.0
    min_pre: int = 3
    threshold: float = 3.3
    scales_m: tuple[float, ...] = (50.0, 100.0, 150.0)
    pixel_m: float = 10.0


@dataclass
class TrackStack:
    track: str
    pre_vv: np.ndarray
    pre_vh: np.ndarray
    post_vv: np.ndarray
    post_vh: np.ndarray


def _log_lee(stack: np.ndarray, p: PwttParams) -> np.ndarray:
    return np.log(np.maximum(np.stack([lee_filter(a, p.lee_window, p.enl) for a in stack]), EPS))


def welch_t(pre: np.ndarray, post: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    n1 = np.sum(np.isfinite(pre), axis=0).astype(np.float64)
    n2 = np.sum(np.isfinite(post), axis=0).astype(np.float64)
    with np.errstate(all="ignore"):
        m1, m2 = np.nanmean(pre, axis=0), np.nanmean(post, axis=0)
        v1 = np.nanvar(pre, axis=0, ddof=1)
        v2 = np.nanvar(post, axis=0, ddof=1) if post.shape[0] >= 2 else v1
        v2 = np.where(n2 >= 2, v2, v1)
        a, b = v1 / n1, v2 / np.maximum(n2, 1)
        se = np.sqrt(a + b)
        t = np.abs(m2 - m1) / np.maximum(se, EPS)
        df = (a + b) ** 2 / (a**2 / np.maximum(n1 - 1, 1) + b**2 / np.maximum(n2 - 1, 1))
        df = np.where(n2 >= 2, df, n1 - 1)
    bad = (n1 < 2) | (n2 < 1) | ~np.isfinite(t) | ~np.isfinite(df)
    t[bad] = np.nan
    df[bad] = np.nan
    return t.astype(np.float32), df.astype(np.float32)


def t_to_z(t: np.ndarray, df: np.ndarray) -> np.ndarray:
    ok = np.isfinite(t) & np.isfinite(df)
    z = np.full(t.shape, np.nan, dtype=np.float64)
    p = stats.t.sf(t[ok].astype(np.float64), df[ok].astype(np.float64))
    z[ok] = stats.norm.isf(np.clip(p, 1e-300, 0.5))
    return z.astype(np.float32)


def stouffer(ts: list[np.ndarray], dfs: list[np.ndarray]) -> np.ndarray:
    num = np.zeros_like(ts[0], dtype=np.float64)
    den = np.zeros_like(ts[0], dtype=np.float64)
    for t, df in zip(ts, dfs, strict=True):
        ok = np.isfinite(t) & np.isfinite(df)
        num += np.where(ok, np.sqrt(np.where(ok, df, 0)) * np.where(ok, t, 0), 0)
        den += np.where(ok, df, 0)
    with np.errstate(all="ignore"):
        z = num / np.sqrt(den)
    z[den == 0] = np.nan
    return z.astype(np.float32)


def _disk(radius_px: float) -> np.ndarray:
    r = max(round(radius_px), 1)
    y, x = np.ogrid[-r : r + 1, -r : r + 1]
    k = (x * x + y * y <= r * r).astype(np.float64)
    return k / k.sum()


def multiscale(z: np.ndarray, p: PwttParams) -> np.ndarray:
    valid = np.isfinite(z)
    filled = np.where(valid, z, 0.0)
    layers = [filled]
    for s in p.scales_m:
        k = _disk(s / p.pixel_m)
        num = ndimage.convolve(filled, k, mode="nearest")
        den = ndimage.convolve(valid.astype(np.float64), k, mode="nearest")
        layers.append(num / np.maximum(den, EPS))
    out = np.mean(layers, axis=0).astype(np.float32)
    out[~valid] = np.nan
    return out


def pwtt(tracks: list[TrackStack], p: PwttParams = PwttParams()) -> dict:
    usable = [tr for tr in tracks if tr.pre_vv.shape[0] >= p.min_pre and tr.post_vv.shape[0] >= 1]
    if not usable:
        raise ValueError(f"PWTT needs at least one track with >= {p.min_pre} pre and >= 1 post scenes")
    t_vv, df_vv, t_vh, df_vh, per_track, track_z = [], [], [], [], {}, {}
    for tr in usable:
        a, da = welch_t(_log_lee(tr.pre_vv, p), _log_lee(tr.post_vv, p))
        b, db = welch_t(_log_lee(tr.pre_vh, p), _log_lee(tr.post_vh, p))
        a, b = t_to_z(a, da), t_to_z(b, db)
        t_vv.append(a)
        df_vv.append(da)
        t_vh.append(b)
        df_vh.append(db)
        per_track[tr.track] = {"n_pre": int(tr.pre_vv.shape[0]), "n_post": int(tr.post_vv.shape[0]), "z_median": float(np.nanmedian(np.fmax(a, b)))}
        track_z[tr.track] = np.fmax(a, b)
    z = np.fmax(stouffer(t_vv, df_vv), stouffer(t_vh, df_vh))
    zs = multiscale(z, p)
    return {"t_raw": z, "t_smooth": zs, "mask": np.nan_to_num(zs) > p.threshold, "per_track": per_track, "track_z": track_z}
