from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from .motion import IDENTITY, compose


@dataclass(frozen=True)
class EventParams:
    bg_half_window_s: float = 30.0
    bg_stride_s: float = 1.0
    bg_refresh_s: float = 5.0
    k_sigma: float = 4.0
    min_dn: float = 6.0
    min_peak_dn: float = 10.0
    min_area_px: int = 20
    merge_gap_px: int = 8
    max_area_frac: float = 0.4
    sigma_floor_dn: float = 1.5
    link_gap_s: float = 1.0
    stitch_gap_s: float = 1.5
    stitch_px: float = 30.0
    min_track_s: float = 1.0
    min_hits: int = 5
    min_excursion_px: float = 12.0
    scored_min_s: float = 2.0
    scored_max_area_frac: float = 0.1
    scored_min_peak_dn: float = 30.0
    shock_width_frac: float = 0.8
    trajectory_step_s: float = 0.5


@dataclass
class Detection:
    t: float
    bbox: tuple[int, int, int, int]
    centroid: tuple[float, float]
    area: int
    peak: float


@dataclass
class TrackBuild:
    id: int
    dets: list[Detection] = field(default_factory=list)

    @property
    def last(self) -> Detection:
        return self.dets[-1]

    def excursion(self) -> float:
        c = np.array([d.centroid for d in self.dets])
        return float(np.hypot(*(c.max(axis=0) - c.min(axis=0))))

    def path(self) -> float:
        c = np.array([d.centroid for d in self.dets])
        return float(np.linalg.norm(np.diff(c, axis=0), axis=1).sum()) if len(c) > 1 else 0.0


def cumulative_warps(warps: list[np.ndarray], start: int, end: int) -> list[np.ndarray]:
    cum = [IDENTITY.copy()]
    for k in range(start + 1, end + 1):
        cum.append(compose(cum[-1], warps[k]))
    return cum


def to_reference(gray: np.ndarray, cum: np.ndarray) -> np.ndarray:
    h, w = gray.shape
    return cv2.warpAffine(gray, cum, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)


def valid_mask(shape: tuple[int, int], cum: np.ndarray) -> np.ndarray:
    h, w = shape
    ones = np.full((h, w), 255, np.uint8)
    m = cv2.warpAffine(ones, cum, (w, h), flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return cv2.erode(m, np.ones((5, 5), np.uint8)) > 0


def robust_gain(frame: np.ndarray, ref: np.ndarray, mask: np.ndarray | None = None) -> tuple[float, float]:
    f = frame[::4, ::4].astype(np.float32).ravel()
    r = ref[::4, ::4].astype(np.float32).ravel()
    keep = np.ones_like(f, dtype=bool) if mask is None else mask[::4, ::4].ravel()
    a, b = 1.0, 0.0
    for _ in range(4):
        if keep.sum() < 100:
            break
        A = np.vstack([r[keep], np.ones(int(keep.sum()), np.float32)]).T
        a, b = np.linalg.lstsq(A, f[keep], rcond=None)[0]
        res = f - (a * r + b)
        mad = float(np.median(np.abs(res[keep] - np.median(res[keep])))) * 1.4826 + 1e-3
        keep = keep & (np.abs(res) < 2.5 * mad)
    return float(a), float(b)


def normalise_to(frame: np.ndarray, ref: np.ndarray, mask: np.ndarray | None = None) -> np.ndarray:
    a, b = robust_gain(frame, ref, mask)
    if abs(a) < 1e-3:
        return frame.astype(np.float32)
    return (frame.astype(np.float32) - b) / a


class Background:
    def __init__(self, times: np.ndarray, stack: np.ndarray, p: EventParams):
        self.times = times
        self.stack = stack
        self.p = p
        self.centre: float | None = None
        self.median: np.ndarray | None = None
        self.sigma: np.ndarray | None = None

    def at(self, t: float) -> tuple[np.ndarray, np.ndarray]:
        if self.centre is None or abs(t - self.centre) >= self.p.bg_refresh_s / 2:
            self._build(t)
        assert self.median is not None and self.sigma is not None
        return self.median, self.sigma

    def _build(self, t: float) -> None:
        half = self.p.bg_half_window_s
        lo, hi = t - half, t + half
        first, last = float(self.times[0]), float(self.times[-1])
        if hi > last:
            lo, hi = max(first, lo - (hi - last)), last
        if lo < first:
            lo, hi = first, min(last, hi + (first - lo))
        sel = (self.times >= lo) & (self.times <= hi)
        window = self.stack[sel].astype(np.float32)
        self.median = np.median(window, axis=0)
        mad = np.median(np.abs(window - self.median), axis=0) * 1.4826
        self.sigma = np.maximum(cv2.GaussianBlur(mad, (5, 5), 0), self.p.sigma_floor_dn)
        self.centre = t


def detect(frame_ref: np.ndarray, mask: np.ndarray, median: np.ndarray, sigma: np.ndarray, t: float, p: EventParams) -> tuple[list[Detection], np.ndarray]:
    a, b = robust_gain(frame_ref, median.astype(np.float32), mask)
    expected = a * median + b
    residual = cv2.GaussianBlur(frame_ref.astype(np.float32) - expected, (3, 3), 0)
    scale = abs(a) if abs(a) > 1e-3 else 1.0
    fg = (residual > np.maximum(p.k_sigma * sigma * scale, p.min_dn)) & mask
    fg = cv2.morphologyEx(fg.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
    boxes = [(int(stats[k][0]), int(stats[k][1]), int(stats[k][2]), int(stats[k][3])) for k in range(1, n)]
    out = []
    limit = p.max_area_frac * fg.size
    for members in merge_nearby(boxes, p.merge_gap_px):
        area = int(sum(stats[k + 1][4] for k in members))
        if area < p.min_area_px or area > limit:
            continue
        x0 = min(boxes[k][0] for k in members)
        y0 = min(boxes[k][1] for k in members)
        x1 = max(boxes[k][0] + boxes[k][2] for k in members)
        y1 = max(boxes[k][1] + boxes[k][3] for k in members)
        pix = np.isin(lab[y0:y1, x0:x1], [k + 1 for k in members])
        peak = float(residual[y0:y1, x0:x1][pix].max())
        if peak < p.min_peak_dn * scale:
            continue
        ys, xs = np.nonzero(pix)
        out.append(Detection(t, (x0, y0, x1 - x0, y1 - y0), (float(xs.mean() + x0), float(ys.mean() + y0)), area, peak / scale))
    return out, residual


def merge_nearby(boxes: list[tuple[int, int, int, int]], gap: int) -> list[list[int]]:
    parent = list(range(len(boxes)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, a in enumerate(boxes):
        for j in range(i + 1, len(boxes)):
            b = boxes[j]
            dx = max(0, max(a[0], b[0]) - min(a[0] + a[2], b[0] + b[2]))
            dy = max(0, max(a[1], b[1]) - min(a[1] + a[3], b[1] + b[3]))
            if dx <= gap and dy <= gap:
                parent[root(i)] = root(j)
    groups: dict[int, list[int]] = {}
    for i in range(len(boxes)):
        groups.setdefault(root(i), []).append(i)
    return list(groups.values())


class Linker:
    def __init__(self, p: EventParams):
        self.p = p
        self.active: list[TrackBuild] = []
        self.done: list[TrackBuild] = []
        self.next_id = 0

    def update(self, dets: list[Detection], t: float) -> None:
        stale = [tr for tr in self.active if t - tr.last.t > self.p.link_gap_s]
        self.done += stale
        self.active = [tr for tr in self.active if tr not in stale]
        pairs = []
        for i, tr in enumerate(self.active):
            last = tr.last
            gate = max(30.0, 1.0 * max(last.bbox[2], last.bbox[3])) * (1.0 + (t - last.t))
            for j, d in enumerate(dets):
                dist = float(np.hypot(d.centroid[0] - last.centroid[0], d.centroid[1] - last.centroid[1]))
                size_ratio = max(d.area, last.area) / max(1, min(d.area, last.area))
                if dist <= gate and (size_ratio <= 6.0 or _iou(d.bbox, last.bbox) > 0.2):
                    pairs.append((dist, i, j))
        used_t, used_d = set(), set()
        for _, i, j in sorted(pairs):
            if i in used_t or j in used_d:
                continue
            used_t.add(i)
            used_d.add(j)
            self.active[i].dets.append(dets[j])
        for j, d in enumerate(dets):
            if j not in used_d:
                self.active.append(TrackBuild(self.next_id, [d]))
                self.next_id += 1

    def finish(self) -> list[TrackBuild]:
        self.done += self.active
        self.active = []
        return sorted(self.done, key=lambda tr: tr.dets[0].t)


def _velocity(tr: TrackBuild, at_end: bool, span_s: float = 1.0) -> np.ndarray:
    dets = tr.dets
    if len(dets) < 2:
        return np.zeros(2)
    if at_end:
        tail = [d for d in dets if dets[-1].t - d.t <= span_s]
        a, b = tail[0], tail[-1]
    else:
        head = [d for d in dets if d.t - dets[0].t <= span_s]
        a, b = head[0], head[-1]
    dt = b.t - a.t
    return np.array([(b.centroid[0] - a.centroid[0]) / dt, (b.centroid[1] - a.centroid[1]) / dt]) if dt > 0 else np.zeros(2)


def _union(dets: list[Detection]) -> Detection:
    x0 = min(d.bbox[0] for d in dets)
    y0 = min(d.bbox[1] for d in dets)
    x1 = max(d.bbox[0] + d.bbox[2] for d in dets)
    y1 = max(d.bbox[1] + d.bbox[3] for d in dets)
    area = sum(d.area for d in dets)
    cx = sum(d.centroid[0] * d.area for d in dets) / area
    cy = sum(d.centroid[1] * d.area for d in dets) / area
    return Detection(dets[0].t, (x0, y0, x1 - x0, y1 - y0), (cx, cy), area, max(d.peak for d in dets))


def _merge(a: TrackBuild, b: TrackBuild) -> TrackBuild:
    by_t: dict[float, list[Detection]] = {}
    for d in a.dets + b.dets:
        by_t.setdefault(d.t, []).append(d)
    return TrackBuild(min(a.id, b.id), [_union(by_t[t]) if len(by_t[t]) > 1 else by_t[t][0] for t in sorted(by_t)])


def _fragments_of_one_object(a: TrackBuild, b: TrackBuild, p: EventParams) -> bool:
    ta = {d.t: d for d in a.dets}
    common = [t for t in (d.t for d in b.dets) if t in ta]
    if len(common) >= 3:
        db = {d.t: d for d in b.dets}
        dist = [np.hypot(ta[t].centroid[0] - db[t].centroid[0], ta[t].centroid[1] - db[t].centroid[1]) for t in common]
        reach = max(p.stitch_px, 1.5 * max(max(ta[t].bbox[2:]) for t in common))
        return float(np.median(dist)) <= reach
    first, second = (a, b) if a.dets[0].t <= b.dets[0].t else (b, a)
    gap = second.dets[0].t - first.dets[-1].t
    if not -0.3 <= gap <= p.stitch_gap_s:
        return False
    v = _velocity(first, at_end=True)
    predicted = np.array(first.dets[-1].centroid) + v * max(gap, 0.0)
    miss = float(np.hypot(*(np.array(second.dets[0].centroid) - predicted)))
    if miss > p.stitch_px + 0.5 * float(np.hypot(*v)) * max(gap, 0.1):
        return False
    v2 = _velocity(second, at_end=False)
    speeds = float(np.hypot(*v)), float(np.hypot(*v2))
    return min(speeds) < 5.0 or float(np.dot(v, v2)) > 0


def stitch(tracks: list[TrackBuild], p: EventParams) -> list[TrackBuild]:
    tracks = sorted((tr for tr in tracks if len(tr.dets) >= 2), key=lambda tr: tr.dets[0].t)
    i = 0
    while i < len(tracks):
        merged = False
        for j in range(i + 1, len(tracks)):
            a, b = tracks[i], tracks[j]
            if b.dets[0].t > a.dets[-1].t + p.stitch_gap_s:
                break
            if _fragments_of_one_object(a, b, p):
                tracks[i] = _merge(a, b)
                del tracks[j]
                merged = True
                break
        if not merged:
            i += 1
    return tracks


def _iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ax2, ay2, bx2, by2 = a[0] + a[2], a[1] + a[3], b[0] + b[2], b[1] + b[3]
    iw = max(0, min(ax2, bx2) - max(a[0], b[0]))
    ih = max(0, min(ay2, by2) - max(a[1], b[1]))
    inter = iw * ih
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union else 0.0


def bbox_to_frame(bbox: tuple[int, int, int, int], cum: np.ndarray) -> list[float]:
    x, y, w, h = bbox
    corners = np.array([[x, y], [x + w, y], [x, y + h], [x + w, y + h]], dtype=np.float32)
    moved = corners @ cum[:, :2].T + cum[:, 2]
    x0, y0 = moved.min(axis=0)
    x1, y1 = moved.max(axis=0)
    return [round(float(x0), 1), round(float(y0), 1), round(float(x1 - x0), 1), round(float(y1 - y0), 1)]
