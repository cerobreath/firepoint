from __future__ import annotations

import json
import math
import os
import random
import sys
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from firepoint_eo.access import assess
from firepoint_eo.contract import Evidence, EvidenceKind, Sensor
from firepoint_eo.geo import reproject
from firepoint_eo.roads import RoadParams, build_network, criticality, site_access
from firepoint_eo.sites import Site

RUN_NAME = "dev-synthetic-kyiv-oblast"
API = os.environ.get("FP_SEED_API", "http://caddy:8080")
METRES_PER_DEGREE_LAT = 111_320.0


@dataclass(frozen=True)
class Incident:
    name: str
    lat: float
    lon: float
    event: datetime
    sensors: tuple[Sensor, ...]
    strength: float


INCIDENTS = (
    Incident("Site A (synthetic)", 49.7411, 30.6875, datetime(2026, 9, 9, 6, tzinfo=UTC), (Sensor.S1, Sensor.S2, Sensor.S3), 0.95),
    Incident("Site B (synthetic)", 50.2168, 31.6016, datetime(2026, 9, 21, 3, tzinfo=UTC), (Sensor.S1, Sensor.S3), 0.85),
    Incident("Site E (synthetic)", 49.4123, 30.6333, datetime(2026, 10, 22, 22, tzinfo=UTC), (Sensor.S2, Sensor.S3), 0.75),
    Incident("Site C (synthetic)", 49.5382, 30.2249, datetime(2026, 11, 3, 1, tzinfo=UTC), (Sensor.S1, Sensor.S2), 0.7),
    Incident("Site D (synthetic)", 50.4453, 31.5434, datetime(2026, 11, 9, 4, tzinfo=UTC), (Sensor.S3,), 0.6),
    Incident("Site F (synthetic)", 49.6543, 29.9439, datetime(2026, 11, 15, 23, tzinfo=UTC), (Sensor.S1,), 0.45),
    Incident("Site G (synthetic)", 49.6030, 31.2362, datetime(2026, 11, 20, 13, tzinfo=UTC), (Sensor.S2,), 0.4),
    Incident("Site H (synthetic)", 50.1349, 31.8730, datetime(2026, 11, 25, 2, tzinfo=UTC), (Sensor.S1, Sensor.S2, Sensor.S3), 0.8),
)

SITES = (
    ("Energy site A (synthetic)", "energy", 1.0, 30.6889, 49.7415),
    ("Energy site B (synthetic)", "energy", 1.0, 31.6026, 50.2173),
    ("Transport site C (synthetic)", "transport", 0.8, 30.2264, 49.5392),
    ("Transport site D (synthetic)", "transport", 0.7, 31.5444, 50.4463),
)


def jitter(rng: random.Random, lat: float, lon: float, metres: float) -> tuple[float, float]:
    dlat = rng.gauss(0, metres) / METRES_PER_DEGREE_LAT
    dlon = rng.gauss(0, metres) / (METRES_PER_DEGREE_LAT * math.cos(math.radians(lat)))
    return round(lat + dlat, 6), round(lon + dlon, 6)


def square(lat: float, lon: float, half_side_m: float) -> dict:
    dlat = half_side_m / METRES_PER_DEGREE_LAT
    dlon = half_side_m / (METRES_PER_DEGREE_LAT * math.cos(math.radians(lat)))
    ring = [[lon - dlon, lat - dlat], [lon + dlon, lat - dlat], [lon + dlon, lat + dlat], [lon - dlon, lat + dlat], [lon - dlon, lat - dlat]]
    return {"type": "Polygon", "coordinates": [[[round(x, 6), round(y, 6)] for x, y in ring]]}


def iso(t: datetime) -> str:
    return t.replace(microsecond=0).isoformat()


def frp_hotspots(rng: random.Random, inc: Incident) -> list[Evidence]:
    out = []
    for i in range(rng.randint(2, 4)):
        lat, lon = jitter(rng, inc.lat, inc.lon, 400)
        out.append(
            Evidence(
                kind=EvidenceKind.FRP_HOTSPOT,
                sensor=Sensor.S3,
                observed_at=iso(inc.event + timedelta(hours=2 + 6 * i)),
                geometry={"type": "Point", "coordinates": [lon, lat]},
                centroid=(lon, lat),
                position_uncertainty_m=1000,
                confidence=round(min(0.99, inc.strength * rng.uniform(0.8, 1.05)), 2),
                magnitude=round(rng.uniform(4, 60) * inc.strength, 1),
                magnitude_unit="MW",
                scene_ids=(f"S3B_SL_2_FRP_{(inc.event + timedelta(hours=2 + 6 * i)):%Y%m%dT%H%M}",),
            )
        )
    return out


def s2_evidence(rng: random.Random, inc: Incident) -> list[Evidence]:
    out = []
    fire_at = inc.event + timedelta(hours=5)
    lat, lon = jitter(rng, inc.lat, inc.lon, 60)
    out.append(
        Evidence(
            kind=EvidenceKind.ACTIVE_FIRE,
            sensor=Sensor.S2,
            observed_at=iso(fire_at),
            geometry={"type": "Point", "coordinates": [lon, lat]},
            centroid=(lon, lat),
            position_uncertainty_m=20,
            confidence=round(min(0.99, inc.strength * rng.uniform(0.85, 1.0)), 2),
            magnitude=float(rng.randint(3, 40)),
            magnitude_unit="px",
            scene_ids=(f"S2A_MSIL2A_{fire_at:%Y%m%dT%H%M}",),
        )
    )
    scar_at = inc.event + timedelta(days=rng.randint(2, 5))
    half_side = rng.uniform(40, 160)
    lat, lon = jitter(rng, inc.lat, inc.lon, 40)
    out.append(
        Evidence(
            kind=EvidenceKind.BURN_SCAR,
            sensor=Sensor.S2,
            observed_at=iso(scar_at),
            geometry=square(lat, lon, half_side),
            centroid=(lon, lat),
            position_uncertainty_m=30,
            confidence=round(min(0.99, inc.strength * rng.uniform(0.7, 0.95)), 2),
            magnitude=round(rng.uniform(0.15, 0.6), 2),
            magnitude_unit="dNBR",
            area_m2=round((2 * half_side) ** 2),
            scene_ids=(f"S2B_MSIL2A_{scar_at:%Y%m%dT%H%M}",),
        )
    )
    return out


def s1_change(rng: random.Random, inc: Incident) -> list[Evidence]:
    out = []
    for orbit, offset_days in (("ASC_36", 1), ("DSC_109", 3)):
        at = inc.event + timedelta(days=offset_days, hours=rng.randint(0, 12))
        half_side = rng.uniform(60, 220)
        lat, lon = jitter(rng, inc.lat, inc.lon, 50)
        out.append(
            Evidence(
                kind=EvidenceKind.BACKSCATTER_CHANGE,
                sensor=Sensor.S1,
                observed_at=iso(at),
                geometry=square(lat, lon, half_side),
                centroid=(lon, lat),
                position_uncertainty_m=15,
                confidence=round(min(0.99, inc.strength * rng.uniform(0.6, 0.95)), 2),
                magnitude=round(rng.uniform(2.5, 9.0), 2),
                magnitude_unit="z",
                area_m2=round((2 * half_side) ** 2),
                scene_ids=(f"S1A_IW_GRDH_{at:%Y%m%dT%H%M}_{orbit}",),
                attrs={"method": "pwtt", "track": orbit},
            )
        )
    return out


PRODUCERS = {Sensor.S1: s1_change, Sensor.S2: s2_evidence, Sensor.S3: frp_hotspots}

BENCH_LAT, BENCH_LON = 50.4510, 31.1226
STREET_STEP_M = 150.0
STREETS = 11
ROAD_SITE = Site("Aid delivery point A (demo)", "aid_delivery", 31.1241, 50.4523, 1.0, "operator")
ROAD_EVENT = datetime(2026, 11, 27, 9, 20, tzinfo=UTC)


def street_grid() -> dict:
    dlat = STREET_STEP_M / METRES_PER_DEGREE_LAT
    dlon = STREET_STEP_M / (METRES_PER_DEGREE_LAT * math.cos(math.radians(BENCH_LAT)))
    half = STREETS // 2

    def node(i: int, j: int) -> dict:
        return {"lat": round(BENCH_LAT + (i - half) * dlat, 7), "lon": round(BENCH_LON + (j - half) * dlon, 7)}

    ways = []
    for axis in ("row", "col"):
        for k in range(STREETS):
            cells = [(k, m) if axis == "row" else (m, k) for m in range(STREETS)]
            outer = k in (0, STREETS - 1)
            ways.append(
                {
                    "type": "way",
                    "id": len(ways) + 1,
                    "nodes": [i * STREETS + j + 1 for i, j in cells],
                    "geometry": [node(i, j) for i, j in cells],
                    "tags": {"highway": "primary" if outer else "residential", "name": f"{'Avenue' if outer else 'Street'} {axis[0].upper()}{k} (synthetic)"},
                }
            )
    return {"elements": ways}


def road_evidence() -> list[Evidence]:
    net = build_network(street_grid(), 32636)
    acc = site_access(net, ROAD_SITE, RoadParams(gateway_min_m=600.0))
    route = acc.routes[0]
    seg = net.segments[route.segments[len(route.segments) // 2]]
    look = reproject(seg.line_utm.interpolate(0.4, normalized=True), 32636, 4326)
    lon, lat = round(look.x, 6), round(look.y, 6)
    s2_at, s1_at = ROAD_EVENT, ROAD_EVENT + timedelta(hours=7)
    items = [
        Evidence(
            kind=EvidenceKind.ROAD_SURFACE_CHANGE,
            sensor=Sensor.S2,
            observed_at=iso(s2_at),
            geometry=square(lat, lon, 12),
            centroid=(lon, lat),
            position_uncertainty_m=15,
            confidence=0.42,
            magnitude=7.4,
            magnitude_unit="z",
            area_m2=500.0,
            scene_ids=(f"S2B_MSIL2A_{s2_at:%Y%m%dT%H%M}",),
            attrs={"scope": "road", "segment_id": seg.segment_id, "surface": "brighter", "n_pixels": 5},
        ),
        Evidence(
            kind=EvidenceKind.BACKSCATTER_CHANGE,
            sensor=Sensor.S1,
            observed_at=iso(s1_at),
            geometry=square(lat, lon, 10),
            centroid=(lon, lat),
            position_uncertainty_m=20,
            confidence=0.3,
            magnitude=5.1,
            magnitude_unit="z",
            area_m2=400.0,
            scene_ids=(f"S1A_IW_GRDH_{s1_at:%Y%m%dT%H%M}_DSC_36",),
            attrs={"scope": "road", "segment_id": seg.segment_id, "method": "pwtt", "track": "DSC_36"},
        ),
    ]
    return assess(items, net, [acc], criticality([acc])).evidence


def build_run() -> tuple[dict, dict]:
    rng = random.Random(20261128)
    features = []
    for rank, inc in enumerate(INCIDENTS, start=1):
        evidence = [ev for sensor in inc.sensors for ev in PRODUCERS[sensor](rng, inc)]
        features.append(
            {
                "type": "Feature",
                "id": f"dev-{rank}",
                "geometry": {"type": "Point", "coordinates": [inc.lon, inc.lat]},
                "properties": {"rank": rank, "name": inc.name, "evidence": [ev.to_dict() for ev in evidence]},
            }
        )
    road = road_evidence()
    features.append(
        {
            "type": "Feature",
            "id": "dev-road",
            "geometry": {"type": "Point", "coordinates": list(road[0].centroid)},
            "properties": {"rank": len(features) + 1, "name": "Road obstruction suspect (synthetic)", "evidence": [ev.to_dict() for ev in road]},
        }
    )
    site_rows = [*SITES, (ROAD_SITE.name, ROAD_SITE.kind, ROAD_SITE.weight, ROAD_SITE.lon, ROAD_SITE.lat)]
    sites = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": {"name": name, "kind": kind, "weight": weight}}
            for name, kind, weight, lon, lat in site_rows
        ],
    }
    return {"type": "FeatureCollection", "features": features}, sites


def operator_token() -> str:
    pairs = os.environ.get("FP_OPERATOR_TOKENS", "")
    first = pairs.split(",")[0]
    if ":" not in first:
        sys.exit("FP_OPERATOR_TOKENS is not set (expected name:token in .env)")
    return first.split(":", 1)[1]


def main() -> None:
    candidates, sites = build_run()
    body = json.dumps({"run_name": RUN_NAME, "candidates": candidates, "sites": sites}).encode()
    req = urllib.request.Request(
        f"{API}/api/v1/screens:import",
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {operator_token()}"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        print(resp.status, resp.read().decode())


if __name__ == "__main__":
    main()
