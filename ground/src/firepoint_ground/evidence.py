from __future__ import annotations

import dataclasses

from firepoint_eo.contract import Evidence, EvidenceKind, Sensor

ACCESS_OBSTRUCTION = "access_obstruction"
GROUND_ONLY_KINDS = frozenset({ACCESS_OBSTRUCTION})
_CONTRACT_KINDS = frozenset(kind.value for kind in EvidenceKind)
_STAND_IN_KIND = EvidenceKind.THERMAL_ANOMALY


def parse_evidence(raw: dict) -> Evidence:
    kind = raw.get("kind")
    if kind in _CONTRACT_KINDS or kind not in GROUND_ONLY_KINDS:
        ev = Evidence.from_dict(raw)
    else:
        stand_in = Evidence.from_dict({**raw, "kind": _STAND_IN_KIND})
        ev = dataclasses.replace(stand_in, kind=kind, evidence_id=raw.get("evidence_id") or "")
    if str(ev.kind) in GROUND_ONLY_KINDS and str(ev.sensor) != Sensor.THERMAL_GROUND:
        raise ValueError(f"{ev.kind} evidence must come from the {Sensor.THERMAL_GROUND} sensor")
    return ev
