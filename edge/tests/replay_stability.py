from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2

RECORDINGS = Path(os.environ.get("FIREPOINT_THERMAL_DIR", "data/firepoint/thermal"))


def evaluate(video: Path, target_fps: float = 10, start_s: float = 0.0, end_s: float = float("inf")) -> dict:
    from firepoint_edge.config import EdgeConfig, SiteConfig
    from firepoint_edge.node import EdgeNode

    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise ValueError(f"cannot open {video.name}")
    fps = cap.get(cv2.CAP_PROP_FPS)
    captured = datetime(2026, 11, 28, tzinfo=UTC)
    with TemporaryDirectory(prefix="replay-") as directory:
        node = EdgeNode(EdgeConfig("replay", str(video), SiteConfig(50, 30), data_dir=Path(directory)))
        node._save_crop = lambda *args: None
        node._save_evidence_frame = lambda *args: None
        alerts, periods, timings, motion = [], [], [], []
        if start_s > 0:
            cap.set(cv2.CAP_PROP_POS_MSEC, start_s * 1000)
        index, next_t, unstable_start = round(cap.get(cv2.CAP_PROP_POS_FRAMES)), start_s, None
        try:
            while cap.grab():
                t = index / fps
                index += 1
                if t > end_s:
                    break
                if t + 1e-9 < next_t:
                    continue
                next_t += 1 / target_fps
                ok, frame = cap.retrieve()
                if not ok:
                    continue
                events = node.step(frame, captured + timedelta(seconds=t), t, keep_preview=False)
                unstable = getattr(node, "camera_unstable", t < node.settle_until)
                if unstable and unstable_start is None:
                    unstable_start = t
                if not unstable and unstable_start is not None:
                    periods.append([round(unstable_start, 2), round(t, 2)])
                    unstable_start = None
                alerts.extend(
                    {
                        "t": round(t, 2),
                        "label": e.attrs.get("label"),
                        "verified": e.attrs.get("verified"),
                        "bbox": e.attrs.get("bbox_xywh"),
                        "unstable": unstable,
                    }
                    for e in events
                )
                timings.append(node.lat[-1])
                stats = getattr(node, "camera_motion_stats", {})
                motion.append(
                    {
                        "t": round(t, 2),
                        "raw_unstable": bool(getattr(node.det, "_last_unstable", False)),
                        **{key: round(stats.get(key, 0), 4) for key in ("changed_fraction", "motion_tiles", "phase_response", "phase_shift_px")},
                    }
                )
            duration = min(index / fps, end_s) - start_s
            if unstable_start is not None:
                periods.append([round(unstable_start, 2), round(start_s + duration, 2)])
            return {
                "clip": video.name,
                "duration_s": round(duration, 2),
                "processed": node.processed,
                "alerts": len(alerts),
                "alerts_per_min": round(len(alerts) * 60 / duration, 3),
                "alerts_during_unstable": sum(a["unstable"] for a in alerts),
                "unstable_periods": len(periods),
                "unstable_s": round(sum(b - a for a, b in periods), 2),
                "periods": periods,
                "events": alerts,
                "motion_samples": motion,
                "latency_ms_p50": round(sorted(timings)[len(timings) // 2], 3),
                "latency_ms_p95": round(sorted(timings)[int(len(timings) * 0.95)], 3),
            }
        finally:
            node.outbox.close()
            cap.release()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--revision")
    args = parser.parse_args()
    cv2.setNumThreads(1)
    logging.disable(logging.WARNING)
    with TemporaryDirectory(prefix="revision-") as source:
        if args.revision:
            top = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip())
            prefix = (Path(__file__).resolve().parents[1] / "src").relative_to(top).as_posix() + "/"
            names = subprocess.check_output(["git", "ls-tree", "-r", "--name-only", args.revision, prefix], text=True).splitlines()
            for name in names:
                if name.endswith(".py"):
                    path = Path(source) / name.removeprefix(prefix)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(subprocess.check_output(["git", "show", f"{args.revision}:{name}"]))
            sys.path.insert(0, source)
        reports = []
        for pattern in ("pan-run-*.mkv", "window-run-*.mkv", "shake-run-*.mkv"):
            for video in sorted(RECORDINGS.glob(pattern)):
                report = evaluate(video)
                reports.append(report)
                print(json.dumps({k: v for k, v in report.items() if k != "motion_samples"}), flush=True)
                args.output.write_text(json.dumps(reports, indent=2) + "\n")


if __name__ == "__main__":
    main()
