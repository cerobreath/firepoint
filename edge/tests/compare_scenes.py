import argparse
import json
import sys
from pathlib import Path

import pytest


class SceneRecorder:
    def __init__(self):
        self.scenes = {}

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_call(self, item):
        from firepoint_edge.node import EdgeNode

        original = EdgeNode.step
        nodes = {}

        def step(node, frame, t_utc, t_mono, **kwargs):
            key = nodes.setdefault(node, f"{item.name}/{len(nodes) + 1}")
            records = self.scenes.setdefault(key, [])
            alerts = original(node, frame, t_utc, t_mono, **kwargs)
            records.extend(
                {
                    "t": round(t_mono, 3),
                    "track": ev.attrs["track_id"],
                    "kind": ev.attrs["verified"].split("(")[0],
                    "bbox": ev.attrs["bbox_xywh"],
                    "z": ev.magnitude,
                }
                for ev in alerts
            )
            return alerts

        EdgeNode.step = step
        try:
            return (yield)
        finally:
            EdgeNode.step = original


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    record = commands.add_parser("record")
    record.add_argument("report", type=Path)
    record.add_argument("--source", type=Path, default=Path(__file__).parents[1] / "src")
    compare = commands.add_parser("compare")
    compare.add_argument("before", type=Path)
    compare.add_argument("after", type=Path)
    args = parser.parse_args()
    if args.command == "record":
        source = args.source.resolve()
        eo = Path(__file__).parents[2] / "src"
        sys.path.insert(0, str(source))
        recorder = SceneRecorder()
        result = pytest.main(
            [str(Path(__file__).with_name("test_edge.py")), "-q", "-k", "not outbox_is_idempotent", "-o", f"pythonpath={source} {eo}"], plugins=[recorder]
        )
        args.report.write_text(json.dumps(recorder.scenes, indent=2) + "\n")
        return int(result)
    before, after = (json.loads(path.read_text()) for path in (args.before, args.after))
    if before.keys() != after.keys():
        raise ValueError("scene sets differ")
    decisions = lambda alerts: [{k: v for k, v in alert.items() if k not in ("bbox", "track")} for alert in alerts]
    changed = [key for key in before if before[key] != after[key]]
    decisions_changed = [key for key in before if decisions(before[key]) != decisions(after[key])]
    counts_changed = [key for key in before if len(before[key]) != len(after[key])]
    print(json.dumps({"scenes": len(before), "changed": changed, "decisions_changed": decisions_changed, "alert_counts_changed": counts_changed}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
