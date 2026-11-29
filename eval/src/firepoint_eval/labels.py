from __future__ import annotations

import itertools
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

SCHEMA = "firepoint-eval-labels/1"
PROVENANCE = "automatic_reference"


@dataclass(frozen=True)
class MotionThresholds:
    step_on_px: float = 1.0
    step_hold_px: float = 0.4
    drift_window_s: float = 1.0
    drift_px: float = 2.0
    drift_step_px: float = 0.15
    merge_gap_s: float = 0.5
    significant_step_px: float = 3.0
    significant_travel_px: float = 10.0
    shake_net_to_path: float = 0.35
    burst_merge_gap_s: float = 1.0


@dataclass
class CameraMotion:
    id: int
    start: float
    end: float
    peak_step_px: float
    mean_speed_px_s: float
    path_px: float
    net_px: float
    max_rot_deg: float
    kind: str
    significant: bool
    unreliable_steps: int
    bursts: list[list[float]] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass
class Interval:
    start: float
    end: float
    events_labelled: bool = True

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass
class Event:
    id: int
    start: float
    end: float
    static_interval: int
    hits: int
    max_area_px: int
    median_area_px: float
    excursion_px: float
    path_px: float
    peak_contrast_dn: float
    complete: bool
    scored: bool
    trajectory: list[list[float]] = field(default_factory=list)
    unscored_reason: str | None = None

    @property
    def duration(self) -> float:
        return self.end - self.start

    def bbox_at(self, t: float) -> list[float] | None:
        if not self.trajectory:
            return None
        times = [p[0] for p in self.trajectory]
        k = int(np.argmin([abs(x - t) for x in times]))
        return self.trajectory[k][1:5]


@dataclass
class ClipLabels:
    clip: dict
    generator: dict
    camera_motion: list[CameraMotion]
    static_intervals: list[Interval]
    events: list[Event]
    quiet_segments: list[Interval]
    stationary_warm: list[dict] = field(default_factory=list)
    schema: str = SCHEMA
    provenance: str = PROVENANCE
    ground_truth: bool = False
    checks: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "schema": self.schema,
            "provenance": self.provenance,
            "ground_truth": self.ground_truth,
            "clip": self.clip,
            "generator": self.generator,
            "camera_motion": [asdict(m) for m in self.camera_motion],
            "static_intervals": [asdict(i) for i in self.static_intervals],
            "events": [asdict(e) for e in self.events],
            "quiet_segments": [asdict(i) for i in self.quiet_segments],
            "stationary_warm": self.stationary_warm,
            "checks": self.checks,
        }

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=1))


class SchemaError(ValueError):
    pass


def _require(d: dict, keys: tuple[str, ...], where: str) -> None:
    missing = [k for k in keys if k not in d]
    if missing:
        raise SchemaError(f"{where}: missing {', '.join(missing)}")


def validate(d: dict) -> None:
    _require(d, ("schema", "provenance", "ground_truth", "clip", "camera_motion", "static_intervals", "events", "quiet_segments"), "labels")
    if d["schema"] != SCHEMA:
        raise SchemaError(f"labels: schema {d['schema']!r} is not {SCHEMA!r}")
    _require(d["clip"], ("path", "name", "duration_s", "sample_fps"), "clip")
    duration = float(d["clip"]["duration_s"])
    spans = []
    for m in d["camera_motion"]:
        _require(m, ("id", "start", "end", "peak_step_px", "kind", "significant"), f"camera_motion {m.get('id')}")
        spans.append(("camera_motion", m["start"], m["end"]))
    for i in d["static_intervals"]:
        _require(i, ("start", "end"), "static_interval")
        spans.append(("static_interval", i["start"], i["end"]))
    for e in d["events"]:
        _require(e, ("id", "start", "end", "static_interval", "trajectory", "scored"), f"event {e.get('id')}")
        spans.append(("event", e["start"], e["end"]))
        for p in e["trajectory"]:
            if len(p) != 5 or p[3] <= 0 or p[4] <= 0:
                raise SchemaError(f"event {e['id']}: trajectory point must be [t, x, y, w, h] with positive size")
            if not e["start"] - 1e-6 <= p[0] <= e["end"] + 1e-6:
                raise SchemaError(f"event {e['id']}: trajectory point at {p[0]} outside the event")
    for kind, a, b in spans:
        if not 0 <= a <= b <= duration + 1e-6:
            raise SchemaError(f"{kind} [{a}, {b}] outside the clip [0, {duration}]")
    for name in ("camera_motion", "static_intervals"):
        items = sorted(d[name], key=lambda x: x["start"])
        for x, y in itertools.pairwise(items):
            if y["start"] < x["end"] - 1e-6:
                raise SchemaError(f"{name}: overlapping [{x['start']}, {x['end']}] and [{y['start']}, {y['end']}]")
    for m in d["camera_motion"]:
        for s in d["static_intervals"]:
            if m["start"] < s["end"] - 1e-6 and s["start"] < m["end"] - 1e-6:
                raise SchemaError(f"camera motion [{m['start']}, {m['end']}] overlaps static interval [{s['start']}, {s['end']}]")


def load(path: Path) -> dict:
    d = json.loads(Path(path).read_text())
    validate(d)
    return d


def _close_gaps(mask: np.ndarray, max_gap: int) -> np.ndarray:
    out = mask.copy()
    idx = np.flatnonzero(mask)
    for a, b in itertools.pairwise(idx):
        if 1 < b - a <= max_gap + 1:
            out[a:b] = True
    return out


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    runs = []
    start = None
    for k, v in enumerate(mask):
        if v and start is None:
            start = k
        elif not v and start is not None:
            runs.append((start, k - 1))
            start = None
    if start is not None:
        runs.append((start, len(mask) - 1))
    return runs


def segment_motion(
    t: np.ndarray, dx: np.ndarray, dy: np.ndarray, rot: np.ndarray, step_px: np.ndarray, reliable: np.ndarray, th: MotionThresholds = MotionThresholds()
) -> list[CameraMotion]:
    n = len(t)
    if n < 2:
        return []
    dt = float(np.median(np.diff(t)))
    window = max(1, round(th.drift_window_s / dt))
    cx, cy = np.cumsum(dx), np.cumsum(dy)
    drift = np.zeros(n, dtype=bool)
    for k in range(n):
        j = max(0, k - window)
        if np.hypot(cx[k] - cx[j], cy[k] - cy[j]) >= th.drift_px:
            drift[j + 1 : k + 1] |= step_px[j + 1 : k + 1] >= th.drift_step_px
    seed = (step_px >= th.step_on_px) | ~reliable | drift
    seed[0] = False
    hold = (step_px >= th.step_hold_px) | drift
    moving = seed.copy()
    for order in (range(1, n), range(n - 2, 0, -1)):
        for k in order:
            if not moving[k] and hold[k] and (moving[k - 1] or (k + 1 < n and moving[k + 1])):
                moving[k] = True
    moving = _close_gaps(moving, max(0, round(th.merge_gap_s / dt)))
    moving[0] = False
    out: list[CameraMotion] = []
    for a, b in _runs(moving):
        if not seed[a : b + 1].any():
            continue
        sl = slice(a, b + 1)
        start, end = float(t[a - 1]), float(t[b])
        path = float(step_px[sl].sum())
        net = float(np.hypot(dx[sl].sum(), dy[sl].sum()))
        peak = float(step_px[sl].max())
        unreliable = int((~reliable[sl]).sum())
        kind = "shake" if path > 0 and net / path < th.shake_net_to_path else "pan"
        if unreliable and peak < th.significant_step_px:
            kind = "unregistered"
        significant = peak >= th.significant_step_px or net >= th.significant_travel_px or unreliable > 0
        strong = (step_px[sl] >= th.significant_step_px) | ~reliable[sl]
        strong = _close_gaps(strong, max(0, round(th.burst_merge_gap_s / dt)))
        bursts = [[round(float(t[a + x - 1]), 3), round(float(t[a + y]), 3), round(float(step_px[a + x : a + y + 1].max()), 2)] for x, y in _runs(strong)]
        if significant and not bursts:
            bursts = [[round(start, 3), round(end, 3), round(peak, 2)]]
        out.append(
            CameraMotion(
                id=len(out),
                start=round(start, 3),
                end=round(end, 3),
                peak_step_px=round(peak, 2),
                mean_speed_px_s=round(path / max(end - start, dt), 1),
                path_px=round(path, 1),
                net_px=round(net, 1),
                max_rot_deg=round(float(np.abs(rot[sl]).max()), 3),
                kind=kind,
                significant=significant,
                unreliable_steps=unreliable,
                bursts=bursts,
            )
        )
    return out


def complement(motion: list[CameraMotion], duration: float, pad_before: float, pad_after: float, min_len: float) -> list[Interval]:
    out = []
    cursor = 0.0
    for m in sorted(motion, key=lambda m: m.start):
        end = m.start - pad_before
        if end - cursor >= min_len:
            out.append(Interval(round(cursor, 3), round(end, 3)))
        cursor = max(cursor, m.end + pad_after)
    if duration - cursor >= min_len:
        out.append(Interval(round(cursor, 3), round(duration, 3)))
    return out


def quiet_segments(static: list[Interval], events: list[Event], margin: float, min_len: float) -> list[Interval]:
    out = []
    for s in static:
        busy = sorted((e.start - margin, e.end + margin) for e in events if e.end + margin > s.start and e.start - margin < s.end)
        cursor = s.start
        for a, b in busy:
            if a - cursor >= min_len:
                out.append(Interval(round(cursor, 3), round(a, 3)))
            cursor = max(cursor, b)
        if s.end - cursor >= min_len:
            out.append(Interval(round(cursor, 3), round(s.end, 3)))
    return out
