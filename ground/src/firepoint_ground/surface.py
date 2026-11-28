from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass

import h3
import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import mapping, shape

from firepoint_eo.contract import Evidence


@dataclass(frozen=True)
class SurfaceParams:
    res: int = 10
    sigma_min_m: float = 15.0
    truncate_sigma: float = 3.0
    min_p: float = 0.005
    max_cells_per_evidence: int = 20_000


@dataclass(frozen=True)
class Cell:
    h3: str
    p: float
    per_sensor: dict[str, float]


def _utm(lon: float, lat: float) -> int:
    return (32600 if lat >= 0 else 32700) + int((lon + 180) // 6) + 1


def evidence_mass(ev: Evidence, params: SurfaceParams) -> dict[str, float]:
    lon, lat = ev.centroid
    epsg = _utm(lon, lat)
    fwd = Transformer.from_crs(4326, epsg, always_xy=True).transform
    inv = Transformer.from_crs(epsg, 4326, always_xy=True).transform
    sigma = max(ev.position_uncertainty_m / 2.0, params.sigma_min_m)

    foot = shapely.transform(shape(ev.geometry), lambda xy: np.column_stack(fwd(xy[:, 0], xy[:, 1])))
    if not foot.is_valid:
        foot = shapely.make_valid(foot)
    reach = shapely.transform(foot.buffer(params.truncate_sigma * sigma), lambda xy: np.column_stack(inv(xy[:, 0], xy[:, 1])))

    cells = set(h3.geo_to_cells(mapping(reach), params.res)) if not reach.is_empty else set()
    cells |= set(h3.grid_disk(h3.latlng_to_cell(lat, lon, params.res), 1))
    if len(cells) > params.max_cells_per_evidence:
        raise ValueError(f"evidence {ev.evidence_id} covers {len(cells)} cells at res {params.res}; lower the resolution")

    ids = sorted(cells)
    latlng = np.array([h3.cell_to_latlng(c) for c in ids])
    xs, ys = fwd(latlng[:, 1], latlng[:, 0])
    d = shapely.distance(foot, shapely.points(np.column_stack([xs, ys])))
    w = np.exp(-0.5 * (np.asarray(d) / sigma) ** 2)
    total = float(w.sum())
    if total <= 0:
        return {}
    return {c: float(v / total) for c, v in zip(ids, w, strict=True) if v > 0}


def compute(evidence: list[Evidence], params: SurfaceParams = SurfaceParams()) -> list[Cell]:
    q: dict[str, dict[str, float]] = defaultdict(dict)
    for ev in evidence:
        s = str(ev.sensor)
        for cell, m in evidence_mass(ev, params).items():
            v = ev.confidence * m
            if v > q[cell].get(s, 0.0):
                q[cell][s] = v
    out = []
    for cell, per in q.items():
        p = 1.0 - math.prod(1.0 - v for v in per.values())
        if p >= params.min_p:
            out.append(Cell(cell, round(p, 6), {k: round(v, 6) for k, v in sorted(per.items())}))
    out.sort(key=lambda c: (-c.p, c.h3))
    return out


def cell_polygon_wkt(cell: str) -> str:
    ring = [(lng, lat) for lat, lng in h3.cell_to_boundary(cell)]
    ring.append(ring[0])
    return "POLYGON((" + ", ".join(f"{x:.7f} {y:.7f}" for x, y in ring) + "))"


def cell_area_m2(res: int) -> float:
    return h3.average_hexagon_area(res, unit="m^2")
