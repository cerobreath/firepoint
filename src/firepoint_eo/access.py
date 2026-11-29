from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field, replace

from pyproj import Transformer
from shapely import STRtree
from shapely.geometry import LineString, Point, mapping, shape
from shapely.ops import substring

from .contract import Evidence, EvidenceKind, Sensor
from .geo import reproject
from .roads import RoadNetwork, RoadParams, SiteAccess, access_routes, segment_feature

OBSTRUCTION_KINDS = {
    EvidenceKind.ROAD_SURFACE_CHANGE: 1.0,
    EvidenceKind.BACKSCATTER_CHANGE: 1.0,
    EvidenceKind.ACTIVE_FIRE: 0.6,
    EvidenceKind.BURN_SCAR: 0.4,
}
FIRE_KINDS = {EvidenceKind.ACTIVE_FIRE, EvidenceKind.BURN_SCAR, EvidenceKind.FRP_HOTSPOT}
CHECKLIST = {
    EvidenceKind.ROAD_SURFACE_CHANGE: "debris, a stopped vehicle, a crater or surface damage across the carriageway",
    EvidenceKind.BACKSCATTER_CHANGE: "collapsed structure, rubble or new large objects on or beside the road",
    EvidenceKind.ACTIVE_FIRE: "fire or smouldering on or next to the road; heat or smoke that closes access",
    EvidenceKind.BURN_SCAR: "fallen trees, burnt debris or damaged surface after a fire",
}


@dataclass(frozen=True)
class AccessParams:
    likely_p: float = 0.5
    possible_p: float = 0.2
    sharp_max_m: float = 100.0
    off_centreline_factor: float = 0.7
    access_gain: float = 1.0
    look_window_m: float = 75.0
    corridor_pad_m: float = 10.0


@dataclass
class SegmentState:
    index: int
    criticality: float = 0.0
    per_sensor: dict[str, float] = field(default_factory=dict)
    evidence: list[tuple[Evidence, object]] = field(default_factory=list)
    fire_nearby: bool = False

    @property
    def likelihood(self) -> float:
        return 1.0 - math.prod(1.0 - p for p in self.per_sensor.values())


def indication(p: float, params: AccessParams) -> str:
    if p >= params.likely_p:
        return "likely_obstruction"
    if p >= params.possible_p:
        return "possible_obstruction"
    return "no_indication"


@dataclass
class AccessResult:
    segments: dict[int, SegmentState]
    sites: list[dict]
    tasks: list[dict]
    evidence: list[Evidence]
    alternatives: dict[str, list] = field(default_factory=dict)
    on_route: frozenset[int] = frozenset()


def assess(
    evidence: list[Evidence],
    net: RoadNetwork,
    accesses: list[SiteAccess],
    crit: dict[int, float],
    road_params: RoadParams = RoadParams(),
    params: AccessParams = AccessParams(),
) -> AccessResult:
    fwd = Transformer.from_crs(4326, net.epsg, always_xy=True).transform
    corridor = set(crit)
    states: dict[int, SegmentState] = {i: SegmentState(i, crit.get(i, 0.0)) for i in corridor}
    buffers = [seg.line_utm.buffer(seg.half_width_m, cap_style="flat") for seg in net.segments]
    tree = STRtree(buffers)

    contacts: dict[str, list[tuple[int, float]]] = defaultdict(list)
    coarse_fires = [e for e in evidence if e.position_uncertainty_m > params.sharp_max_m and e.kind in FIRE_KINDS]
    for e in evidence:
        if e.position_uncertainty_m > params.sharp_max_m:
            continue
        g = reproject(shape(e.geometry), 4326, net.epsg)
        weight = OBSTRUCTION_KINDS.get(e.kind)
        if weight is None:
            continue
        reach = g.buffer(min(e.position_uncertainty_m, 30.0)) if g.geom_type == "Point" else g
        for k in tree.query(reach, predicate="intersects"):
            idx = int(k)
            seg = net.segments[idx]
            crosses = reach.intersects(seg.line_utm)
            p = e.confidence * weight * (1.0 if crosses else params.off_centreline_factor)
            st = states.setdefault(idx, SegmentState(idx, crit.get(idx, 0.0)))
            st.per_sensor[str(e.sensor)] = max(st.per_sensor.get(str(e.sensor), 0.0), p)
            st.evidence.append((e, reach.intersection(buffers[idx])))
            if e.kind in FIRE_KINDS:
                st.fire_nearby = True
            contacts[e.evidence_id].append((idx, p))
    for e in coarse_fires:
        for k in tree.query(Point(*fwd(*e.centroid)).buffer(e.position_uncertainty_m), predicate="intersects"):
            if int(k) in states:
                states[int(k)].fire_nearby = True

    suspect = frozenset(i for i, st in states.items() if st.likelihood >= params.possible_p)
    sites, alternatives = _site_impact(net, accesses, states, suspect, road_params)
    tasks = _camera_tasks(net, states, suspect, accesses, params)
    task_by_segment = {t["segment_index"]: t for t in tasks}

    enriched = []
    for e in evidence:
        hits = contacts.get(e.evidence_id)
        if not hits:
            enriched.append(e)
            continue
        ranked = sorted(hits, key=lambda h: (-(states[h[0]].likelihood * (1.0 + states[h[0]].criticality)), net.segments[h[0]].segment_id))
        top = ranked[0][0]
        attrs = {**e.attrs, "access": _access_block(net, states, ranked[:3], accesses, params)}
        if top in task_by_segment:
            attrs["camera_task"] = {k: v for k, v in task_by_segment[top].items() if k != "segment_index"}
        enriched.append(replace(e, attrs=attrs, evidence_id=e.evidence_id))
    on_route = frozenset(i for acc in accesses for r in acc.routes for i in r.segments)
    return AccessResult(states, sites, tasks, enriched, alternatives, on_route)


def _sites_using(accesses: list[SiteAccess], idx: int) -> list[str]:
    return sorted({a.site.name for a in accesses if idx in a.ring or any(idx in r.segments for r in a.routes)})


def _access_block(net: RoadNetwork, states: dict[int, SegmentState], ranked: list[tuple[int, float]], accesses: list[SiteAccess], params: AccessParams) -> dict:
    segs = []
    for idx, _p in ranked:
        st, seg = states[idx], net.segments[idx]
        segs.append(
            {
                "segment_id": seg.segment_id,
                "road": seg.label,
                "highway": seg.highway,
                "obstruction_likelihood": round(st.likelihood, 3),
                "indication": indication(st.likelihood, params),
                "criticality": round(st.criticality, 3),
                "sites": _sites_using(accesses, idx),
                "fire_nearby": st.fire_nearby,
            }
        )
    head = segs[0]
    return {
        "segments": segs,
        "obstruction_likelihood": head["obstruction_likelihood"],
        "indication": head["indication"],
        "criticality": head["criticality"],
        "sites": head["sites"],
        "status": "unverified_satellite_indication",
    }


def _route_risk(route_segments: list[int], states: dict[int, SegmentState]) -> float:
    return 1.0 - math.prod(1.0 - states[i].likelihood for i in set(route_segments) if i in states)


def _site_impact(net: RoadNetwork, accesses: list[SiteAccess], states: dict[int, SegmentState], suspect: frozenset[int], road_params: RoadParams):
    fwd = Transformer.from_crs(4326, net.epsg, always_xy=True).transform
    out, alternatives = [], {}
    for acc in accesses:
        row = {
            "site": acc.site.name,
            "kind": acc.site.kind,
            "source": acc.site.source,
            "lon": acc.site.lon,
            "lat": acc.site.lat,
            "snap_m": round(acc.snap_m, 1) if math.isfinite(acc.snap_m) else None,
            "routes": len(acc.routes),
        }
        out.append(row)
        if acc.node is None or not acc.routes:
            row["status"] = "off_network"
            continue
        on_route = [r for r in acc.routes if suspect.intersection(r.segments)]
        nearby = sorted({net.segments[i].segment_id for i in suspect.intersection(acc.ring)})
        row.update(
            {
                "route_risk": [round(_route_risk(r.segments, states), 3) for r in acc.routes],
                "routes_with_suspect": len(on_route),
                "suspect_segments": sorted({net.segments[i].segment_id for r in on_route for i in suspect.intersection(r.segments)}),
                "suspect_nearby": nearby,
                "baseline_m": round(min(acc.routes, key=lambda r: r.cost).length_m, 1),
            }
        )
        if not on_route:
            row["status"] = "suspect_nearby" if nearby else "no_indication"
            continue
        pt = Point(*fwd(acc.site.lon, acc.site.lat))
        arterial = any(r.arterial for r in acc.routes)
        alt = access_routes(net, acc.node, (pt.x, pt.y), acc.site, road_params, blocked=suspect, arterial_only=arterial)
        alternatives[acc.site.name] = alt
        best_base = min(acc.routes, key=lambda r: r.cost)
        best_alt = min(alt, key=lambda r: r.cost) if alt else None
        row["baseline_m"] = round(best_base.length_m, 1)
        row["alternative_m"] = round(best_alt.length_m, 1) if best_alt else None
        row["detour_m"] = round(best_alt.cost - best_base.cost, 1) if best_alt else None
        row["status"] = _impact_status(len(on_route), len(acc.routes), bool(alt))
    return out, alternatives


def _impact_status(routes_hit: int, routes_total: int, alternative: bool) -> str:
    if not alternative:
        return "no_alternative_found"
    return "access_reduced" if routes_hit < routes_total else "detour_needed"


def _look_point(seg_line: LineString, contact) -> tuple[Point, float]:
    target = contact.centroid if contact is not None and not contact.is_empty else seg_line.interpolate(0.5, normalized=True)
    d = seg_line.project(target)
    return seg_line.interpolate(d), d


def _bearing(line: LineString, d: float) -> float:
    a = line.interpolate(max(d - 5.0, 0.0))
    b = line.interpolate(min(d + 5.0, line.length))
    return round(math.degrees(math.atan2(b.x - a.x, b.y - a.y)) % 360.0, 1)


def _camera_tasks(net: RoadNetwork, states: dict[int, SegmentState], suspect: frozenset[int], accesses: list[SiteAccess], params: AccessParams) -> list[dict]:
    tasks = []
    for idx in suspect:
        st, seg = states[idx], net.segments[idx]
        _, contact = max(st.evidence, key=lambda ec: (ec[0].confidence, ec[0].evidence_id))
        look, d = _look_point(seg.line_utm, contact)
        window = substring(seg.line_utm, max(d - params.look_window_m, 0.0), min(d + params.look_window_m, seg.line_utm.length))
        corridor = window.buffer(seg.half_width_m + params.corridor_pad_m, cap_style="flat")
        look_wgs = reproject(look, net.epsg, 4326)
        kinds = sorted({str(e.kind) for e, _ in st.evidence})
        tasks.append(
            {
                "segment_index": idx,
                "task_id": f"road-{seg.segment_id}",
                "kind": "road_check",
                "segment_id": seg.segment_id,
                "road": seg.label,
                "highway": seg.highway,
                "look_at": [round(look_wgs.x, 6), round(look_wgs.y, 6)],
                "road_bearing_deg": _bearing(seg.line_utm, d),
                "corridor": mapping(reproject(corridor, net.epsg, 4326)),
                "corridor_length_m": round(window.length, 1),
                "obstruction_likelihood": round(st.likelihood, 3),
                "indication": indication(st.likelihood, params),
                "criticality": round(st.criticality, 3),
                "sites": _sites_using(accesses, idx),
                "triggered_by": kinds,
                "sensors": sorted(st.per_sensor),
                "evidence_ids": sorted({e.evidence_id for e, _ in st.evidence}),
                "check_for": [CHECKLIST[EvidenceKind(k)] for k in kinds if EvidenceKind(k) in CHECKLIST],
                "fire_nearby": st.fire_nearby,
                "priority": round(st.likelihood * (1.0 + st.criticality), 4),
            }
        )
    tasks.sort(key=lambda t: (-t["priority"], t["segment_id"]))
    for i, t in enumerate(tasks, 1):
        t["order"] = i
    return tasks


def segments_geojson(net: RoadNetwork, res: AccessResult, params: AccessParams = AccessParams()) -> dict:
    feats = []
    for idx, st in sorted(res.segments.items(), key=lambda kv: net.segments[kv[0]].segment_id):
        feats.append(
            segment_feature(
                net.segments[idx],
                {
                    "criticality": round(st.criticality, 3),
                    "obstruction_likelihood": round(st.likelihood, 3),
                    "indication": indication(st.likelihood, params),
                    "sensors": sorted(st.per_sensor),
                    "fire_nearby": st.fire_nearby,
                    "evidence_ids": sorted({e.evidence_id for e, _ in st.evidence}),
                    "on_access_route": idx in res.on_route,
                },
            )
        )
    return {"type": "FeatureCollection", "features": feats}


def routes_geojson(net: RoadNetwork, accesses: list[SiteAccess], alternatives: dict[str, list]) -> dict:
    feats = []
    for acc in accesses:
        for variant, routes in (("baseline", acc.routes), ("avoiding_suspects", alternatives.get(acc.site.name, []))):
            for r in routes:
                coords = [[list(pt) for pt in net.segments[i].line_wgs84] for i in r.segments]
                feats.append(
                    {
                        "type": "Feature",
                        "geometry": {"type": "MultiLineString", "coordinates": coords},
                        "properties": {
                            "site": acc.site.name,
                            "variant": variant,
                            "sector": r.sector,
                            "length_m": round(r.length_m, 1),
                            "segments": len(r.segments),
                        },
                    }
                )
    return {"type": "FeatureCollection", "features": feats}


def tasks_geojson(tasks: list[dict]) -> dict:
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": t["task_id"],
                "geometry": t["corridor"],
                "properties": {k: v for k, v in t.items() if k not in ("corridor", "segment_index")},
            }
            for t in tasks
        ],
    }


def access_boost(members: list[Evidence], gain: float) -> tuple[float, dict | None, dict | None]:
    best, task = None, None
    for e in members:
        acc = e.attrs.get("access") if isinstance(e.attrs, dict) else None
        if not acc:
            continue
        key = acc["obstruction_likelihood"] * (1.0 + acc["criticality"])
        if best is None or key > best[0]:
            best = (key, acc)
            task = e.attrs.get("camera_task")
    if best is None:
        return 1.0, None, None
    acc = best[1]
    return 1.0 + gain * min(acc["criticality"], 1.0) * acc["obstruction_likelihood"], acc, task


def access_rationale(access: dict) -> str:
    head = access["segments"][0]
    sites = ", ".join(f"'{n}'" for n in access["sites"]) or "no designated site"
    what = access["indication"].replace("_", " ")
    return f"{what} on {head['road']} (p {access['obstruction_likelihood']:.2f}), access route to {sites}, criticality {access['criticality']:.2f}"


SITE_CHECKS = {
    EvidenceKind.FRP_HOTSPOT: "active fire or hot ground within the satellite pixel",
    EvidenceKind.ACTIVE_FIRE: "flames, embers or hot debris",
    EvidenceKind.BURN_SCAR: "residual heat, smouldering material, damaged structures",
    EvidenceKind.BACKSCATTER_CHANGE: "collapsed or damaged structures, rubble, new large objects",
    EvidenceKind.ROAD_SURFACE_CHANGE: CHECKLIST[EvidenceKind.ROAD_SURFACE_CHANGE],
}


def site_task(members: list[Evidence], look_at: tuple[float, float], radius_m: float) -> dict | None:
    satellite = [e for e in members if e.sensor in (Sensor.S1, Sensor.S2, Sensor.S3)]
    if not satellite:
        return None
    kinds = sorted({e.kind for e in satellite})
    return {
        "kind": "site_check",
        "look_at": list(look_at),
        "radius_m": radius_m,
        "triggered_by": [str(k) for k in kinds],
        "sensors": sorted({str(e.sensor) for e in satellite}),
        "check_for": [SITE_CHECKS[k] for k in kinds if k in SITE_CHECKS],
    }
