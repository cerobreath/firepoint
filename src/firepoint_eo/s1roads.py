from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio

from .contract import Evidence, EvidenceKind, Sensor
from .roadraster import RoadComponent, rasterize_roads, road_components
from .roads import RoadNetwork


@dataclass(frozen=True)
class S1RoadParams:
    z_threshold: float = 3.3
    min_pixels: int = 2
    confidence_cap: float = 0.35


def components(run_dir: Path, net: RoadNetwork, p: S1RoadParams = S1RoadParams()) -> list[RoadComponent]:
    with rasterio.open(run_dir / "point_z.tif") as ds:
        z = np.abs(ds.read(1).astype(np.float32))
        transform = ds.transform
        epsg = ds.crs.to_epsg()
    if epsg != net.epsg:
        raise ValueError(f"S1 grid EPSG:{epsg} differs from road network EPSG:{net.epsg}")
    labels = rasterize_roads(net, z.shape, transform)
    flag = np.nan_to_num(z) >= p.z_threshold
    return road_components(flag, labels, z, transform, epsg, p.min_pixels)


def confidence(peak_z: float, p: S1RoadParams) -> float:
    strength = 1.0 - math.exp(-max(peak_z - p.z_threshold, 0.0) / 1.5)
    return round(min(p.confidence_cap, max(0.05, p.confidence_cap * strength)), 3)


def s1_road_evidence(run_dir: Path, net: RoadNetwork, p: S1RoadParams = S1RoadParams()) -> list[Evidence]:
    m = json.loads((run_dir / "manifest.json").read_text())
    post = m.get("post_event_scenes", [])
    observed = post[0]["acquired"] if post else m["event_utc"]
    scene_ids = tuple(s["scene_id"] for s in post)
    out = []
    for c in components(run_dir, net, p):
        seg = net.segments[c.segment]
        out.append(
            Evidence(
                kind=EvidenceKind.BACKSCATTER_CHANGE,
                sensor=Sensor.S1,
                observed_at=observed,
                geometry=c.geometry,
                centroid=c.centroid,
                position_uncertainty_m=20.0,
                confidence=confidence(c.peak, p),
                magnitude=round(c.peak, 2),
                magnitude_unit="z",
                area_m2=c.area_m2,
                scene_ids=scene_ids,
                attrs={
                    "scope": "road",
                    "segment_id": seg.segment_id,
                    "road": seg.label,
                    "n_pixels": c.n_pixels,
                    "test": f"unsmoothed PWTT z >= {p.z_threshold} on >= {p.min_pixels} connected road pixels",
                    "method": m.get("stats", {}).get("method", "logratio"),
                    "track": m.get("track"),
                },
            )
        )
    return out
