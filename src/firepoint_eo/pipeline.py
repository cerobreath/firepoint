from __future__ import annotations

import json
import logging
import math
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import rasterio
from affine import Affine
from pyproj import Transformer
from rasterio.io import MemoryFile
from scipy import ndimage
from shapely.geometry import Point

from . import __version__
from .cache import DiskCache
from .cdse import CdseClient, S1Scene
from .change import ChangeParams, ChangeResult, detect_change, remove_small, to_db
from .pwtt import PwttParams, TrackStack, pwtt
from .sites import Site, fetch_osm, load_designated
from .zones import PriorityParams, Zone, prioritise, to_geojson, vectorize

log = logging.getLogger(__name__)

MAX_PIXELS_PER_SIDE = 2500


class SelectionError(RuntimeError):
    pass


@dataclass
class RunConfig:
    bbox: tuple[float, float, float, float]
    event: datetime
    out_dir: Path
    cache_dir: Path
    before_days: int = 48
    after_days: int = 12
    min_before: int = 3
    max_before: int = 6
    max_after: int = 2
    orbit: str | None = None
    min_coverage: float = 0.95
    resolution_m: float = 10.0
    designated_sites: Path | None = None
    use_osm: bool = True
    offline: bool = False
    method: str = "logratio"
    change: ChangeParams = field(default_factory=ChangeParams)
    pwtt: PwttParams = field(default_factory=PwttParams)
    agree_z: float = 2.0
    min_scene_valid: float = 0.98
    fetch_workers: int = 4
    priority: PriorityParams = field(default_factory=PriorityParams)


@dataclass
class Grid:
    epsg: int
    bbox_utm: tuple[float, float, float, float]
    width: int
    height: int


def utm_epsg(lon: float, lat: float) -> int:
    zone = math.floor((lon + 180) / 6) + 1
    return (32600 if lat >= 0 else 32700) + zone


def make_grid(bbox: tuple[float, float, float, float], res: float) -> Grid:
    w, s, e, n = bbox
    if not (w < e and s < n):
        raise ValueError("bbox must be min_lon,min_lat,max_lon,max_lat")
    epsg = utm_epsg((w + e) / 2, (s + n) / 2)
    fwd = Transformer.from_crs(4326, epsg, always_xy=True).transform
    xs, ys = zip(*(fwd(x, y) for x, y in ((w, s), (w, n), (e, s), (e, n))), strict=True)
    minx, miny = math.floor(min(xs) / res) * res, math.floor(min(ys) / res) * res
    maxx, maxy = math.ceil(max(xs) / res) * res, math.ceil(max(ys) / res) * res
    width, height = round((maxx - minx) / res), round((maxy - miny) / res)
    if max(width, height) > MAX_PIXELS_PER_SIDE:
        raise ValueError(f"AOI is {width}x{height} px at {res} m; max {MAX_PIXELS_PER_SIDE} per side. Shrink the bbox.")
    return Grid(epsg, (minx, miny, maxx, maxy), width, height)


def select_scenes(
    scenes: list[S1Scene],
    event: datetime,
    min_before: int,
    max_before: int,
    max_after: int,
    orbit: str | None,
    min_coverage: float = 0.0,
) -> tuple[str, list[S1Scene], list[S1Scene]]:
    tracks: dict[str, list[S1Scene]] = {}
    for s in scenes:
        if orbit and s.orbit_state != orbit:
            continue
        if s.coverage < min_coverage:
            continue
        tracks.setdefault(s.track_key, []).append(s)

    candidates = []
    for key, items in tracks.items():
        before = [s for s in items if s.acquired < event][-max_before:]
        after = [s for s in items if s.acquired >= event][:max_after]
        if len(before) >= min_before and after:
            candidates.append((len(before), -after[0].acquired.timestamp(), key, before, after))
    if not candidates:
        summary = {k: (sum(s.acquired < event for s in v), sum(s.acquired >= event for s in v)) for k, v in tracks.items()}
        raise SelectionError(
            f"no track with >= {min_before} reference and >= 1 post-event scene at >= {min_coverage:.0%} AOI coverage; "
            f"(before, after) per track: {summary}. Shrink the AOI or lower --min-coverage."
        )
    candidates.sort(reverse=True)
    _, _, key, before, after = candidates[0]
    return key, before, after


def select_tracks(
    scenes: list[S1Scene], event: datetime, min_before: int, max_before: int, max_after: int, min_coverage: float
) -> list[tuple[str, list[S1Scene], list[S1Scene]]]:
    tracks: dict[str, list[S1Scene]] = {}
    for s in scenes:
        if s.coverage >= min_coverage:
            tracks.setdefault(s.track_key, []).append(s)
    out = []
    for key, items in sorted(tracks.items()):
        before = [s for s in items if s.acquired < event][-max_before:]
        after = [s for s in items if s.acquired >= event][:max_after]
        if len(before) >= min_before and after:
            out.append((key, before, after))
    if not out:
        raise SelectionError(f"no track with >= {min_before} reference and >= 1 post-event scene at >= {min_coverage:.0%} coverage")
    return out


def read_s1_tiff(raw: bytes, grid: Grid) -> tuple[np.ndarray, np.ndarray, Affine]:
    with MemoryFile(raw) as mf, mf.open() as ds:
        vv, vh, mask = ds.read(1).astype(np.float32), ds.read(2).astype(np.float32), ds.read(3)
        transform = ds.transform
    if vv.shape != (grid.height, grid.width):
        raise RuntimeError(f"unexpected raster shape {vv.shape}, grid is {(grid.height, grid.width)}")
    bad = (mask == 0) | ~np.isfinite(vv) | ~np.isfinite(vh) | (vv <= 0) | (vh <= 0)
    vv[bad] = np.nan
    vh[bad] = np.nan
    return vv, vh, transform


def run(cfg: RunConfig) -> dict:
    t_start = time.monotonic()
    cfg.out_dir.mkdir(parents=True, exist_ok=True)
    cache = DiskCache(cfg.cache_dir)
    client = CdseClient(cache, offline=cfg.offline)
    grid = make_grid(cfg.bbox, cfg.resolution_m)
    log.info("grid EPSG:%d %dx%d px", grid.epsg, grid.width, grid.height)

    scenes = client.search_s1(cfg.bbox, cfg.event - timedelta(days=cfg.before_days), cfg.event + timedelta(days=cfg.after_days))

    rejected: list[dict] = []

    def load(group: list[S1Scene]):
        vvs, vhs, kept, tr = [], [], [], None
        with ThreadPoolExecutor(max_workers=cfg.fetch_workers) as pool:
            raws = list(pool.map(lambda sc: client.fetch_s1_gamma0(grid.bbox_utm, grid.epsg, sc, cfg.resolution_m), group))
        for s, raw in zip(group, raws, strict=True):
            vv, vh, tr = read_s1_tiff(raw, grid)
            frac = float(np.isfinite(vv).mean())
            if frac < cfg.min_scene_valid:
                log.warning("QC drop %s %s: only %.1f%% of AOI valid", s.track_key, s.acquired.date(), 100 * frac)
                rejected.append({**s.as_dict(), "valid_fraction": round(frac, 3)})
                continue
            vvs.append(vv)
            vhs.append(vh)
            kept.append(s)
        if not vvs:
            return None, None, tr, kept
        return np.stack(vvs), np.stack(vhs), tr, kept

    track_z: dict[str, np.ndarray] = {}
    if cfg.method == "pwtt":
        selected = select_tracks(scenes, cfg.event, cfg.min_before, cfg.max_before, cfg.max_after, cfg.min_coverage)
        stacks, transform, used = [], None, []
        for key, b, a in selected:
            bvv, bvh, transform, b_ok = load(b)
            avv, avh, _, a_ok = load(a)
            log.info("track %s: %d/%d reference, %d/%d post-event after QC", key, len(b_ok), len(b), len(a_ok), len(a))
            if len(b_ok) < cfg.min_before or not a_ok:
                log.warning("track %s dropped after QC", key)
                continue
            stacks.append(TrackStack(key, bvv, bvh, avv, avh))
            used.append((key, b_ok, a_ok))
        if not stacks:
            raise SelectionError("no track left after scene QC")
        result, track_z = _pwtt_result(stacks, cfg)
        track = "+".join(k for k, _, _ in used)
        before = sorted((s for _, b, _ in used for s in b), key=lambda s: s.acquired)
        after = sorted((s for _, _, a in used for s in a), key=lambda s: s.acquired)
    else:
        track, before, after = select_scenes(scenes, cfg.event, cfg.min_before, cfg.max_before, cfg.max_after, cfg.orbit, cfg.min_coverage)
        log.info("track %s: %d reference, %d post-event", track, len(before), len(after))
        bvv, bvh, transform, before = load(before)
        avv, avh, _, after = load(after)
        if len(before) < cfg.min_before or not after:
            raise SelectionError(f"track {track} has too few scenes after QC ({len(before)} ref, {len(after)} post)")
        result = detect_change(bvv, bvh, avv, avh, cfg.change)

    assert transform is not None
    zones = vectorize(result.labels, result.delta_db, result.zscore, transform)
    if track_z:
        for z in zones:
            sel = result.labels == z.zone_id
            agree = sum(1 for tz in track_z.values() if np.nanmedian(tz[sel]) >= cfg.agree_z)
            z.tracks_agree, z.tracks_total = agree, len(track_z)
            z.confidence = agree / len(track_z)

    sites = load_designated(cfg.designated_sites) if cfg.designated_sites else []
    if cfg.use_osm:
        sites += fetch_osm(_expand(cfg.bbox, cfg.priority.search_radius_m), cache, offline=cfg.offline)
    fwd = Transformer.from_crs(4326, grid.epsg, always_xy=True).transform
    sites_utm = [(s, Point(*fwd(s.lon, s.lat))) for s in sites]
    zones = prioritise(zones, sites_utm, cfg.priority)

    manifest = _write_outputs(cfg, grid, transform, track, before, after, result, zones, sites, time.monotonic() - t_start)
    manifest["qc_rejected_scenes"] = rejected
    (cfg.out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


def _pwtt_result(stacks: list[TrackStack], cfg: RunConfig) -> tuple[ChangeResult, dict[str, np.ndarray]]:
    r = pwtt(stacks, cfg.pwtt)
    full = np.ones(stacks[0].pre_vv.shape[1:], dtype=bool)
    d_vv, d_vh, ref = [], [], []
    for st in stacks:
        full &= (np.sum(np.isfinite(st.pre_vv), axis=0) >= cfg.min_before) & np.any(np.isfinite(st.post_vv), axis=0)
        with np.errstate(all="ignore"):
            r_vv = np.nanmedian(st.pre_vv, axis=0)
            ref.append(to_db(r_vv))
            d_vv.append(to_db(np.nanmedian(st.post_vv, axis=0)) - to_db(r_vv))
            d_vh.append(to_db(np.nanmedian(st.post_vh, axis=0)) - to_db(np.nanmedian(st.pre_vh, axis=0)))
    with np.errstate(all="ignore"):
        dvv, dvh = np.nanmean(d_vv, axis=0), np.nanmean(d_vh, axis=0)
        ref_vv_db = np.nanmean(ref, axis=0)
    delta = np.where(np.abs(dvh) > np.abs(dvv), dvh, dvv).astype(np.float32)

    water = ref_vv_db <= cfg.change.water_db
    water = ndimage.binary_dilation(water, structure=np.ones((3, 3)), iterations=cfg.pwtt.lee_window // 2 + 1)
    valid = full & ~water & np.isfinite(r["t_smooth"])
    mask = remove_small(r["mask"] & valid, cfg.change.min_pixels)
    labels, n = ndimage.label(mask, structure=np.ones((3, 3), dtype=bool))
    delta[~valid] = np.nan
    n_valid = int(valid.sum())
    stats = {
        "method": "pwtt",
        "tracks": r["per_track"],
        "valid_pixels": n_valid,
        "changed_pixels": int(mask.sum()),
        "changed_fraction": float(mask.sum() / max(n_valid, 1)),
        "zones": int(n),
        "t_smooth_p99": float(np.nanpercentile(r["t_smooth"][valid], 99)) if n_valid else None,
        "threshold": cfg.pwtt.threshold,
    }
    res = ChangeResult(
        delta_db=delta,
        zscore=np.where(valid, r["t_smooth"], np.nan).astype(np.float32),
        mask=mask,
        labels=labels.astype(np.int32),
        valid=valid,
        stable=np.ones_like(valid),
        not_water=~water,
        reference_vv_db=ref_vv_db.astype(np.float32),
        stats=stats,
        point_z=np.where(valid, r["t_raw"], np.nan).astype(np.float32),
    )
    return res, r["track_z"]


def _expand(bbox, metres: float):
    w, s, e, n = bbox
    dlat = metres / 111_320.0
    dlon = metres / (111_320.0 * max(math.cos(math.radians((s + n) / 2)), 0.1))
    return (w - dlon, s - dlat, e + dlon, n + dlat)


def _write_outputs(cfg, grid, transform, track, before, after, result: ChangeResult, zones: list[Zone], sites: list[Site], elapsed: float) -> dict:
    out = cfg.out_dir
    profile = dict(driver="GTiff", width=grid.width, height=grid.height, count=1, crs=f"EPSG:{grid.epsg}", transform=transform, compress="deflate", tiled=True)
    with rasterio.open(out / "delta_db.tif", "w", dtype="float32", nodata=np.nan, **profile) as ds:
        ds.write(result.delta_db, 1)
    with rasterio.open(out / "zones.tif", "w", dtype="int32", nodata=0, **profile) as ds:
        ds.write(result.labels, 1)
    point_z = result.point_z if result.point_z is not None else result.zscore
    with rasterio.open(out / "point_z.tif", "w", dtype="float32", nodata=np.nan, **profile) as ds:
        ds.write(point_z.astype(np.float32), 1)

    (out / "zones.geojson").write_text(json.dumps(to_geojson(zones, grid.epsg), indent=1))
    (out / "sites.geojson").write_text(json.dumps(_sites_geojson(sites), indent=1))

    manifest = {
        "tool": f"firepoint-eo {__version__}",
        "generated": datetime.now(UTC).isoformat(),
        "elapsed_s": round(elapsed, 2),
        "data_source": "Copernicus Sentinel-1 GRD IW (CDSE Sentinel Hub), gamma0 terrain-flattened, Copernicus DEM GLO-30",
        "aoi_bbox_wgs84": list(cfg.bbox),
        "grid": asdict(grid),
        "event_utc": cfg.event.isoformat(),
        "track": track,
        "reference_scenes": [s.as_dict() for s in before],
        "post_event_scenes": [s.as_dict() for s in after],
        "params": {"change": asdict(cfg.change), "priority": asdict(cfg.priority)},
        "stats": result.stats,
        "sites": {"total": len(sites), "operator": sum(s.source == "operator" for s in sites)},
        "zones_top10": [
            {
                "rank": z.rank,
                "priority": z.priority,
                "area_m2": round(z.area_m2),
                "mean_db": round(z.mean_db, 2),
                "direction": z.direction,
                "site": z.nearest_site.name if z.nearest_site else None,
                "site_m": round(z.nearest_site_m) if z.nearest_site_m is not None else None,
                "tracks_agree": z.tracks_agree,
                "tracks_total": z.tracks_total,
            }
            for z in zones[:10]
        ],
        "limitations": [
            "Sentinel-1 pixel ~10-20 m: detects block-scale change (collapse, large debris, craters), not single poles or vehicles.",
            "Zones are inspection candidates for an operator, not confirmed damage.",
        ],
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    try:
        _quicklook(out / "quicklook.png", result, zones, transform, before, after)
    except Exception as exc:
        log.warning("quicklook failed: %s", exc)
    return manifest


def _sites_geojson(sites: list[Site]) -> dict:
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [s.lon, s.lat]},
                "properties": {"name": s.name, "kind": s.kind, "weight": s.weight, "source": s.source},
            }
            for s in sites
        ],
    }


def _quicklook(path: Path, r: ChangeResult, zones: list[Zone], transform: Affine, before, after) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(10, 10 * r.delta_db.shape[0] / max(r.delta_db.shape[1], 1)), dpi=120)
    base = np.clip((r.reference_vv_db + 25) / 25, 0, 1)
    ax.imshow(np.nan_to_num(base), cmap="gray")
    overlay = np.ma.masked_where(~r.mask, r.delta_db)
    ax.imshow(overlay, cmap="RdBu_r", vmin=-10, vmax=10, alpha=0.85)
    inv = ~transform
    for z in zones[:15]:
        c = z.geom_utm.centroid
        col, row = inv * (c.x, c.y)
        ax.annotate(f"#{z.rank}", (col, row), color="yellow", fontsize=9, weight="bold", ha="center")
    ax.set_title(
        f"S1 change: ref {before[0].acquired:%d.%m}–{before[-1].acquired:%d.%m} ({len(before)}) → "
        f"post {after[0].acquired:%d.%m.%Y}   red = backscatter up, blue = down",
        fontsize=9,
    )
    ax.axis("off")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
