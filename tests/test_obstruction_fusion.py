from dataclasses import replace

import pytest
from test_platform import ev

from firepoint_eo.contract import EvidenceKind, Sensor
from firepoint_eo.fusion import fuse
from firepoint_eo.sites import Site


@pytest.mark.parametrize("with_thermal", [False, True])
def test_access_obstruction_attaches_without_increasing_fire_confidence_or_ranking(with_thermal):
    fire = ev(30, 50, conf=0.4)
    other = ev(30.01, 50, conf=0.6)
    members = [fire, other]
    if with_thermal:
        members.append(ev(30, 50, Sensor.THERMAL_GROUND, EvidenceKind.THERMAL_ANOMALY, conf=0.3))
    obstruction = replace(ev(30, 50, Sensor.THERMAL_GROUND, EvidenceKind.ACCESS_OBSTRUCTION, conf=1), area_m2=400_000)
    before = fuse(members)
    after = fuse([*members, obstruction])
    assert [(c.centroid, c.score, c.confidence) for c in after] == [(c.centroid, c.score, c.confidence) for c in before]
    assert obstruction in next(c for c in after if fire in c.evidence).evidence
    only = fuse([obstruction])[0]
    assert only.confidence == 0 and only.score == 0


@pytest.mark.parametrize("uncertainty", [45, 150])
def test_obstruction_cannot_bridge_shift_rename_or_change_site_distance(uncertainty):
    fires = [ev(30, 50, unc=10), ev(30.001, 50, unc=10)]
    obstruction = ev(30.00045, 50, Sensor.THERMAL_GROUND, EvidenceKind.ACCESS_OBSTRUCTION, unc=uncertainty)
    site = Site("Station", "aid", 30.0002, 50.0001, 1.0, "test")
    before, after = fuse(fires, [site]), fuse([*fires, obstruction], [site])
    assert len(before) == len(after) == 2
    for expected, actual in zip(before, after, strict=True):
        assert actual.candidate_id == expected.candidate_id
        assert actual.centroid == expected.centroid and actual.geometry == expected.geometry
        assert actual.nearest_site == expected.nearest_site
        assert actual.score == expected.score and actual.rank == expected.rank
        assert actual.position_uncertainty_m == expected.position_uncertainty_m
    assert sum(obstruction in c.evidence for c in after) == 1
    assert obstruction in next(c for c in after if fires[0] in c.evidence).evidence


def test_separate_obstructions_form_separate_candidates_and_never_attach_to_each_other():
    events = [ev(30 + i * 0.00001, 50, Sensor.THERMAL_GROUND, EvidenceKind.ACCESS_OBSTRUCTION, unc=100) for i in range(2)]
    candidates = fuse(events)
    assert len(candidates) == 2 and all(len(c.evidence) == 1 for c in candidates)


def test_obstruction_only_candidate_does_not_change_a_zero_confidence_fire_rank():
    fire = ev(30, 50, conf=0)
    obstruction = ev(31, 50, Sensor.THERMAL_GROUND, EvidenceKind.ACCESS_OBSTRUCTION)
    before = fuse([fire])[0]
    after = fuse([fire, obstruction])
    assert after[0].candidate_id == before.candidate_id
    assert after[0].rank == before.rank == 1
