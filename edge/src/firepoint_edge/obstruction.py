from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Protocol, cast

import cv2
import numpy as np
from numpy.typing import NDArray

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
    truncated: bool = False


@dataclass
class LatchedRegion:
    event: Obstruction
    mask: np.ndarray
    background: np.ndarray
    peak_contrast: float
    checked_at: float
    removal_since: float | None = None
    departure_seen: bool = False
    coverage: np.ndarray | None = None


class MaskOperations(Protocol):
    def compare(self, src: np.ndarray, scalar: float, operation: int) -> NDArray[np.uint8]: ...

    def subtract(self, src: np.ndarray, scalar: float, *, dst: np.ndarray, mask: np.ndarray) -> np.ndarray: ...

    def bitwise_and(self, first: NDArray[np.uint8], second: NDArray[np.uint8]) -> NDArray[np.uint8]: ...

    def bitwise_not(self, src: NDArray[np.uint8]) -> NDArray[np.uint8]: ...

    def inRange(self, src: np.ndarray, lower: float, upper: float) -> NDArray[np.uint8]: ...

    def warpAffine(self, src: NDArray[np.uint8], matrix: np.ndarray, size: Sequence[int], *, flags: int, borderValue: int) -> NDArray[np.uint8]: ...


mask_operations = cast(MaskOperations, cv2)


def _minimum_area(corridor: CorridorConfig) -> int:
    assert corridor.min_area_px is not None
    return corridor.min_area_px


class ObstructionDetector:
    def __init__(
        self, corridors: tuple[CorridorConfig, ...], params: ObstructionParams = ObstructionParams(), ignore_zones: tuple = (), references: dict | None = None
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
        self._previous: np.ndarray | None = None
        self._allowed: NDArray[np.uint8]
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
        self._use_commissioned = True
        self._failure_since: float | None = None
        self._odd_shape: tuple[int, int] | None = None
        self._odd_since: float | None = None
        self.fit_failure_s = 0.0
        self.fit_failure_total_s = 0.0
        self.fit_recoveries = 0
        self.processed = 0
        self.input_fps: float | None = None
        self.undersampled = False
        self.odd_frames = 0
        self.monitoring_resets = 0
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
        if len(self.disabled) == len(self.corridors):
            return
        log.error("obstruction corridors disabled: %s", reason)
        self.disabled.update({c.id: reason for c in self.corridors})
        self._latched.clear()
        self._pending.clear()
        for evidence in self._evidence:
            evidence.fill(0)

    def pause(self, camera_moving: bool = False) -> None:
        self._last_t = self._input_t = None
        self._previous = None

    def reset_monitoring(self) -> None:
        self.pause()
        self.monitoring_resets += 1
        log.warning("obstruction monitoring reset: large camera view change; references retained, verify calibration")
        self._latched.clear()
        self._pending.clear()
        self._long = self._short = self._reference = self._foreground = None
        self._use_commissioned = False
        self._warm.clear()
        self._warm_elapsed = self._clock = 0.0
        self._failure_since = None
        self.fit_failure_s = 0.0
        self.gain, self._offset = 1.0, 0.0
        for evidence in self._evidence:
            evidence.fill(0)

    def register(self, transform: np.ndarray) -> None:
        if self._long is None:
            self._warm.clear()
            self._warm_elapsed = 0.0
            return
        ox, oy = self._origin
        matrix = transform.copy()
        matrix[:, 2] += matrix[:, :2] @ np.array([ox, oy]) - (ox, oy)
        size = self._long.shape[::-1]
        for name in ("_long", "_short", "_reference", "_current"):
            setattr(self, name, cv2.warpAffine(getattr(self, name), matrix, size, borderMode=cv2.BORDER_REPLICATE))
        for name in ("_foreground", "_stalled", "_since", "_arrival"):
            array = getattr(self, name)
            fill = float("nan") if name == "_since" else 0
            setattr(self, name, cv2.warpAffine(array, matrix, size, flags=cv2.INTER_NEAREST, borderValue=fill))
        warped_evidence = {id(e): cv2.warpAffine(e, matrix, size, flags=cv2.INTER_NEAREST) for e in self._evidence}
        self._evidence = [warped_evidence[id(e)] for e in self._evidence]
        self._masks = [cv2.warpAffine(mask, matrix, size, flags=cv2.INTER_NEAREST) for mask in self._masks]
        self._allowed = mask_operations.warpAffine(self._allowed, matrix, size, flags=cv2.INTER_NEAREST, borderValue=255)
        for region in [*self._latched, *self._pending.values()]:
            region.mask = cv2.warpAffine(region.mask.astype(np.uint8), matrix, size, flags=cv2.INTER_NEAREST).astype(bool)
            if region.coverage is not None:
                region.coverage = cv2.warpAffine(region.coverage.astype(np.uint8), matrix, size, flags=cv2.INTER_NEAREST).astype(bool)
            region.background = cv2.warpAffine(region.background, matrix, size, borderMode=cv2.BORDER_REPLICATE)
            x, y, w, h = region.event.bbox
            corners = np.array([[[x, y], [x + w, y], [x + w, y + h], [x, y + h]]], dtype=np.float32)
            moved = cv2.transform(corners, transform)[0]
            lo, hi = np.floor(moved.min(axis=0)).astype(int), np.ceil(moved.max(axis=0)).astype(int)
            bbox_size = hi - lo
            region.event = replace(region.event, bbox=(int(lo[0]), int(lo[1]), int(bbox_size[0]), int(bbox_size[1])))
        self._previous = None

    def acknowledge(self, event_id: int) -> None:
        region = self._pending.pop(event_id, None)
        if region is not None:
            self._latched.append(region)

    def _rebase(self, mask: np.ndarray) -> None:
        assert self._long is not None and self._short is not None and self._current is not None
        for evidence in self._evidence:
            evidence[mask] = 0
        self._long[mask] = self._current[mask]
        self._short[mask] = self._current[mask]
        self._stalled[mask] = 0
        self._since[mask] = np.nan
        self._arrival[mask] = 0

    def clear(self, corridor_id: str | None = None) -> int:
        selected = [r for r in self._latched if corridor_id is None or r.event.corridor.id == corridor_id]
        for region in selected:
            self._rebase(region.coverage if region.coverage is not None else region.mask)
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
        timers = {}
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
            if corridor.alarm_s not in timers:
                timers[corridor.alarm_s] = np.zeros(shape, np.float32)
            self._evidence.append(timers[corridor.alarm_s])
        self._allowed = np.full(shape, 255, np.uint8)
        for x, y, w, h in self.ignore_zones:
            ax, ay = max(0, x - x0), max(0, y - y0)
            bx, by = min(shape[1], x + w - x0), min(shape[0], y + h - y0)
            if bx > ax and by > ay:
                self._allowed[ay:by, ax:bx] = 0
        return len(self.disabled) < len(self.corridors)

    def _initialize_models(self, reference: np.ndarray, keep_latches: bool = False) -> None:
        old_long, old_short = self._long, self._short
        self._reference = reference.astype(np.float32)
        self._long = self._reference.copy()
        self._short = self._reference.copy()
        if keep_latches and old_long is not None:
            assert old_short is not None
            for region in [*self._latched, *self._pending.values()]:
                self._long[region.mask] = old_long[region.mask]
                self._short[region.mask] = old_short[region.mask]
        self._foreground = np.zeros(reference.shape, np.uint8)
        self._stalled = np.zeros(reference.shape, np.float32)
        self._since = np.full(reference.shape, np.nan, np.float64)
        self._arrival = np.zeros(reference.shape, np.uint8)
        self._current = self._reference.copy()
        self._previous = None
        self._sample_stride = max(1, math.ceil(math.sqrt(reference.size / 1024)))
        self._reference_elapsed = 0.0
        assert self._last_t is not None
        self._startup_reference_t = -math.inf if keep_latches else self._last_t

    def _warmup(self, frame: np.ndarray, dt: float) -> None:
        if not self._warm and self.references and self._use_commissioned:
            self._use_commissioned = False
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
        assert self._reference is not None and self._long is not None and self._foreground is not None
        stride = self._sample_stride
        current = frame[::stride, ::stride].astype(np.float64).ravel()
        reference = self._reference[::stride, ::stride].astype(np.float64).ravel()
        if self._previous is not None:
            residual = current * self.gain + self._offset - self._previous[::stride, ::stride].ravel()
            noise = 1.4826 * float(np.median(np.abs(residual - np.median(residual)))) / math.sqrt(2)
            threshold = self.p.noise_k * max(self.p.noise_floor, noise)
            if abs(threshold / self.noise_threshold - 1) > 0.1:
                foreground = mask_operations.compare(cv2.absdiff(self._previous, self._long), threshold, cv2.CMP_GT) & self._arrival
                self._foreground = cv2.dilate(foreground, self._kernel)
            self.noise_threshold = threshold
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
            self._previous = None
            return None
        compensated = frame.astype(np.float32)
        cv2.multiply(compensated, gain, dst=compensated)
        cv2.add(compensated, offset, dst=compensated)
        self._previous = compensated
        return compensated

    def _update_latches(self, short_fg: np.ndarray) -> None:
        assert self._current is not None
        kept = []
        for region in self._latched:
            x, y, w, h = region.event.bbox
            ox, oy = self._origin
            sub = (slice(max(0, y - oy), min(region.mask.shape[0], y - oy + h)), slice(max(0, x - ox), min(region.mask.shape[1], x - ox + w)))
            core = region.mask[sub]
            if not core.any():
                kept.append(region)
                continue
            contrast = float(np.median(np.abs(self._current[sub][core] - region.background[sub][core])))
            region.peak_contrast = max(region.peak_contrast, contrast)
            if np.mean(short_fg[sub][core] != 0) > 0.25:
                region.departure_seen = True
            returned = contrast < 0.6 * self.noise_threshold
            if region.departure_seen and returned:
                if region.removal_since is None:
                    region.removal_since = self._clock
            else:
                region.removal_since = None
            held = region.removal_since is not None and self._clock - region.removal_since + 1e-6 >= max(self.p.removal_hold_s, region.event.corridor.clear_s)
            if held:
                self._rebase(region.coverage if region.coverage is not None else region.mask)
                continue
            kept.append(region)
        self._latched = kept

    def _removed_startup_object(self, mask: np.ndarray) -> bool:
        assert self._long is not None and self._current is not None
        first_seen = self._since[mask]
        valid = first_seen[np.isfinite(first_seen)]
        if not valid.size or float(np.median(valid)) > self._startup_reference_t + self.p.startup_window_s:
            return False
        ring = cv2.dilate(mask.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool) & ~mask
        if not ring.any():
            return False
        old = abs(float(np.median(self._long[mask]) - np.median(self._long[ring])))
        new = abs(float(np.median(self._current[mask]) - np.median(self._current[ring])))
        return old > 2 * self.noise_threshold and new < old * 0.5

    def _expand_region(self, region: LatchedRegion, expanded: np.ndarray) -> None:
        coverage = region.coverage if region.coverage is not None else region.mask
        combined = coverage | expanded
        if combined.sum() <= 2 * region.mask.sum():
            region.coverage = combined

    def _events(self, candidate: np.ndarray, t: float) -> None:
        assert self._long is not None and self._current is not None
        _, labels, stats, _ = cv2.connectedComponentsWithStats(candidate, connectivity=8)
        ox, oy = self._origin
        minimum = min(_minimum_area(c) for c in self.corridors if c.id not in self.disabled)
        eligible = np.flatnonzero(stats[1:, cv2.CC_STAT_AREA] >= minimum) + 1
        for label in eligible:
            x, y, w, h, area = (int(v) for v in stats[label])
            if y + h == labels.shape[0]:
                continue
            sub = (slice(y, y + h), slice(x, x + w))
            local_mask = labels[sub] == label
            mature = []
            for corridor, polygon, evidence in zip(self.corridors, self._masks, self._evidence, strict=True):
                if corridor.id in self.disabled or area < _minimum_area(corridor) or not polygon[y + h - 1, x + w // 2]:
                    continue
                if float(np.median(evidence[sub][local_mask])) + 1e-5 >= corridor.alarm_s:
                    mature.append(corridor)
            if not mature:
                continue
            mask = np.zeros(labels.shape, bool)
            mask[sub] = local_mask
            overlapping = [r for r in [*self._latched, *self._pending.values()] if np.any((r.coverage if r.coverage is not None else r.mask)[sub] & local_mask)]
            for region in overlapping:
                self._expand_region(region, mask)
            for corridor in mature:
                if any(r.event.corridor.id == corridor.id for r in overlapping):
                    continue
                if self._removed_startup_object(mask):
                    self._rebase(mask)
                    continue
                first_seen = float(np.nanmedian(self._since[sub][local_mask]))
                truncated = x == 0 or y == 0 or x + w == labels.shape[1]
                event = Obstruction(corridor, self._next_id, (x + ox, y + oy, w, h), area, round(t - first_seen, 3), 0.5, first_seen, t, truncated)
                self._next_id += 1
                contrast = float(np.median(np.abs(self._current[sub][local_mask] - self._long[sub][local_mask])))
                self._pending[event.event_id] = LatchedRegion(event, mask, self._long.copy(), contrast, self._clock)

    def accept_shape(self, shape: tuple[int, int], t: float) -> bool:
        if len(self.disabled) == len(self.corridors):
            return False
        if self._shape is None or shape == self._shape:
            self._odd_shape = self._odd_since = None
            return True
        self.odd_frames += 1
        if self._odd_shape != shape:
            self._odd_shape, self._odd_since = shape, t
            log.warning("obstruction skipped unexpected frame size %s", shape)
        else:
            assert self._odd_since is not None
            if t - self._odd_since >= self.p.size_change_s:
                self.disable("sustained frame size changed; recalibrate polygons")
        return False

    def process(self, frame: np.ndarray, t: float, paused: bool = False, camera_moving: bool = False) -> list[Obstruction]:
        if not self.corridors or len(self.disabled) == len(self.corridors):
            return []
        if not self.accept_shape(frame.shape, t):
            return []
        if paused or camera_moving:
            self.pause(camera_moving)
            return []
        input_dt = None if self._input_t is None else t - self._input_t
        if input_dt is not None and input_dt <= 0:
            return []
        self._input_t = t
        if input_dt is not None:
            self.input_fps = 1 / input_dt
            undersampled = input_dt > self.p.max_gap_s + 0.1
            if undersampled and not self.undersampled:
                log.warning("obstruction input undersampled: %.2f fps; using actual timestamps", self.input_fps)
            self.undersampled = undersampled
        if input_dt is not None and input_dt > max(5.0, self.p.max_gap_s):
            self._last_t = t
            self._previous = None
            return []
        if self._shape is None and not self._geometry(frame):
            return []
        dt = 0.0 if self._last_t is None else t - self._last_t
        if self._last_t is not None and dt + 1e-6 < 1 / self.p.process_hz:
            return []
        self._last_t = t
        self.processed += 1
        crop = frame[self.roi_slice]
        if self._long is None:
            self._warmup(crop, dt)
            return []
        compensated = self._compensate(crop)
        if compensated is None:
            if self._failure_since is None:
                self._failure_since = t
            self.fit_failure_s = t - self._failure_since
            self.fit_failure_total_s += dt
            if self.fit_failure_s >= self.p.fit_recovery_s and np.mean((crop > 2) & (crop < 253)) > 0.5:
                self._initialize_models(crop.astype(np.float32) * self.gain + self._offset, keep_latches=True)
                for evidence in self._evidence:
                    evidence.fill(0)
                self.fit_recoveries += 1
                self._failure_since = None
                self.fit_failure_s = 0.0
                log.warning("obstruction fit recovered: scene re-warmed, latches retained")
            return []
        self._failure_since = None
        self.fit_failure_s = 0.0
        self._clock += dt
        self._current = compensated
        assert self._short is not None and self._reference is not None
        long_difference = cv2.absdiff(compensated, self._long)
        long_fg = mask_operations.compare(long_difference, self.noise_threshold, cv2.CMP_GT)
        short_fg = mask_operations.compare(cv2.absdiff(compensated, self._short), self.noise_threshold, cv2.CMP_GT)
        self._arrival |= short_fg
        returned = long_difference < 0.5 * self.noise_threshold
        self._arrival[returned] = 0
        candidate = mask_operations.bitwise_and(long_fg, mask_operations.bitwise_not(short_fg))
        candidate &= self._arrival
        candidate &= self._allowed
        new_foreground = (long_fg != 0) & np.isnan(self._since)
        self._since[new_foreground] = t
        self._since[returned] = np.nan
        self._update_latches(short_fg)
        growing = np.zeros(candidate.shape, np.uint8)
        newly_mature = np.zeros(candidate.shape, np.uint8)
        updated = set()
        for corridor, evidence in zip(self.corridors, self._evidence, strict=True):
            if corridor.id in self.disabled or id(evidence) in updated:
                continue
            updated.add(id(evidence))
            growing |= mask_operations.bitwise_and(candidate, mask_operations.compare(evidence, corridor.alarm_s, cv2.CMP_LT))
            approaching = mask_operations.inRange(evidence, max(0, corridor.alarm_s - dt - 1e-5), corridor.alarm_s - 1e-5)
            newly_mature |= approaching & candidate
            mask_operations.subtract(evidence, dt * self.p.decay_rate, dst=evidence, mask=mask_operations.bitwise_not(candidate))
            cv2.add(evidence, dt, dst=evidence, mask=candidate)
            np.clip(evidence, 0, corridor.alarm_s, out=evidence)
        ox, oy = self._origin
        for region in [*self._latched, *self._pending.values()]:
            x, y, w, h = region.event.bbox
            sub = (slice(max(0, y - oy), max(0, y - oy + h)), slice(max(0, x - ox), max(0, x - ox + w)))
            coverage = region.coverage if region.coverage is not None else region.mask
            newly_mature[sub][coverage[sub]] = 0
        if cv2.countNonZero(newly_mature) and min(_minimum_area(c) for c in self.corridors) >= 3:
            neighbours = cv2.boxFilter(candidate, cv2.CV_16U, (5, 5), normalize=False, borderType=cv2.BORDER_CONSTANT)
            newly_mature &= mask_operations.compare(neighbours, 3 * 255, cv2.CMP_GE)
        if cv2.countNonZero(newly_mature):
            self._events(candidate, t)
        self._stalled[growing != 0] = 0
        cv2.add(self._stalled, dt, dst=self._stalled, mask=mask_operations.bitwise_not(growing))
        absorb = mask_operations.compare(self._stalled, max(self.p.long_term_s, 2 * max(c.alarm_s for c in self.corridors)), cv2.CMP_GE)
        update = mask_operations.bitwise_not(long_fg & self._arrival) | absorb
        for region in [*self._latched, *self._pending.values()]:
            update[region.coverage if region.coverage is not None else region.mask] = 0
        cv2.accumulateWeighted(compensated, self._long, -math.expm1(-dt / self.p.long_term_s), mask=update)
        self._reference_elapsed += dt
        if self._reference_elapsed >= min(30.0, self.p.reference_s / 10):
            cv2.accumulateWeighted(self._long, self._reference, -math.expm1(-self._reference_elapsed / self.p.reference_s), mask=update)
            self._reference_elapsed = 0.0
        cv2.accumulateWeighted(compensated, self._short, -math.expm1(-dt / self.p.short_term_s))
        self._foreground = cv2.dilate(long_fg & self._arrival, self._kernel)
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
