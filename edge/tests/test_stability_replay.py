import json
from pathlib import Path

import cv2
import pytest
from replay_stability import RECORDINGS, evaluate

HANDLING_WINDOWS = ((7, 29), (267, 330), (383, 425))
OUTDOOR_END_S = 73.0


@pytest.mark.parametrize("pattern", ["pan-run-*.mkv", "window-run-*.mkv", "shake-run-*.mkv"])
def test_real_recording_stability_and_scene_baseline(pattern):
    videos = sorted(RECORDINGS.glob(pattern))
    if not videos:
        pytest.skip(f"local recording absent: {pattern}")
    cv2.setNumThreads(1)
    report = evaluate(videos[0])
    output = Path(__file__).parents[1] / "reports"
    output.mkdir(exist_ok=True)
    compact = {key: value for key, value in report.items() if key != "motion_samples"}
    (output / f"{videos[0].stem}.json").write_text(json.dumps(compact, indent=2) + "\n")
    assert report["alerts_during_unstable"] == 0
    if pattern.startswith("pan"):
        handling_alerts = [event for event in report["events"] if any(start <= event["t"] <= end for start, end in HANDLING_WINDOWS)]
        assert handling_alerts == []
        assert report["unstable_periods"] >= 3 and report["unstable_s"] > 90
    elif pattern.startswith("window"):
        outdoor_alerts = [event for event in report["events"] if event["t"] < OUTDOOR_END_S]
        assert outdoor_alerts == []
    else:
        assert report["alerts"] == 0
        assert report["unstable_s"] > 0.95 * report["duration_s"]
