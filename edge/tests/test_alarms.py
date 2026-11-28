import json
from collections.abc import Iterable
from itertools import pairwise

import numpy as np
import pytest

from firepoint_edge.alarms import (
    Action,
    AlarmConfig,
    AlarmManager,
    Candidate,
    Decision,
    Kind,
    Priority,
    Reason,
)

TEN_MIN = 600.0


def run(manager: AlarmManager, candidates: Iterable[Candidate], tick_every: float = 1.0, until: float | None = None) -> list[Decision]:
    ordered = sorted(candidates, key=lambda c: c.t)
    decisions: list[Decision] = []
    next_tick = 0.0
    for c in ordered:
        while next_tick < c.t:
            decisions += manager.tick(next_tick)
            next_tick += tick_every
        decisions += manager.process(c)
    end = until if until is not None else (ordered[-1].t if ordered else 0.0)
    while next_tick <= end:
        decisions += manager.tick(next_tick)
        next_tick += tick_every
    return decisions


def annunciations(decisions: list[Decision], min_priority: Priority = Priority.MEDIUM) -> list[Decision]:
    return [d for d in decisions if d.annunciates and d.priority.rank >= min_priority.rank]


def max_rolling_count(times: list[float], window: float = TEN_MIN) -> int:
    times = sorted(times)
    best, lo = 0, 0
    for hi, t in enumerate(times):
        while t - times[lo] >= window:
            lo += 1
        best = max(best, hi - lo + 1)
    return best


def track(track_id, kind, t0, duration, bbox_at, hz=2.0, contrast=4.0, **kw) -> list[Candidate]:
    steps = int(duration * hz)
    return [Candidate(track_id, kind, bbox_at(i / hz), contrast=contrast, t=t0 + i / hz, **kw) for i in range(steps + 1)]


def road_scene(minutes: float = 30.0, seed: int = 7) -> tuple[list[Candidate], int]:
    rng = np.random.default_rng(seed)
    cands: list[Candidate] = []
    tracks = 0
    end = minutes * 60
    t = 0.0
    while t < end:
        y = int(rng.integers(150, 300))
        cands += track(f"car{tracks}", Kind.WARM_MOVING, t, 6.0, lambda s, y=y: (int(40 + 60 * s), y, 40, 24), moving=True)
        tracks += 1
        t += 15.0
    t = 5.0
    while t < end:
        x, y = int(rng.integers(0, 600)), int(rng.integers(0, 400))
        cands += track(f"glint{tracks}", Kind.HOTSPOT, t, 2.0, lambda s, x=x, y=y: (x, y, 12, 12), contrast=3.0)
        tracks += 1
        t += 30.0
    t = 20.0
    while t < end:
        cands += track(f"lamp{tracks}", Kind.HOTSPOT, t, 8.0, lambda s: (500, 40, 16, 16), contrast=3.2)
        tracks += 1
        t += 120.0
    return cands, tracks


def test_road_scene_alarm_rate_meets_isa_budget():
    cands, distinct = road_scene()
    baseline_per_10min = distinct / 3
    manager = AlarmManager()
    decisions = run(manager, cands, until=40 * 60)

    medium_high = annunciations(decisions)
    assert baseline_per_10min >= 55
    assert max_rolling_count([d.t for d in medium_high]) <= 2
    assert len(medium_high) <= 6
    assert not any(d.annunciates and d.kind is Kind.WARM_MOVING for d in decisions)

    glints = [d for d in decisions if d.track_id and str(d.track_id).startswith("glint")]
    assert glints and all(d.action is Action.SUPPRESS and d.reason is Reason.PERSISTENCE_NOT_MET for d in glints)

    shelves = [d for d in decisions if d.action is Action.SHELVE]
    assert len(shelves) == 1 and shelves[0].reason is Reason.REPEAT_LIMIT
    assert shelves[0].detail["repeats"] == 3
    shelved_lamp = [d for d in decisions if d.reason is Reason.SHELVED]
    assert shelved_lamp and all(str(d.track_id).startswith("lamp") for d in shelved_lamp)
    unshelves = [d for d in decisions if d.action is Action.UNSHELVE]
    assert len(unshelves) == 1 and unshelves[0].t == pytest.approx(shelves[0].detail["shelved_until"], abs=1.0)

    flushes = [d for d in decisions if d.action is Action.DIGEST_FLUSH]
    assert len(flushes) >= 3
    first = flushes[0].digest
    assert first.counts[Kind.WARM_MOVING] == pytest.approx(40, abs=2)
    assert all(e.reason in (Reason.PERSON_OR_VEHICLE, Reason.BUDGET_DEMOTED, Reason.NEW_STATIC_HOTSPOT) for e in first.entries)
    assert any(d.reason is Reason.BUDGET_DEMOTED for d in decisions)


def test_handheld_burst_raises_nothing_and_keeps_the_existing_alarm():
    manager = AlarmManager()
    rng = np.random.default_rng(3)
    lamp = (300, 200, 20, 20)
    before = track("fire0", Kind.HOTSPOT, 0.0, 40.0, lambda s: lamp, hz=1.0)
    burst_t = np.linspace(41.0, 100.0, 38)
    burst = [
        Candidate(
            f"shake{i}",
            [Kind.HOTSPOT, Kind.WARM_MOVING, Kind.ACCESS_OBSTRUCTION][i % 3],
            (int(rng.integers(0, 600)), int(rng.integers(0, 400)), 30, 30),
            contrast=5.0,
            t=float(t),
            camera_unstable=True,
            corridor_id="gate-a" if i % 3 == 2 else None,
        )
        for i, t in enumerate(burst_t)
    ]
    settling = track("ghost", Kind.HOTSPOT, 101.0, 8.0, lambda s: (100, 100, 20, 20), hz=1.0)
    after = track("fire1", Kind.HOTSPOT, 115.0, 40.0, lambda s: lamp, hz=1.0)
    decisions = run(manager, before + burst + settling + after)

    raised_before = [d for d in decisions if d.annunciates and d.t <= 40.0]
    assert len(raised_before) == 1
    in_burst = [d for d in decisions if d.track_id and str(d.track_id).startswith("shake")]
    assert len(in_burst) == 38
    assert all(d.action is Action.SUPPRESS and d.reason is Reason.CAMERA_UNSTABLE for d in in_burst)
    ghost = [d for d in decisions if d.track_id == "ghost"]
    assert all(d.reason is Reason.CAMERA_SETTLING for d in ghost)
    assert not any(d.annunciates for d in decisions if d.t > 40.0)
    assert not any(d.action is Action.CLEAR for d in decisions)
    resumed = [d for d in decisions if d.track_id == "fire1"]
    assert {d.alarm_id for d in resumed} == {raised_before[0].alarm_id}


def growing_fire(t0: float = 0.0, track_id: str = "fire") -> list[Candidate]:
    def bbox(s: float):
        side = int(20 * (1 + s / 40))
        return (200 - side // 2, 150 - side // 2, side, side)

    return track(track_id, Kind.HOTSPOT, t0, 60.0, bbox, hz=1.0, contrast=6.0)


def test_growing_fire_raises_promptly_and_escalates_to_high():
    decisions = run(AlarmManager(), growing_fire())
    raised = [d for d in decisions if d.annunciates]
    assert raised[0].action is Action.RAISE and raised[0].priority is Priority.MEDIUM
    assert raised[0].t <= 6.0
    high = [d for d in raised if d.priority is Priority.HIGH]
    assert len(high) == 1 and high[0].action is Action.ESCALATE and high[0].reason is Reason.GROWING_HEAT_SOURCE
    assert high[0].t <= 12.0
    assert len(raised) == 2


def test_growing_fire_raises_high_even_with_the_budget_spent():
    manager = AlarmManager()
    spend = track("a", Kind.HOTSPOT, 0.0, 10.0, lambda s: (10, 10, 12, 12), hz=1.0) + track("b", Kind.HOTSPOT, 0.0, 10.0, lambda s: (500, 300, 12, 12), hz=1.0)
    decisions = run(manager, spend + growing_fire(t0=20.0))
    fire = [d for d in decisions if d.track_id == "fire"]
    demoted = [d for d in fire if d.action is Action.DIGEST]
    assert demoted and demoted[0].reason is Reason.BUDGET_DEMOTED and demoted[0].classified is Priority.MEDIUM
    high = [d for d in fire if d.annunciates]
    assert len(high) == 1 and high[0].action is Action.RAISE and high[0].priority is Priority.HIGH
    assert high[0].t - 20.0 <= 12.0
    assert manager.budget_used(high[0].t) == 3


def test_detector_growth_flag_raises_high_on_confirmation():
    cands = track("fire", Kind.HOTSPOT, 0.0, 10.0, lambda s: (50, 50, 20, 20), hz=1.0, growing=True)
    raised = [d for d in run(AlarmManager(), cands) if d.annunciates]
    assert len(raised) == 1 and raised[0].priority is Priority.HIGH and raised[0].t <= 6.0


def test_parked_car_obstruction_raises_after_30s_and_escalates():
    manager = AlarmManager()
    cands = [
        Candidate("car", Kind.ACCESS_OBSTRUCTION, (100, 300, 80, 40), contrast=max(0.2, 4.0 - i / 60), t=float(i), corridor_id="gate-a") for i in range(300)
    ]
    decisions = run(manager, cands, until=400.0)
    raised = [d for d in decisions if d.annunciates]
    assert raised[0].action is Action.RAISE and raised[0].priority is Priority.MEDIUM and raised[0].reason is Reason.OBSTRUCTION
    assert 30.0 <= raised[0].t <= 35.0
    assert raised[0].detail["corridor_id"] == "gate-a"
    assert raised[1].action is Action.ESCALATE and raised[1].priority is Priority.HIGH and raised[1].reason is Reason.OBSTRUCTION_ESCALATED
    assert 120.0 <= raised[1].t <= 122.0
    assert len(raised) == 2
    updates = [d.t for d in decisions if d.action is Action.UPDATE]
    assert all(b - a >= 30.0 for a, b in pairwise(updates))
    clears = [d for d in decisions if d.action is Action.CLEAR]
    assert len(clears) == 1 and clears[0].reason is Reason.SOURCE_GONE and 359.0 <= clears[0].t <= 361.0


def test_obstruction_in_another_corridor_is_not_merged():
    manager = AlarmManager(AlarmConfig(budget_max=10))
    a = track("a", Kind.ACCESS_OBSTRUCTION, 0.0, 40.0, lambda s: (100, 100, 40, 40), hz=1.0, corridor_id="gate-a")
    b = track("b", Kind.ACCESS_OBSTRUCTION, 0.0, 40.0, lambda s: (105, 100, 40, 40), hz=1.0, corridor_id="gate-b")
    raised = [d for d in run(manager, a + b) if d.action is Action.RAISE]
    assert len({d.alarm_id for d in raised}) == 2


def test_shelving_is_audited_and_expires():
    manager = AlarmManager(AlarmConfig(budget_max=100))
    cands = []
    for n, t0 in enumerate([0.0, 60.0, 120.0, 180.0, 2000.0]):
        cands += track(f"lamp{n}", Kind.HOTSPOT, t0, 8.0, lambda s: (40, 40, 16, 16), hz=1.0)
    decisions = run(manager, cands)
    by_track = {n: [d for d in decisions if d.track_id == f"lamp{n}"] for n in range(5)}
    assert [any(d.action is Action.RAISE for d in by_track[n]) for n in range(5)] == [True, True, True, False, True]
    assert any(d.reason is Reason.SHELVED for d in by_track[3])
    shelve = next(d for d in decisions if d.action is Action.SHELVE)
    assert shelve.detail["shelved_until"] == pytest.approx(shelve.t + 1800.0)
    unshelve = next(d for d in decisions if d.action is Action.UNSHELVE)
    assert unshelve.reason is Reason.SHELF_EXPIRED and unshelve.detail["source_id"] == shelve.detail["source_id"]
    reasons = {row["reason"] for row in manager.audit_log}
    assert {"repeat_limit", "shelved", "shelf_expired", "new_static_hotspot"} <= reasons


def test_high_priority_is_never_shelved():
    manager = AlarmManager(AlarmConfig(budget_max=100, shelve_repeats=1))
    cands = track("lamp", Kind.HOTSPOT, 0.0, 8.0, lambda s: (40, 40, 16, 16), hz=1.0)
    cands += track("fire", Kind.HOTSPOT, 60.0, 8.0, lambda s: (40, 40, 16, 16), hz=1.0, growing=True)
    decisions = run(manager, cands)
    assert any(d.action is Action.SHELVE for d in decisions)
    fire = [d for d in decisions if d.track_id == "fire" and d.annunciates]
    assert len(fire) == 1 and fire[0].priority is Priority.HIGH


def test_audit_rows_are_json_and_reasons_are_known():
    cands, _ = road_scene(minutes=12)
    manager = AlarmManager()
    decisions = run(manager, cands + growing_fire(t0=300.0))
    known = {r.value for r in Reason}
    rows = [d.audit() for d in decisions]
    assert rows and all(row["reason"] in known for row in rows)
    json.dumps(rows)
    assert len(manager.audit_log) == len(rows)


def test_injected_clock_supplies_missing_timestamps():
    now = [0.0]
    manager = AlarmManager(clock=lambda: now[0])
    decisions = []
    for i in range(8):
        now[0] = float(i)
        decisions += manager.process(Candidate("h", Kind.HOTSPOT, (10, 10, 20, 20), contrast=5.0))
    raised = [d for d in decisions if d.action is Action.RAISE]
    assert len(raised) == 1 and raised[0].t == 5.0


def random_stream(rng: np.random.Generator, n_tracks: int = 25, horizon: float = 1800.0) -> list[Candidate]:
    cands = []
    for k in range(n_tracks):
        kind = rng.choice([Kind.HOTSPOT, Kind.WARM_MOVING, Kind.ACCESS_OBSTRUCTION])
        t0 = float(rng.uniform(0, horizon))
        duration = float(rng.uniform(1, 200))
        x, y = int(rng.integers(0, 8)) * 60, int(rng.integers(0, 6)) * 60
        size = int(rng.integers(10, 40))
        grow = float(rng.choice([0.0, 0.0, 0.05]))
        growing_flag = bool(rng.random() < 0.15)
        moving = kind is Kind.WARM_MOVING or bool(rng.random() < 0.1)
        corridor = str(rng.choice(["gate-a", "gate-b"])) if kind is Kind.ACCESS_OBSTRUCTION else None
        contrast = float(rng.uniform(1.0, 6.0))

        def bbox(s, x=x, y=y, size=size, grow=grow):
            side = int(size * (1 + grow * s))
            return (x, y, side, side)

        cands += track(f"t{k}", Kind(kind), t0, duration, bbox, hz=1.0, contrast=contrast, moving=moving, growing=growing_flag, corridor_id=corridor)
    return cands


@pytest.mark.parametrize("seed", range(40))
def test_property_high_priority_is_never_dropped_and_medium_respects_budget(seed):
    rng = np.random.default_rng(seed)
    manager = AlarmManager()
    decisions = run(manager, random_stream(rng))

    high_alarms = {d.alarm_id for d in decisions if d.annunciates and d.priority is Priority.HIGH}
    for d in decisions:
        if d.classified is not Priority.HIGH:
            continue
        assert d.reason not in (Reason.BUDGET_DEMOTED, Reason.SHELVED)
        assert d.action in (Action.RAISE, Action.ESCALATE, Action.UPDATE, Action.SUPPRESS, Action.CLEAR)
        if d.action is Action.SUPPRESS:
            assert d.reason is Reason.DUPLICATE_REGION
        assert d.alarm_id in high_alarms

    times = [d.t for d in decisions if d.annunciates]
    for d in decisions:
        if d.annunciates and d.priority is Priority.MEDIUM:
            prior = [t for t in times if d.t - TEN_MIN < t < d.t]
            assert len(prior) < 2
