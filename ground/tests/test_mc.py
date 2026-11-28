from datetime import UTC, datetime

from firepoint_eo.contract import Evidence, EvidenceKind, Sensor
from firepoint_eo.fusion import fuse
from firepoint_ground.identity import Persisted
from firepoint_ground.mc import MCParams, simulate

LON, LAT = 30.6771, 49.7425
T0 = datetime(2026, 11, 28, tzinfo=UTC)


def ev(sensor, conf, unc, lon, lat, scene="sc1"):
    return Evidence(
        kind=EvidenceKind.ACTIVE_FIRE,
        sensor=sensor,
        observed_at="2026-11-28T00:00:00Z",
        geometry={"type": "Point", "coordinates": [lon, lat]},
        centroid=(lon, lat),
        position_uncertainty_m=unc,
        confidence=conf,
        magnitude=1.0,
        magnitude_unit="px",
        scene_ids=(scene,),
    )


def baseline(evs):
    return [Persisted(f"K{i}", frozenset(e.evidence_id for e in c.evidence), "pending_review", T0) for i, c in enumerate(fuse(evs))]


def test_certain_isolated_candidate_always_survives():
    evs = [ev(Sensor.S2, 1.0, 10, LON, LAT), ev(Sensor.S2, 1.0, 10, LON + 0.05, LAT, scene="sc2")]
    out = simulate(evs, [], baseline(evs), params=MCParams(draws=40, chunks=4))
    assert all(v["survival"] == 1.0 for v in out.values())


def test_weak_evidence_survives_about_as_often_as_its_confidence():
    evs = [ev(Sensor.S2, 0.3, 10, LON, LAT), ev(Sensor.S2, 1.0, 10, LON + 0.05, LAT, scene="sc2")]
    base = baseline(evs)
    out = simulate(evs, [], base, params=MCParams(draws=300, chunks=4))
    weak = next(p.key for p in base if evs[0].evidence_id in p.evidence)
    assert 0.2 < out[weak]["survival"] < 0.4


def test_deterministic():
    evs = [ev(Sensor.S2, 0.6, 200, LON, LAT), ev(Sensor.S1, 0.5, 30, LON + 0.002, LAT, scene="s1")]
    base = baseline(evs)
    a = simulate(evs, [], base, params=MCParams(draws=50, chunks=5))
    b = simulate(evs, [], base, params=MCParams(draws=50, chunks=5))
    assert a == b
