import json

import cv2
import pytest
from replay_obstructions import event_metrics, main
from test_obstruction import BOX, H, W, scene


def test_event_metrics_report_matches_misses_duplicates_and_false_alarms():
    truth = [
        {"corridor_id": "north", "start_s": 10, "end_s": 60, "bbox_xywh": [20, 20, 30, 30]},
        {"corridor_id": "north", "start_s": 100, "end_s": 160},
    ]
    detections = [
        {"corridor_id": "north", "alarm_s": 40, "bbox_xywh": [20, 20, 30, 30]},
        {"corridor_id": "north", "alarm_s": 42, "bbox_xywh": [20, 20, 30, 30]},
        {"corridor_id": "south", "alarm_s": 50, "bbox_xywh": [20, 20, 30, 30]},
    ]
    report = event_metrics(detections, truth, 1800)
    assert report["truth_events"] == 2 and report["detected_events"] == 1 and report["missed_events"] == 1
    assert report["false_alarms"] == 2 and report["false_alarms_per_hour"] == 4
    assert report["events"][0]["time_to_alarm_s"] == 30
    assert report["events"][1]["time_to_alarm_s"] is None


def test_event_matching_respects_object_boxes():
    report = event_metrics(
        [{"corridor_id": "north", "alarm_s": 40, "bbox_xywh": [70, 70, 10, 10]}],
        [{"corridor_id": "north", "start_s": 10, "end_s": 60, "bbox_xywh": [20, 20, 30, 30]}],
        60,
    )
    assert report["detected_events"] == 0 and report["false_alarms"] == 1


def test_video_replay_prints_event_time_to_alarm_and_false_alarms_per_hour(tmp_path, capsys):
    video = tmp_path / "access.avi"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"FFV1"), 10, (W, H))
    assert writer.isOpened()
    try:
        for i in range(55):
            frame = scene(BOX if i >= 20 else None)
            writer.write(cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR))
    finally:
        writer.release()
    config = tmp_path / "edge.toml"
    config.write_text("""device_id = "replay"
source = "none"
[site]
lat = 50.0
lon = 30.0
[[corridor]]
id = "gate-north"
name = "North gate driveway"
site_name = "Aid point A"
polygon_px = [[20,20], [100,20], [100,80], [20,80]]
lat = 50.1
lon = 30.2
position_uncertainty_m = 12
alarm_s = 1.0
""")
    truth = tmp_path / "truth.json"
    truth.write_text(json.dumps([{"corridor_id": "gate-north", "start_s": 2, "end_s": 5.5, "bbox_xywh": BOX}]))
    assert main([str(video), "--config", str(config), "--truth", str(truth)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["detected_events"] == 1 and report["missed_events"] == 0
    assert report["false_alarms_per_hour"] == 0
    assert report["events"][0]["time_to_alarm_s"] == pytest.approx(1, abs=0.1)
