from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

_REVIEWED = {"confirmed", "rejected"}


@dataclass(frozen=True)
class Persisted:
    key: str
    evidence: frozenset[str]
    status: str
    created_at: datetime


@dataclass(frozen=True)
class Plan:
    keys: list[str | None]
    retired: dict[str, int | None]


def assign(fresh: list[frozenset[str]], persisted: list[Persisted]) -> Plan:
    by_ev: dict[str, list[int]] = {}
    for j, p in enumerate(persisted):
        for e in p.evidence:
            by_ev.setdefault(e, []).append(j)

    pairs: list[tuple[int, int, int]] = []
    for i, members in enumerate(fresh):
        counts: dict[int, int] = {}
        for e in members:
            for j in by_ev.get(e, ()):
                counts[j] = counts.get(j, 0) + 1
        pairs.extend((i, j, n) for j, n in counts.items())

    def pref(t: tuple[int, int, int]):
        i, j, n = t
        p = persisted[j]
        return (p.status not in _REVIEWED, -n, p.created_at, p.key, i)

    pairs.sort(key=pref)
    keys: list[str | None] = [None] * len(fresh)
    taken: set[int] = set()
    for i, j, _n in pairs:
        if keys[i] is None and j not in taken:
            keys[i] = persisted[j].key
            taken.add(j)

    retired: dict[str, int | None] = {}
    for j, p in enumerate(persisted):
        if j in taken:
            continue
        best = max(((n, -i) for i, jj, n in pairs if jj == j), default=None)
        retired[p.key] = -best[1] if best else None
    return Plan(keys=keys, retired=retired)
