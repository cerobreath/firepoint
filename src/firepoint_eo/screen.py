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

from . import __version__
from .cache import DiskCache
from .change import ChangeParams
from .config import ScreenConfig
from .contract import SCHEMA_VERSION, Evidence
from .frp import hotspots
from .fusion import FusionParams, fuse
from .obs import METRICS, timed
from .pipeline import RunConfig, _expand
from .pipeline import run as run_s1
from .s2burn import BurnParams, run_burn
from .sites import fetch_osm, load_designated
from .sources import s1_evidence, s2_evidence, s3_evidence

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

    jobs = {k: f for k, f, on in (("s1_change", _s1, cfg.s1.enabled), ("s2_burn", _s2, cfg.s2.enabled)) if on}
    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = {k: pool.submit(guarded, k, f) for k, f in jobs.items()}
        for _k, fu in futs.items():
            r = fu.result()
            if r:
                evidence += r["evidence"]

    if cfg.validation.placebo_days > 0 and cfg.s1.enabled:

        def _placebo():
            fake = cfg.event - timedelta(days=cfg.validation.placebo_days)
            run_s1(_s1_cfg(cfg, fake, out / "s1_placebo", offline))
            n_fake = len(json.loads((out / "s1_placebo" / "zones.geojson").read_text())["features"])
            n_real = stages.get("s1_change", {}).get("zones")
            ratio = (n_real / n_fake) if (n_real is not None and n_fake) else None
            return {
                "summary": {
                    "placebo_event": fake.isoformat(),
                    "zones_placebo": n_fake,
                    "zones_real": n_real,
                    "real_to_placebo": round(ratio, 2) if ratio is not None else None,
                    "verdict": None
                    if ratio is None
                    else ("signal above background" if ratio >= cfg.validation.min_real_to_placebo else "NOT distinguishable from background"),
                }
            }

        guarded("validation_placebo", _placebo)
        v = stages.get("validation_placebo", {})
        if v.get("verdict") == "NOT distinguishable from background":
            w = cfg.validation.failed_weight
            evidence = [
                replace(
                    e,
                    confidence=round(e.confidence * w, 3),
                    evidence_id=e.evidence_id,
                    attrs={**e.attrs, "downweighted": f"placebo ratio {v.get('real_to_placebo')} < {cfg.validation.min_real_to_placebo}"},
                )
                if e.sensor == "sentinel-1"
                else e
                for e in evidence
            ]
            v["s1_confidence_weight"] = w

    sites = []

    def _sites():
        s = load_designated(cfg.designated_sites) if cfg.designated_sites else []
        if cfg.use_osm:
            s += fetch_osm(_expand(cfg.bbox, FusionParams().site_radius_m), cache, offline=offline)
        sites.extend(s)
        return {"summary": {"sites": len(s)}}

    guarded("sites", _sites)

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
        "metrics": METRICS.snapshot(),
    }
    (out / "screen_manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    return manifest, (3 if degraded else 0)


def _count(items) -> dict:
    d: dict[str, int] = {}
    for i in items:
        d[str(i)] = d.get(str(i), 0) + 1
    return d
