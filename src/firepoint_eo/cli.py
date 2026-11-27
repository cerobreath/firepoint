from __future__ import annotations

import argparse
import json
import logging
import math
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .cache import DiskCache
from .cdse import CdseClient, CdseError
from .change import ChangeParams
from .config import ConfigError
from .obs import setup_logging
from .pipeline import RunConfig, SelectionError, run

DEFAULT_ROOT = Path("data/firepoint")


def _bbox(s: str) -> tuple[float, float, float, float]:
    parts = [float(x) for x in s.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("bbox = min_lon,min_lat,max_lon,max_lat")
    return tuple(parts)  # type: ignore[return-value]


def _date(s: str) -> datetime:
    d = datetime.fromisoformat(s)
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def _center_bbox(center: str, radius_m: float) -> tuple[float, float, float, float]:
    lat, lon = (float(x) for x in center.split(","))
    dlat = radius_m / 111_320.0
    dlon = radius_m / (111_320.0 * math.cos(math.radians(lat)))
    return (lon - dlon, lat - dlat, lon + dlon, lat + dlat)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="firepoint-eo", description="Sentinel-1 change screening for inspection priority")
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--log-format", choices=["text", "json"], default="text")
    p.add_argument("--cache", type=Path, default=DEFAULT_ROOT / "cache")
    p.add_argument("--offline", action="store_true", help="use only cached API responses (no network)")
    sub = p.add_subparsers(dest="cmd", required=True)

    sc = sub.add_parser("scenes", help="list Sentinel-1 IW passes over the AOI, grouped by track")
    sc.add_argument("--bbox", type=_bbox, required=True)
    sc.add_argument("--start", type=_date, required=True)
    sc.add_argument("--end", type=_date, required=True)

    ch = sub.add_parser("change", help="run change detection and inspection prioritisation")
    aoi = ch.add_mutually_exclusive_group(required=True)
    aoi.add_argument("--bbox", type=_bbox)
    aoi.add_argument("--center", type=str, help="lat,lon of an object; AOI is a square of --radius-m around it")
    ch.add_argument("--radius-m", type=float, default=1200.0)
    ch.add_argument("--method", choices=["logratio", "pwtt"], default="pwtt")
    ch.add_argument("--max-before", type=int, default=None)
    ch.add_argument("--event", type=_date, required=True, help="UTC date/time of the disruption (ISO 8601)")
    ch.add_argument("--out", type=Path, default=None)
    ch.add_argument("--orbit", choices=["ascending", "descending"], default=None)
    ch.add_argument("--before-days", type=int, default=None, help="default: 90 for pwtt, 48 for logratio")
    ch.add_argument("--after-days", type=int, default=12)
    ch.add_argument("--min-before", type=int, default=3)
    ch.add_argument("--min-coverage", type=float, default=0.95)
    ch.add_argument("--sites", type=Path, default=None, help="GeoJSON of operator-designated delivery/emergency sites (Points)")
    ch.add_argument("--no-osm", action="store_true")
    ch.add_argument("--min-db", type=float, default=ChangeParams.min_abs_db)
    ch.add_argument("--z", type=float, default=ChangeParams.z_threshold)
    ch.add_argument("--min-pixels", type=int, default=ChangeParams.min_pixels)

    fi = sub.add_parser("fires", help="Sentinel-3 SLSTR FRP hotspots (day and night) in a bbox and time window")
    fi.add_argument("--bbox", type=_bbox, required=True)
    fi.add_argument("--start", type=_date, required=True)
    fi.add_argument("--end", type=_date, required=True)
    fi.add_argument("--out", type=Path, default=None, help="GeoJSON output path")

    bu = sub.add_parser("burn", help="Sentinel-2 burn scars (dNBR) and active fire (NHI) around an event")
    bu_aoi = bu.add_mutually_exclusive_group(required=True)
    bu_aoi.add_argument("--bbox", type=_bbox)
    bu_aoi.add_argument("--center", type=str)
    bu.add_argument("--radius-m", type=float, default=1200.0)
    bu.add_argument("--event", type=_date, required=True)
    bu.add_argument("--out", type=Path, required=True)
    bu.add_argument("--pre-days", type=int, default=60)
    bu.add_argument("--post-days", type=int, default=25)
    bu.add_argument("--frp", type=Path, default=None, help="GeoJSON from `fires`: S3 hotspots used as thermal evidence")
    bu.add_argument("--keep-unconfirmed", action="store_true")

    sr = sub.add_parser("screen", help="full multi-sensor screening from a TOML config -> ranked inspection queue")
    sr.add_argument("config", type=Path)

    a = p.parse_args(argv)
    setup_logging(logging.DEBUG if a.verbose else logging.INFO, a.log_format)

    try:
        if a.cmd == "scenes":
            client = CdseClient(DiskCache(a.cache), offline=a.offline)
            by_track: dict[str, list[str]] = {}
            for s in client.search_s1(a.bbox, a.start, a.end):
                by_track.setdefault(s.track_key, []).append(f"{s.acquired:%Y-%m-%d %H:%M} cov={s.coverage:4.0%} {s.platform} {s.scene_id}")
            for k in sorted(by_track):
                print(f"\n{k}  ({len(by_track[k])} passes)")
                for line in by_track[k]:
                    print("  " + line)
            return 0

        if a.cmd == "screen":
            from .config import load as load_config
            from .screen import screen

            manifest, code = screen(load_config(a.config), offline=a.offline)
            print(json.dumps({k: manifest[k] for k in ("status", "elapsed_s", "stages", "evidence", "candidates")}, indent=1, ensure_ascii=False, default=str))
            return code

        if a.cmd == "fires":
            from .frp import hotspots

            hs, prods = hotspots(a.bbox, a.start, a.end, DiskCache(a.cache), offline=a.offline)
            fc = {"type": "FeatureCollection", "features": [h.as_feature() for h in hs]}
            if a.out:
                a.out.parent.mkdir(parents=True, exist_ok=True)
                a.out.write_text(json.dumps(fc, indent=1))
            print(f"{len(prods)} overpasses, {len(hs)} hotspots")
            for h in hs:
                print(
                    f"{h.time[:16]} {h.lat:.4f},{h.lon:.4f} FRP {h.frp_mw:6.1f}±{h.frp_uncertainty_mw:4.1f} MW "
                    f"{'day' if h.is_day else 'NIGHT'} ±{h.position_uncertainty_m:.0f} m"
                )
            return 0

        if a.cmd == "burn":
            from .s2burn import run_burn

            bbox = a.bbox or _center_bbox(a.center, a.radius_m)
            from .s2burn import BurnParams

            pts = []
            if a.frp:
                for f in json.loads(a.frp.read_text())["features"]:
                    p_ = f["properties"]
                    t = datetime.fromisoformat(p_["time"])
                    if a.event - timedelta(days=1) <= t <= a.event + timedelta(days=a.post_days):
                        pts.append((p_["lon"], p_["lat"], p_["position_uncertainty_m"]))
            m = run_burn(
                bbox,
                a.event,
                a.out,
                DiskCache(a.cache),
                offline=a.offline,
                pre_days=a.pre_days,
                post_days=a.post_days,
                params=BurnParams(keep_unconfirmed=a.keep_unconfirmed),
                thermal_points=pts,
            )
            print(
                json.dumps(
                    {k: m.get(k) for k in ("pre_scenes", "post_scenes", "burned_px", "burn_scars_total", "burn_scars_confirmed", "features", "note")}, indent=1
                )
            )
            return 0

        if a.center:
            a.bbox = _center_bbox(a.center, a.radius_m)
        pw = a.method == "pwtt"
        before_days = a.before_days or (90 if pw else 48)
        max_before = a.max_before or (15 if pw else 6)
        out = a.out or DEFAULT_ROOT / "runs" / f"{a.event:%Y%m%d}-{datetime.now():%H%M%S}"
        cfg = RunConfig(
            bbox=a.bbox,
            event=a.event,
            out_dir=out,
            cache_dir=a.cache,
            before_days=before_days,
            max_before=max_before,
            method=a.method,
            after_days=a.after_days,
            min_before=a.min_before,
            orbit=a.orbit,
            min_coverage=a.min_coverage,
            designated_sites=a.sites,
            use_osm=not a.no_osm,
            offline=a.offline,
            change=ChangeParams(min_abs_db=a.min_db, z_threshold=a.z, min_pixels=a.min_pixels),
        )
        manifest = run(cfg)
        print(
            json.dumps({"out": str(out), "track": manifest["track"], "stats": manifest["stats"], "top": manifest["zones_top10"]}, indent=1, ensure_ascii=False)
        )
        return 0
    except (CdseError, SelectionError, ConfigError, ValueError) as exc:
        logging.getLogger("firepoint_eo").error("%s", exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
