from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import rasterio
from rasterio.io import MemoryFile

from .cache import DiskCache
from .cdse import PROCESS_URL, CdseClient, OfflineCacheMiss
from .pipeline import make_grid
from .roadraster import grid_transform, rasterize_roads, road_components, robust_context
from .roads import RoadNetwork
from .s2burn import S2Scene, search_s2

log = logging.getLogger(__name__)

EVALSCRIPT = """//VERSION=3
function setup() {
  return {input: [{bands: ["B02", "B03", "B04", "B08", "B11", "B12", "SCL", "dataMask"],
                   units: ["REFLECTANCE","REFLECTANCE","REFLECTANCE","REFLECTANCE","REFLECTANCE","REFLECTANCE","DN","DN"]}],
          output: {bands: 8, sampleType: "FLOAT32"}};
}
function evaluatePixel(s) { return [s.B02, s.B03, s.B04, s.B08, s.B11, s.B12, s.SCL, s.dataMask]; }
"""
ROAD_CLEAR_SCL = (4, 5, 7)


@dataclass(frozen=True)
class RoadChangeParams:
    max_pre: int = 6
    max_post: int = 2
    min_pre: int = 2
    min_clear_road: float = 0.5
    sigma_floor: float = 0.01
    sigma_rel: float = 0.05
    z_abs: float = 3.0
    z_context: float = 4.0
    min_pixels: int = 2
    max_pre_ndvi: float = 0.45
    max_cloud_cover: float = 80.0
    confidence_cap: float = 0.5


@dataclass
class Look:
    scene: S2Scene
    refl: np.ndarray
    clear: np.ndarray


def fetch_look(client: CdseClient, grid, scene: S2Scene) -> Look:
    t0, t1 = scene.acquired - timedelta(minutes=30), scene.acquired + timedelta(minutes=30)
    payload = {
        "input": {
            "bounds": {"bbox": list(grid.bbox_utm), "properties": {"crs": f"http://www.opengis.net/def/crs/EPSG/0/{grid.epsg}"}},
            "data": [{"type": "sentinel-2-l2a", "dataFilter": {"timeRange": {"from": f"{t0:%Y-%m-%dT%H:%M:%SZ}", "to": f"{t1:%Y-%m-%dT%H:%M:%SZ}"}}}],
        },
        "output": {"width": grid.width, "height": grid.height, "responses": [{"identifier": "default", "format": {"type": "image/tiff"}}]},
        "evalscript": EVALSCRIPT,
    }
    key = client.cache.key("s2-road", payload)
    raw = client.cache.get_bytes(key)
    if raw is None:
        if client.offline:
            raise OfflineCacheMiss(f"S2 10 m {scene.scene_id} not cached")
        raw = client._post(PROCESS_URL, payload, "image/tiff")
        client.cache.put_bytes(key, raw, {"source": PROCESS_URL, "scene": scene.scene_id})
    with MemoryFile(raw) as mf, mf.open() as ds:
        a = ds.read().astype(np.float32)
    refl, scl, dm = a[:6], a[6].astype(np.int16), a[7]
    clear = (dm > 0) & np.isin(scl, ROAD_CLEAR_SCL)
    refl = np.where(clear[None], refl, np.nan)
    return Look(scene, refl, clear)


def change_score(pre: np.ndarray, post: np.ndarray, p: RoadChangeParams) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    with np.errstate(all="ignore"):
        med = np.nanmedian(pre, axis=0)
        mad = 1.4826 * np.nanmedian(np.abs(pre - med[None]), axis=0)
        sigma = np.fmax(mad, p.sigma_floor + p.sigma_rel * np.abs(med))
        post_med = np.nanmedian(post, axis=0)
        z = (post_med - med) / sigma
        score = np.sqrt(np.nanmean(z * z, axis=0))
        n_pre = np.sum(np.all(np.isfinite(pre), axis=1), axis=0)
        ok = (n_pre >= p.min_pre) & np.all(np.isfinite(post_med), axis=0)
        ndvi_pre = (med[3] - med[2]) / (med[3] + med[2])
        ok &= ~(ndvi_pre > p.max_pre_ndvi)
        brightness = np.nanmean(post_med[:3] - med[:3], axis=0)
    score = np.where(ok, score, np.nan).astype(np.float32)
    return score, ok, brightness.astype(np.float32)


def detect(pre: np.ndarray, post: np.ndarray, road_labels: np.ndarray, transform, epsg: int, p: RoadChangeParams):
    score, ok, brightness = change_score(pre, post, p)
    valid = ok & (road_labels > 0)
    context = robust_context(score, valid)
    flag = valid & (np.nan_to_num(score) >= p.z_abs) & (np.nan_to_num(context) >= p.z_context)
    comps = road_components(flag, road_labels, context, transform, epsg, p.min_pixels, extras={"brightness": brightness})
    return comps, score, context, brightness, int(valid.sum())


def _road_clear(look: Look, road: np.ndarray) -> float:
    n = int(road.sum())
    return float((look.clear & road).sum() / n) if n else 0.0


def run_road_change(
    bbox,
    event: datetime,
    out_dir: Path,
    cache: DiskCache,
    net: RoadNetwork,
    offline: bool = False,
    pre_days: int = 60,
    post_days: int = 25,
    params: RoadChangeParams = RoadChangeParams(),
) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    client = CdseClient(cache, offline=offline)
    grid = make_grid(bbox, 10.0)
    if grid.epsg != net.epsg:
        raise ValueError(f"road network EPSG:{net.epsg} differs from S2 grid EPSG:{grid.epsg}")
    transform = grid_transform(grid.bbox_utm, 10.0)
    road_labels = rasterize_roads(net, (grid.height, grid.width), transform)
    road = road_labels > 0
    scenes = search_s2(client, bbox, event - timedelta(days=pre_days), event + timedelta(days=post_days), params.max_cloud_cover)

    rows: list[dict] = []
    pre: list[Look] = []
    post: list[Look] = []
    for s in sorted((s for s in scenes if s.acquired < event), key=lambda s: s.acquired, reverse=True):
        if len(pre) >= params.max_pre:
            break
        look = fetch_look(client, grid, s)
        frac = _road_clear(look, road)
        rows.append({"scene": s.scene_id, "date": s.acquired.isoformat(), "role": "pre", "road_clear": round(frac, 3), "used": frac >= params.min_clear_road})
        if frac >= params.min_clear_road:
            pre.append(look)
    for s in sorted((s for s in scenes if s.acquired >= event), key=lambda s: s.acquired):
        if len(post) >= params.max_post:
            break
        look = fetch_look(client, grid, s)
        frac = _road_clear(look, road)
        rows.append({"scene": s.scene_id, "date": s.acquired.isoformat(), "role": "post", "road_clear": round(frac, 3), "used": frac >= params.min_clear_road})
        if frac >= params.min_clear_road:
            post.append(look)
    pre.sort(key=lambda lk: lk.scene.acquired)

    manifest: dict = {
        "data_source": "Copernicus Sentinel-2 L2A 10 m (CDSE Sentinel Hub), OpenStreetMap road network",
        "event_utc": event.isoformat(),
        "grid": {"epsg": grid.epsg, "w": grid.width, "h": grid.height, "res_m": 10},
        "road_pixels": int(road.sum()),
        "scenes": rows,
        "params": asdict(params),
        "pre_scenes": [lk.scene.scene_id for lk in pre],
        "post_scenes": [lk.scene.scene_id for lk in post],
        "post_dates": [lk.scene.acquired.isoformat() for lk in post],
    }
    feats: list[dict] = []
    if len(pre) >= params.min_pre and post:
        pre_stack = np.stack([lk.refl for lk in pre])
        post_stack = np.stack([lk.refl for lk in post])
        comps, _, context, _, n_valid = detect(pre_stack, post_stack, road_labels, transform, grid.epsg, params)
        manifest["valid_road_pixels"] = n_valid
        manifest["components"] = len(comps)
        for c in comps:
            sel_bright = c.extras.get("brightness")
            feats.append(
                {
                    "type": "Feature",
                    "geometry": c.geometry,
                    "properties": {
                        "kind": "road_surface_change",
                        "centroid": list(c.centroid),
                        "area_m2": c.area_m2,
                        "n_pixels": c.n_pixels,
                        "peak_context_z": round(c.peak, 2),
                        "mean_context_z": round(c.mean, 2),
                        "segment_index": c.segment,
                        "segment_indices": list(c.segments),
                        "segment_id": net.segments[c.segment].segment_id,
                        "brightness_change": None if sel_bright is None else round(sel_bright, 4),
                        "position_uncertainty_m": 15,
                    },
                }
            )
        manifest["placebo"] = _placebo(pre_stack, len(post), road_labels, transform, grid.epsg, params, len(comps))
        _write_tif(out_dir / "road_change_z.tif", context, grid, transform)
    else:
        manifest["note"] = f"no usable pair: {len(pre)} clear pre (need {params.min_pre}), {len(post)} clear post on the road network"
    (out_dir / "road_change.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}, indent=1))
    (out_dir / "s2_roads_manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


def _placebo(pre: np.ndarray, n_post: int, road_labels: np.ndarray, transform, epsg: int, p: RoadChangeParams, n_real: int) -> dict:
    if pre.shape[0] < p.min_pre + n_post:
        return {"status": "skipped", "reason": f"needs >= {p.min_pre + n_post} clear pre scenes, have {pre.shape[0]}"}
    comps, *_ = detect(pre[:-n_post], pre[-n_post:], road_labels, transform, epsg, p)
    n_fake = len(comps)
    ratio = n_real / n_fake if n_fake else None
    return {"status": "ok", "components_placebo": n_fake, "components_real": n_real, "real_to_placebo": None if ratio is None else round(ratio, 2)}


def _write_tif(path: Path, arr: np.ndarray, grid, transform) -> None:
    profile = dict(
        driver="GTiff",
        width=grid.width,
        height=grid.height,
        count=1,
        crs=f"EPSG:{grid.epsg}",
        transform=transform,
        compress="deflate",
        dtype="float32",
        nodata=np.nan,
    )
    with rasterio.open(path, "w", **profile) as ds:
        ds.write(arr.astype(np.float32), 1)
