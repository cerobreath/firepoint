import json

import cv2
import pytest
from replay_stability import RECORDINGS, evaluate

HANDLING_WINDOWS = ((7, 29), (267, 330), (383, 425))
OUTDOOR_END_S = 73.0
MAIN_PAN_UNSTABLE_S = 83.0


@pytest.mark.parametrize("pattern", ["pan-run-*.mkv", "window-run-*.mkv", "shake-run-*.mkv"])
def test_real_recording_stability_and_scene_baseline(pattern, tmp_path):
    videos = sorted(RECORDINGS.glob(pattern))
    if not videos:
        pytest.skip(f"local recording absent: {pattern}")
    cv2.setNumThreads(1)
    report = evaluate(videos[0])
    output = tmp_path
    compact = {key: value for key, value in report.items() if key != "motion_samples"}
    (output / f"{videos[0].stem}.json").write_text(json.dumps(compact, indent=2) + "\n")
    assert report["alerts_during_unstable"] == 0
    if pattern.startswith("pan"):
        handling_alerts = [event for event in report["events"] if any(start <= event["t"] <= end for start, end in HANDLING_WINDOWS)]
        assert handling_alerts == []
        assert report["unstable_periods"] >= 3 and report["unstable_s"] >= MAIN_PAN_UNSTABLE_S
    elif pattern.startswith("window"):
        outdoor_alerts = [event for event in report["events"] if event["t"] < OUTDOOR_END_S and event["verified"] != "present-at-startup"]
        assert outdoor_alerts == []
    else:
        assert report["alerts"] == 0
        assert report["unstable_s"] > 0.8 * report["duration_s"]


MAIN_UNSTABLE_S_PERSON_NEAR_LENS = 2.4
PROCESSED_FRAME_S = 0.1


def test_person_near_the_lens_on_a_static_camera_pauses_no_longer_than_main():
    videos = sorted(RECORDINGS.glob("pan-run-*.mkv"))
    if not videos:
        pytest.skip("local recording absent: pan-run-*.mkv")
    cv2.setNumThreads(1)
    report = evaluate(videos[0], start_s=112, end_s=152)
    assert report["unstable_s"] <= MAIN_UNSTABLE_S_PERSON_NEAR_LENS + PROCESSED_FRAME_S, report["periods"]
