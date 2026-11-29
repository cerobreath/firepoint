from __future__ import annotations

import argparse
import json
import logging
import time
from collections import Counter
from dataclasses import asdict
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np

from .ego import motion_series
from .events import (
    Background,
    Detection,
    EventParams,
    Linker,
    TrackBuild,
    bbox_to_frame,
    cumulative_warps,
    detect,
    normalise_to,
    stitch,
    to_reference,
    valid_mask,
)
from .labels import ClipLabels, Event, Interval, MotionThresholds, complement, quiet_segments, segment_motion
from .motion import MotionSample
from .sheets import Tile, contact_sheet, motion_timeline
from .video import sampled_frames, source_fps

log = logging.getLogger("firepoint_eval.labeller")

GENERATOR_VERSION = "0.1.0"
DEFAULT_OUT = Path("data/firepoint/thermal/labels/reference")
PAD_BEFORE_MOTION_S = 0.3
PAD_AFTER_MOTION_S = 1.0
MIN_STATIC_S = 5.0
QUIET_MARGIN_S = 2.0
QUIET_MIN_S = 10.0
MIN_EVENT_INTERVAL_S = 20.0


def _interval_of(t: float, intervals: list[Interval]) -> int | None:
    for i, s in enumerate(intervals):
        if s.start - 1e-6 <= t <= s.end + 1e-6:
            return i
    return None


def _touches_border(d: Detection, shape: tuple[int, int], margin: int = 3) -> bool:
    x, y, w, h = d.bbox
    return x <= margin or y <= margin or x + w >= shape[1] - margin or y + h >= shape[0] - margin


def unscored_reason(dets: list[Detection], interval: Interval, shape: tuple[int, int], p: EventParams) -> str | None:
    if dets[-1].t - dets[0].t < p.scored_min_s:
        return "short"
    if dets[0].t <= interval.start + 1.0:
        return "present_when_camera_settled"
    if max(d.area for d in dets) > p.scored_max_area_frac * shape[0] * shape[1]:
        return "large"
    if max(d.peak for d in dets) < p.scored_min_peak_dn:
        return "faint"
    if sum(_touches_border(d, shape) for d in dets) > 0.5 * len(dets):
        return "frame_edge"
    return None


def _track_to_event(tr: TrackBuild, interval_id: int, interval: Interval, cum_by_t: dict[float, np.ndarray], p: EventParams, shape: tuple[int, int]) -> Event:
    dets = tr.dets
    start, end = dets[0].t, dets[-1].t
    traj = []
    next_t = start
    for k, d in enumerate(dets):
        if d.t + 1e-6 >= next_t or k == len(dets) - 1:
            traj.append([round(d.t, 3), *bbox_to_frame(d.bbox, cum_by_t[d.t])])
            next_t = d.t + p.trajectory_step_s
    areas = [d.area for d in dets]
    complete = start > interval.start + 1.0 and end < interval.end - 1.0
    reason = unscored_reason(dets, interval, shape, p)
    return Event(
        id=0,
        start=round(start, 3),
        end=round(end, 3),
        static_interval=interval_id,
        hits=len(dets),
        max_area_px=int(max(areas)),
        median_area_px=float(np.median(areas)),
        excursion_px=round(tr.excursion(), 1),
        path_px=round(tr.path(), 1),
        peak_contrast_dn=round(max(d.peak for d in dets), 1),
        complete=complete,
        scored=reason is None,
        unscored_reason=reason,
        trajectory=traj,
    )


MOTION_FIELDS = ("t", "dx", "dy", "rot_deg", "scale", "disp_px", "method", "inliers", "ecc_rho", "reliable")


def load_motion(path: Path, limit_s: float | None) -> tuple[list[MotionSample], list[np.ndarray], tuple[int, int]]:
    d = json.loads(path.read_text())
    if d.get("limit_s") != limit_s or "warp" not in d["fields"]:
        raise ValueError(f"{path}: cached motion was made with other settings, rerun without --reuse-motion")
    samples = [MotionSample(*row[: len(MOTION_FIELDS)]) for row in d["rows"]]
    warps = [np.array(row[-1], dtype=np.float32).reshape(2, 3) for row in d["rows"]]
    return samples, warps, tuple(d["shape"])


def label_clip(
    video: Path, out_dir: Path, sample_fps: float = 10.0, sheets: bool = True, limit_s: float | None = None, reuse_motion: bool = False
) -> ClipLabels:
    cv2.setNumThreads(2)
    wall = time.perf_counter()
    th = MotionThresholds()
    p = EventParams()
    cached = out_dir / f"{video.stem}.motion.json"
    shape: tuple[int, int] | None
    if reuse_motion and cached.exists():
        samples, warps, shape = load_motion(cached, limit_s)
    else:
        samples, warps, shape = motion_series(video, sample_fps, limit_s)
    if not samples or shape is None:
        raise RuntimeError(f"{video}: no frames decoded")
    t = np.array([s.t for s in samples])
    duration = float(t[-1])
    motion = segment_motion(
        t,
        np.array([s.dx for s in samples]),
        np.array([s.dy for s in samples]),
        np.array([s.rot_deg for s in samples]),
        np.array([s.disp_px for s in samples]),
        np.array([s.reliable for s in samples]),
        th,
    )
    static = complement(motion, duration, PAD_BEFORE_MOTION_S, PAD_AFTER_MOTION_S, MIN_STATIC_S)
    for s in static:
        s.events_labelled = s.duration >= MIN_EVENT_INTERVAL_S
    log.info("%s: %d samples, %d motion intervals, %d static intervals (%.0fs)", video.name, len(t), len(motion), len(static), time.perf_counter() - wall)

    index = {round(s.t, 3): k for k, s in enumerate(samples)}
    spans = []
    for s in static:
        ks = [k for k, x in enumerate(t) if s.start - 1e-6 <= x <= s.end + 1e-6]
        spans.append((ks[0], ks[-1]))
    cums = [cumulative_warps(warps, a, b) for a, b in spans]
    stride = max(1, round(p.bg_stride_s * sample_fps))

    refs: dict[int, np.ndarray] = {}
    stacks: dict[int, list[np.ndarray]] = {i: [] for i, s in enumerate(static) if s.events_labelled}
    stack_t: dict[int, list[float]] = {i: [] for i in stacks}
    for fr in sampled_frames(video, sample_fps, limit_s):
        k = index.get(round(fr.t, 3))
        i = _interval_of(fr.t, static)
        if k is None or i not in stacks:
            continue
        a, _ = spans[i]
        cum = cums[i][k - a]
        warped = to_reference(fr.gray, cum)
        if i not in refs:
            refs[i] = warped
        if (k - a) % stride:
            continue
        mask = valid_mask(fr.gray.shape, cum)
        stacks[i].append(np.clip(normalise_to(warped, refs[i], mask), 0, 255).astype(np.uint8))
        stack_t[i].append(fr.t)
    backgrounds = {i: Background(np.array(stack_t[i]), np.stack(stacks[i]), p) for i in stacks if stacks[i]}
    del stacks

    linkers = {i: Linker(p) for i in backgrounds}
    cum_by_t: dict[int, dict[float, np.ndarray]] = {i: {} for i in backgrounds}
    shocks: list[float] = []
    for fr in sampled_frames(video, sample_fps, limit_s):
        k = index.get(round(fr.t, 3))
        i = _interval_of(fr.t, static)
        if k is None or i is None or i not in backgrounds:
            continue
        a, _ = spans[i]
        cum = cums[i][k - a]
        cum_by_t[i][fr.t] = cum
        warped = to_reference(fr.gray, cum)
        mask = valid_mask(fr.gray.shape, cum)
        median, sigma = backgrounds[i].at(fr.t)
        dets, _ = detect(warped, mask, median, sigma, fr.t, p)
        if any(d.bbox[2] > p.shock_width_frac * fr.gray.shape[1] for d in dets):
            shocks.append(round(fr.t, 3))
            dets = []
        linkers[i].update(dets, fr.t)

    events: list[Event] = []
    stationary: list[dict] = []
    for i, linker in linkers.items():
        for tr in stitch(linker.finish(), p):
            dur = tr.dets[-1].t - tr.dets[0].t
            if dur < p.min_track_s or len(tr.dets) < p.min_hits:
                continue
            ev = _track_to_event(tr, i, static[i], cum_by_t[i], p, shape)
            if tr.excursion() >= p.min_excursion_px:
                events.append(ev)
            else:
                stationary.append(
                    {"start": ev.start, "end": ev.end, "bbox": ev.trajectory[0][1:5], "peak_contrast_dn": ev.peak_contrast_dn, "static_interval": i}
                )
    events.sort(key=lambda e: e.start)
    for n, e in enumerate(events):
        e.id = n
    quiet = quiet_segments([s for s in static if s.events_labelled], events, QUIET_MARGIN_S, QUIET_MIN_S)

    methods = Counter(s.method for s in samples)
    labels = ClipLabels(
        clip={
            "path": str(video),
            "name": video.name,
            "source_fps": source_fps(video),
            "sample_fps": sample_fps,
            "samples": len(samples),
            "duration_s": round(duration, 3),
            "frame_wh": [shape[1], shape[0]],
            "time_base": "decoded frame index / source fps, as firepoint_edge.cli replay",
        },
        generator={
            "name": "firepoint_eval.labeller",
            "version": GENERATOR_VERSION,
            "motion": asdict(th),
            "events": asdict(p),
            "pad_before_motion_s": PAD_BEFORE_MOTION_S,
            "pad_after_motion_s": PAD_AFTER_MOTION_S,
            "min_static_s": MIN_STATIC_S,
            "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "wall_s": round(time.perf_counter() - wall, 1),
        },
        camera_motion=motion,
        static_intervals=static,
        events=events,
        quiet_segments=quiet,
        stationary_warm=stationary,
        checks={
            "registration_methods": dict(methods),
            "unreliable_samples": int(sum(not s.reliable for s in samples)),
            "ecc_rho_median": round(float(np.median([s.ecc_rho for s in samples])), 4),
            "static_step_px_p95": round(float(np.percentile([s.disp_px for s in samples if _interval_of(s.t, static) is not None] or [0.0], 95)), 3),
            "photometric_shock_frames": shocks,
            "motion_s": round(sum(m.duration for m in motion), 1),
            "static_s": round(sum(s.duration for s in static), 1),
            "quiet_s": round(sum(q.duration for q in quiet), 1),
            "sheets": [],
        },
    )
    stem = video.stem
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{stem}.motion.json").write_text(
        json.dumps(
            {
                "schema": "firepoint-eval-motion/1",
                "fields": [*MOTION_FIELDS, "warp"],
                "shape": list(shape),
                "limit_s": limit_s,
                "rows": [[*(getattr(s, f) for f in MOTION_FIELDS), [round(float(v), 6) for v in w.ravel()]] for s, w in zip(samples, warps, strict=True)],
            }
        )
    )
    if sheets:
        labels.checks["sheets"] = [str(x) for x in render_sheets(video, labels, out_dir / "sheets") if x]
        timeline = motion_timeline(
            t,
            np.array([s.disp_px for s in samples]),
            [(m.start, m.end) for m in motion],
            [(s.start, s.end) for s in static],
            [(e.start, e.end) for e in events],
            out_dir / "sheets" / f"{stem}-timeline.png",
        )
        labels.checks["sheets"].append(str(timeline))
    labels.write(out_dir / f"{stem}.labels.json")
    log.info("%s: done in %.0fs: %d motion, %d events", video.name, time.perf_counter() - wall, len(motion), len(events))
    return labels


def render_sheets(video: Path, labels: ClipLabels, out_dir: Path) -> list[Path | None]:
    stem = video.stem
    dt = 1.0 / labels.clip["sample_fps"]
    snap = lambda x: round(round(x / dt) * dt, 3)
    spans = [(m, b) for m in labels.camera_motion for b in (m.bursts or [[m.start, m.end, m.peak_step_px]])]
    spans = sorted(spans, key=lambda mb: -mb[1][2])[:12]
    tiles = [
        Tile(snap((b[0] + b[1]) / 2), f"M{m.id} {m.kind} {b[0]:.1f}-{b[1]:.1f}s\nburst peak {b[2]}px/step") for m, b in sorted(spans, key=lambda mb: mb[1][0])
    ]
    for s in labels.static_intervals[:4]:
        tiles.append(Tile(snap((s.start + s.end) / 2), f"static {s.start:.0f}-{s.end:.0f}s"))
    events = sorted(labels.events, key=lambda e: -e.duration)[:16]
    ev_tiles = []
    for e in events:
        mid = e.trajectory[len(e.trajectory) // 2]
        x, y, w, h = (round(v) for v in mid[1:5])
        ev_tiles.append(
            Tile(snap(mid[0]), f"E{e.id} {e.start:.1f}-{e.end:.1f}s{' *' if e.scored else ''}\narea {e.max_area_px} exc {e.excursion_px}", [(x, y, w, h)])
        )
    rng = np.random.default_rng(0)
    quiet_tiles = []
    per_segment = max(1, 12 // max(1, len(labels.quiet_segments)))
    for q in labels.quiet_segments[:12]:
        for tq in sorted(snap(float(x)) for x in rng.uniform(q.start, q.end, per_segment)):
            quiet_tiles.append(Tile(tq, f"quiet {q.start:.0f}-{q.end:.0f}s\nat {tq:.1f}s"))
    return [
        contact_sheet(video, tiles, out_dir / f"{stem}-motion.jpg"),
        contact_sheet(video, ev_tiles, out_dir / f"{stem}-events.jpg"),
        contact_sheet(video, quiet_tiles, out_dir / f"{stem}-quiet.jpg"),
    ]


def _run(args: tuple[Path, Path, float, float | None, bool]) -> str:
    video, out, fps, limit_s, reuse = args
    try:
        labels = label_clip(video, out, fps, limit_s=limit_s, reuse_motion=reuse)
    except Exception as e:
        log.exception("%s failed", video)
        return f"{video.name}: FAILED {e}"
    return f"{video.name}: {len(labels.camera_motion)} motion intervals, {len(labels.events)} events, {len(labels.quiet_segments)} quiet segments"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="firepoint-eval-label", description="automatic reference labels for thermal clips (not ground truth)")
    ap.add_argument("videos", type=Path, nargs="+")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--fps", type=float, default=10.0)
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--limit-s", type=float, help="label only the first N seconds (trials)")
    ap.add_argument("--reuse-motion", action="store_true", help="take camera motion from an existing <clip>.motion.json")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(processName)s %(message)s")
    jobs = [(v, a.out, a.fps, a.limit_s, a.reuse_motion) for v in sorted(a.videos, key=lambda v: -v.stat().st_size)]
    with Pool(min(a.jobs, len(jobs))) as pool:
        for line in pool.imap_unordered(_run, jobs):
            print(line, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
