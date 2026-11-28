from __future__ import annotations

import logging
import math
from dataclasses import dataclass

import cv2
import numpy as np

from .config import CorridorConfig, ObstructionParams

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Obstruction:
    corridor: CorridorConfig
    event_id: int
    bbox: tuple[int, int, int, int]
    area_px: int
    persistence_s: float
    confidence: float
    first_seen_t: float = 0.0
    detected_t: float = 0.0


@dataclass
class LatchedRegion:
    event: Obstruction
    mask: np.ndarray
    background: np.ndarray
    peak_contrast: float
    checked_at: float
    removal_since: float | None = None


class ObstructionDetector:
    def __init__(
        self,
        corridors: tuple[CorridorConfig, ...],
        params: ObstructionParams = ObstructionParams(),
        ignore_zones: tuple = (),
        references: dict | None = None,
    ):
        self.corridors = corridors
        self.p = params
        self.ignore_zones = ignore_zones
        self.references = references or {}
        self.disabled: dict[str, str] = {}
        self._shape: tuple[int, int] | None = None
        self.roi_slice = (slice(None), slice(None))
        self._origin = (0, 0)
        self._long: np.ndarray | None = None
        self._short: np.ndarray | None = None
        self._reference: np.ndarray | None = None
        self._foreground: np.ndarray | None = None
        self._masks: list[np.ndarray] = []
        self._evidence: list[np.ndarray] = []
        self._warm: list[np.ndarray] = []
        self._warm_elapsed = 0.0
        self._clock = 0.0
        self._last_t: float | None = None
        self._input_t: float | None = None
        self._next_id = 1
        self._latched: list[LatchedRegion] = []
        self._pending: dict[int, LatchedRegion] = {}
        self._current: np.ndarray | None = None
        self.gain = 1.0
        self._offset = 0.0
        self.noise_threshold = self.p.noise_k * self.p.noise_floor
        self._kernel = np.ones((3, 3), np.uint8)

    @property
    def active(self) -> list[Obstruction]:
        return [r.event for r in self._latched]

    @property
    def latched_counts(self) -> dict[str, int]:
        return {c.id: sum(r.event.corridor.id == c.id for r in self._latched) for c in self.corridors}

    def disable(self, reason: str) -> None:
        log.error("obstruction corridors disabled: %s", reason)
        self.disabled.update({c.id: reason for c in self.corridors})
        self._latched.clear()
        self._pending.clear()
        for evidence in self._evidence:
            evidence.fill(0)

    def pause(self, camera_moving: bool = False) -> None:
        self._last_t = self._input_t = None
        if camera_moving:
            if self._long is not None or self._warm or self._pending or self._latched or self.references:
                log.warning("obstruction camera reset: dropping latches and re-warming; verify corridor calibration")
            self._latched.clear()
            self._pending.clear()
            self._long = self._short = self._reference = self._foreground = None
            self.references = {}
            self._warm.clear()
            self._warm_elapsed = 0.0
            self.gain, self._offset = 1.0, 0.0
            for evidence in self._evidence:
                evidence.fill(0)

    def acknowledge(self, event_id: int) -> None:
        region = self._pending.pop(event_id, None)
        if region is not None:
            self._latched.append(region)

    def _rebase(self, mask: np.ndarray) -> None:
        for evidence in self._evidence:
            evidence[mask] = 0
        self._long[mask] = self._current[mask]
        self._short[mask] = self._current[mask]
        self._stalled[mask] = 0
        self._since[mask] = np.nan

    def clear(self, corridor_id: str | None = None) -> int:
        selected = [r for r in self._latched if corridor_id is None or r.event.corridor.id == corridor_id]
        for region in selected:
            self._rebase(region.mask)
        cleared_ids = {r.event.event_id for r in selected}
        self._latched = [r for r in self._latched if r.event.event_id not in cleared_ids]
        return len(selected)

    def _geometry(self, frame: np.ndarray) -> bool:
        self._shape = frame.shape
        height, width = frame.shape
        valid = []
        for corridor in self.corridors:
            points = np.asarray(corridor.polygon_px, dtype=np.int32)
            if np.any(points[:, 0] >= width) or np.any(points[:, 1] >= height):
                self.disabled[corridor.id] = "polygon bbox outside frame"
                log.error("obstruction corridor %s: polygon bbox outside frame", corridor.id)
                continue
            valid.append(points)
        if not valid:
            return False
        points = np.concatenate(valid)
        pad = self.p.roi_padding_px
        x0, y0 = np.maximum(0, points.min(axis=0) - pad)
        x1, y1 = np.minimum((width, height), points.max(axis=0) + pad + 1)
        self._origin = (int(x0), int(y0))
        self.roi_slice = (slice(int(y0), int(y1)), slice(int(x0), int(x1)))
        shape = frame[self.roi_slice].shape
        for corridor in self.corridors:
            mask = np.zeros(shape, np.uint8)
            if corridor.id not in self.disabled:
                points = np.asarray(corridor.polygon_px, dtype=np.int32) - (x0, y0)
                cv2.fillPoly(mask, [points.astype(np.int32)], 1)
                for x, y, w, h in self.ignore_zones:
                    ax, ay = max(0, x - x0), max(0, y - y0)
                    bx, by = min(shape[1], x + w - x0), min(shape[0], y + h - y0)
                    if bx > ax and by > ay:
                        mask[ay:by, ax:bx] = 0
                if not mask.any():
                    self.disabled[corridor.id] = "empty polygon mask after ignore zones"
                    log.error("obstruction corridor %s: empty polygon mask", corridor.id)
            self._masks.append(mask)
            self._evidence.append(np.zeros(shape, np.float32))
        self._allowed = np.full(shape, 255, np.uint8)
        for x, y, w, h in self.ignore_zones:
            ax, ay = max(0, x - x0), max(0, y - y0)
            bx, by = min(shape[1], x + w - x0), min(shape[0], y + h - y0)
            if bx > ax and by > ay:
                self._allowed[ay:by, ax:bx] = 0
        return len(self.disabled) < len(self.corridors)

    def _initialize_models(self, reference: np.ndarray) -> None:
        self._reference = reference.astype(np.float32)
        self._long = self._reference.copy()
        self._short = self._reference.copy()
        self._foreground = np.zeros(reference.shape, np.uint8)
        self._stalled = np.zeros(reference.shape, np.float32)
        self._since = np.full(reference.shape, np.nan, np.float32)
        self._current = self._reference.copy()
        self._sample_stride = max(1, math.ceil(math.sqrt(reference.size / 2048)))

    def _warmup(self, frame: np.ndarray, dt: float) -> None:
        if not self._warm and self.references:
            reference = frame.astype(np.float32)
            loaded = set()
            for corridor in self.corridors:
                saved = self.references.get(corridor.id)
                if saved is not None and saved[0] == tuple(map(tuple, corridor.polygon_px)) and saved[1].shape == self._shape:
                    reference[:] = saved[1][self.roi_slice]
                    loaded.add(corridor.id)
            if loaded == {c.id for c in self.corridors if c.id not in self.disabled}:
                self._initialize_models(reference)
                return
        self._warm.append(frame.copy())
        self._warm_elapsed += dt
        if self._warm_elapsed + 1e-6 >= self.p.warmup_s:
            self._initialize_models(np.median(np.stack(self._warm), axis=0))
            self._warm.clear()

    def _compensate(self, frame: np.ndarray) -> np.ndarray | None:
        stride = self._sample_stride
        current = frame[::stride, ::stride].astype(np.float64).ravel()
        reference = self._reference[::stride, ::stride].astype(np.float64).ravel()
        usable = (self._foreground[::stride, ::stride].ravel() == 0) & (current > 2) & (current < 253) & (reference > 2) & (reference < 253)
        if usable.sum() < max(16, current.size * 0.5):
            return None
        x, y = reference[usable], current[usable]
        slope, intercept = 1 / self.gain, -self._offset / self.gain
        for _ in range(3):
            residual = y - (slope * x + intercept)
            center = float(np.median(residual))
            sigma = 1.4826 * float(np.median(np.abs(residual - center)))
            inliers = np.abs(residual - center) <= max(1.5, 3 * sigma)
            if inliers.sum() < max(16, current.size * 0.5):
                return None
            a, b = x[inliers], y[inliers]
            da = a - a.mean()
            variance = float(da @ da)
            slope = float(da @ (b - b.mean()) / variance) if variance > len(a) else 1 / self.gain
            intercept = float(np.median(b - slope * a))
        if not 0.25 <= slope <= 4:
            return None
        gain, offset = 1 / slope, -intercept / slope
        jump = abs(gain / self.gain - 1) > self.p.max_gain_jump
        self.gain, self._offset = gain, offset
        if jump:
            return None
        residual = (y[inliers] - (slope * x[inliers] + intercept)) * gain
        noise = 1.4826 * float(np.median(np.abs(residual - np.median(residual))))
        self.noise_threshold = self.p.noise_k * max(self.p.noise_floor, noise)
        return cv2.add(cv2.multiply(frame.astype(np.float32), gain), offset)

    def _update_latches(self) -> None:
        kept = []
        for region in self._latched:
            contrast = float(np.median(np.abs(self._current[region.mask] - region.background)))
            region.peak_contrast = max(region.peak_contrast, contrast)
            below_half = contrast < region.peak_contrast * 0.5
            if below_half and region.removal_since is None:
                region.removal_since = self._clock
            elif contrast >= region.peak_contrast * 0.75:
                region.removal_since = None
            held = region.removal_since is not None and self._clock - region.removal_since + 1e-6 >= max(self.p.removal_hold_s, region.event.corridor.clear_s)
            expired = self._clock - region.checked_at >= self.p.max_latch_age_s
            if held or (expired and contrast < self.noise_threshold):
                self._rebase(region.mask)
                continue
            if expired:
                region.checked_at = self._clock
            kept.append(region)
        self._latched = kept

    def _removed_startup_object(self, mask: np.ndarray) -> bool:
        ring = cv2.dilate(mask.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool) & ~mask
        if not ring.any():
            return False
        old = abs(float(np.median(self._long[mask]) - np.median(self._long[ring])))
        new = abs(float(np.median(self._current[mask]) - np.median(self._current[ring])))
        return old > 2 * self.noise_threshold and new < old * 0.5

    def _expand_region(self, region: LatchedRegion, expanded: np.ndarray) -> None:
        combined = region.mask | expanded
        if np.array_equal(combined, region.mask):
            return
        background = self._long[combined].copy()
        background[region.mask[combined]] = region.background
        region.mask = combined
        region.background = background

    def _events(self, candidate: np.ndarray, t: float) -> None:
        if not any(e.max() + 1e-5 >= c.alarm_s for c, e in zip(self.corridors, self._evidence, strict=True)):
            return
        count, labels, stats, _ = cv2.connectedComponentsWithStats(candidate, connectivity=8)
        ox, oy = self._origin
        for label in range(1, count):
            x, y, w, h, area = (int(v) for v in stats[label])
            if (x == 0 and ox > 0) or (y == 0 and oy > 0) or (x + w == labels.shape[1] and ox + x + w < self._shape[1]):
                continue
            if y + h == labels.shape[0] and oy + y + h < self._shape[0]:
                continue
            mask = labels == label
            expanded = cv2.dilate(mask.astype(np.uint8), self._kernel).astype(bool)
            overlapping = [r for r in [*self._latched, *self._pending.values()] if np.any(r.mask & mask)]
            for region in overlapping:
                self._expand_region(region, expanded)
            for corridor, polygon, evidence in zip(self.corridors, self._masks, self._evidence, strict=True):
                if corridor.id in self.disabled or area < corridor.min_area_px or not polygon[y + h - 1, x + w // 2]:
                    continue
                persistence = float(np.median(evidence[mask]))
                if persistence + 1e-5 < corridor.alarm_s:
                    continue
                if any(r.event.corridor.id == corridor.id for r in overlapping):
                    continue
                if self._removed_startup_object(mask):
                    self._rebase(expanded)
                    continue
                event = Obstruction(
                    corridor, self._next_id, (x + ox, y + oy, w, h), area, round(persistence, 3), 0.5, float(np.nanmedian(self._since[mask])), t
                )
                self._next_id += 1
                contrast = float(np.median(np.abs(self._current[mask] - self._long[mask])))
                self._pending[event.event_id] = LatchedRegion(event, expanded, self._long[expanded].copy(), contrast, self._clock)

    def process(self, frame: np.ndarray, t: float, paused: bool = False, camera_moving: bool = False) -> list[Obstruction]:
        if not self.corridors:
            return []
        if len(self.disabled) == len(self.corridors):
            return []
        if self._shape is not None and frame.shape != self._shape:
            self.disable("frame size changed; recalibrate polygons")
            return []
        if paused or camera_moving:
            self.pause(camera_moving)
            return []
        gap = self._input_t is not None and t - self._input_t > self.p.max_gap_s
        self._input_t = t
        if gap:
            self._last_t = t
            return []
        if self._shape is None and not self._geometry(frame):
            return []
        dt = 0.0 if self._last_t is None else t - self._last_t
        if self._last_t is not None and dt + 1e-6 < 1 / self.p.process_hz:
            return []
        self._last_t = t
        if dt > self.p.max_gap_s:
            return []
        crop = frame[self.roi_slice]
        if self._long is None:
            self._warmup(crop, dt)
            return []
        compensated = self._compensate(crop)
        if compensated is None:
            return []
        self._clock += dt
        self._current = compensated
        long_fg = cv2.compare(cv2.absdiff(compensated, self._long), self.noise_threshold, cv2.CMP_GT)
        short_fg = cv2.compare(cv2.absdiff(compensated, self._short), self.noise_threshold, cv2.CMP_GT)
        candidate = cv2.bitwise_and(long_fg, cv2.bitwise_not(short_fg))
        candidate &= self._allowed
        new_foreground = (long_fg != 0) & np.isnan(self._since)
        self._since[new_foreground] = t
        self._since[long_fg == 0] = np.nan
        self._update_latches()
        growing = np.zeros(candidate.shape, np.uint8)
        for corridor, evidence in zip(self.corridors, self._evidence, strict=True):
            if corridor.id in self.disabled:
                continue
            growing |= cv2.bitwise_and(candidate, cv2.compare(evidence, corridor.alarm_s, cv2.CMP_LT))
            cv2.subtract(evidence, dt * self.p.decay_rate, dst=evidence, mask=cv2.bitwise_not(candidate))
            cv2.add(evidence, dt, dst=evidence, mask=candidate)
            np.clip(evidence, 0, corridor.alarm_s, out=evidence)
        self._events(candidate, t)
        self._stalled[growing != 0] = 0
        cv2.add(self._stalled, dt, dst=self._stalled, mask=cv2.bitwise_not(growing))
        absorb = self._stalled >= max(self.p.long_term_s, 2 * max(c.alarm_s for c in self.corridors))
        update = ((long_fg == 0) | absorb).astype(np.uint8)
        for region in [*self._latched, *self._pending.values()]:
            update[region.mask] = 0
        cv2.accumulateWeighted(compensated, self._long, -math.expm1(-dt / self.p.long_term_s), mask=update)
        cv2.accumulateWeighted(compensated, self._short, -math.expm1(-dt / self.p.short_term_s))
        self._foreground = cv2.dilate(long_fg, self._kernel)
        return [r.event for r in self._pending.values()]


def annotate_obstructions(image: np.ndarray, corridors: tuple[CorridorConfig, ...], obstructions: list[Obstruction]) -> None:
    for corridor in corridors:
        polygon = np.asarray(corridor.polygon_px, dtype=np.int32)
        cv2.polylines(image, [polygon], True, (255, 200, 0), 1, cv2.LINE_AA)
        x, y = polygon[0]
        cv2.putText(image, corridor.name, (int(x), max(30, int(y) - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 200, 0), 1, cv2.LINE_AA)
    for obstruction in obstructions:
        x, y, w, h = obstruction.bbox
        cv2.rectangle(image, (x, y), (x + w, y + h), (0, 0, 255), 2)
        cv2.putText(
            image, f"ACCESS OBSTRUCTION #{obstruction.event_id} latched", (x, max(30, y - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 255), 1, cv2.LINE_AA
        )
