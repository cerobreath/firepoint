from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from affine import Affine
from rasterio import features
from scipy import ndimage
from shapely.geometry import mapping, shape
from shapely.ops import unary_union

from .change import remove_small
from .geo import reproject
from .roads import RoadNetwork


def grid_transform(bbox_utm: tuple[float, float, float, float], res: float) -> Affine:
    return Affine(res, 0.0, bbox_utm[0], 0.0, -res, bbox_utm[3])


def rasterize_roads(net: RoadNetwork, shape_hw: tuple[int, int], transform: Affine, only: set[int] | None = None) -> np.ndarray:
    shapes = [(seg.line_utm.buffer(seg.half_width_m, cap_style="flat"), idx + 1) for idx, seg in enumerate(net.segments) if only is None or idx in only]
    if not shapes:
        return np.zeros(shape_hw, dtype=np.int32)
    return features.rasterize(shapes, out_shape=shape_hw, transform=transform, fill=0, all_touched=True, dtype="int32")


@dataclass
class RoadComponent:
    geometry: dict
    centroid: tuple[float, float]
    n_pixels: int
    area_m2: float
    peak: float
    mean: float
    segment: int
    segments: tuple[int, ...]
    extras: dict[str, float] = field(default_factory=dict)


def road_components(
    flag: np.ndarray,
    road_labels: np.ndarray,
    value: np.ndarray,
    transform: Affine,
    epsg: int,
    min_pixels: int,
    extras: dict[str, np.ndarray] | None = None,
) -> list[RoadComponent]:
    mask = remove_small(flag & (road_labels > 0), min_pixels)
    if not mask.any():
        return []
    labels, _ = ndimage.label(mask, structure=np.ones((3, 3), dtype=bool))
    parts: dict[int, list] = {}
    for geom, v in features.shapes(labels.astype(np.int32), mask=labels > 0, transform=transform, connectivity=8):
        parts.setdefault(int(v), []).append(shape(geom))
    px_area = abs(transform.a * transform.e)
    out = []
    for lab, polys in sorted(parts.items()):
        sel = labels == lab
        segs, counts = np.unique(road_labels[sel], return_counts=True)
        order = np.argsort(-counts)
        segs_sorted = tuple(int(segs[i]) - 1 for i in order if segs[i] > 0)
        g = reproject(unary_union(polys), epsg, 4326)
        vals = value[sel]
        out.append(
            RoadComponent(
                geometry=mapping(g),
                centroid=(round(g.centroid.x, 6), round(g.centroid.y, 6)),
                n_pixels=int(sel.sum()),
                area_m2=float(sel.sum() * px_area),
                peak=float(np.nanmax(vals)),
                mean=float(np.nanmean(vals)),
                segment=segs_sorted[0],
                segments=segs_sorted,
                extras={name: float(np.nanmean(arr[sel])) for name, arr in (extras or {}).items() if np.isfinite(arr[sel]).any()},
            )
        )
    return out


def robust_context(score: np.ndarray, valid: np.ndarray) -> np.ndarray:
    vals = score[valid & np.isfinite(score)]
    if vals.size < 20:
        return np.full(score.shape, np.nan, dtype=np.float32)
    med = float(np.median(vals))
    spread = 1.4826 * float(np.median(np.abs(vals - med)))
    with np.errstate(all="ignore"):
        out = (score - med) / max(spread, 1e-6)
    out[~valid] = np.nan
    return out.astype(np.float32)
