from __future__ import annotations

import json
import logging
import subprocess
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from shapely.geometry import box

from . import __version__
from .access import assess, routes_geojson, segments_geojson, tasks_geojson
from .cache import DiskCache
from .change import ChangeParams
from .config import ScreenConfig
from .contract import SCHEMA_VERSION, Evidence, EvidenceKind, Sensor
from .frp import hotspots
from .fusion import FusionParams, fuse
from .obs import METRICS, timed
from .pipeline import RunConfig, _expand, make_grid
from .pipeline import run as run_s1
from .roads import RoadParams, build_network, criticality, fetch_roads, select_access_sites, site_access
from .s1roads import components as s1_road_components
from .s1roads import s1_road_evidence
from .s2burn import BurnParams, run_burn
from .s2roads import run_road_change
from .sites import fetch_osm, load_designated
from .sources import s1_evidence, s2_evidence, s2_road_evidence, s3_evidence

log = logging.getLogger(__name__)


def _git_sha() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5, check=True).stdout.strip()
    except Exception:
        return None


def _git_dirty() -> bool | None:
    try:
        out = subprocess.run(["git", "status", "--porcelain", "--", "firepoint"], capture_output=True, text=True, timeout=5, check=True).stdout
        return bool(out.strip())
    except Exception:
        return None


def _s1_cfg(cfg: ScreenConfig, event: datetime, out: Path, offline: bool) -> RunConfig:
    c = cfg.s1
    return RunConfig(
        bbox=cfg.bbox,
        event=event,
        out_dir=out,
        cache_dir=cfg.cache_dir,
        before_days=c.before_days,
        after_days=c.after_days,
        min_before=c.min_before,
        max_before=c.max_before,
        max_after=c.max_after,
        min_coverage=c.min_coverage,
        method=c.method,
        designated_sites=cfg.designated_sites,
        use_osm=cfg.use_osm,
        offline=offline,
        change=ChangeParams(),
    )


def screen(cfg: ScreenConfig, offline: bool = False) -> tuple[dict, int]:
    METRICS.reset()
    t0 = time.monotonic()
    out = cfg.out_dir
    out.mkdir(parents=True, exist_ok=True)
    cache = DiskCache(cfg.cache_dir)
    stages: dict[str, dict] = {}
    evidence: list[Evidence] = []

    def guarded(name: str, fn):
        st = time.monotonic()
        try:
            with timed(f"stage.{name}"):
                res = fn()
            stages[name] = {"status": "ok", "seconds": round(time.monotonic() - st, 2), **(res.get("summary", {}) if isinstance(res, dict) else {})}
            return res
        except Exception as exc:
            log.error("stage %s failed: %s", name, exc)
            stages[name] = {
                "status": "failed",
                "error": f"{type(exc).__name__}: {exc}",
                "trace": traceback.format_exc(limit=3),
                "seconds": round(time.monotonic() - st, 2),
            }
            return None

    hs = []
    if cfg.s3.enabled:

        def _s3():
            found, prods = hotspots(cfg.bbox, cfg.event - timedelta(hours=cfg.s3.hours_before), cfg.event + timedelta(days=cfg.s3.days_after), cache, offline)
            hs.extend(found)
            (out / "s3_hotspots.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [h.as_feature() for h in found]}, indent=1))
            return {"summary": {"overpasses": len(prods), "hotspots": len(found), "night_hotspots": sum(not h.is_day for h in found)}}

        guarded("s3_frp", _s3)
        evidence += s3_evidence(hs)

    def _s1():
        run_s1(_s1_cfg(cfg, cfg.event, out / "s1", offline))
        ev = s1_evidence(out / "s1")
        return {"evidence": ev, "summary": {"zones": len(ev)}}

    def _s2():
        pts = [(h.lon, h.lat, h.position_uncertainty_m) for h in hs]
        m = run_burn(
            cfg.bbox, cfg.event, out / "s2", cache, offline, cfg.s2.pre_days, cfg.s2.post_days, BurnParams(fire_days_after=cfg.s2.fire_days_after), pts
        )
        ev = s2_evidence(out / "s2")
        return {
            "evidence": ev,
            "summary": {"active_fire": sum(e.kind == "active_fire" for e in ev), "burn_scars_confirmed": m.get("burn_scars_confirmed"), "note": m.get("note")},
        }

    sites = []

    def _sites():
        s = load_designated(cfg.designated_sites) if cfg.designated_sites else []
        if cfg.use_osm:
            s += fetch_osm(_expand(cfg.bbox, FusionParams().site_radius_m), cache, offline=offline)
        sites.extend(s)
        return {"summary": {"sites": len(s)}}

    guarded("sites", _sites)

    rc = cfg.roads
    road_params = RoadParams(margin_m=rc.margin_m, gateway_min_m=rc.gateway_min_m, max_routes=rc.max_routes, site_ring_m=rc.site_ring_m, max_sites=rc.max_sites)
    road: dict = {}
    if rc.enabled:

        def _roads():
            grid = make_grid(cfg.bbox, 10.0)
            net = build_network(fetch_roads(_expand(cfg.bbox, road_params.margin_m), cache, offline), grid.epsg)
            chosen = select_access_sites(sites, box(*grid.bbox_utm), grid.epsg, road_params.max_sites)
            tree = net.tree()
            accesses = [site_access(net, site, road_params, tree) for site in chosen]
            road.update(net=net, accesses=accesses, crit=criticality(accesses))
            return {
                "summary": {
                    "segments": len(net.segments),
                    "access_sites": len(accesses),
                    "access_routes": sum(len(a.routes) for a in accesses),
                    "corridor_segments": len(road["crit"]),
                    "off_network_sites": [a.site.name for a in accesses if a.node is None],
                }
            }

        guarded("roads", _roads)

    def _s2r():
        m = run_road_change(cfg.bbox, cfg.event, out / "s2_roads", cache, road["net"], offline, rc.s2_pre_days, rc.s2_post_days)
        ev = s2_road_evidence(out / "s2_roads")
        return {"evidence": ev, "summary": {"components": m.get("components"), "placebo": m.get("placebo"), "note": m.get("note")}}

    has_net = "net" in road
    jobs = {
        k: f
        for k, f, on in (
            ("s1_change", _s1, cfg.s1.enabled),
            ("s2_burn", _s2, cfg.s2.enabled),
            ("s2_roads", _s2r, cfg.s2.enabled and rc.s2_change and has_net),
        )
        if on
    }
    with ThreadPoolExecutor(max_workers=3) as pool:
        futs = {k: pool.submit(guarded, k, f) for k, f in jobs.items()}
        for _k, fu in futs.items():
            r = fu.result()
            if r:
                evidence += r["evidence"]

    if has_net and rc.s1_sampling and cfg.s1.method == "pwtt" and stages.get("s1_change", {}).get("status") == "ok":

        def _s1r():
            ev = s1_road_evidence(out / "s1", road["net"])
            return {"evidence": ev, "summary": {"components": len(ev)}}

        r = guarded("s1_roads", _s1r)
        if r:
            evidence += r["evidence"]

    if cfg.validation.placebo_days > 0 and cfg.s1.enabled:

        def _placebo():
            fake = cfg.event - timedelta(days=cfg.validation.placebo_days)
            run_s1(_s1_cfg(cfg, fake, out / "s1_placebo", offline))
            n_fake = len(json.loads((out / "s1_placebo" / "zones.geojson").read_text())["features"])
            n_real = stages.get("s1_change", {}).get("zones")
            summary = {
                "placebo_event": fake.isoformat(),
                "zones_placebo": n_fake,
                "zones_real": n_real,
                **_verdict(n_real, n_fake, cfg.validation.min_real_to_placebo),
            }
            if "components" in stages.get("s1_roads", {}):
                n_fake_road = len(s1_road_components(out / "s1_placebo", road["net"]))
                n_real_road = stages["s1_roads"]["components"]
                summary["roads"] = {
                    "components_placebo": n_fake_road,
                    "components_real": n_real_road,
                    **_verdict(n_real_road, n_fake_road, cfg.validation.min_real_to_placebo),
                }
            return {"summary": summary}

        guarded("validation_placebo", _placebo)
        v = stages.get("validation_placebo", {})
        if v.get("verdict") == FAILED:
            evidence = _downweight(evidence, _is_s1_zone, v.get("real_to_placebo"), cfg)
            v["s1_confidence_weight"] = cfg.validation.failed_weight
        if (v.get("roads") or {}).get("verdict") == FAILED:
            evidence = _downweight(evidence, _is_s1_road, v["roads"].get("real_to_placebo"), cfg)
            v["roads"]["s1_road_confidence_weight"] = cfg.validation.failed_weight

    s2r_placebo = stages.get("s2_roads", {}).get("placebo") or {}
    if s2r_placebo.get("status") == "ok":
        s2r_placebo.update(_verdict(s2r_placebo["components_real"], s2r_placebo["components_placebo"], cfg.validation.min_real_to_placebo))
        if s2r_placebo["verdict"] == FAILED:
            evidence = _downweight(evidence, _is_s2_road, s2r_placebo["real_to_placebo"], cfg)
            s2r_placebo["confidence_weight"] = cfg.validation.failed_weight

    access_summary = None
    if has_net:

        def _access():
            res = assess(evidence, road["net"], road["accesses"], road["crit"], road_params)
            d = out / "access"
            d.mkdir(parents=True, exist_ok=True)
            (d / "road_segments.geojson").write_text(json.dumps(segments_geojson(road["net"], res), ensure_ascii=False))
            (d / "routes.geojson").write_text(json.dumps(routes_geojson(road["net"], road["accesses"], res.alternatives), ensure_ascii=False))
            (d / "camera_tasks.geojson").write_text(json.dumps(tasks_geojson(res.tasks), indent=1, ensure_ascii=False))
            (d / "sites_access.json").write_text(json.dumps(res.sites, indent=1, ensure_ascii=False))
            summary = {
                "camera_tasks": len(res.tasks),
                "sites_at_risk": sum(1 for r in res.sites if r.get("status") not in ("no_indication", "off_network")),
            }
            return {"evidence": res.evidence, "sites": res.sites, "tasks": res.tasks, "summary": summary}

        r = guarded("access", _access)
        if r:
            evidence = r["evidence"]
            access_summary = {
                "sites": r["sites"],
                "camera_tasks_top": [
                    {k: t[k] for k in ("order", "task_id", "road", "look_at", "indication", "obstruction_likelihood", "criticality", "sites")}
                    for t in r["tasks"][:10]
                ],
            }

    with timed("fusion"):
        cands = fuse(evidence, sites)
    fc = {"type": "FeatureCollection", "schema_version": SCHEMA_VERSION, "features": [c.to_feature() for c in cands]}
    (out / "candidates.geojson").write_text(json.dumps(fc, indent=1, ensure_ascii=False))

    degraded = any(v["status"] != "ok" for v in stages.values())
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "tool": f"firepoint-eo {__version__}",
        "run_at": datetime.now(UTC).isoformat(),
        "elapsed_s": round(time.monotonic() - t0, 2),
        "status": "degraded" if degraded else "ok",
        "config": {**json.loads(json.dumps(asdict(cfg), default=str)), "digest": cfg.digest()},
        "git": {"commit": _git_sha(), "dirty": _git_dirty()},
        "offline": offline,
        "stages": stages,
        "evidence": {"total": len(evidence), "by_kind": _count(e.kind for e in evidence), "by_sensor": _count(e.sensor for e in evidence)},
        "candidates": {
            "total": len(cands),
            "multi_sensor": sum(len(c.sensors) > 1 for c in cands),
            "top": [
                {
                    "rank": c.rank,
                    "score": c.score,
                    "confidence": c.confidence,
                    "sensors": c.sensors,
                    "centroid": c.centroid,
                    "uncertainty_m": c.position_uncertainty_m,
                    "site": c.nearest_site,
                    "rationale": c.rationale,
                }
                for c in cands[:10]
            ],
        },
        "access": access_summary,
        "metrics": METRICS.snapshot(),
    }
    (out / "screen_manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    return manifest, (3 if degraded else 0)


FAILED = "NOT distinguishable from background"


def _verdict(n_real: int | None, n_fake: int | None, min_ratio: float) -> dict:
    ratio = (n_real / n_fake) if (n_real is not None and n_fake) else None
    if ratio is None:
        return {"real_to_placebo": None, "verdict": None}
    return {"real_to_placebo": round(ratio, 2), "verdict": "signal above background" if ratio >= min_ratio else FAILED}


def _is_s1_zone(e: Evidence) -> bool:
    return e.sensor == Sensor.S1 and e.attrs.get("scope") != "road"


def _is_s1_road(e: Evidence) -> bool:
    return e.sensor == Sensor.S1 and e.attrs.get("scope") == "road"


def _is_s2_road(e: Evidence) -> bool:
    return e.kind == EvidenceKind.ROAD_SURFACE_CHANGE


def _downweight(evidence: list[Evidence], match, ratio, cfg: ScreenConfig) -> list[Evidence]:
    w = cfg.validation.failed_weight
    note = f"placebo ratio {ratio} < {cfg.validation.min_real_to_placebo}"
    return [
        replace(e, confidence=round(e.confidence * w, 3), evidence_id=e.evidence_id, attrs={**e.attrs, "downweighted": note}) if match(e) else e
        for e in evidence
    ]


def _count(items) -> dict:
    d: dict[str, int] = {}
    for i in items:
        d[str(i)] = d.get(str(i), 0) + 1
    return d
