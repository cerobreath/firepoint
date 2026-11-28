from __future__ import annotations

import dataclasses
import hashlib
import math
from collections import defaultdict
from concurrent.futures import Executor
from dataclasses import dataclass

import numpy as np
from shapely import affinity
from shapely.geometry import mapping, shape

from firepoint_eo.contract import Evidence
from firepoint_eo.fusion import FusionParams, fuse
from firepoint_eo.sites import Site

from .identity import Persisted, assign

_M_PER_DEG = 111_320.0


@dataclass(frozen=True)
class MCParams:
    draws: int = 200
    chunks: int = 8
    top_n: int = 10


def seed_for(evidence: list[Evidence]) -> int:
    h = hashlib.sha256("|".join(sorted(e.evidence_id for e in evidence)).encode()).digest()
    return int.from_bytes(h[:8], "big")


def perturb(evidence: list[Evidence], rng: np.random.Generator) -> list[Evidence]:
    groups: dict[tuple, np.ndarray] = {}
    out: list[Evidence] = []
    keep = rng.random(len(evidence)) < np.array([e.confidence for e in evidence])
    for e, k in zip(evidence, keep, strict=True):
        key = (str(e.sensor), tuple(e.scene_ids))
        if key not in groups:
            groups[key] = rng.standard_normal(2)
        if not k:
            continue
        sigma = e.position_uncertainty_m / 2.0
        dx, dy = groups[key] * sigma
        lon, lat = e.centroid
        dlon = dx / (_M_PER_DEG * max(math.cos(math.radians(lat)), 1e-6))
        dlat = dy / _M_PER_DEG
        geom = mapping(affinity.translate(shape(e.geometry), xoff=dlon, yoff=dlat))
        out.append(dataclasses.replace(e, geometry=geom, centroid=(lon + dlon, lat + dlat)))
    return out


def run_chunk(evidence: list[Evidence], sites: list[Site], fparams: FusionParams, seeds: list[int]) -> list[list[tuple[frozenset[str], float, int]]]:
    draws = []
    for s in seeds:
        rng = np.random.default_rng(s)
        fused = fuse(perturb(evidence, rng), sites, fparams)
        draws.append([(frozenset(e.evidence_id for e in c.evidence), c.score, c.rank) for c in fused])
    return draws


def summarise(draws: list[list[tuple[frozenset[str], float, int]]], persisted: list[Persisted], top_n: int) -> dict[str, dict]:
    scores: dict[str, list[float]] = defaultdict(list)
    ranks: dict[str, list[int]] = defaultdict(list)
    for d in draws:
        plan = assign([m for m, _, _ in d], persisted)
        for (_, score, rank), key in zip(d, plan.keys, strict=True):
            if key is not None:
                scores[key].append(score)
                ranks[key].append(rank)
    n = len(draws)
    out = {}
    for p in persisted:
        sc, rk = scores.get(p.key, []), ranks.get(p.key, [])
        if sc:
            q = np.quantile(sc, [0.1, 0.5, 0.9])
            out[p.key] = {
                "draws": n,
                "survival": round(len(sc) / n, 3),
                "score_p10": round(float(q[0]), 1),
                "score_p50": round(float(q[1]), 1),
                "score_p90": round(float(q[2]), 1),
                "rank_p50": int(np.median(rk)),
                "top_n": top_n,
                "top_n_rate": round(sum(r <= top_n for r in rk) / n, 3),
            }
        else:
            out[p.key] = {"draws": n, "survival": 0.0, "top_n": top_n, "top_n_rate": 0.0}
    return out


def simulate(
    evidence: list[Evidence],
    sites: list[Site],
    persisted: list[Persisted],
    fparams: FusionParams = FusionParams(),
    params: MCParams = MCParams(),
    executor: Executor | None = None,
) -> dict[str, dict]:
    if not evidence or not persisted:
        return {}
    ss = np.random.SeedSequence(seed_for(evidence))
    seeds = [int(s.generate_state(1, dtype=np.uint64)[0]) for s in ss.spawn(params.draws)]
    chunks = [seeds[i :: params.chunks] for i in range(params.chunks) if seeds[i :: params.chunks]]
    if executor is None:
        results = [run_chunk(evidence, sites, fparams, c) for c in chunks]
    else:
        futs = [executor.submit(run_chunk, evidence, sites, fparams, c) for c in chunks]
        results = [f.result() for f in futs]
    draws = [d for r in results for d in r]
    return summarise(draws, persisted, params.top_n)
