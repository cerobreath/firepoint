import math

import h3
import pytest

from firepoint_eo.contract import Evidence, EvidenceKind, Sensor
from firepoint_ground.surface import SurfaceParams, compute, evidence_mass

LON, LAT = 30.6771, 49.7425


def ev(sensor=Sensor.THERMAL_GROUND, conf=0.8, unc=150.0, lon=LON, lat=LAT, t="2026-11-28T00:00:00Z", geom=None):
    return Evidence(
        kind=EvidenceKind.THERMAL_ANOMALY,
        sensor=sensor,
        observed_at=t,
        geometry=geom or {"type": "Point", "coordinates": [lon, lat]},
        centroid=(lon, lat),
        position_uncertainty_m=unc,
        confidence=conf,
        magnitude=1.0,
        magnitude_unit="z",
    )


def test_mass_is_normalised_and_peaks_at_the_evidence():
    m = evidence_mass(ev(), SurfaceParams())
    assert math.isclose(sum(m.values()), 1.0, rel_tol=1e-9)
    assert max(m, key=m.get) in h3.grid_disk(h3.latlng_to_cell(LAT, LON, 10), 1)


def test_larger_uncertainty_spreads_mass():
    sharp = evidence_mass(ev(unc=30), SurfaceParams())
    vague = evidence_mass(ev(unc=1000), SurfaceParams())
    assert len(vague) > 10 * len(sharp)
    assert max(vague.values()) < max(sharp.values())


def test_same_sensor_does_not_stack():
    one = {c.h3: c.p for c in compute([ev()])}
    many = {c.h3: c.p for c in compute([ev(t=f"2026-11-28T00:0{i}:00Z") for i in range(5)])}
    assert one == pytest.approx(many)


def test_independent_sensors_combine_by_noisy_or():
    a, b = ev(Sensor.THERMAL_GROUND, 0.6, unc=30), ev(Sensor.S2, 0.5, unc=30)
    pa = {c.h3: c for c in compute([a])}
    pb = {c.h3: c for c in compute([b])}
    both = {c.h3: c for c in compute([a, b])}
    top = max(both, key=lambda k: both[k].p)
    expect = 1 - (1 - pa[top].p) * (1 - pb[top].p)
    assert both[top].p == pytest.approx(expect, rel=1e-5)
    assert both[top].p > max(pa[top].p, pb[top].p)


def test_polygon_footprint_mass_inside():
    d = 0.003
    poly = {"type": "Polygon", "coordinates": [[[LON, LAT], [LON + d, LAT], [LON + d, LAT + d], [LON, LAT + d], [LON, LAT]]]}
    m = evidence_mass(ev(Sensor.S1, unc=20, geom=poly, lon=LON + d / 2, lat=LAT + d / 2), SurfaceParams())
    inside = {c for c in h3.geo_to_cells(poly, 10)}
    assert sum(v for c, v in m.items() if c in inside) > 0.6
