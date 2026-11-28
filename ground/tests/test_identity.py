import itertools
from datetime import UTC, datetime, timedelta

from firepoint_ground.identity import Persisted, assign

T0 = datetime(2026, 11, 28, tzinfo=UTC)


def P(key, ev, status="pending_review", age=0):
    return Persisted(key, frozenset(ev), status, T0 + timedelta(minutes=age))


def test_new_evidence_keeps_key():
    plan = assign([frozenset({"a", "b", "c"})], [P("K1", {"a", "b"})])
    assert plan.keys == ["K1"] and plan.retired == {}


def test_unrelated_cluster_is_new_and_stale_retires():
    plan = assign([frozenset({"x"})], [P("K1", {"a"})])
    assert plan.keys == [None] and plan.retired == {"K1": None}


def test_merge_prefers_reviewed_candidate_and_supersedes_other():
    plan = assign([frozenset({"a", "b", "c", "d"})], [P("PEND", {"a", "b", "c"}), P("CONF", {"d"}, "confirmed")])
    assert plan.keys == ["CONF"]
    assert plan.retired == {"PEND": 0}


def test_split_best_overlap_keeps_key():
    plan = assign([frozenset({"a"}), frozenset({"b", "c"})], [P("K1", {"a", "b", "c"})])
    assert plan.keys == [None, "K1"] and plan.retired == {}


def test_order_independent():
    fresh = [frozenset({"a", "b"}), frozenset({"c"}), frozenset({"d", "e"})]
    persisted = [P("K1", {"a"}), P("K2", {"b", "c"}, age=1), P("K3", {"e"}, "rejected", age=2)]
    ref = None
    for pf in itertools.permutations(range(3)):
        for pp in itertools.permutations(persisted):
            plan = assign([fresh[i] for i in pf], list(pp))
            got = {fresh[pf[k]]: key for k, key in enumerate(plan.keys)}
            ret = {k: (fresh[pf[v]] if v is not None else None) for k, v in plan.retired.items()}
            if ref is None:
                ref = (got, ret)
            assert (got, ret) == ref
