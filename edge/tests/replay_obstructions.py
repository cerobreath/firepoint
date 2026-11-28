from __future__ import annotations

import argparse
import json
import math
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
from firepoint_eo.contract import EvidenceKind

from firepoint_edge.config import ConfigError, load
from firepoint_edge.node import EdgeNode


def event_metrics(detections: list[dict], truth: list[dict], duration_s: float) -> dict:
    unmatched = set(range(len(truth)))
    events = []
    for detection in sorted(detections, key=lambda d: d["alarm_s"]):
        match = next((i for i in sorted(unmatched) if _matches(detection, truth[i])), None)
        if match is not None:
            unmatched.remove(match)
        events.append(
            {
                **detection,
                "matched_truth_index": match,
                "time_to_alarm_s": None if match is None else round(detection["alarm_s"] - truth[match]["start_s"], 3),
                "false_alarm": match is None,
            }
        )
    false_alarms = sum(e["false_alarm"] for e in events)
    return {
        "duration_s": duration_s,
        "truth_events": len(truth),
        "detected_events": len(truth) - len(unmatched),
        "missed_events": len(unmatched),
        "missed_truth_indices": sorted(unmatched),
        "false_alarms": false_alarms,
        "false_alarms_per_hour": false_alarms * 3600 / duration_s if duration_s > 0 else None,
        "events": events,
    }


def _matches(detection: dict, annotation: dict) -> bool:
    if detection["corridor_id"] != annotation["corridor_id"] or not annotation["start_s"] <= detection["alarm_s"] <= annotation["end_s"]:
        return False
    if "bbox_xywh" not in annotation:
        return True
    ax, ay, aw, ah = detection["bbox_xywh"]
    bx, by, bw, bh = annotation["bbox_xywh"]
    return min(ax + aw, bx + bw) > max(ax, bx) and min(ay + ah, by + bh) > max(ay, by)


def evaluate(video: Path, config: Path, truth: list[dict], target_fps: float = 10) -> dict:
    cfg = load(config)
    if not cfg.corridors:
        raise ConfigError("evaluation requires at least one [[corridor]]")
    if not math.isfinite(target_fps) or target_fps <= 0:
        raise ConfigError("evaluation fps must be positive and finite")
    for annotation in truth:
        if annotation["corridor_id"] not in {c.id for c in cfg.corridors}:
            raise ConfigError("truth annotation refers to an unconfigured corridor")
        if not 0 <= annotation["start_s"] <= annotation["end_s"] or not math.isfinite(annotation["end_s"]):
            raise ConfigError("truth intervals must be finite and satisfy 0 <= start_s <= end_s")
    cap = cv2.VideoCapture(str(video))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not cap.isOpened() or not math.isfinite(fps) or fps <= 0:
            raise ConfigError("cannot open video with a valid frame rate")
        with TemporaryDirectory(prefix="firepoint-obstruction-") as directory:
            node = EdgeNode(replace(cfg, source=str(video), server=None, data_dir=Path(directory), target_fps=target_fps))
            detections = []
            index = 0
            next_t = 0.0
            captured = datetime(2026, 11, 28, tzinfo=UTC)
            try:
                while True:
                    ok, frame = cap.read()
                    if not ok:
                        break
                    t = index / fps
                    index += 1
                    if t + 1e-9 < next_t:
                        continue
                    next_t = t + 1 / target_fps
                    for evidence in node.step(frame, captured + timedelta(seconds=t), t, keep_preview=False):
                        if evidence.kind == EvidenceKind.ACCESS_OBSTRUCTION:
                            detections.append(
                                {
                                    "corridor_id": evidence.attrs["corridor_id"],
                                    "alarm_s": t,
                                    "persistence_s": evidence.attrs["persistence_s"],
                                    "bbox_xywh": evidence.attrs["bbox_xywh"],
                                }
                            )
                return event_metrics(detections, truth, index / fps)
            finally:
                node.outbox.close()
    finally:
        cap.release()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay access obstructions and report event-level metrics.")
    parser.add_argument("video", type=Path)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--truth", type=Path, required=True, help="JSON array: corridor_id, start_s, end_s, optional bbox_xywh; [] for a negative clip")
    parser.add_argument("--fps", type=float, default=10)
    args = parser.parse_args(argv)
    try:
        result = evaluate(args.video, args.config, json.loads(args.truth.read_text()), args.fps)
    except (ConfigError, OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
