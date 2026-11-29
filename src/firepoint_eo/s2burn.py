from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import TypedDict

import numpy as np
from affine import Affine
from numpy.typing import NDArray
from pyproj import Transformer
from rasterio import features
from rasterio.io import MemoryFile
from shapely.geometry import mapping, shape
from shapely.ops import unary_union

from .cache import DiskCache
from .cdse import CATALOG_URL, PROCESS_URL, CdseClient, OfflineCacheMiss
from .change import remove_small
from .geo import reproject
from .pipeline import Grid, make_grid

log = logging.getLogger(__name__)

EVALSCRIPT = """//VERSION=3
function setup() {
  return {input: [{bands: ["B04", "B8A", "B11", "B12", "SCL", "dataMask"], units: ["REFLECTANCE","REFLECTANCE","REFLECTANCE","REFLECTANCE","DN","DN"]}],
          output: {bands: 6, sampleType: "FLOAT32"}};
}
function evaluatePixel(s) { return [s.B04, s.B8A, s.B11, s.B12, s.SCL, s.dataMask]; }
"""
CLEAR_SCL = (4, 5, 6, 7)
SEVERITY = [(0.66, "high"), (0.44, "moderate-high"), (0.27, "moderate-low"), (0.10, "low")]


@dataclass
class S2Scene:
    scene_id: str
    acquired: datetime
    cloud_cover: float


class SceneRaster(TypedDict):
    nbr: NDArray[np.float32]
    nhi: NDArray[np.float32]
    b12: NDArray[np.float32]
    b8a: NDArray[np.float32]
    valid: NDArray[np.bool_]
    clear: NDArray[np.bool_]
    fire_ok: NDArray[np.bool_]
    water: NDArray[np.bool_]
    transform: Affine


@dataclass(frozen=True)
class BurnParams:
    dnbr_threshold: float = 0.27
    min_pixels: int = 3
    min_clear: float = 0.5
    nhi_b12_floor: float = 0.15
    max_cloud_cover: float = 80.0
    confirm_radius_m: float = 300.0
    fire_days_after: int = 3
    keep_unconfirmed: bool = False


def search_s2(client: CdseClient, bbox, start: datetime, end: datetime, max_cc: float) -> list[S2Scene]:
    body = {
        "collections": ["sentinel-2-l2a"],
        "bbox": list(bbox),
        "limit": 100,
        "datetime": f"{start:%Y-%m-%dT%H:%M:%SZ}/{end:%Y-%m-%dT%H:%M:%SZ}",
        "filter": f"eo:cloud_cover < {max_cc}",
        "filter-lang": "cql2-text",
    }
    key = client.cache.key("catalog-s2", body)
    feats = client.cache.get_json(key)
    if feats is None:
        if client.offline:
            raise OfflineCacheMiss("S2 catalog not cached")
        feats, b = [], dict(body)
        for _ in range(20):
            page = json.loads(client._post(CATALOG_URL, b, "application/geo+json"))
            feats += page.get("features", [])
            nxt = (page.get("context") or {}).get("next")
            if nxt is None:
                break
            b = {**body, "next": nxt}
        client.cache.put_json(key, feats, {"source": CATALOG_URL, "request": body})
    scenes: dict[str, S2Scene] = {}
    for f in feats:
        p = f.get("properties", {})
        t = datetime.fromisoformat(p["datetime"].replace("Z", "+00:00"))
        day = t.strftime("%Y-%m-%d")
        cc = float(p.get("eo:cloud_cover", 100))
        if day not in scenes or cc < scenes[day].cloud_cover:
            scenes[day] = S2Scene(f.get("id", "?"), t, cc)
    return sorted(scenes.values(), key=lambda s: s.acquired)


def fetch(client: CdseClient, grid: Grid, scene: S2Scene) -> SceneRaster:
    t0, t1 = scene.acquired - timedelta(minutes=30), scene.acquired + timedelta(minutes=30)
    payload = {
        "input": {
            "bounds": {"bbox": list(grid.bbox_utm), "properties": {"crs": f"http://www.opengis.net/def/crs/EPSG/0/{grid.epsg}"}},
            "data": [{"type": "sentinel-2-l2a", "dataFilter": {"timeRange": {"from": f"{t0:%Y-%m-%dT%H:%M:%SZ}", "to": f"{t1:%Y-%m-%dT%H:%M:%SZ}"}}}],
        },
        "output": {"width": grid.width, "height": grid.height, "responses": [{"identifier": "default", "format": {"type": "image/tiff"}}]},
        "evalscript": EVALSCRIPT,
    }
    key = client.cache.key("s2-swir", payload)
    raw = client.cache.get_bytes(key)
    if raw is None:
        if client.offline:
            raise OfflineCacheMiss(f"S2 {scene.scene_id} not cached")
        raw = client._post(PROCESS_URL, payload, "image/tiff")
        client.cache.put_bytes(key, raw, {"source": PROCESS_URL, "scene": scene.scene_id})
    with MemoryFile(raw) as mf, mf.open() as ds:
        a = ds.read().astype(np.float32)
        tr = ds.transform
    _b04, b8a, b11, b12, scl, dm = a
    valid = dm > 0
    clear = valid & np.isin(scl.astype(np.int16), CLEAR_SCL)
    with np.errstate(all="ignore"):
        nbr = (b8a - b12) / (b8a + b12)
        nhi = (b12 - b11) / (b12 + b11)
    return {
        "nbr": np.where(clear, nbr, np.nan),
        "nhi": nhi,
        "b12": b12,
        "b8a": b8a,
        "valid": valid,
        "clear": clear,
        "fire_ok": valid & ~np.isin(scl.astype(np.int16), (9, 10, 11)),
        "water": scl.astype(np.int16) == 6,
        "transform": tr,
    }


def run_burn(
    bbox,
    event: datetime,
    out_dir: Path,
    cache: DiskCache,
    offline: bool = False,
    pre_days: int = 60,
    post_days: int = 25,
    params: BurnParams = BurnParams(),
    thermal_points: list[tuple[float, float, float]] | None = None,
) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    client = CdseClient(cache, offline=offline)
    grid = make_grid(bbox, 20.0)
    scenes = search_s2(client, bbox, event - timedelta(days=pre_days), event + timedelta(days=post_days), params.max_cloud_cover)

    pre: list[tuple[S2Scene, SceneRaster]] = []
    post: list[tuple[S2Scene, SceneRaster]] = []
    log_rows, fires, tr = [], [], None
    persistent = None
    hot_post = []
    for s in scenes:
        d = fetch(client, grid, s)
        tr = d["transform"]
        clear_frac = float(d["clear"].sum() / max(int(d["valid"].sum()), 1))
        row: dict[str, str | float | bool | None] = {
            "scene": s.scene_id,
            "date": s.acquired.isoformat(),
            "tile_cloud_cover": s.cloud_cover,
            "aoi_clear": round(clear_frac, 3),
        }
        hot = d["fire_ok"] & (d["nhi"] > 0) & (d["b12"] > d["b8a"]) & (d["b12"] > params.nhi_b12_floor) & ~d["water"]
        if s.acquired < event:
            persistent = hot if persistent is None else (persistent | hot)
        else:
            hot_post.append((s, hot, row))
        if clear_frac >= params.min_clear:
            (pre if s.acquired < event else post).append((s, d))
            row["used"] = True
        log_rows.append(row)

    from scipy import ndimage as _nd

    pers = _nd.binary_dilation(persistent, iterations=1) if persistent is not None else None
    for s, hot, row in hot_post:
        if s.acquired > event + timedelta(days=params.fire_days_after):
            row["active_fire_px"] = None
            continue
        if pers is not None:
            row["persistent_hot_px_removed"] = int((hot & pers).sum())
            hot = hot & ~pers
        hot = remove_small(hot, 2)
        row["active_fire_px"] = int(hot.sum())
        if hot.any():
            fires.append((s, hot))

    manifest: dict[str, object] = {
        "aoi_bbox_wgs84": list(bbox),
        "event_utc": event.isoformat(),
        "grid": {"epsg": grid.epsg, "w": grid.width, "h": grid.height, "res_m": 20},
        "scenes": log_rows,
        "params": params.__dict__,
        "data_source": "Copernicus Sentinel-2 L2A (CDSE Sentinel Hub)",
    }
    feats = []
    if pre and post:
        post = post[:2]
        with np.errstate(all="ignore"):
            nbr_pre = np.nanmedian(np.stack([d["nbr"] for _, d in pre]), axis=0)
            nbr_post = np.nanmedian(np.stack([d["nbr"] for _, d in post]), axis=0)
        dnbr = nbr_pre - nbr_post
        water = np.any(np.stack([d["water"] for _, d in pre + post]), axis=0)
        burned = remove_small(np.nan_to_num(dnbr) >= params.dnbr_threshold, params.min_pixels) & ~water
        evidence = _evidence_mask(burned.shape, tr, grid.epsg, [h for _, h in fires], thermal_points or [], params.confirm_radius_m)
        scars = _polygons(burned, dnbr, tr, grid.epsg, "burn_scar")
        labels_conf = _confirmed_labels(burned, evidence)
        for i, f in enumerate(scars, 1):
            f["properties"]["confirmed_by_thermal"] = i in labels_conf
        manifest["burn_scars_total"] = len(scars)
        manifest["burn_scars_confirmed"] = sum(f["properties"]["confirmed_by_thermal"] for f in scars)
        feats += [f for f in scars if f["properties"]["confirmed_by_thermal"] or params.keep_unconfirmed]
        manifest.update(
            {
                "pre_scenes": [s.acquired.date().isoformat() for s, _ in pre],
                "post_scenes": [s.acquired.date().isoformat() for s, _ in post],
                "burned_px": int(burned.sum()),
                "dnbr_p99": float(np.nanpercentile(dnbr, 99)) if np.isfinite(dnbr).any() else None,
            }
        )
    else:
        manifest["note"] = f"no clear pair: {len(pre)} clear pre, {len(post)} clear post (optical needs cloud-free days)"
    for s, hot in fires:
        for f in _polygons(hot, hot.astype(np.float32), tr, grid.epsg, "active_fire"):
            f["properties"]["date"] = s.acquired.isoformat()
            feats.append(f)
    manifest["features"] = len(feats)
    (out_dir / "s2_burn.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}, indent=1))
    (out_dir / "s2_manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


def _evidence_mask(shape_, transform, epsg, fire_masks, points, radius_m) -> np.ndarray:
    from scipy import ndimage

    ev = np.zeros(shape_, dtype=bool)
    for m in fire_masks:
        ev |= m
    if points:
        fwd = Transformer.from_crs(4326, epsg, always_xy=True).transform
        inv = ~transform
        for lon, lat, r in points:
            col, row = inv * fwd(lon, lat)
            rr = max(r / abs(transform.a), 1)
            y, x = np.ogrid[: shape_[0], : shape_[1]]
            ev |= (x - col) ** 2 + (y - row) ** 2 <= rr * rr
    if radius_m > 0 and ev.any():
        ev = ndimage.distance_transform_edt(~ev) * abs(transform.a) <= radius_m
    return ev


def _confirmed_labels(mask: np.ndarray, evidence: np.ndarray) -> set[int]:
    from scipy import ndimage

    labels, _ = ndimage.label(mask, structure=np.ones((3, 3), dtype=bool))
    return set(int(v) for v in np.unique(labels[evidence & mask]) if v > 0)


def _polygons(mask: np.ndarray, value: np.ndarray, transform, epsg: int, kind: str) -> list[dict]:
    if not mask.any():
        return []
    from scipy import ndimage

    labels, _n = ndimage.label(mask, structure=np.ones((3, 3), dtype=bool))
    parts: dict[int, list] = {}
    for geom, v in features.shapes(labels.astype(np.int32), mask=labels > 0, transform=transform, connectivity=8):
        parts.setdefault(int(v), []).append(shape(geom))
    px_area = abs(transform.a * transform.e)
    out = []
    for lab, polys in sorted(parts.items()):
        sel = labels == lab
        g = reproject(unary_union(polys), epsg, 4326)
        mean = float(np.nanmean(value[sel]))
        props = {
            "kind": kind,
            "area_m2": float(sel.sum() * px_area),
            "centroid": [round(g.centroid.x, 6), round(g.centroid.y, 6)],
            "position_uncertainty_m": 30,
        }
        if kind == "burn_scar":
            props["mean_dnbr"] = round(mean, 3)
            props["severity"] = next((name for thr, name in SEVERITY if mean >= thr), "unburned")
        out.append({"type": "Feature", "geometry": mapping(g), "properties": props})
    return out
