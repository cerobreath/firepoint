import pytest

from firepoint_eval.metrics import Alert, MatchParams, aggregate, match_events, score_clip, spatial_distance, trace_from_records


def _event(eid: int, start: float, end: float, x0: float, x1: float, scored: bool = True) -> dict:
    n = 5
    traj = [[start + (end - start) * k / (n - 1), x0 + (x1 - x0) * k / (n - 1), 100.0, 20.0, 40.0] for k in range(n)]
    return {"id": eid, "start": start, "end": end, "static_interval": 0, "trajectory": traj, "scored": scored}


def _labels() -> dict:
    return {
        "clip": {"name": "synthetic.mkv", "duration_s": 600.0},
        "camera_motion": [
            {
                "id": 0,
                "start": 100.0,
                "end": 104.0,
                "peak_step_px": 12.0,
                "significant": True,
                "kind": "pan",
                "bursts": [[100.0, 101.0, 12.0], [103.0, 104.0, 8.0]],
            },
            {"id": 1, "start": 300.0, "end": 300.5, "peak_step_px": 1.2, "significant": False, "kind": "shake", "bursts": []},
        ],
        "static_intervals": [{"start": 0.0, "end": 99.7}, {"start": 105.0, "end": 299.7}, {"start": 301.5, "end": 600.0}],
        "quiet_segments": [{"start": 0.0, "end": 40.0}, {"start": 400.0, "end": 600.0}],
        "events": [_event(0, 50.0, 60.0, 100.0, 300.0), _event(1, 200.0, 201.0, 400.0, 420.0, scored=False), _event(2, 350.0, 370.0, 500.0, 100.0)],
    }


def _records(alerts: list[tuple[float, list[float]]], moved_at: list[float], step_ms: float = 8.0) -> list[dict]:
    recs = []
    moves = 0
    for k in range(6000):
        ts = k / 10
        if any(abs(ts - m) < 1e-6 for m in moved_at):
            moves += 1
            recs.append({"type": "log", "ts": ts, "msg": "camera moved (9.0 px)", "camera_signal": True})
        recs.append({"type": "step", "ts": ts, "ms": step_ms, "camera_moves": moves, "paused": False})
    recs += [{"type": "alert", "ts": t, "bbox": b, "label": "moving"} for t, b in alerts]
    return recs


def test_spatial_distance_overlap_near_and_far():
    assert spatial_distance([0, 0, 10, 10], [5, 5, 10, 10], 12.0) == 0.0
    assert spatial_distance([0, 0, 10, 10], [25, 0, 10, 10], 12.0) is None
    assert spatial_distance([0, 0, 10, 10], [15, 0, 10, 10], 12.0) == pytest.approx(15 / 19.5)
    assert spatial_distance([0, 0, 10, 10], [200, 200, 10, 10], 12.0) is None
    assert spatial_distance(None, [0, 0, 1, 1], 12.0) is None


def test_alert_goes_to_spatially_matching_event_only():
    events = [_event(0, 10.0, 20.0, 100.0, 100.0), _event(1, 10.0, 20.0, 500.0, 500.0)]
    m = match_events([Alert(15.0, (505.0, 100.0, 20.0, 40.0)), Alert(15.0, (300.0, 300.0, 10.0, 10.0))], events)
    assert m.alert_event == {0: 1, 1: None}
    assert [len(m.matched[0]), len(m.matched[1])] == [0, 1]


def test_time_tolerance_is_asymmetric():
    ev = [_event(0, 10.0, 20.0, 100.0, 100.0)]
    box = (100.0, 100.0, 20.0, 40.0)
    p = MatchParams()
    assert match_events([Alert(10.0 - p.before_s - 0.1, box)], ev).alert_event[0] is None
    assert match_events([Alert(10.0 - p.before_s + 0.1, box)], ev).alert_event[0] == 0
    assert match_events([Alert(20.0 + p.after_s - 0.1, box)], ev).alert_event[0] == 0
    assert match_events([Alert(20.0 + p.after_s + 0.1, box)], ev).alert_event[0] is None


def test_score_counts_every_segment_type():
    alerts = [
        (52.0, [140.0, 100.0, 20.0, 40.0]),
        (53.0, [150.0, 100.0, 20.0, 40.0]),
        (102.0, [10.0, 10.0, 10.0, 10.0]),
        (105.5, [10.0, 10.0, 10.0, 10.0]),
        (200.5, [410.0, 100.0, 20.0, 40.0]),
        (450.0, [10.0, 400.0, 10.0, 10.0]),
    ]
    trace = trace_from_records(_records(alerts, moved_at=[100.2]))
    r = score_clip(_labels(), trace)
    seg = r["segments"]
    assert seg["camera_motion"]["alerts"] == 1
    assert seg["post_motion_settle"]["alerts"] == 1
    assert seg["static"]["alerts"] == 5
    assert seg["quiet"]["alerts"] == 1
    cm = r["camera_motion"]
    assert (cm["bursts"], cm["recognised_bursts"], cm["significant"]) == (2, 1, 1)
    assert cm["missed_bursts"] == [[103.0, 104.0, 8.0]]
    ev = r["events"]
    assert (ev["scored"], ev["detected"], ev["recall"]) == (2, 1, 0.5)
    assert ev["true_alerts"] == 2 and ev["duplicate_alerts"] == 1 and ev["dont_care_alerts"] == 1
    assert ev["false_alerts"] == 2
    assert ev["precision"] == pytest.approx(2 / 4, abs=1e-3)
    assert ev["latency_s_median"] == 2.0
    assert r["processing_ms"]["p95"] == 8.0


def test_paused_flag_counts_as_recognition():
    recs = [{"type": "step", "ts": k / 10, "ms": 5.0, "camera_moves": None, "paused": 100.0 <= k / 10 <= 102.0} for k in range(6000)]
    r = score_clip(_labels(), trace_from_records(recs))
    assert r["camera_motion"]["recognised_bursts"] == 1
    assert r["camera_motion"]["paused_fraction_of_motion_frames"] == pytest.approx(21 / 46, abs=0.02)


def test_aggregate_verdicts():
    recs = _records([(52.0, [140.0, 100.0, 20.0, 40.0])], moved_at=[100.2, 103.1])
    recs.append({"type": "alert", "ts": 355.0, "bbox": [410.0, 100.0, 20.0, 40.0], "label": "person", "priority": "low"})
    clean = score_clip(_labels(), trace_from_records(recs))
    agg = aggregate([clean])
    c = agg["criteria"]
    assert c["C2a_no_alerts_in_motion"]["verdict"] == "PASS"
    assert c["C2b_motion_recognised"]["verdict"] == "PASS"
    assert c["C3_no_false_alerts_quiet"]["verdict"] == "PASS"
    assert c["C1_alert_rate"]["value"] == pytest.approx(600 / (99.7 + 194.7 + 298.5), abs=0.01)
    assert c["C1_alert_rate"]["verdict"] == "PASS"
    assert c["C6_ms_per_frame"]["verdict"] == "PASS"
    assert agg["totals"]["event_recall"] == 1.0
    noisy = score_clip(_labels(), trace_from_records(_records([(t, [10.0, 400.0, 10.0, 10.0]) for t in range(410, 590, 10)], moved_at=[], step_ms=30.0)))
    c = aggregate([noisy])["criteria"]
    assert c["C1_alert_rate"]["verdict"] == "FAIL"
    assert c["C2b_motion_recognised"]["verdict"] == "FAIL"
    assert c["C3_no_false_alerts_quiet"]["verdict"] == "FAIL"
    assert c["C6_ms_per_frame"]["verdict"] == "FAIL"


def test_low_priority_alerts_do_not_count_against_the_rate():
    recs = _records([], moved_at=[])
    recs += [{"type": "alert", "ts": float(t), "bbox": [10.0, 400.0, 10.0, 10.0], "label": "person", "priority": "low"} for t in range(410, 590, 10)]
    r = score_clip(_labels(), trace_from_records(recs))
    assert r["segments"]["static_high_priority"]["alerts"] == 0
    assert aggregate([r])["criteria"]["C1_alert_rate"]["verdict"] == "PASS"


def test_alerts_in_short_unlabelled_intervals_count_for_rate_only():
    labels = _labels()
    labels["static_intervals"][1]["events_labelled"] = False
    r = score_clip(labels, trace_from_records(_records([(150.0, [10.0, 10.0, 10.0, 10.0])], moved_at=[])))
    assert r["segments"]["static"]["alerts"] == 1
    assert r["events"]["false_alerts"] == 0 and r["events"]["alerts_in_unlabelled_static"] == 1
