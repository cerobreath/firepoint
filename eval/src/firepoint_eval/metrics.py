from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass(frozen=True)
class MatchParams:
    before_s: float = 1.0
    after_s: float = 3.0
    centre_slack_px: float = 12.0
    recognise_before_s: float = 0.3
    recognise_after_s: float = 1.0
    settle_after_s: float = 2.0


@dataclass(frozen=True)
class Alert:
    t: float
    bbox: tuple[float, float, float, float] | None
    label: str | None = None
    priority: str | None = None


@dataclass
class Trace:
    alerts: list[Alert]
    step_t: list[float]
    step_ms: list[float]
    camera_signals: list[float]
    paused_t: list[float] = field(default_factory=list)


def trace_from_records(records: list[dict]) -> Trace:
    alerts, step_t, step_ms, signals, paused = [], [], [], [], []
    last_moves = None
    last_paused = False
    for r in records:
        kind, ts = r.get("type"), r.get("ts")
        if ts is None:
            continue
        if kind == "alert":
            bbox = r.get("bbox")
            bounds = tuple(float(v) for v in bbox) if bbox else None
            if bounds is not None:
                assert len(bounds) == 4
            alerts.append(Alert(float(ts), bounds, r.get("label"), r.get("priority")))
        elif kind == "step":
            step_t.append(float(ts))
            step_ms.append(float(r["ms"]))
            moves = r.get("camera_moves")
            if isinstance(moves, int) and last_moves is not None and moves > last_moves:
                signals.append(float(ts))
            last_moves = moves if isinstance(moves, int) else last_moves
            p = r.get("paused")
            if p:
                paused.append(float(ts))
                if not last_paused:
                    signals.append(float(ts))
            last_paused = bool(p)
        elif kind == "log" and r.get("camera_signal"):
            signals.append(float(ts))
    return Trace(alerts, step_t, step_ms, sorted(set(signals)), paused)


def inside(t: float, spans: list[dict], before: float = 0.0, after: float = 0.0) -> dict | None:
    for s in spans:
        if s["start"] - before <= t <= s["end"] + after:
            return s
    return None


def _centre(b) -> tuple[float, float]:
    return b[0] + b[2] / 2.0, b[1] + b[3] / 2.0


def iou(a, b) -> float:
    ax2, ay2, bx2, by2 = a[0] + a[2], a[1] + a[3], b[0] + b[2], b[1] + b[3]
    iw = max(0.0, min(ax2, bx2) - max(a[0], b[0]))
    ih = max(0.0, min(ay2, by2) - max(a[1], b[1]))
    inter = iw * ih
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union > 0 else 0.0


def bbox_at(event: dict, t: float) -> list[float] | None:
    traj = event.get("trajectory") or []
    if not traj:
        return None
    k = int(np.argmin([abs(p[0] - t) for p in traj]))
    return traj[k][1:5]


def spatial_distance(alert_bbox, event_bbox, slack: float) -> float | None:
    if alert_bbox is None or event_bbox is None:
        return None
    if iou(alert_bbox, event_bbox) > 0:
        return 0.0
    (ax, ay), (ex, ey) = _centre(alert_bbox), _centre(event_bbox)
    reach = 0.75 * max(alert_bbox[2], alert_bbox[3], event_bbox[2], event_bbox[3]) + slack
    d = float(np.hypot(ax - ex, ay - ey)) / reach
    return d if d <= 1.0 else None


@dataclass
class EventMatch:
    matched: dict[int, list[Alert]]
    alert_event: dict[int, int | None]


def match_events(alerts: list[Alert], events: list[dict], p: MatchParams = MatchParams()) -> EventMatch:
    matched: dict[int, list[Alert]] = {e["id"]: [] for e in events}
    owner: dict[int, int | None] = {}
    for k, a in enumerate(alerts):
        best = None
        for e in events:
            if not e["start"] - p.before_s <= a.t <= e["end"] + p.after_s:
                continue
            d = spatial_distance(a.bbox, bbox_at(e, a.t), p.centre_slack_px)
            if d is None:
                continue
            gap = max(0.0, e["start"] - a.t, a.t - e["end"])
            key = (d + gap, e["id"])
            if best is None or key < best:
                best = key
        owner[k] = None if best is None else best[1]
        if best is not None:
            matched[best[1]].append(a)
    return EventMatch(matched, owner)


def rate_per_10min(n: int, seconds: float) -> float | None:
    return round(n * 600.0 / seconds, 2) if seconds > 0 else None


def percentile(values: list[float], q: float) -> float | None:
    return round(float(np.percentile(values, q)), 2) if values else None


def score_clip(labels: dict, trace: Trace, p: MatchParams = MatchParams()) -> dict:
    motion = labels["camera_motion"]
    static = labels["static_intervals"]
    quiet = labels["quiet_segments"]
    events = labels["events"]
    duration = float(labels["clip"]["duration_s"])
    static_s = sum(s["end"] - s["start"] for s in static)
    quiet_s = sum(s["end"] - s["start"] for s in quiet)
    motion_s = sum(m["end"] - m["start"] for m in motion)

    in_motion = [a for a in trace.alerts if inside(a.t, motion)]
    settling = [a for a in trace.alerts if not inside(a.t, motion) and inside(a.t, motion, after=p.settle_after_s)]
    in_static = [a for a in trace.alerts if inside(a.t, static)]
    in_quiet = [a for a in trace.alerts if inside(a.t, quiet)]
    high = [a for a in in_static if a.priority != "low"]

    significant = [m for m in motion if m["significant"]]
    bursts = [b for m in significant for b in (m.get("bursts") or [[m["start"], m["end"], m["peak_step_px"]]])]

    def signalled(a: float, b: float) -> bool:
        return any(a - p.recognise_before_s <= s <= b + p.recognise_after_s for s in trace.camera_signals)

    recognised = [m for m in significant if signalled(m["start"], m["end"])]
    recognised_bursts = [b for b in bursts if signalled(b[0], b[1])]
    paused_cover = None
    if motion and trace.step_t:
        steps_in_motion = [t for t in trace.step_t if inside(t, motion)]
        paused_set = set(trace.paused_t)
        paused_cover = round(sum(t in paused_set for t in steps_in_motion) / len(steps_in_motion), 3) if steps_in_motion else None

    labelled = [s for s in static if s.get("events_labelled", True)]
    in_labelled = [a for a in in_static if inside(a.t, labelled)]
    unlabelled_alerts = len(in_static) - len(in_labelled)
    match = match_events(in_labelled, events, p)
    scored = [e for e in events if e["scored"]]
    scored_ids = {e["id"] for e in scored}
    tp_alerts = sum(1 for k, eid in match.alert_event.items() if eid in scored_ids)
    dont_care = sum(1 for k, eid in match.alert_event.items() if eid is not None and eid not in scored_ids)
    false_alerts = [in_labelled[k] for k, eid in match.alert_event.items() if eid is None]
    hit_events = [e for e in scored if match.matched[e["id"]]]
    latencies = [min(a.t for a in match.matched[e["id"]]) - e["start"] for e in hit_events]
    duplicates = sum(max(0, len(match.matched[e["id"]]) - 1) for e in events)
    denom = len(in_labelled) - dont_care

    return {
        "clip": labels["clip"]["name"],
        "duration_s": round(duration, 1),
        "frames_processed": len(trace.step_t),
        "alerts_total": len(trace.alerts),
        "segments": {
            "static": {"seconds": round(static_s, 1), "alerts": len(in_static), "per_10min": rate_per_10min(len(in_static), static_s)},
            "static_high_priority": {"seconds": round(static_s, 1), "alerts": len(high), "per_10min": rate_per_10min(len(high), static_s)},
            "quiet": {"seconds": round(quiet_s, 1), "alerts": len(in_quiet), "per_10min": rate_per_10min(len(in_quiet), quiet_s)},
            "camera_motion": {"seconds": round(motion_s, 1), "alerts": len(in_motion), "per_10min": rate_per_10min(len(in_motion), motion_s)},
            "post_motion_settle": {"seconds": None, "alerts": len(settling), "per_10min": None},
        },
        "camera_motion": {
            "intervals": len(motion),
            "significant": len(significant),
            "recognised": len(recognised),
            "bursts": len(bursts),
            "recognised_bursts": len(recognised_bursts),
            "recognised_fraction": round(len(recognised_bursts) / len(bursts), 3) if bursts else None,
            "alerts_during": len(in_motion),
            "paused_fraction_of_motion_frames": paused_cover,
            "missed_bursts": [b for b in bursts if b not in recognised_bursts],
        },
        "events": {
            "reference": len(events),
            "scored": len(scored),
            "detected": len(hit_events),
            "recall": round(len(hit_events) / len(scored), 3) if scored else None,
            "precision": round(tp_alerts / denom, 3) if denom > 0 else None,
            "true_alerts": tp_alerts,
            "dont_care_alerts": dont_care,
            "alerts_in_unlabelled_static": unlabelled_alerts,
            "duplicate_alerts": duplicates,
            "false_alerts": len(false_alerts),
            "false_alerts_in_quiet": len(in_quiet),
            "false_alert_times": [round(a.t, 1) for a in false_alerts],
            "latency_s_median": percentile(latencies, 50),
            "latency_s_p90": percentile(latencies, 90),
        },
        "processing_ms": {"p50": percentile(trace.step_ms, 50), "p95": percentile(trace.step_ms, 95), "max": percentile(trace.step_ms, 100)},
    }


CRITERIA = {
    "C1_alert_rate": "alerts on static scenes <= 2 per 10 min (high-priority alerts, all static-camera time)",
    "C2a_no_alerts_in_motion": "0 alerts during labelled camera motion",
    "C2b_motion_recognised": "every significant camera-motion burst (step >= 3 px per 0.1 s) recognised by a camera-moved signal",
    "C3_no_false_alerts_quiet": "0 alerts in quiet static segments (no reference movers: facades, windows, sky edges)",
    "C4_static_object_30s": "static object alarms ~30 s after it stops",
    "C5_new_heat_and_movers": "new/growing heat alerts; people/vehicles separate low-priority class",
    "C6_ms_per_frame": "<= 20 ms per frame p95 on the Pi 5",
}


def aggregate(clips: list[dict], max_rate_10min: float = 2.0, max_ms: float = 20.0) -> dict:
    def total(path: tuple[str, ...]) -> float:
        acc = 0.0
        for c in clips:
            v: object = c
            for k in path:
                assert isinstance(v, dict)
                v = v[k]
            assert v is None or isinstance(v, (int, float))
            acc += v or 0
        return acc

    static_s = total(("segments", "static", "seconds"))
    high = int(total(("segments", "static_high_priority", "alerts")))
    in_motion = int(total(("camera_motion", "alerts_during")))
    significant = int(total(("camera_motion", "bursts")))
    recognised = int(total(("camera_motion", "recognised_bursts")))
    quiet_alerts = int(total(("segments", "quiet", "alerts")))
    scored = int(total(("events", "scored")))
    detected = int(total(("events", "detected")))
    p95s = [c["processing_ms"]["p95"] for c in clips if c["processing_ms"]["p95"] is not None]
    worst_p95 = max(p95s) if p95s else None
    rate = rate_per_10min(high, static_s)

    def verdict(ok: bool | None) -> str:
        return "n/a" if ok is None else ("PASS" if ok else "FAIL")

    return {
        "totals": {
            "static_s": round(static_s, 1),
            "static_alerts": int(total(("segments", "static", "alerts"))),
            "static_high_priority_alerts": high,
            "static_alerts_per_10min": rate,
            "quiet_s": round(total(("segments", "quiet", "seconds")), 1),
            "quiet_alerts": quiet_alerts,
            "motion_s": round(total(("segments", "camera_motion", "seconds")), 1),
            "alerts_during_motion": in_motion,
            "post_motion_settle_alerts": int(total(("segments", "post_motion_settle", "alerts"))),
            "significant_motion_bursts": significant,
            "recognised_motion_bursts": recognised,
            "scored_events": scored,
            "detected_events": detected,
            "event_recall": round(detected / scored, 3) if scored else None,
            "false_alerts": int(total(("events", "false_alerts"))),
            "worst_ms_p95": worst_p95,
        },
        "criteria": {
            "C1_alert_rate": {"value": rate, "target": f"<= {max_rate_10min}", "verdict": verdict(None if rate is None else rate <= max_rate_10min)},
            "C2a_no_alerts_in_motion": {"value": in_motion, "target": "0", "verdict": verdict(in_motion == 0)},
            "C2b_motion_recognised": {
                "value": f"{recognised}/{significant}",
                "target": "all",
                "verdict": verdict(None if significant == 0 else recognised == significant),
            },
            "C3_no_false_alerts_quiet": {"value": quiet_alerts, "target": "0", "verdict": verdict(quiet_alerts == 0)},
            "C4_static_object_30s": {"value": None, "target": "~30 s", "verdict": "n/a", "note": "no labelled object drop in these clips"},
            "C5_new_heat_and_movers": {
                "value": f"mover recall {detected}/{scored}",
                "target": "info",
                "verdict": "n/a",
                "note": "no fire in these clips; people/vehicle recall is informative, they are low priority",
            },
            "C6_ms_per_frame": {
                "value": worst_p95,
                "target": f"<= {max_ms} on Pi 5",
                "verdict": verdict(None if worst_p95 is None else worst_p95 <= max_ms),
                "note": "measured on the scoring host, not the Pi",
            },
        },
    }
