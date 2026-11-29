from __future__ import annotations

from firepoint_eo.access import SITE_CHECKS
from firepoint_eo.contract import Sensor

SATELLITES = frozenset({Sensor.S1.value, Sensor.S2.value, Sensor.S3.value})
CHECK_FOR = {kind.value: text for kind, text in SITE_CHECKS.items()}


def _road_task(evidence: list[dict]) -> dict | None:
    tasks = [e["attrs"]["camera_task"] for e in evidence if isinstance(e.get("attrs"), dict) and e["attrs"].get("camera_task")]
    return max(tasks, key=lambda t: (t.get("priority", 0.0), t["task_id"])) if tasks else None


def _site_task(props: dict, satellite: list[dict]) -> dict:
    kinds = sorted({e["kind"] for e in satellite})
    return {
        "task_id": f"site-{props['candidate_key']}",
        "kind": "site_check",
        "look_at": props["centroid"],
        "radius_m": props["position_uncertainty_m"],
        "triggered_by": kinds,
        "sensors": sorted({e["sensor"] for e in satellite}),
        "check_for": [CHECK_FOR[k] for k in kinds if k in CHECK_FOR],
    }


def camera_tasks(features: list[dict], limit: int) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    for f in sorted(features, key=lambda f: f["properties"]["rank"]):
        props = f["properties"]
        evidence = props.get("evidence") or []
        satellite = [e for e in evidence if e.get("sensor") in SATELLITES]
        if not satellite:
            continue
        task = _road_task(satellite) or _site_task(props, satellite)
        if task["task_id"] in seen:
            continue
        seen.add(task["task_id"])
        camera = [e for e in evidence if e.get("sensor") == Sensor.THERMAL_GROUND.value]
        out.append(
            {
                **task,
                "candidate_key": props["candidate_key"],
                "rank": props["rank"],
                "status": props["status"],
                "confidence": props["confidence"],
                "satellite_observed": [e["observed_at"] for e in satellite],
                "camera_evidence": len(camera),
                "camera_last_observed": max((e["observed_at"] for e in camera), default=None),
            }
        )
        if len(out) >= limit:
            break
    return out
