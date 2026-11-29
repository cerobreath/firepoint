from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path

from .contract import Evidence, EvidenceKind, Sensor
from .frp import Hotspot

S1_CAP = 0.6


def _point(lon: float, lat: float) -> dict:
    return {"type": "Point", "coordinates": [lon, lat]}


def s1_evidence(run_dir: Path) -> list[Evidence]:
    m = json.loads((run_dir / "manifest.json").read_text())
    post = m.get("post_event_scenes", [])
    observed = post[0]["acquired"] if post else m["event_utc"]
    scene_ids = tuple(s["scene_id"] for s in post)
    out = []
    for f in json.loads((run_dir / "zones.geojson").read_text())["features"]:
        p = f["properties"]
        z = abs(p.get("max_abs_z") or 0.0)
        agree = (p["tracks_agree"] / p["tracks_total"]) if p.get("tracks_total") else 0.5
        strength = 1.0 - math.exp(-max(z - 2.0, 0.0) / 1.5)
        conf = round(max(0.05, min(S1_CAP, S1_CAP * agree * strength)), 3)
        out.append(
            Evidence(
                kind=EvidenceKind.BACKSCATTER_CHANGE,
                sensor=Sensor.S1,
                observed_at=observed,
                geometry=f["geometry"],
                centroid=tuple(p["centroid"]),
                position_uncertainty_m=float(p.get("position_uncertainty_m", 20)),
                confidence=conf,
                magnitude=float(p["mean_db"]),
                magnitude_unit="dB",
                area_m2=float(p["area_m2"]),
                scene_ids=scene_ids,
                attrs={
                    "direction": p.get("direction"),
                    "max_abs_z": z,
                    "tracks_agree": p.get("tracks_agree"),
                    "tracks_total": p.get("tracks_total"),
                    "method": m.get("stats", {}).get("method", "logratio"),
                    "track": m.get("track"),
                },
            )
        )
    return out


def s2_evidence(run_dir: Path) -> list[Evidence]:
    m = json.loads((run_dir / "s2_manifest.json").read_text())
    by_date = {r["date"][:10]: r["scene"] for r in m.get("scenes", [])}
    post_dates = m.get("post_scenes", [])
    out = []
    for f in json.loads((run_dir / "s2_burn.geojson").read_text())["features"]:
        p = f["properties"]
        if p["kind"] == "active_fire":
            date = p["date"]
            px = p["area_m2"] / 400.0
            conf = 0.7 if px >= 2 else 0.45
            out.append(
                Evidence(
                    kind=EvidenceKind.ACTIVE_FIRE,
                    sensor=Sensor.S2,
                    observed_at=date,
                    geometry=f["geometry"],
                    centroid=tuple(p["centroid"]),
                    position_uncertainty_m=float(p.get("position_uncertainty_m", 30)),
                    confidence=conf,
                    magnitude=px,
                    magnitude_unit="px",
                    area_m2=float(p["area_m2"]),
                    scene_ids=(by_date.get(date[:10], "?"),),
                    attrs={"test": "NHI_SWIR>0 & B12>B8A & B12>0.15, pre-event persistent pixels removed"},
                )
            )
        elif p["kind"] == "burn_scar" and p.get("confirmed_by_thermal"):
            sev = float(p["mean_dnbr"])
            conf = round(0.5 + 0.3 * min(1.0, max(sev - 0.27, 0.0) / 0.4), 3)
            observed = (post_dates[0] + "T00:00:00+00:00") if post_dates else m["event_utc"]
            out.append(
                Evidence(
                    kind=EvidenceKind.BURN_SCAR,
                    sensor=Sensor.S2,
                    observed_at=observed,
                    geometry=f["geometry"],
                    centroid=tuple(p["centroid"]),
                    position_uncertainty_m=float(p.get("position_uncertainty_m", 30)),
                    confidence=conf,
                    magnitude=sev,
                    magnitude_unit="dNBR",
                    area_m2=float(p["area_m2"]),
                    scene_ids=tuple(by_date.get(d, "?") for d in post_dates),
                    attrs={"severity": p.get("severity")},
                )
            )
    return out


def s3_evidence(hotspots: list[Hotspot], start: datetime | None = None, end: datetime | None = None) -> list[Evidence]:
    out = []
    for h in hotspots:
        t = datetime.fromisoformat(h.time)
        if (start and t < start) or (end and t > end):
            continue
        rel = (h.frp_uncertainty_mw / h.frp_mw) if h.frp_mw > 0 else 1.0
        conf = round(0.85 * (1.0 - 0.5 * min(rel, 1.0)), 3)
        out.append(
            Evidence(
                kind=EvidenceKind.FRP_HOTSPOT,
                sensor=Sensor.S3,
                observed_at=h.time,
                geometry=_point(h.lon, h.lat),
                centroid=(h.lon, h.lat),
                position_uncertainty_m=h.position_uncertainty_m,
                confidence=conf,
                magnitude=h.frp_mw,
                magnitude_unit="MW",
                scene_ids=(h.product,),
                attrs={"frp_uncertainty_mw": h.frp_uncertainty_mw, "night": not h.is_day, "bt_mir_k": h.bt_mir_k, "classification": h.classification},
            )
        )
    return out


def s2_road_evidence(run_dir: Path, z_context: float = 4.0, cap: float = 0.5) -> list[Evidence]:
    m = json.loads((run_dir / "s2_roads_manifest.json").read_text())
    post_dates = m.get("post_dates", [])
    observed = post_dates[0] if post_dates else m["event_utc"]
    scene_ids = tuple(m.get("post_scenes", []))
    out = []
    for f in json.loads((run_dir / "road_change.geojson").read_text())["features"]:
        p = f["properties"]
        strength = 1.0 - math.exp(-max(p["peak_context_z"] - z_context, 0.0) / 2.0)
        conf = round(min(cap, max(0.05, cap * strength * min(1.0, p["n_pixels"] / 4.0))), 3)
        bright = p.get("brightness_change")
        out.append(
            Evidence(
                kind=EvidenceKind.ROAD_SURFACE_CHANGE,
                sensor=Sensor.S2,
                observed_at=observed,
                geometry=f["geometry"],
                centroid=tuple(p["centroid"]),
                position_uncertainty_m=float(p.get("position_uncertainty_m", 15)),
                confidence=conf,
                magnitude=float(p["peak_context_z"]),
                magnitude_unit="z",
                area_m2=float(p["area_m2"]),
                scene_ids=scene_ids,
                attrs={
                    "scope": "road",
                    "segment_id": p["segment_id"],
                    "n_pixels": p["n_pixels"],
                    "surface": None if bright is None else ("brighter" if bright > 0 else "darker"),
                    "test": "RMS z of B02-B12 vs pre-event median/MAD, against all road pixels of the scene pair",
                },
            )
        )
    return out
