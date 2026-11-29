from __future__ import annotations

import heapq
import json
import logging
import math
from collections import defaultdict
from dataclasses import dataclass, field

from pyproj import Transformer
from shapely import STRtree
from shapely.geometry import LineString, Point, mapping

from .cache import DiskCache
from .contract import stable_id
from .net import build_session
from .sites import OVERPASS_URL, Site

log = logging.getLogger(__name__)

HIGHWAY_PROFILE: dict[str, tuple[float, float]] = {
    "motorway": (12.0, 1.0),
    "trunk": (10.0, 1.0),
    "primary": (8.0, 1.0),
    "secondary": (7.0, 1.1),
    "tertiary": (6.0, 1.2),
    "unclassified": (4.0, 1.4),
    "residential": (4.0, 1.4),
    "living_street": (3.0, 1.8),
    "service": (3.0, 1.8),
    "track": (2.5, 3.0),
}
ARTERIAL = frozenset({"motorway", "trunk", "primary", "secondary"})
ACCESS_SITE_KINDS = frozenset({"aid_delivery", "designated", "emergency", "health", "shelter", "water", "energy"})
SECTORS = 8


@dataclass(frozen=True)
class RoadParams:
    margin_m: float = 1500.0
    gateway_min_m: float = 1000.0
    max_network_m: float = 4000.0
    max_routes: int = 4
    max_shared: float = 0.7
    site_ring_m: float = 300.0
    max_snap_m: float = 300.0
    max_sites: int = 8


@dataclass(frozen=True)
class RoadSegment:
    segment_id: str
    way_id: int
    highway: str
    name: str | None
    a: str
    b: str
    line_utm: LineString
    line_wgs84: tuple[tuple[float, float], ...]

    @property
    def length_m(self) -> float:
        return float(self.line_utm.length)

    @property
    def half_width_m(self) -> float:
        return HIGHWAY_PROFILE[self.highway][0]

    @property
    def cost(self) -> float:
        return self.length_m * HIGHWAY_PROFILE[self.highway][1]

    @property
    def label(self) -> str:
        return f"{self.name or self.highway} (osm way {self.way_id})"


@dataclass
class AccessRoute:
    site: Site
    sector: int
    segments: list[int]
    length_m: float
    gateway: str
    cost: float
    arterial: bool


@dataclass
class SiteAccess:
    site: Site
    snap_m: float
    node: str | None
    routes: list[AccessRoute] = field(default_factory=list)
    ring: list[int] = field(default_factory=list)


@dataclass
class RoadNetwork:
    epsg: int
    segments: list[RoadSegment]
    adjacency: dict[str, list[tuple[str, int]]]
    node_xy: dict[str, tuple[float, float]]

    def tree(self) -> STRtree:
        return STRtree([s.line_utm for s in self.segments])


def base_highway(tag: str | None) -> str | None:
    if not tag:
        return None
    base = tag.removesuffix("_link")
    return base if base in HIGHWAY_PROFILE else None


def overpass_query(bbox: tuple[float, float, float, float]) -> str:
    w, s, e, n = bbox
    classes = "|".join(HIGHWAY_PROFILE)
    return (
        "[out:json][timeout:90];"
        f'way["highway"~"^({classes})(_link)?$"]["area"!="yes"]["access"!~"^(private|no)$"]'
        f'["service"!~"^(parking_aisle|driveway|drive-through)$"]({s},{w},{n},{e});'
        "out body geom;"
    )


def fetch_roads(bbox: tuple[float, float, float, float], cache: DiskCache, offline: bool = False, timeout: int = 120) -> dict:
    body = overpass_query(bbox)
    key = cache.key("overpass-roads", body)
    raw = cache.get_bytes(key)
    if raw is None:
        if offline:
            raise RuntimeError("OSM road network not cached; run once online")
        r = build_session().post(OVERPASS_URL, data={"data": body}, timeout=timeout)
        r.raise_for_status()
        raw = r.content
        cache.put_bytes(key, raw, {"source": OVERPASS_URL, "bbox": list(bbox)})
    return json.loads(raw)


def _node_keys(el: dict) -> list[str]:
    geom = el.get("geometry") or []
    nodes = el.get("nodes") or []
    if len(nodes) == len(geom):
        return [f"n{n}" for n in nodes]
    return [f"c{p['lon']:.7f},{p['lat']:.7f}" for p in geom]


def build_network(payload: dict, epsg: int) -> RoadNetwork:
    fwd = Transformer.from_crs(4326, epsg, always_xy=True).transform
    ways = []
    uses: dict[str, int] = defaultdict(int)
    canonical: dict[str, str] = {}
    for el in payload.get("elements", []):
        if el.get("type") != "way":
            continue
        tags = el.get("tags") or {}
        hw = base_highway(tags.get("highway"))
        geom = el.get("geometry") or []
        if hw is None or len(geom) < 2:
            continue
        keys = [canonical.setdefault(f"{p['lon']:.7f},{p['lat']:.7f}", k) for k, p in zip(_node_keys(el), geom, strict=True)]
        for k in keys:
            uses[k] += 1
        ways.append((el["id"], hw, tags.get("name:en") or tags.get("name") or tags.get("ref"), keys, geom))

    segments: list[RoadSegment] = []
    node_xy: dict[str, tuple[float, float]] = {}
    adjacency: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for way_id, hw, name, keys, geom in ways:
        start = 0
        for i in range(1, len(keys)):
            if i < len(keys) - 1 and uses[keys[i]] < 2:
                continue
            pts = geom[start : i + 1]
            lonlat = tuple((float(p["lon"]), float(p["lat"])) for p in pts)
            xy = [fwd(lon, lat) for lon, lat in lonlat]
            line = LineString(xy)
            if line.length > 0:
                idx = len(segments)
                a, b = keys[start], keys[i]
                segments.append(RoadSegment(stable_id("osm-way", way_id, start), way_id, hw, name, a, b, line, lonlat))
                node_xy.setdefault(a, xy[0])
                node_xy.setdefault(b, xy[-1])
                adjacency[a].append((b, idx))
                adjacency[b].append((a, idx))
            start = i
    return RoadNetwork(epsg, segments, dict(adjacency), node_xy)


def dijkstra(net: RoadNetwork, source: str, blocked: frozenset[int] = frozenset(), max_cost: float = math.inf):
    dist = {source: 0.0}
    prev: dict[str, tuple[str, int]] = {}
    heap = [(0.0, source)]
    while heap:
        d, u = heapq.heappop(heap)
        if d > dist.get(u, math.inf) or d > max_cost:
            continue
        for v, seg in net.adjacency.get(u, ()):
            if seg in blocked:
                continue
            nd = d + net.segments[seg].cost
            if nd < dist.get(v, math.inf):
                dist[v] = nd
                prev[v] = (u, seg)
                heapq.heappush(heap, (nd, v))
    return dist, prev


def path_segments(prev: dict[str, tuple[str, int]], target: str) -> list[int]:
    out = []
    node = target
    while node in prev:
        node, seg = prev[node]
        out.append(seg)
    return out[::-1]


def select_access_sites(sites: list[Site], bbox_utm_poly, epsg: int, max_sites: int) -> list[Site]:
    fwd = Transformer.from_crs(4326, epsg, always_xy=True).transform
    inside = [s for s in sites if bbox_utm_poly.contains(Point(*fwd(s.lon, s.lat)))]
    operator = [s for s in inside if s.source == "operator"]
    pool = operator or [s for s in inside if s.kind in ACCESS_SITE_KINDS and s.weight >= 0.7]
    pool.sort(key=lambda s: (-s.weight, s.name))
    return pool[:max_sites]


def _bearing_sector(origin: tuple[float, float], xy: tuple[float, float]) -> int:
    angle = math.degrees(math.atan2(xy[0] - origin[0], xy[1] - origin[1])) % 360.0
    return int(((angle + 180.0 / SECTORS) % 360.0) // (360.0 / SECTORS))


def site_access(net: RoadNetwork, site: Site, params: RoadParams, tree: STRtree | None = None) -> SiteAccess:
    fwd = Transformer.from_crs(4326, net.epsg, always_xy=True).transform
    pt = Point(*fwd(site.lon, site.lat))
    tree = tree or net.tree()
    nearest = tree.nearest(pt)
    if nearest is None:
        return SiteAccess(site, math.inf, None)
    seg = net.segments[int(nearest)]
    snap = float(seg.line_utm.distance(pt))
    if snap > params.max_snap_m:
        return SiteAccess(site, snap, None)
    node = min((seg.a, seg.b), key=lambda k: Point(net.node_xy[k]).distance(pt))
    ring = [int(i) for i in tree.query(pt.buffer(params.site_ring_m), predicate="intersects")]
    acc = SiteAccess(site, snap, node, ring=sorted(ring))
    acc.routes = access_routes(net, node, (pt.x, pt.y), site, params)
    return acc


def access_routes(
    net: RoadNetwork,
    node: str,
    origin: tuple[float, float],
    site: Site,
    params: RoadParams,
    blocked: frozenset[int] = frozenset(),
    arterial_only: bool = False,
) -> list[AccessRoute]:
    dist, prev = dijkstra(net, node, blocked, params.max_network_m * 3.0)
    arterial_nodes = {k for s in net.segments if s.highway in ARTERIAL for k in (s.a, s.b)}
    best: dict[int, tuple[float, str]] = {}
    arterial = True
    for arterial in (True,) if arterial_only else (True, False):
        for k, d in dist.items():
            if arterial and k not in arterial_nodes:
                continue
            xy = net.node_xy[k]
            if math.dist(xy, origin) < params.gateway_min_m:
                continue
            sector = _bearing_sector(origin, xy)
            if sector not in best or d < best[sector][0]:
                best[sector] = (d, k)
        if best:
            break
    routes: list[AccessRoute] = []
    for sector, (cost, gate) in sorted(best.items(), key=lambda kv: kv[1][0]):
        segs = path_segments(prev, gate)
        if not segs:
            continue
        if any(_shared_fraction(net, segs, r.segments) > params.max_shared for r in routes):
            continue
        routes.append(AccessRoute(site, sector, segs, sum(net.segments[i].length_m for i in segs), gate, cost, arterial))
        if len(routes) >= params.max_routes:
            break
    return routes


def _shared_fraction(net: RoadNetwork, a: list[int], b: list[int]) -> float:
    total = sum(net.segments[i].length_m for i in a) or 1.0
    common = set(a) & set(b)
    return sum(net.segments[i].length_m for i in common) / total


def criticality(accesses: list[SiteAccess]) -> dict[int, float]:
    crit: dict[int, float] = defaultdict(float)
    for acc in accesses:
        if not acc.routes:
            continue
        share = 1.0 / len(acc.routes)
        for r in acc.routes:
            for seg in set(r.segments):
                crit[seg] += acc.site.weight * share
        for seg in acc.ring:
            crit[seg] = max(crit[seg], 0.5 * acc.site.weight)
    return dict(crit)


def segment_feature(seg: RoadSegment, props: dict) -> dict:
    return {
        "type": "Feature",
        "id": seg.segment_id,
        "geometry": mapping(LineString(seg.line_wgs84)),
        "properties": {
            "segment_id": seg.segment_id,
            "osm_way": seg.way_id,
            "highway": seg.highway,
            "name": seg.name,
            "length_m": round(seg.length_m, 1),
            **props,
        },
    }
