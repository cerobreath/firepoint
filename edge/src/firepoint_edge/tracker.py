from __future__ import annotations

import itertools
from dataclasses import dataclass, field

from .detector import Blob


def iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix, iy = max(ax, bx), max(ay, by)
    ix2, iy2 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    inter = max(0, ix2 - ix) * max(0, iy2 - iy)
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


@dataclass(frozen=True)
class TrackerParams:
    iou_min: float = 0.2
    confirm_hits: int = 5
    confirm_window: int = 8
    max_misses: int = 15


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
    peak_z: float = 0.0
    peak_bbox: tuple[int, int, int, int] = (0, 0, 0, 0)
    peak_t: float = 0.0
    labels: dict = field(default_factory=dict)

    @property
    def duration_s(self) -> float:
        return self.last_t - self.first_t


class Tracker:
    def __init__(self, params: TrackerParams = TrackerParams()):
        self.p = params
        self.tracks: dict[int, Track] = {}
        self._ids = itertools.count(1)

    def update(self, blobs: list[Blob], t: float) -> tuple[list[Track], list[Track]]:
        pairs = sorted(
            ((iou(tr.bbox, b.bbox), tid, j) for tid, tr in self.tracks.items() for j, b in enumerate(blobs)),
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

        for j, b in enumerate(blobs):
            if j not in used_b:
                tid = next(self._ids)
                self.tracks[tid] = Track(tid, b.bbox, b.label, t, t, peak_z=b.peak_z, peak_bbox=b.bbox, peak_t=t, labels={b.label: 1})

        confirmed, ended = [], []
        for tid in list(self.tracks):
            tr = self.tracks[tid]
            if tid not in used_t and tr.last_t != t:
                tr.misses += 1
                tr.age += 1
            if not tr.confirmed and tr.hits >= self.p.confirm_hits and tr.age <= self.p.confirm_window + self.p.confirm_hits:
                tr.confirmed = True
                confirmed.append(tr)
            if tr.misses > self.p.max_misses or (not tr.confirmed and tr.age > self.p.confirm_window + self.p.confirm_hits):
                if tr.confirmed:
                    ended.append(tr)
                del self.tracks[tid]
        return confirmed, ended

    def _hit(self, tr: Track, b: Blob, t: float) -> None:
        tr.bbox, tr.last_t = b.bbox, t
        tr.hits += 1
        tr.age += 1
        tr.misses = 0
        tr.labels[b.label] = tr.labels.get(b.label, 0) + 1
        tr.label = max(tr.labels, key=tr.labels.get)
        if b.peak_z > tr.peak_z:
            tr.peak_z, tr.peak_bbox, tr.peak_t = b.peak_z, b.bbox, t
