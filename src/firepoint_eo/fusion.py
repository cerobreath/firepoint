from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass

from pyproj import Transformer
from shapely import STRtree
from shapely.geometry import Point, mapping, shape
from shapely.ops import unary_union

from .access import access_boost, access_rationale, site_task
from .contract import Evidence, EvidenceKind, InspectionCandidate, stable_id
from .geo import reproject
from .sites import Site


@dataclass(frozen=True)
class FusionParams:
    site_decay_m: float = 400.0
    site_radius_m: float = 2000.0
    site_gain: float = 1.5
    sharp_max_m: float = 100.0
    locate_max_m: float = 500.0
    access_gain: float = 1.0


class _UF:
    def __init__(self, n: int):
        self.p = list(range(n))

    def find(self, a: int) -> int:
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


def _utm_epsg(lon: float, lat: float) -> int:
    return (32600 if lat >= 0 else 32700) + int((lon + 180) // 6) + 1


def _nearest_site(location: Point, epsg: int, sites: list[Site], radius_m: float) -> dict | None:
    fwd = Transformer.from_crs(4326, epsg, always_xy=True).transform
    measured = [(location.distance(Point(*fwd(site.lon, site.lat))), site) for site in sites]
    within = [(d, site) for d, site in measured if d <= radius_m]
    if not within:
        return None
    distance, site = min(within, key=lambda pair: pair[0])
    return {"name": site.name, "kind": site.kind, "distance_m": round(distance, 1), "source": site.source}


def fuse(evidence: list[Evidence], sites: list[Site] | None = None, params: FusionParams = FusionParams()) -> list[InspectionCandidate]:
    if not evidence:
        return []
    obstructions = [e for e in evidence if e.kind == EvidenceKind.ACCESS_OBSTRUCTION]
    if obstructions:
        candidates = fuse([e for e in evidence if e.kind != EvidenceKind.ACCESS_OBSTRUCTION], sites, params)
        fire_candidates = list(candidates)
        for event in sorted(obstructions, key=lambda e: e.evidence_id):
            epsg = _utm_epsg(*event.centroid)
            location = reproject(shape(event.geometry), 4326, epsg)
            nearest = min(fire_candidates, key=lambda c: location.distance(reproject(shape(c.geometry), 4326, epsg)), default=None)
            if nearest is not None and location.distance(reproject(shape(nearest.geometry), 4326, epsg)) <= event.position_uncertainty_m:
                nearest.evidence = sorted([*nearest.evidence, event], key=lambda e: (e.observed_at, e.evidence_id))
                nearest.sensors = sorted({*nearest.sensors, str(event.sensor)})
                continue
            candidates.append(
                InspectionCandidate(
                    candidate_id=stable_id(event.evidence_id),
                    centroid=event.centroid,
                    geometry=event.geometry,
                    position_uncertainty_m=event.position_uncertainty_m,
                    score=0.0,
                    confidence=0.0,
                    rank=0,
                    sensors=[str(event.sensor)],
                    first_observed=event.observed_at,
                    last_observed=event.observed_at,
                    evidence=[event],
                    nearest_site=_nearest_site(location, epsg, sites or [], params.site_radius_m),
                    rationale=["access obstruction; no fire confidence"],
                )
            )
        for rank, candidate in enumerate(candidates, 1):
            candidate.rank = rank
        return candidates
    lon0 = sum(e.centroid[0] for e in evidence) / len(evidence)
    lat0 = sum(e.centroid[1] for e in evidence) / len(evidence)
    epsg = _utm_epsg(lon0, lat0)
    fwd = Transformer.from_crs(4326, epsg, always_xy=True).transform
    inv = Transformer.from_crs(epsg, 4326, always_xy=True).transform

    geoms = [reproject(shape(e.geometry), 4326, epsg) for e in evidence]
    sharp_idx = [i for i, e in enumerate(evidence) if e.position_uncertainty_m <= params.sharp_max_m]
    coarse_idx = [i for i, e in enumerate(evidence) if e.position_uncertainty_m > params.sharp_max_m]

    uf = _UF(len(evidence))
    if sharp_idx:
        grown = [geoms[i].buffer(evidence[i].position_uncertainty_m) for i in sharp_idx]
        tree = STRtree(grown)
        for a, g in enumerate(grown):
            for b in tree.query(g, predicate="intersects"):
                if int(b) != a:
                    uf.union(sharp_idx[a], sharp_idx[int(b)])

    clusters: dict[int, list[int]] = defaultdict(list)
    for i in sharp_idx:
        clusters[uf.find(i)].append(i)
    roots = list(clusters)
    if roots:
        hulls = [unary_union([geoms[i] for i in clusters[r]]) for r in roots]
        hull_tree = STRtree(hulls)
    for i in coarse_idx:
        circle = geoms[i].buffer(evidence[i].position_uncertainty_m)
        hits = [roots[int(k)] for k in hull_tree.query(circle, predicate="intersects")] if roots else []
        if hits:
            for r in hits:
                clusters[r].append(i)
        else:
            clusters[i].append(i)

    site_pts = [(s, Point(*fwd(s.lon, s.lat))) for s in (sites or [])]
    site_tree = STRtree([p for _, p in site_pts]) if site_pts else None

    out: list[InspectionCandidate] = []
    for members in clusters.values():
        ev = sorted((evidence[i] for i in members), key=lambda e: (e.observed_at, e.evidence_id))
        per_sensor: dict[str, float] = {}
        for e in ev:
            if e.kind == EvidenceKind.ACCESS_OBSTRUCTION:
                continue
            per_sensor[str(e.sensor)] = max(per_sensor.get(str(e.sensor), 0.0), e.confidence)
        conf = 1.0 - math.prod(1.0 - c for c in per_sensor.values())

        best_m = min(e.position_uncertainty_m for e in ev)
        anchors = [geoms[i] for i in members if evidence[i].position_uncertainty_m <= max(params.sharp_max_m, best_m)]
        loc = unary_union(anchors)
        c = loc.centroid
        locating = [i for i in members if evidence[i].position_uncertainty_m <= max(params.locate_max_m, best_m)]
        radius_m = max(evidence[i].position_uncertainty_m for i in locating)
        rationale = [f"{s}: max confidence {v:.2f}" for s, v in sorted(per_sensor.items())]

        site_info, boost = None, 0.0
        if site_tree is not None:
            for k in site_tree.query(loc.buffer(params.site_radius_m)):
                site, pt = site_pts[int(k)]
                d = float(loc.distance(pt))
                if d <= params.site_radius_m:
                    b = site.weight * math.exp(-d / params.site_decay_m)
                    if b > boost:
                        boost = b
                        site_info = {"name": site.name, "kind": site.kind, "distance_m": round(d, 1), "source": site.source}
        if site_info:
            rationale.append(f"near {site_info['kind']} '{site_info['name']}' at {site_info['distance_m']:.0f} m")

        access_factor, access, task = access_boost(ev, params.access_gain)
        if access:
            rationale.append(access_rationale(access))
        area = sum(e.area_m2 or 0.0 for e in ev if e.kind != EvidenceKind.ACCESS_OBSTRUCTION)
        size = 1.0 + math.log1p(area / 1000.0) / 5.0
        raw = conf * (1.0 + params.site_gain * boost) * size * access_factor
        lon, lat = inv(c.x, c.y)
        out.append(
            InspectionCandidate(
                candidate_id=stable_id(*sorted(e.evidence_id for e in ev)),
                centroid=(round(lon, 6), round(lat, 6)),
                geometry=mapping(reproject(loc, epsg, 4326)),
                position_uncertainty_m=round(radius_m, 1),
                score=raw,
                confidence=round(conf, 3),
                rank=0,
                sensors=sorted({str(e.sensor) for e in ev}),
                first_observed=ev[0].observed_at,
                last_observed=ev[-1].observed_at,
                evidence=ev,
                nearest_site=site_info,
                rationale=rationale,
                access=access,
                camera_task=task or site_task(ev, (round(lon, 6), round(lat, 6)), radius_m),
            )
        )

    top = max((c.score for c in out), default=0.0) or 1.0
    for cand in out:
        cand.score = round(100.0 * cand.score / top, 1)
    out.sort(key=lambda c: (-c.score, c.candidate_id))
    for i, cand in enumerate(out, 1):
        cand.rank = i
    return out
