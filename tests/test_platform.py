import json
from pathlib import Path

import numpy as np
import pytest
from affine import Affine

from firepoint_eo import screen as screen_mod
from firepoint_eo.cache import DiskCache
from firepoint_eo.config import ConfigError, load
from firepoint_eo.contract import Evidence, EvidenceKind, Sensor
from firepoint_eo.frp import read_hotspots
from firepoint_eo.fusion import fuse
from firepoint_eo.s2burn import _confirmed_labels, _evidence_mask
from firepoint_eo.sites import Site

T = "2026-09-09T09:00:00+00:00"


def ev(lon, lat, sensor=Sensor.S2, kind=EvidenceKind.ACTIVE_FIRE, unc=30.0, conf=0.7, t=T):
    return Evidence(
        kind=kind,
        sensor=sensor,
        observed_at=t,
        geometry={"type": "Point", "coordinates": [lon, lat]},
        centroid=(lon, lat),
        position_uncertainty_m=unc,
        confidence=conf,
        magnitude=1.0,
        magnitude_unit="px",
        area_m2=400.0,
    )


def test_evidence_id_is_deterministic_and_validated():
    assert ev(30.0, 50.0).evidence_id == ev(30.0, 50.0).evidence_id
    assert ev(30.0, 50.0).evidence_id != ev(30.001, 50.0).evidence_id
    with pytest.raises(ValueError):
        ev(30.0, 50.0, conf=1.2)
    with pytest.raises(ValueError):
        ev(30.0, 50.0, unc=-1)


def test_noisy_or_across_sensors_and_max_within_sensor():
    c = fuse([ev(30.0, 50.0, conf=0.7), ev(30.0001, 50.0, conf=0.5), ev(30.0, 50.0001, Sensor.S1, EvidenceKind.BACKSCATTER_CHANGE, 20, 0.5)])
    assert len(c) == 1
    assert c[0].confidence == pytest.approx(1 - 0.3 * 0.5, abs=1e-3)
    assert c[0].sensors == ["sentinel-1", "sentinel-2"]


def test_coarse_evidence_supports_but_does_not_chain():
    a, b = ev(30.000, 50.0), ev(30.012, 50.0)
    s3 = ev(30.006, 50.0, Sensor.S3, EvidenceKind.FRP_HOTSPOT, unc=800, conf=0.8)
    c = fuse([a, b, s3])
    assert len(c) == 2, "a 1 km S3 pixel must not merge two distinct sharp clusters"
    assert all("sentinel-3" in x.sensors for x in c)
    assert all(x.position_uncertainty_m == 30.0 for x in c), "location comes from sharp evidence"


def test_lonely_coarse_evidence_becomes_candidate_and_site_boost_ranks():
    s3 = ev(31.0, 50.0, Sensor.S3, EvidenceKind.FRP_HOTSPOT, unc=800, conf=0.8)
    near, far = ev(30.0, 50.0), ev(30.5, 50.0)
    c = fuse([s3, near, far], [Site("substation", "energy", 30.0003, 50.0, 0.9, "test")])
    assert len(c) == 3
    assert c[0].evidence[0] == near and c[0].nearest_site["kind"] == "energy"
    assert [x.rank for x in c] == [1, 2, 3] and c[0].score == 100.0


def test_fusion_is_order_independent():
    items = [ev(30.0, 50.0), ev(30.0002, 50.0, Sensor.S1, EvidenceKind.BACKSCATTER_CHANGE, 20, 0.4), ev(30.3, 50.1)]
    a = [(x.candidate_id, x.score) for x in fuse(items)]
    b = [(x.candidate_id, x.score) for x in fuse(list(reversed(items)))]
    assert a == b


METRES_PER_DEG_LON_AT_50N = 71_700.0


def east_of(lon, metres):
    return lon + metres / METRES_PER_DEG_LON_AT_50N


def test_single_sharp_member_keeps_its_own_uncertainty():
    c = fuse([ev(30.0, 50.0, Sensor.S1, EvidenceKind.BACKSCATTER_CHANGE, 15, 0.6)])
    assert c[0].position_uncertainty_m == 15.0


def test_uncertainty_is_the_worst_locating_member_when_a_camera_joins_an_s1_zone():
    s1 = ev(30.0, 50.0, Sensor.S1, EvidenceKind.BACKSCATTER_CHANGE, 15, 0.6)
    camera = ev(east_of(30.0, 80), 50.0, Sensor.THERMAL_GROUND, EvidenceKind.THERMAL_ANOMALY, 150, 0.8)
    c = fuse([s1, camera])
    assert len(c) == 1 and c[0].centroid == (30.0, 50.0)
    assert c[0].position_uncertainty_m == 150.0
    assert [x.position_uncertainty_m for x in fuse([camera, s1])] == [c[0].position_uncertainty_m]


def test_uncertainty_does_not_grow_with_the_spread_of_an_extended_event():
    chain = [ev(east_of(30.0, 20 * k), 50.0) for k in range(100)]
    c = fuse(chain)
    assert len(c) == 1
    assert c[0].position_uncertainty_m == max(e.position_uncertainty_m for e in chain)


def test_polygon_member_reports_its_own_uncertainty_not_its_extent():
    west, east = east_of(30.0, -50), east_of(30.0, 50)
    ring = [[west, 50.0], [east, 50.0], [east, 50.0001], [west, 50.0001], [west, 50.0]]
    zone = Evidence(
        kind=EvidenceKind.BACKSCATTER_CHANGE,
        sensor=Sensor.S1,
        observed_at=T,
        geometry={"type": "Polygon", "coordinates": [ring]},
        centroid=(30.0, 50.00005),
        position_uncertainty_m=15,
        confidence=0.6,
        magnitude=4.0,
        magnitude_unit="z",
    )
    assert fuse([zone])[0].position_uncertainty_m == 15.0


def test_coarse_s3_support_neither_shrinks_nor_inflates_the_radius():
    s1 = ev(30.0, 50.0, Sensor.S1, EvidenceKind.BACKSCATTER_CHANGE, 15, 0.6)
    camera = ev(east_of(30.0, 80), 50.0, Sensor.THERMAL_GROUND, EvidenceKind.THERMAL_ANOMALY, 150, 0.8)
    s3 = ev(east_of(30.0, 300), 50.0, Sensor.S3, EvidenceKind.FRP_HOTSPOT, unc=800, conf=0.8)
    assert fuse([s1, s3])[0].position_uncertainty_m == 15.0
    with_camera = fuse([s1, camera])[0].position_uncertainty_m
    c = fuse([s1, camera, s3])
    assert len(c) == 1 and "sentinel-3" in c[0].sensors
    assert c[0].position_uncertainty_m == with_camera
    assert fuse([s3])[0].position_uncertainty_m == 800.0


def test_config_rejects_unknown_keys_and_parses_center(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('name="x"\n[aoi]\ncenter=[50.0,30.0]\nradius_m=1000\n[event]\ntime="2026-09-09T06:00:00"\n[s1]\nmethod="pwtt"\n')
    cfg = load(p)
    assert cfg.event.tzinfo is not None and cfg.bbox[0] < 30.0 < cfg.bbox[2]
    assert len(cfg.digest()) == 16
    p.write_text(p.read_text() + "befor_days=3\n")
    with pytest.raises(ConfigError):
        load(p)


def test_shipped_example_config_loads():
    cfg = load(Path(__file__).resolve().parents[1] / "configs" / "example.toml")
    assert cfg.name == "example-site"
    assert cfg.bbox == (30.660, 49.725, 30.715, 49.758)
    assert cfg.event.tzinfo is not None
    assert cfg.validation.placebo_days == 30


def test_frp_parsing_filters_bbox(tmp_path):
    netCDF4 = pytest.importorskip("netCDF4")
    f = tmp_path / "FRP_in.nc"
    d = netCDF4.Dataset(f, "w")
    d.createDimension("fires", 2)
    vals = {
        "latitude": [49.74, 48.0],
        "longitude": [30.68, 30.0],
        "FRP_MWIR": [22.0, 5.0],
        "FRP_uncertainty_MWIR": [2.0, 1.0],
        "Day_night": [1, 0],
        "classification": [1, 1],
        "BT_MIR": [330.0, 320.0],
        "IFOV_area": [1.3e6, 1.0e6],
    }
    for k, v in vals.items():
        d.createVariable(k, "f8", ("fires",))[:] = v
    d.createVariable("time", "i8", ("fires",))[:] = [842_258_400_000_000, 842_258_400_000_000]
    d.close()
    cache = DiskCache(tmp_path / "cache")
    prod = {"name": "S3B_SL_2_FRP____TEST", "s3": "/eodata/x"}
    cache.put_bytes(cache.key("frp-in", prod["name"]), f.read_bytes())
    hs = read_hotspots(prod, (30.4, 49.5, 30.9, 50.0), cache, offline=True)
    assert len(hs) == 1 and hs[0].frp_mw == 22.0 and hs[0].is_day
    assert 780 < hs[0].position_uncertainty_m < 830


def test_frp_scan_fails_when_every_granule_fails_instead_of_reporting_no_fires(tmp_path, monkeypatch):
    from firepoint_eo import frp

    prods = [{"name": "S3A_SL_2_FRP____A", "s3": "/eodata/a"}, {"name": "S3B_SL_2_FRP____B", "s3": "/eodata/b"}]
    monkeypatch.setattr(frp, "search_products", lambda *a, **k: prods)

    def broken(*a, **k):
        raise PermissionError("no CDSE S3 credentials")

    monkeypatch.setattr(frp, "read_hotspots", broken)
    with pytest.raises(RuntimeError, match="all 2 FRP granules failed"):
        frp.hotspots((30.0, 50.0, 31.0, 51.0), None, None, DiskCache(tmp_path))

    calls = iter([PermissionError("one bad granule"), []])

    def one_bad(*a, **k):
        r = next(calls)
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(frp, "read_hotspots", one_bad)
    assert frp.hotspots((30.0, 50.0, 31.0, 51.0), None, None, DiskCache(tmp_path)) == ([], prods)


def test_thermal_confirmation_of_scars():
    tr = Affine(20, 0, 0, 0, -20, 0)
    scars = np.zeros((50, 50), bool)
    scars[5:10, 5:10] = True
    scars[40:45, 40:45] = True
    fire = np.zeros_like(scars)
    fire[12, 12] = True
    evm = _evidence_mask(scars.shape, tr, 32636, [fire], [], 100)
    assert _confirmed_labels(scars, evm) == {1}


def test_screen_degrades_when_a_sensor_fails(tmp_path, monkeypatch):
    p = tmp_path / "c.toml"
    p.write_text(
        f'name="t"\n[aoi]\ncenter=[50.0,30.0]\n[event]\ntime="2026-09-09T06:00:00"\n[output]\ndir="{tmp_path / "out"}"\ncache_dir="{tmp_path / "cache"}"\n'
        "[sites]\nosm=false\n"
    )
    monkeypatch.setattr(screen_mod, "hotspots", lambda *a, **k: ([], []))
    monkeypatch.setattr(screen_mod, "run_s1", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("CDSE down")))
    monkeypatch.setattr(screen_mod, "fetch_roads", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Overpass down")))

    def fake_burn(bbox, event, out_dir, *a, **k):
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "s2_manifest.json").write_text(json.dumps({"event_utc": T, "scenes": [], "post_scenes": []}))
        f = {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [30.0, 50.0]},
            "properties": {"kind": "active_fire", "date": T, "area_m2": 800.0, "centroid": [30.0, 50.0], "position_uncertainty_m": 30},
        }
        (out_dir / "s2_burn.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [f]}))
        return {"burn_scars_confirmed": 0}

    monkeypatch.setattr(screen_mod, "run_burn", fake_burn)
    manifest, code = screen_mod.screen(load(p))
    assert code == 3 and manifest["status"] == "degraded"
    assert manifest["stages"]["s1_change"]["status"] == "failed" and "CDSE down" in manifest["stages"]["s1_change"]["error"]
    assert manifest["stages"]["roads"]["status"] == "failed" and "s2_roads" not in manifest["stages"]
    assert manifest["candidates"]["total"] == 1
    out = json.loads(Path(tmp_path / "out" / "candidates.geojson").read_text())
    assert out["features"][0]["properties"]["status"] == "pending_review"
