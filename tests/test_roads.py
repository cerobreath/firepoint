import json
from pathlib import Path

import numpy as np
import pytest
import rasterio
from shapely.geometry import Point, box, shape

from firepoint_eo import screen as screen_mod
from firepoint_eo.access import AccessParams, assess
from firepoint_eo.config import load
from firepoint_eo.contract import Evidence, EvidenceKind, Sensor
from firepoint_eo.fusion import fuse
from firepoint_eo.geo import reproject
from firepoint_eo.pipeline import make_grid
from firepoint_eo.roadraster import grid_transform, rasterize_roads
from firepoint_eo.roads import RoadParams, build_network, criticality, select_access_sites, site_access
from firepoint_eo.s1roads import components as s1_components
from firepoint_eo.s2roads import RoadChangeParams, detect
from firepoint_eo.sites import Site

LON0, LAT0 = 30.0, 50.0
STEP_M = 200.0
N = 13
DLAT = STEP_M / 111_320.0
DLON = STEP_M / 71_700.0
EPSG = 32636
T = "2026-09-09T09:00:00+00:00"


def node_id(i, j):
    return 1000 + i * N + j


def coord(i, j):
    return {"lon": LON0 + (j - N // 2) * DLON, "lat": LAT0 + (i - N // 2) * DLAT}


def grid_payload(skip_rows=()):
    ways, wid = [], 1
    for i in range(N):
        if i in skip_rows:
            continue
        hw = "primary" if i in (0, N - 1) else "residential"
        ways.append(
            {"type": "way", "id": wid, "nodes": [node_id(i, j) for j in range(N)], "geometry": [coord(i, j) for j in range(N)], "tags": {"highway": hw}}
        )
        wid += 1
    for j in range(N):
        hw = "primary" if j in (0, N - 1) else "residential"
        ways.append(
            {"type": "way", "id": wid, "nodes": [node_id(i, j) for i in range(N)], "geometry": [coord(i, j) for i in range(N)], "tags": {"highway": hw}}
        )
        wid += 1
    ways.append({"type": "way", "id": 999, "geometry": [coord(0, 0), coord(1, 1)], "tags": {"highway": "footway"}})
    return {"elements": ways}


CENTRE_SITE = Site("Aid point (test)", "aid_delivery", LON0, LAT0, 1.0, "operator")


@pytest.fixture(scope="module")
def net():
    return build_network(grid_payload(), EPSG)


def test_ways_are_split_at_junctions_and_unknown_highways_dropped(net):
    assert len(net.segments) == 2 * N * (N - 1)
    assert all(abs(s.length_m - STEP_M) < 2.0 for s in net.segments)
    assert {s.highway for s in net.segments} == {"primary", "residential"}


def test_access_routes_reach_the_arterial_ring_from_distinct_directions(net):
    acc = site_access(net, CENTRE_SITE, RoadParams())
    assert acc.node is not None and acc.snap_m < 1.0
    assert len(acc.routes) == 4
    assert len({r.sector for r in acc.routes}) == 4
    arterial_nodes = {k for seg in net.segments if seg.highway == "primary" for k in (seg.a, seg.b)}
    assert all(r.gateway in arterial_nodes for r in acc.routes)
    shared = set(acc.routes[0].segments)
    assert all(len(shared & set(r.segments)) <= 1 for r in acc.routes[1:])


def test_site_outside_the_network_is_off_network(net):
    far = Site("far", "aid_delivery", LON0 + 0.5, LAT0, 1.0, "operator")
    assert site_access(net, far, RoadParams()).node is None


def test_operator_sites_take_precedence_over_osm_sites():
    grid = make_grid((LON0 - 0.02, LAT0 - 0.01, LON0 + 0.02, LAT0 + 0.01), 10.0)
    osm = Site("hospital", "health", LON0 + 0.001, LAT0, 0.9, "osm:node/1")
    school = Site("school", "school", LON0 + 0.002, LAT0, 0.5, "osm:node/2")
    chosen = select_access_sites([osm, school, CENTRE_SITE], box(*grid.bbox_utm), grid.epsg, 8)
    assert chosen == [CENTRE_SITE]
    assert select_access_sites([osm, school], box(*grid.bbox_utm), grid.epsg, 8) == [osm]


def evidence_on(net, idx, kind=EvidenceKind.ROAD_SURFACE_CHANGE, sensor=Sensor.S2, conf=0.45, unc=15.0):
    mid = reproject(net.segments[idx].line_utm.interpolate(0.5, normalized=True), EPSG, 4326)
    return Evidence(
        kind=kind,
        sensor=sensor,
        observed_at=T,
        geometry={"type": "Point", "coordinates": [mid.x, mid.y]},
        centroid=(mid.x, mid.y),
        position_uncertainty_m=unc,
        confidence=conf,
        magnitude=6.0,
        magnitude_unit="z",
        area_m2=300.0,
    )


def test_suspect_on_a_route_creates_a_camera_task_and_a_detour(net):
    acc = site_access(net, CENTRE_SITE, RoadParams())
    crit = criticality([acc])
    route = acc.routes[0]
    target = route.segments[len(route.segments) // 2]
    res = assess([evidence_on(net, target)], net, [acc], crit)
    assert len(res.tasks) == 1
    task = res.tasks[0]
    assert task["segment_id"] == net.segments[target].segment_id and task["kind"] == "road_check"
    look = reproject(Point(task["look_at"]), 4326, EPSG)
    assert net.segments[target].line_utm.distance(look) < 0.5
    assert shape(task["corridor"]).contains(Point(task["look_at"]))
    assert task["indication"] == "possible_obstruction" and task["sites"] == [CENTRE_SITE.name]
    site = res.sites[0]
    assert site["status"] == "access_reduced" and site["routes_with_suspect"] >= 1
    enriched = res.evidence[0]
    assert enriched.evidence_id == evidence_on(net, target).evidence_id
    assert enriched.attrs["access"]["status"] == "unverified_satellite_indication"
    assert enriched.attrs["camera_task"]["task_id"] == task["task_id"]


def test_every_approach_blocked_reports_no_alternative(net):
    acc = site_access(net, CENTRE_SITE, RoadParams())
    first_hops = [idx for _, idx in net.adjacency[acc.node]]
    res = assess([evidence_on(net, i, conf=0.6) for i in first_hops], net, [acc], criticality([acc]))
    assert res.sites[0]["status"] == "no_alternative_found"
    assert len(res.tasks) == len(first_hops)


def test_coarse_s3_pixel_only_flags_fire_nearby(net):
    acc = site_access(net, CENTRE_SITE, RoadParams())
    s3 = Evidence(
        kind=EvidenceKind.FRP_HOTSPOT,
        sensor=Sensor.S3,
        observed_at=T,
        geometry={"type": "Point", "coordinates": [LON0, LAT0]},
        centroid=(LON0, LAT0),
        position_uncertainty_m=800.0,
        confidence=0.8,
        magnitude=20.0,
        magnitude_unit="MW",
    )
    res = assess([s3], net, [acc], criticality([acc]))
    assert res.tasks == [] and "access" not in res.evidence[0].attrs
    assert any(st.fire_nearby for st in res.segments.values())
    assert res.sites[0]["status"] == "no_indication"


def test_weak_evidence_below_threshold_makes_no_task(net):
    acc = site_access(net, CENTRE_SITE, RoadParams())
    idx = acc.routes[0].segments[1]
    res = assess([evidence_on(net, idx, conf=0.1)], net, [acc], criticality([acc]), params=AccessParams())
    assert res.tasks == []
    assert res.evidence[0].attrs["access"]["indication"] == "no_indication"


def test_fused_candidate_carries_access_task_and_ranks_above_an_equal_off_road_one(net):
    acc = site_access(net, CENTRE_SITE, RoadParams())
    on_road = evidence_on(net, acc.routes[0].segments[2])
    res = assess([on_road], net, [acc], criticality([acc]))
    off_road = Evidence(
        kind=EvidenceKind.ROAD_SURFACE_CHANGE,
        sensor=Sensor.S2,
        observed_at=T,
        geometry={"type": "Point", "coordinates": [LON0 + 0.3, LAT0]},
        centroid=(LON0 + 0.3, LAT0),
        position_uncertainty_m=15.0,
        confidence=0.45,
        magnitude=6.0,
        magnitude_unit="z",
        area_m2=300.0,
    )
    cands = fuse([*res.evidence, off_road])
    assert cands[0].access is not None and cands[0].camera_task["kind"] == "road_check"
    assert cands[1].access is None and cands[1].camera_task["kind"] == "site_check"
    props = cands[0].to_feature()["properties"]
    assert props["access"]["indication"] == "possible_obstruction" and props["camera_task"]["look_at"]


def test_thermal_only_candidate_gets_no_camera_task():
    cam = Evidence(
        kind=EvidenceKind.THERMAL_ANOMALY,
        sensor=Sensor.THERMAL_GROUND,
        observed_at=T,
        geometry={"type": "Point", "coordinates": [LON0, LAT0]},
        centroid=(LON0, LAT0),
        position_uncertainty_m=150.0,
        confidence=0.6,
        magnitude=5.0,
        magnitude_unit="z",
    )
    c = fuse([cam])[0]
    assert c.camera_task is None and "camera_task" not in c.to_feature()["properties"]


def road_scene(shape_hw=(60, 60), seed=1):
    rng = np.random.default_rng(seed)
    labels = np.zeros(shape_hw, dtype=np.int32)
    labels[28:31, :] = 1
    labels[:, 40:42] = 2
    base = np.array([0.08, 0.09, 0.10, 0.20, 0.25, 0.22], dtype=np.float32)[:, None, None]
    pre = np.stack([base + rng.normal(0, 0.004, (6, *shape_hw)).astype(np.float32) for _ in range(5)])
    post = (base + rng.normal(0, 0.004, (6, *shape_hw)).astype(np.float32))[None]
    return labels, pre, post


def test_s2_road_change_flags_a_bright_patch_on_the_road_only():
    labels, pre, post = road_scene()
    post[0, :4, 29:31, 10:13] += 0.12
    post[0, :, 5:8, 5:8] += 0.2
    tr = grid_transform((500000.0, 5540000.0, 500600.0, 5540600.0), 10.0)
    comps, *_ = detect(pre, post, labels, tr, EPSG, RoadChangeParams())
    assert len(comps) == 1
    assert comps[0].segment == 0 and comps[0].n_pixels >= 2


def test_s2_road_change_ignores_a_global_brightness_shift_and_single_pixels():
    labels, pre, post = road_scene()
    post += 0.03
    post[0, :, 29, 50] += 0.2
    tr = grid_transform((500000.0, 5540000.0, 500600.0, 5540600.0), 10.0)
    comps, *_ = detect(pre, post, labels, tr, EPSG, RoadChangeParams())
    assert comps == []


def test_s2_road_change_skips_vegetated_pixels():
    labels, pre, post = road_scene()
    pre[:, 3] = 0.45
    pre[:, 2] = 0.04
    post[0, :4, 29:31, 10:13] += 0.12
    tr = grid_transform((500000.0, 5540000.0, 500600.0, 5540600.0), 10.0)
    comps, *_ = detect(pre, post, labels, tr, EPSG, RoadChangeParams())
    assert comps == []


def write_point_z(path: Path, net, hot_segment: int, z_value: float = 6.0):
    grid = make_grid((LON0 - 0.02, LAT0 - 0.01, LON0 + 0.02, LAT0 + 0.01), 10.0)
    tr = grid_transform(grid.bbox_utm, 10.0)
    labels = rasterize_roads(net, (grid.height, grid.width), tr)
    z = np.full((grid.height, grid.width), 1.0, dtype=np.float32)
    seg_px = np.argwhere(labels == hot_segment + 1)
    for r, c in seg_px[: max(len(seg_px) // 3, 2)]:
        z[r, c] = z_value
    z[0:3, 0:3] = 9.0
    profile = dict(driver="GTiff", width=grid.width, height=grid.height, count=1, crs=f"EPSG:{grid.epsg}", transform=tr, dtype="float32", nodata=np.nan)
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(path, "w", **profile) as ds:
        ds.write(z, 1)
    return grid


def test_s1_road_sampling_finds_change_on_the_road_not_off_it(net, tmp_path):
    acc = site_access(net, CENTRE_SITE, RoadParams())
    target = acc.routes[0].segments[1]
    write_point_z(tmp_path / "point_z.tif", net, target)
    comps = s1_components(tmp_path, net)
    assert len(comps) == 1 and comps[0].segment == target


def test_screen_end_to_end_produces_road_tasks_from_satellite_evidence(tmp_path, monkeypatch, net):
    p = tmp_path / "c.toml"
    sites = tmp_path / "sites.geojson"
    sites.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "geometry": {"type": "Point", "coordinates": [LON0, LAT0]},
                        "properties": {"name": CENTRE_SITE.name, "kind": "aid_delivery"},
                    }
                ],
            }
        )
    )
    p.write_text(
        f'name="t"\n[aoi]\ncenter=[{LAT0},{LON0}]\nradius_m=1300\n[event]\ntime="2026-09-09T06:00:00"\n'
        f'[output]\ndir="{tmp_path / "out"}"\ncache_dir="{tmp_path / "cache"}"\n[sites]\nosm=false\ndesignated="{sites}"\n'
        "[validation]\nplacebo_days=0\n"
    )
    cfg = load(p)
    acc = site_access(net, CENTRE_SITE, RoadParams())
    target = acc.routes[0].segments[2]
    seg_line = net.segments[target].line_utm

    monkeypatch.setattr(screen_mod, "hotspots", lambda *a, **k: ([], []))
    monkeypatch.setattr(screen_mod, "fetch_roads", lambda *a, **k: grid_payload())

    def fake_s1(rc):
        rc.out_dir.mkdir(parents=True, exist_ok=True)
        (rc.out_dir / "manifest.json").write_text(
            json.dumps({"event_utc": T, "post_event_scenes": [{"acquired": T, "scene_id": "S1A_TEST"}], "track": "asc", "stats": {"method": "pwtt"}})
        )
        (rc.out_dir / "zones.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": []}))
        grid = make_grid(rc.bbox, 10.0)
        tr = grid_transform(grid.bbox_utm, 10.0)
        z = np.full((grid.height, grid.width), 1.0, dtype=np.float32)
        labels = rasterize_roads(net_for(grid.epsg), (grid.height, grid.width), tr)
        px = np.argwhere(labels == target + 1)
        for r, c in px[: max(len(px) // 3, 2)]:
            z[r, c] = 7.0
        profile = dict(driver="GTiff", width=grid.width, height=grid.height, count=1, crs=f"EPSG:{grid.epsg}", transform=tr, dtype="float32", nodata=np.nan)
        with rasterio.open(rc.out_dir / "point_z.tif", "w", **profile) as ds:
            ds.write(z, 1)
        return {}

    def net_for(epsg):
        assert epsg == EPSG
        return net

    def fake_burn(bbox, event, out_dir, *a, **k):
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "s2_manifest.json").write_text(json.dumps({"event_utc": T, "scenes": [], "post_scenes": []}))
        (out_dir / "s2_burn.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": []}))
        return {}

    def fake_road_change(bbox, event, out_dir, cache, network, *a, **k):
        out_dir.mkdir(parents=True, exist_ok=True)
        mid = reproject(seg_line.interpolate(0.3, normalized=True), EPSG, 4326)
        f = {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [mid.x, mid.y]},
            "properties": {
                "kind": "road_surface_change",
                "centroid": [mid.x, mid.y],
                "area_m2": 300.0,
                "n_pixels": 3,
                "peak_context_z": 8.0,
                "mean_context_z": 6.0,
                "segment_index": target,
                "segment_indices": [target],
                "segment_id": network.segments[target].segment_id,
                "brightness_change": 0.05,
                "position_uncertainty_m": 15,
            },
        }
        (out_dir / "road_change.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [f]}))
        m = {
            "event_utc": T,
            "post_dates": [T],
            "post_scenes": ["S2B_TEST"],
            "components": 1,
            "placebo": {"status": "ok", "components_placebo": 0, "components_real": 1},
        }
        (out_dir / "s2_roads_manifest.json").write_text(json.dumps(m))
        return m

    monkeypatch.setattr(screen_mod, "run_s1", fake_s1)
    monkeypatch.setattr(screen_mod, "run_burn", fake_burn)
    monkeypatch.setattr(screen_mod, "run_road_change", fake_road_change)
    manifest, code = screen_mod.screen(cfg)

    assert code == 0, manifest["stages"]
    assert manifest["stages"]["roads"]["access_routes"] == 4
    assert manifest["stages"]["s1_roads"]["components"] == 1
    assert manifest["stages"]["access"]["camera_tasks"] == 1
    out = tmp_path / "out"
    tasks = json.loads((out / "access" / "camera_tasks.geojson").read_text())["features"]
    assert len(tasks) == 1 and tasks[0]["properties"]["sensors"] == ["sentinel-1", "sentinel-2"]
    cands = json.loads((out / "candidates.geojson").read_text())
    assert cands["schema_version"] == "1.1"
    top = cands["features"][0]["properties"]
    assert top["camera_task"]["kind"] == "road_check" and top["access"]["sites"] == [CENTRE_SITE.name]
    assert top["status"] == "pending_review"
    on_road = [f["properties"] for f in cands["features"] if "access" in f["properties"]]
    assert {s for c in on_road for s in c["sensors"]} == {"sentinel-1", "sentinel-2"}
    assert {c["camera_task"]["task_id"] for c in on_road} == {tasks[0]["id"]}
    assert manifest["access"]["sites"][0]["status"] == "access_reduced"
    segs = json.loads((out / "access" / "road_segments.geojson").read_text())["features"]
    assert any(f["properties"]["indication"] != "no_indication" for f in segs)
    routes = json.loads((out / "access" / "routes.geojson").read_text())["features"]
    assert {f["properties"]["variant"] for f in routes} == {"baseline", "avoiding_suspects"}


def line_way(way_id, points, highway, ids=None):
    geom = [{"lon": LON0 + dx / 71_700.0, "lat": LAT0 + dy / 111_320.0} for dx, dy in points]
    return {"type": "way", "id": way_id, "nodes": ids or [way_id * 100 + i for i in range(len(points))], "geometry": geom, "tags": {"highway": highway}}


def dead_end_payload():
    centre = 1
    return {
        "elements": [
            {**line_way(10, [(0, 0), (0, 1200)], "residential"), "nodes": [centre, 1001]},
            {**line_way(11, [(0, 1200), (0, 2000)], "residential"), "nodes": [1001, 1002]},
            {**line_way(12, [(-500, 2000), (0, 2000), (500, 2000)], "primary"), "nodes": [1201, 1002, 1203]},
            {**line_way(13, [(0, 0), (0, -1100)], "residential"), "nodes": [centre, 1301]},
        ]
    }


def test_blocking_the_only_way_to_the_arterial_network_is_not_a_detour_into_a_dead_end():
    net = build_network(dead_end_payload(), EPSG)
    acc = site_access(net, CENTRE_SITE, RoadParams())
    assert len(acc.routes) == 1 and acc.routes[0].arterial
    first = acc.routes[0].segments[0]
    res = assess([evidence_on(net, first, conf=0.6)], net, [acc], criticality([acc]))
    assert res.sites[0]["status"] == "no_alternative_found"
    assert res.sites[0]["detour_m"] is None


def test_detour_is_never_negative(net):
    acc = site_access(net, CENTRE_SITE, RoadParams())
    res = assess([evidence_on(net, acc.routes[0].segments[0], conf=0.6)], net, [acc], criticality([acc]))
    assert res.sites[0]["detour_m"] is not None and res.sites[0]["detour_m"] >= 0


def test_coincident_osm_nodes_are_one_graph_node():
    payload = {
        "elements": [
            line_way(1, [(0, 0), (0, 300)], "residential", ids=[1, 2]),
            line_way(2, [(0, 300), (300, 300)], "residential", ids=[3, 4]),
        ]
    }
    net = build_network(payload, EPSG)
    assert len(net.segments) == 2
    assert net.segments[0].b == net.segments[1].a


def test_access_boost_is_capped_whatever_the_criticality(net):
    from firepoint_eo.access import access_boost

    e = evidence_on(net, 0)
    shared = {"obstruction_likelihood": 0.5, "criticality": 8.0, "segments": [{"road": "x"}], "sites": [], "indication": "possible_obstruction"}
    factor, _, _ = access_boost([replace_attrs(e, {"access": shared})], gain=1.0)
    assert factor == 1.5


def replace_attrs(e, attrs):
    from dataclasses import replace

    return replace(e, attrs=attrs, evidence_id=e.evidence_id)


def test_s3_fire_flags_segments_whatever_the_evidence_order(net):
    acc = site_access(net, CENTRE_SITE, RoadParams(max_routes=1))
    off_corridor = next(i for i in range(len(net.segments)) if i not in criticality([acc]))
    sharp = evidence_on(net, off_corridor, conf=0.5)
    s3 = Evidence(
        kind=EvidenceKind.FRP_HOTSPOT,
        sensor=Sensor.S3,
        observed_at=T,
        geometry={"type": "Point", "coordinates": list(sharp.centroid)},
        centroid=sharp.centroid,
        position_uncertainty_m=800.0,
        confidence=0.8,
        magnitude=20.0,
        magnitude_unit="MW",
    )
    for order in ([s3, sharp], [sharp, s3]):
        res = assess(order, net, [acc], criticality([acc]))
        assert res.segments[off_corridor].fire_nearby


def test_ring_only_segments_are_not_reported_as_on_an_access_route(net):
    from firepoint_eo.access import segments_geojson

    acc = site_access(net, CENTRE_SITE, RoadParams(max_routes=1))
    res = assess([], net, [acc], criticality([acc]))
    feats = {f["properties"]["segment_id"]: f["properties"] for f in segments_geojson(net, res)["features"]}
    on_route = {net.segments[i].segment_id for i in acc.routes[0].segments}
    ring_only = {net.segments[i].segment_id for i in acc.ring} - on_route
    assert ring_only and not any(feats[s]["on_access_route"] for s in ring_only)
    assert all(feats[s]["on_access_route"] for s in on_route)


def test_s2_component_brightness_is_measured_on_the_component_not_the_whole_road():
    labels, pre, post = road_scene()
    post[0, :4, 29:31, 10:13] += 0.12
    post[0, :3, 28:31, 30:60] -= 0.03
    tr = grid_transform((500000.0, 5540000.0, 500600.0, 5540600.0), 10.0)
    comps, *_ = detect(pre, post, labels, tr, EPSG, RoadChangeParams())
    bright = [c for c in comps if c.extras.get("brightness", 0) > 0.05]
    assert len(bright) == 1
