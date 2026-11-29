from __future__ import annotations

import json
import logging
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

EPOCH = datetime(2000, 1, 1, tzinfo=UTC)
CAMERA_SIGNAL = re.compile(r"camera (moved|unstable|shak|motion)", re.IGNORECASE)


class Trace:
    def __init__(self, path: Path):
        self.fh = path.open("w")
        self.ts: float | None = None

    def write(self, kind: str, **fields) -> None:
        self.fh.write(json.dumps({"type": kind, "ts": self.ts, **fields}, default=str) + "\n")


class TraceHandler(logging.Handler):
    def __init__(self, trace: Trace):
        super().__init__(logging.DEBUG)
        self.trace = trace

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = record.getMessage()
        except Exception:
            msg = str(record.msg)
        self.trace.write("log", level=record.levelname, logger=record.name, msg=msg, camera_signal=bool(CAMERA_SIGNAL.search(msg)))


def _fixed_clock(module) -> None:
    class ReplayClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return EPOCH if tz is not None else EPOCH.replace(tzinfo=None)

    module.datetime = ReplayClock


def _alert_record(ev) -> dict:
    attrs = getattr(ev, "attrs", {}) or {}
    return {
        "evidence_id": getattr(ev, "evidence_id", None),
        "observed_at": getattr(ev, "observed_at", None),
        "label": attrs.get("label"),
        "priority": attrs.get("priority"),
        "track_id": attrs.get("track_id"),
        "bbox": attrs.get("bbox_xywh"),
        "z": getattr(ev, "magnitude", None),
    }


def _paused(node, ts: float) -> bool | None:
    for name in ("camera_paused", "paused"):
        v = getattr(node, name, None)
        if isinstance(v, bool):
            return v
    settle = getattr(node, "settle_until", None)
    return bool(ts < settle) if isinstance(settle, (int, float)) else None


def install(trace: Trace) -> None:
    from firepoint_edge import cli, node

    _fixed_clock(cli)
    original = node.EdgeNode.step

    def step(self, frame, t_utc, t_mono, *args, **kwargs):
        trace.ts = float(t_mono)
        start = time.perf_counter()
        out = original(self, frame, t_utc, t_mono, *args, **kwargs)
        ms = (time.perf_counter() - start) * 1000.0
        trace.write("step", ms=round(ms, 3), camera_moves=getattr(self, "camera_moves", None), paused=_paused(self, float(t_mono)), alerts=len(out or ()))
        for ev in out or ():
            trace.write("alert", **_alert_record(ev))
        return out

    replacements: tuple[tuple[object, str, object], ...] = ((node.EdgeNode, "step", step), (cli, "EdgeNode", node.EdgeNode))
    for target, name, replacement in replacements:
        setattr(target, name, replacement)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 2 or args[0] != "--trace":
        print("usage: python -m firepoint_eval.replay_trace --trace out.jsonl replay <clip> [replay options]", file=sys.stderr)
        return 2
    trace = Trace(Path(args[1]))
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if "-v" in args[2:] or "--verbose" in args[2:] else logging.INFO)
    stderr = logging.StreamHandler()
    stderr.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(stderr)
    root.addHandler(TraceHandler(trace))
    install(trace)
    from firepoint_edge import cli

    try:
        return cli.main(args[2:])
    finally:
        trace.fh.close()


if __name__ == "__main__":
    sys.exit(main())
