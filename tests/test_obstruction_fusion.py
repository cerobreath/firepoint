from dataclasses import replace

import pytest
from test_platform import ev

from firepoint_eo.contract import EvidenceKind, Sensor
from firepoint_eo.fusion import fuse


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
