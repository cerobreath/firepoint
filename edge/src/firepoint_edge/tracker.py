from __future__ import annotations

import itertools
import statistics
from collections import deque
from dataclasses import dataclass, field
from typing import NamedTuple

from .detector import Blob


def iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix, iy = max(ax, bx), max(ay, by)
    ix2, iy2 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    inter = max(0, ix2 - ix) * max(0, iy2 - iy)
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


def overlap_of_smaller(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ix = max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    return ix * iy / max(min(a[2] * a[3], b[2] * b[3]), 1)


def shift_box(b: tuple[int, int, int, int], dx: int, dy: int) -> tuple[int, int, int, int]:
    return (b[0] + dx, b[1] + dy, b[2], b[3])


def centre(b: tuple[int, int, int, int]) -> tuple[float, float]:
    return (b[0] + b[2] / 2, b[1] + b[3] / 2)


@dataclass(frozen=True)
class TrackerParams:
    iou_min: float = 0.2
    confirm_hits: int = 5
    confirm_window: int = 8
    max_misses: int = 15
    reid_s: float = 3.0
    size_ratio: float = 0.5
    reid_contrast_ratio: float = 0.5
    parent_overlap: float = 0.6
    history: int = 120


class Observation(NamedTuple):
    t: float
    mean_z: float
    cx: float
    cy: float
    peak_z: float
    area: int = 0


@dataclass
class Track:
    track_id: int
    bbox: tuple[int, int, int, int]
    label: str
    first_t: float
    last_t: float
    age: int = 1
    hits: int = 1
    misses: int = 0
    confirmed: bool = False
    confirmed_t: float | None = None
    peak_z: float = 0.0
    peak_bbox: tuple[int, int, int, int] = (0, 0, 0, 0)
    peak_t: float = 0.0
    labels: dict = field(default_factory=dict)
    hist: deque[Observation] = field(default_factory=lambda: deque(maxlen=120))
    revived: int = 0
    parents: tuple[int, ...] = ()
    scene_baseline: bool = False
    motion_frac: float = 0.0

    @property
    def duration_s(self) -> float:
        return self.last_t - self.first_t

    def displacement(self) -> float:
        if len(self.hist) < 2:
            return 0.0
        x0, y0 = self.hist[0][2], self.hist[0][3]
        return max(((h[2] - x0) ** 2 + (h[3] - y0) ** 2) ** 0.5 for h in self.hist)

    def median_peak_z(self, window_s: float, min_samples: int = 5) -> float | None:
        t_end = self.hist[-1].t
        peaks = [h.peak_z for h in self.hist if t_end - h.t <= window_s]
        return statistics.median(peaks) if len(peaks) >= min_samples else None


class Tracker:
    def __init__(self, params: TrackerParams = TrackerParams()):
        self.p = params
        self.tracks: dict[int, Track] = {}
        self._ended: list[Track] = []
        self._ids = itertools.count(1)

    def reset(self) -> None:
        self.tracks.clear()
        self._ended.clear()

    def update(self, blobs: list[Blob], t: float) -> tuple[list[Track], list[Track]]:
        pairs = sorted(
            ((iou(tr.bbox, b.bbox), tid, j) for tid, tr in self.tracks.items() for j, b in enumerate(blobs) if self._similar_size(tr, b)),
            reverse=True,
        )
        used_t, used_b = set(), set()
        for score, tid, j in pairs:
            if score < self.p.iou_min:
                break
            if tid in used_t or j in used_b:
                continue
            used_t.add(tid)
            used_b.add(j)
            self._hit(self.tracks[tid], blobs[j], t)

        self._ended = [tr for tr in self._ended if t - tr.last_t <= self.p.reid_s]
        lost_this_frame = [tr for tid, tr in self.tracks.items() if tid not in used_t and tr.confirmed and tr.misses == 0]
        for j, b in enumerate(blobs):
            if j in used_b:
                continue
            old = self._reid(b, t)
            if old is not None:
                old.misses = 0
                old.revived += 1
                self.tracks[old.track_id] = old
                self._hit(old, b, t)
                used_t.add(old.track_id)
                continue
            tid = next(self._ids)
            parents = tuple(p.track_id for p in lost_this_frame if overlap_of_smaller(p.bbox, b.bbox) >= self.p.parent_overlap)
            tr = Track(
                tid,
                b.bbox,
                b.label,
                t,
                t,
                peak_z=b.peak_z,
                peak_bbox=b.bbox,
                peak_t=t,
                labels={b.label: 1},
                parents=parents,
                scene_baseline=b.scene_baseline,
                motion_frac=b.motion_frac,
            )
            tr.hist = deque([Observation(t, b.mean_z, *centre(b.bbox), b.peak_z, b.w * b.h)], maxlen=self.p.history)
            self.tracks[tid] = tr

        confirmed, ended = [], []
        for tid in list(self.tracks):
            tr = self.tracks[tid]
            if tid not in used_t and tr.last_t != t:
                tr.misses += 1
                tr.age += 1
            if not tr.confirmed and tr.hits >= self.p.confirm_hits and tr.age <= self.p.confirm_window + self.p.confirm_hits:
                tr.confirmed, tr.confirmed_t = True, t
                confirmed.append(tr)
            if tr.misses > self.p.max_misses or (not tr.confirmed and tr.age > self.p.confirm_window + self.p.confirm_hits):
                if tr.confirmed:
                    ended.append(tr)
                    self._ended.append(tr)
                del self.tracks[tid]
        return confirmed, ended

    def shift(self, dx: int, dy: int) -> None:
        for tr in [*self.tracks.values(), *self._ended]:
            tr.bbox = shift_box(tr.bbox, dx, dy)
            tr.peak_bbox = shift_box(tr.peak_bbox, dx, dy)
            tr.hist = deque((h._replace(cx=h.cx + dx, cy=h.cy + dy) for h in tr.hist), maxlen=tr.hist.maxlen)

    def forget_positions(self) -> None:
        for tr in [*self.tracks.values(), *self._ended]:
            if tr.hist:
                last = tr.hist[-1]
                tr.hist = deque((h._replace(cx=last.cx, cy=last.cy) for h in tr.hist), maxlen=tr.hist.maxlen)

    def is_revivable(self, track_id: int) -> bool:
        return any(tr.track_id == track_id for tr in self._ended)

    def _similar_size(self, tr: Track, b: Blob) -> bool:
        return self.p.size_ratio <= (b.w * b.h) / max(tr.bbox[2] * tr.bbox[3], 1) <= 1 / self.p.size_ratio

    def _similar_contrast(self, tr: Track, b: Blob) -> bool:
        ratio = b.peak_z / max(tr.hist[-1].peak_z, 1e-6)
        return self.p.reid_contrast_ratio <= ratio <= 1 / self.p.reid_contrast_ratio

    def _reid(self, b: Blob, t: float) -> Track | None:
        cb = centre(b.bbox)
        best, best_d = None, None
        for tr in self._ended:
            if not (self._similar_size(tr, b) and self._similar_contrast(tr, b)):
                continue
            ct = centre(tr.bbox)
            d = ((cb[0] - ct[0]) ** 2 + (cb[1] - ct[1]) ** 2) ** 0.5
            if d <= max(tr.bbox[2], tr.bbox[3], b.w, b.h) and (best_d is None or d < best_d):
                best, best_d = tr, d
        if best is not None:
            self._ended.remove(best)
        return best

    def _hit(self, tr: Track, b: Blob, t: float) -> None:
        tr.bbox, tr.last_t = b.bbox, t
        tr.scene_baseline = b.scene_baseline
        tr.motion_frac = b.motion_frac
        tr.hits += 1
        tr.age += 1
        tr.misses = 0
        tr.labels[b.label] = tr.labels.get(b.label, 0) + 1
        tr.label = max(tr.labels, key=lambda label: tr.labels[label])
        tr.hist.append(Observation(t, b.mean_z, *centre(b.bbox), b.peak_z, b.w * b.h))
        if b.peak_z > tr.peak_z:
            tr.peak_z, tr.peak_bbox, tr.peak_t = b.peak_z, b.bbox, t
