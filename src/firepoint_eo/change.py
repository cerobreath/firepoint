from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy import ndimage

EPS = 1e-6
S1_IW_GRDH_ENL = 4.4


@dataclass(frozen=True)
class ChangeParams:
    lee_window: int = 5
    enl: float = S1_IW_GRDH_ENL
    min_abs_db: float = 3.0
    z_threshold: float = 3.0
    max_reference_std_db: float = 2.5
    water_db: float = -18.0
    min_pixels: int = 6
    closing_iterations: int = 1


@dataclass
class ChangeResult:
    delta_db: np.ndarray
    zscore: np.ndarray
    mask: np.ndarray
    labels: np.ndarray
    valid: np.ndarray
    stable: np.ndarray
    not_water: np.ndarray
    reference_vv_db: np.ndarray
    stats: dict = field(default_factory=dict)
    point_z: np.ndarray | None = None


def to_db(linear: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        return 10.0 * np.log10(np.maximum(linear, EPS))


def lee_filter(img: np.ndarray, window: int = 5, enl: float = S1_IW_GRDH_ENL) -> np.ndarray:
    if window < 3 or window % 2 == 0:
        raise ValueError("lee window must be an odd integer >= 3")
    nan = ~np.isfinite(img)
    filled = np.where(nan, 0.0, img).astype(np.float64)
    weight = (~nan).astype(np.float64)

    count = ndimage.uniform_filter(weight, window, mode="reflect")
    count = np.maximum(count, EPS)
    mean = ndimage.uniform_filter(filled, window, mode="reflect") / count
    sq_mean = ndimage.uniform_filter(filled * filled, window, mode="reflect") / count
    var = np.maximum(sq_mean - mean * mean, 0.0)

    cu2 = 1.0 / enl
    ci2 = var / np.maximum(mean * mean, EPS)
    w = np.clip(1.0 - cu2 / np.maximum(ci2, EPS), 0.0, 1.0)
    out = mean + w * (filled - mean)
    out[nan] = np.nan
    return out.astype(np.float32)


def robust_z(values: np.ndarray, valid: np.ndarray) -> tuple[np.ndarray, float, float]:
    sample = values[valid & np.isfinite(values)]
    if sample.size < 10:
        return np.zeros_like(values), 0.0, 1.0
    med = float(np.median(sample))
    mad = float(np.median(np.abs(sample - med)))
    scale = max(1.4826 * mad, 1e-3)
    return (values - med) / scale, med, scale


def remove_small(mask: np.ndarray, min_pixels: int) -> np.ndarray:
    labels, n = ndimage.label(mask, structure=np.ones((3, 3), dtype=bool))
    if n == 0:
        return mask & False
    sizes = np.bincount(labels.ravel())
    keep = sizes >= min_pixels
    keep[0] = False
    return keep[labels]


def detect_change(
    before_vv: np.ndarray,
    before_vh: np.ndarray,
    after_vv: np.ndarray,
    after_vh: np.ndarray,
    params: ChangeParams = ChangeParams(),
) -> ChangeResult:
    before_vv = np.asarray(before_vv, dtype=np.float32)
    before_vh = np.asarray(before_vh, dtype=np.float32)
    if before_vv.ndim != 3 or before_vv.shape != before_vh.shape:
        raise ValueError("before stacks must be (T, H, W) and equal shape for VV and VH")
    after_vv = np.asarray(after_vv, dtype=np.float32)
    after_vh = np.asarray(after_vh, dtype=np.float32)
    if after_vv.ndim == 2:
        after_vv, after_vh = after_vv[None], after_vh[None]
    if after_vv.shape[1:] != before_vv.shape[1:]:
        raise ValueError("after and before rasters must share the grid")

    f = lambda a: lee_filter(a, params.lee_window, params.enl)
    bvv = np.stack([f(a) for a in before_vv])
    bvh = np.stack([f(a) for a in before_vh])
    avv = np.nanmedian(np.stack([f(a) for a in after_vv]), axis=0)
    avh = np.nanmedian(np.stack([f(a) for a in after_vh]), axis=0)

    with np.errstate(all="ignore"):
        ref_vv = np.nanmedian(bvv, axis=0)
        ref_vh = np.nanmedian(bvh, axis=0)
        ref_vv_db = to_db(ref_vv)
        n_before = before_vv.shape[0]
        if n_before >= 3:
            ref_std = np.fmax(np.nanstd(to_db(bvv), axis=0), np.nanstd(to_db(bvh), axis=0))
        else:
            ref_std = np.zeros_like(ref_vv_db)

        d_vv = to_db(avv) - ref_vv_db
        d_vh = to_db(avh) - to_db(ref_vh)

    full = (np.sum(np.isfinite(before_vv), axis=0) >= min(3, before_vv.shape[0])) & np.any(np.isfinite(after_vv), axis=0)
    valid = full & np.isfinite(d_vv) & np.isfinite(d_vh) & (ref_vv > 0) & (avv > 0)

    if valid.sum() > 100:
        d_vv = d_vv - np.median(d_vv[valid])
        d_vh = d_vh - np.median(d_vh[valid])
    use_vh = np.abs(d_vh) > np.abs(d_vv)
    delta = np.where(use_vh, d_vh, d_vv).astype(np.float32)
    delta[~valid] = np.nan

    z, z_med, z_scale = robust_z(delta, valid)
    stable = ref_std <= params.max_reference_std_db
    water = ref_vv_db <= params.water_db
    if params.lee_window > 1:
        water = ndimage.binary_dilation(water, structure=np.ones((3, 3)), iterations=params.lee_window // 2 + 1)
    not_water = ~water

    raw = valid & stable & not_water & (np.abs(delta) >= params.min_abs_db) & (np.abs(z) >= params.z_threshold)
    cleaned = remove_small(raw, params.min_pixels)
    if params.closing_iterations > 0:
        cleaned = ndimage.binary_closing(cleaned, structure=np.ones((3, 3)), iterations=params.closing_iterations)
        cleaned &= valid
    labels, n = ndimage.label(cleaned, structure=np.ones((3, 3), dtype=bool))

    n_valid = int(valid.sum())
    stats = {
        "n_before": int(n_before),
        "n_after": int(after_vv.shape[0]),
        "valid_pixels": n_valid,
        "stable_fraction": float((stable & valid).sum() / max(n_valid, 1)),
        "water_fraction": float((~not_water & valid).sum() / max(n_valid, 1)),
        "raw_pixels": int(raw.sum()),
        "changed_pixels": int(cleaned.sum()),
        "changed_fraction": float(cleaned.sum() / max(n_valid, 1)),
        "zones": int(n),
        "delta_median_db": z_med,
        "delta_robust_sigma_db": z_scale,
        "stability_gate_active": n_before >= 3,
    }
    return ChangeResult(
        delta_db=delta,
        zscore=z.astype(np.float32),
        mask=cleaned,
        labels=labels.astype(np.int32),
        valid=valid,
        stable=stable,
        not_water=not_water,
        reference_vv_db=ref_vv_db.astype(np.float32),
        stats=stats,
    )
