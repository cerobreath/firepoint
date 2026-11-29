from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from affine import Affine
from rasterio import features
from shapely import STRtree
from shapely.geometry import Point, mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from .geo import reproject
from .sites import Site


@dataclass(frozen=True)
class PriorityParams:
    proximity_decay_m: float = 400.0
    search_radius_m: float = 2000.0
    proximity_gain: float = 3.0


@dataclass
class Zone:
    zone_id: int
    geom_utm: BaseGeometry
    n_pixels: int
    area_m2: float
    mean_db: float
    peak_db: float
    direction: str
    max_abs_z: float
    nearest_site: Site | None = None
    nearest_site_m: float | None = None
    priority: float = 0.0
    rank: int = 0
    tracks_agree: int | None = None
    tracks_total: int | None = None
    confidence: float = 1.0


def vectorize(labels: np.ndarray, delta_db: np.ndarray, zscore: np.ndarray, transform: Affine) -> list[Zone]:
    if labels.max() == 0:
        return []
    pixel_area = abs(transform.a * transform.e)
    parts: dict[int, list] = {}
    for geom, value in features.shapes(labels, mask=labels > 0, transform=transform, connectivity=8):
        parts.setdefault(int(value), []).append(shape(geom))

    idx = labels.ravel()
    d = np.nan_to_num(delta_db.ravel())
    z = np.nan_to_num(np.abs(zscore.ravel()))
    n = np.bincount(idx)
    sum_d = np.bincount(idx, weights=d)

    zones = []
    for zid, polys in sorted(parts.items()):
        sel = idx == zid
        dz = d[sel]
        peak = float(dz[np.argmax(np.abs(dz))])
        mean = float(sum_d[zid] / n[zid])
        zones.append(
            Zone(
                zone_id=zid,
                geom_utm=unary_union(polys),
                n_pixels=int(n[zid]),
                area_m2=float(n[zid] * pixel_area),
                mean_db=mean,
                peak_db=peak,
                direction="decrease" if mean < 0 else "increase",
                max_abs_z=float(z[sel].max()),
            )
        )
    return zones


def prioritise(zones: list[Zone], sites_utm: list[tuple[Site, Point]], params: PriorityParams = PriorityParams()) -> list[Zone]:
    tree = STRtree([p for _, p in sites_utm]) if sites_utm else None
    for z in zones:
        severity = abs(z.mean_db)
        size = math.log1p(z.area_m2 / 100.0)
        boost = 0.0
        if tree is not None:
            for i in tree.query(z.geom_utm.buffer(params.search_radius_m)):
                site, pt = sites_utm[int(i)]
                dist = float(z.geom_utm.distance(pt))
                if dist > params.search_radius_m:
                    continue
                b = site.weight * math.exp(-dist / params.proximity_decay_m)
                if b > boost:
                    boost = b
                    z.nearest_site, z.nearest_site_m = site, dist
        z.priority = severity * size * (1.0 + params.proximity_gain * boost) * z.confidence

    top = max((z.priority for z in zones), default=0.0)
    for z in zones:
        z.priority = round(100.0 * z.priority / top, 1) if top > 0 else 0.0
    zones.sort(key=lambda z: z.priority, reverse=True)
    for i, z in enumerate(zones, 1):
        z.rank = i
    return zones


def to_geojson(zones: list[Zone], utm_epsg: int) -> dict:
    feats = []
    for z in zones:
        g = reproject(z.geom_utm, utm_epsg, 4326)
        c = g.centroid
        feats.append(
            {
                "type": "Feature",
                "geometry": mapping(g),
                "properties": {
                    "zone_id": z.zone_id,
                    "rank": z.rank,
                    "priority": z.priority,
                    "area_m2": round(z.area_m2, 1),
                    "n_pixels": z.n_pixels,
                    "mean_db": round(z.mean_db, 2),
                    "peak_db": round(z.peak_db, 2),
                    "max_abs_z": round(z.max_abs_z, 2),
                    "direction": z.direction,
                    "centroid": [round(c.x, 6), round(c.y, 6)],
                    "nearest_site": z.nearest_site.name if z.nearest_site else None,
                    "nearest_site_kind": z.nearest_site.kind if z.nearest_site else None,
                    "nearest_site_m": round(z.nearest_site_m, 1) if z.nearest_site_m is not None else None,
                    "position_uncertainty_m": 20,
                    "tracks_agree": z.tracks_agree,
                    "tracks_total": z.tracks_total,
                },
            }
        )
    return {"type": "FeatureCollection", "features": feats}
