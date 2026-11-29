from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from . import labels as label_schema
from .metrics import CRITERIA, MatchParams, aggregate, score_clip, trace_from_records
from .replay_trace import EPOCH

EVAL_SRC = Path(__file__).resolve().parents[1]
DEFAULT_LABELS = Path("data/firepoint/thermal/labels/reference")
DEFAULT_OUT = Path("data/firepoint/thermal/labels/scores")
DEFAULT_SITE = "50.4510,31.1226"
TABLE_COLUMNS = (
    "clip",
    "static min",
    "alerts static",
    "/10 min",
    "quiet alerts",
    "motion intervals",
    "bursts recognised",
    "alerts in motion",
    "settle alerts",
    "events scored",
    "recall",
    "precision",
    "latency med s",
    "ms p50",
    "ms p95",
)


def tree_pythonpath(tree: Path) -> str:
    parts = [tree / "firepoint" / "src", tree / "firepoint" / "edge" / "src", EVAL_SRC]
    missing = [str(p) for p in parts[:2] if not p.is_dir()]
    if missing:
        raise SystemExit(f"not an edge source tree: missing {', '.join(missing)}")
    return os.pathsep.join(str(p) for p in parts)


def git_revision(tree: Path) -> str | None:
    try:
        rev = subprocess.run(["git", "-C", str(tree), "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(
            ["git", "-C", str(tree), "status", "--porcelain", "--", *(str(d.parent) for d in source_dirs(tree))], capture_output=True, text=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    return rev + ("+dirty" if dirty else "")


SOURCE_DIRS = (Path("firepoint/src"), Path("firepoint/edge/src"))
STANDALONE_SOURCE_DIRS = (Path("src"), Path("edge/src"))


def source_dirs(tree: Path) -> tuple[Path, Path]:
    return SOURCE_DIRS if (tree / SOURCE_DIRS[0]).is_dir() else STANDALONE_SOURCE_DIRS


def snapshot(tree: Path, work_root: Path) -> tuple[Path, str | None]:
    rev = git_revision(tree)
    frozen = work_root / "tree"
    for rel, frozen_rel in zip(source_dirs(tree), SOURCE_DIRS, strict=True):
        shutil.copytree(tree / rel, frozen / frozen_rel, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (work_root / "revision.json").write_text(json.dumps({"tree": str(tree), "revision": rev, "frozen": str(frozen)}))
    return frozen, rev


def recorded_revision(work_root: Path) -> str | None:
    meta = work_root / "revision.json"
    return json.loads(meta.read_text()).get("revision") if meta.exists() else None


def outbox_alert_times(db: Path) -> list[float]:
    if not db.exists():
        return []
    con = sqlite3.connect(db)
    try:
        rows = con.execute("SELECT payload FROM evidence").fetchall()
    finally:
        con.close()
    times = []
    for (payload,) in rows:
        observed = json.loads(payload).get("observed_at")
        if observed:
            times.append(round((datetime.fromisoformat(observed) - EPOCH).total_seconds(), 3))
    return sorted(times)


def run_replay(tree: Path, python: str, clip: Path, work: Path, fps: float, site: str, extra: list[str]) -> tuple[list[dict], dict]:
    work.mkdir(parents=True, exist_ok=True)
    trace_path = work / "trace.jsonl"
    data_dir = work / "data"
    cmd = [
        python,
        "-m",
        "firepoint_eval.replay_trace",
        "--trace",
        str(trace_path),
        "replay",
        str(clip),
        "--fps",
        str(fps),
        "--data-dir",
        str(data_dir),
        "--site",
        site,
        *extra,
    ]
    env = {**os.environ, "PYTHONPATH": tree_pythonpath(tree), "PYTHONDONTWRITEBYTECODE": "1"}
    start = time.perf_counter()
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=work)
    wall = time.perf_counter() - start
    (work / "stderr.log").write_text(proc.stderr)
    (work / "stdout.json").write_text(proc.stdout)
    if proc.returncode != 0:
        raise RuntimeError(f"replay of {clip.name} failed ({proc.returncode}): {proc.stderr[-2000:]}")
    records = [json.loads(line) for line in trace_path.read_text().splitlines() if line.strip()]
    summary = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else {}
    outbox = outbox_alert_times(data_dir / "outbox.sqlite")
    traced = sorted(round(r["ts"], 3) for r in records if r.get("type") == "alert")
    info = {
        "command": " ".join([*cmd[:2], "firepoint_eval.replay_trace", "...", *cmd[5:]]),
        "wall_s": round(wall, 1),
        "summary_latency_ms_p95": summary.get("latency_ms_p95"),
        "summary_alerts": len(summary.get("alerts", [])),
        "outbox_alerts": len(outbox),
        "trace_alerts": len(traced),
        "outbox_matches_trace": outbox == traced,
    }
    return records, info


def reuse_replay(work: Path) -> tuple[list[dict], dict]:
    trace_path = work / "trace.jsonl"
    if not trace_path.exists():
        raise RuntimeError(f"no trace at {trace_path}")
    records = [json.loads(line) for line in trace_path.read_text().splitlines() if line.strip()]
    return records, {"reused_trace": str(trace_path)}


def score(
    tree: Path,
    label_files: list[Path],
    out: Path,
    python: str,
    fps: float,
    site: str,
    jobs: int,
    extra: list[str],
    tag: str | None,
    traces_from: Path | None = None,
) -> dict:
    labels = [label_schema.load(p) for p in label_files]
    if traces_from is not None:
        work_root, frozen, rev = traces_from, None, recorded_revision(traces_from)
    else:
        work_root = Path(tempfile.mkdtemp(prefix="fp-score-"))
        frozen, rev = snapshot(tree, work_root)
    tag = tag or (rev or tree.name)

    def one(lab: dict) -> dict:
        clip = Path(lab["clip"]["path"])
        if frozen is None:
            records, info = reuse_replay(work_root / clip.stem)
        else:
            records, info = run_replay(frozen, python, clip, work_root / clip.stem, fps, site, extra)
        result = score_clip(lab, trace_from_records(records), MatchParams())
        result["replay"] = info
        return result

    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        clips = list(pool.map(one, labels))
    report = {
        "schema": "firepoint-eval-score/1",
        "tree": str(tree),
        "revision": rev,
        "tag": tag,
        "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "replay": {"fps": fps, "site": site, "extra_args": extra, "work_dir": str(work_root)},
        "labels": [str(p) for p in label_files],
        "label_provenance": "automatic reference labels, not human ground truth",
        "criteria_text": CRITERIA,
        "clips": clips,
        **aggregate(clips),
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / f"score-{tag}.json").write_text(json.dumps(report, indent=1))
    (out / f"score-{tag}.md").write_text(markdown(report))
    return report


def _fmt(v) -> str:
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def markdown(r: dict) -> str:
    lines = [
        f"# Fire Point detector score: {r['tag']}",
        "",
        f"Tree `{r['tree']}` at `{r['revision']}`, replay at {r['replay']['fps']} fps, {r['created']}.",
        "Reference labels are automatic (firepoint_eval.labeller), not human ground truth.",
        "",
        "| " + " | ".join(TABLE_COLUMNS) + " |",
        "|" + "---|" * len(TABLE_COLUMNS),
    ]
    for c in r["clips"]:
        s, m, e, p = c["segments"], c["camera_motion"], c["events"], c["processing_ms"]
        lines.append(
            "| "
            + " | ".join(
                _fmt(x)
                for x in (
                    c["clip"],
                    round(s["static"]["seconds"] / 60, 1),
                    s["static"]["alerts"],
                    s["static"]["per_10min"],
                    s["quiet"]["alerts"],
                    m["intervals"],
                    f"{m['recognised_bursts']}/{m['bursts']}",
                    m["alerts_during"],
                    s["post_motion_settle"]["alerts"],
                    e["scored"],
                    e["recall"],
                    e["precision"],
                    e["latency_s_median"],
                    p["p50"],
                    p["p95"],
                )
            )
            + " |"
        )
    lines += ["", "| criterion | value | target | verdict |", "|---|---|---|---|"]
    for key, c in r["criteria"].items():
        note = f" ({c['note']})" if c.get("note") else ""
        lines.append(f"| {key}: {r['criteria_text'][key]} | {_fmt(c['value'])} | {c['target']} | {c['verdict']}{note} |")
    t = r["totals"]
    lines += [
        "",
        f"Totals: {t['static_s'] / 60:.1f} min static camera, {t['static_alerts']} alerts there ({_fmt(t['static_alerts_per_10min'])} per 10 min), "
        f"{t['quiet_alerts']} in quiet segments, {t['alerts_during_motion']} during {t['motion_s']:.0f} s of camera motion, "
        f"{t['recognised_motion_bursts']}/{t['significant_motion_bursts']} significant motion bursts recognised, "
        f"mover recall {t['detected_events']}/{t['scored_events']}, {t['false_alerts']} alerts not matched to a reference mover.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="firepoint-eval-score", description="replay clips through an edge source tree and score it against reference labels")
    ap.add_argument("tree", type=Path, help="repository root holding firepoint/src and firepoint/edge/src, or src and edge/src")
    ap.add_argument("--labels", type=Path, nargs="*", help="label files (default: every *.labels.json in --labels-dir)")
    ap.add_argument("--labels-dir", type=Path, default=DEFAULT_LABELS)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--fps", type=float, default=10.0)
    ap.add_argument("--site", default=DEFAULT_SITE)
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--tag")
    ap.add_argument("--replay-arg", action="append", default=[], help="extra argument passed to the replay, repeatable")
    ap.add_argument("--traces-from", type=Path, help="rescore the traces kept in an earlier work dir instead of replaying")
    a = ap.parse_args(argv)
    files = a.labels or sorted(a.labels_dir.glob("*.labels.json"))
    if not files:
        raise SystemExit(f"no label files in {a.labels_dir}")
    report = score(a.tree.resolve(), files, a.out, a.python, a.fps, a.site, a.jobs, a.replay_arg, a.tag, a.traces_from)
    print(markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
