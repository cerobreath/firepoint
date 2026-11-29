import json

import numpy as np
import pytest

from firepoint_eval.labels import SCHEMA, ClipLabels, Event, Interval, MotionThresholds, SchemaError, complement, load, quiet_segments, segment_motion, validate


def _series(steps: list[float], dt: float = 0.1, direction: tuple[float, float] = (1.0, 0.0)):
    t = np.arange(len(steps)) * dt
    step = np.array(steps, dtype=float)
    dx, dy = step * direction[0], step * direction[1]
    return t, dx, dy, np.zeros_like(step), step, np.ones_like(step, dtype=bool)


def test_tripod_noise_is_not_motion():
    rng = np.random.default_rng(1)
    assert segment_motion(*_series(list(rng.uniform(0.0, 0.05, 300)))) == []


def test_single_pan_is_one_significant_interval():
    steps = [0.02] * 50 + [5.0] * 20 + [0.02] * 50
    (m,) = segment_motion(*_series(steps))
    assert m.start == pytest.approx(4.9) and m.end == pytest.approx(6.9)
    assert m.kind == "pan" and m.significant
    assert m.net_px == pytest.approx(100.0)
    assert len(m.bursts) == 1


def test_oscillating_shake_is_labelled_shake():
    t, _, _, rot, step, rel = _series([0.02] * 30 + [4.0] * 20 + [0.02] * 30)
    sign = np.where(np.arange(len(step)) % 2 == 0, 1.0, -1.0)
    (m,) = segment_motion(t, step * sign, np.zeros_like(step), rot, step, rel)
    assert m.kind == "shake"
    assert m.net_px < 5


def test_slow_drift_is_motion_even_below_step_threshold():
    (m,) = segment_motion(*_series([0.02] * 30 + [0.3] * 40 + [0.02] * 30))
    assert 2.5 <= m.start <= 3.2 and 6.8 <= m.end <= 7.2


def test_short_gap_merges_and_long_gap_splits():
    merged = segment_motion(*_series([0.0] * 20 + [3.0] * 5 + [0.0] * 3 + [3.0] * 5 + [0.0] * 20))
    split = segment_motion(*_series([0.0] * 20 + [3.0] * 5 + [0.0] * 30 + [3.0] * 5 + [0.0] * 20))
    assert len(merged) == 1 and len(split) == 2


def test_bursts_split_inside_a_long_interval():
    steps = [0.0] * 10 + [5.0] * 5 + [1.5] * 30 + [5.0] * 5 + [0.0] * 10
    (m,) = segment_motion(*_series(steps), th=MotionThresholds())
    assert len(m.bursts) == 2


def test_unreliable_registration_is_motion():
    t, dx, dy, rot, step, rel = _series([0.0] * 50)
    rel[20:23] = False
    (m,) = segment_motion(t, dx, dy, rot, step, rel)
    assert m.significant and m.unreliable_steps == 3


def test_complement_pads_and_drops_short_spans():
    t, dx, dy, rot, step, rel = _series([0.0] * 100 + [5.0] * 10 + [0.0] * 30 + [5.0] * 10 + [0.0] * 200)
    motion = segment_motion(t, dx, dy, rot, step, rel)
    static = complement(motion, 34.9, pad_before=0.3, pad_after=1.0, min_len=5.0)
    assert [round(s.start, 1) for s in static] == [0.0, 15.9]
    assert static[0].end == pytest.approx(9.6)


def test_quiet_segments_exclude_events_with_margin():
    ev = Event(0, 20.0, 25.0, 0, 50, 100, 90.0, 40.0, 60.0, 30.0, True, True, [[20.0, 1, 1, 5, 5], [25.0, 9, 1, 5, 5]])
    quiet = quiet_segments([Interval(0.0, 60.0)], [ev], margin=2.0, min_len=10.0)
    assert [(q.start, q.end) for q in quiet] == [(0.0, 18.0), (27.0, 60.0)]


def _valid() -> dict:
    labels = ClipLabels(
        clip={"path": "/x.mkv", "name": "x.mkv", "duration_s": 60.0, "sample_fps": 10.0},
        generator={},
        camera_motion=segment_motion(*_series([0.0] * 100 + [5.0] * 10 + [0.0] * 490)),
        static_intervals=[Interval(0.0, 9.6), Interval(12.0, 60.0)],
        events=[Event(0, 20.0, 25.0, 1, 50, 100, 90.0, 40.0, 60.0, 30.0, True, True, [[20.0, 1, 1, 5, 5], [25.0, 9, 1, 5, 5]])],
        quiet_segments=[Interval(27.0, 60.0)],
    )
    return json.loads(json.dumps(labels.to_dict()))


def test_written_labels_round_trip(tmp_path):
    d = _valid()
    assert d["schema"] == SCHEMA and d["ground_truth"] is False and d["provenance"] == "automatic_reference"
    path = tmp_path / "x.labels.json"
    path.write_text(json.dumps(d))
    assert load(path)["events"][0]["trajectory"][1] == [25.0, 9, 1, 5, 5]


@pytest.mark.parametrize(
    "breakage",
    [
        lambda d: d.pop("events"),
        lambda d: d.update(schema="other/1"),
        lambda d: d["events"][0]["trajectory"].append([30.0, 0, 0, 5, 5]),
        lambda d: d["events"][0]["trajectory"].append([21.0, 0, 0, 0, 5]),
        lambda d: d["static_intervals"].append({"start": 50.0, "end": 70.0}),
        lambda d: d["static_intervals"].append({"start": 9.0, "end": 11.0}),
    ],
)
def test_schema_rejects_broken_labels(breakage):
    d = _valid()
    breakage(d)
    with pytest.raises(SchemaError):
        validate(d)
