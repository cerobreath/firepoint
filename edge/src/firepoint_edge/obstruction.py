from __future__ import annotations

import math
from dataclasses import dataclass

import cv2
import numpy as np

from .config import CorridorConfig, ObstructionParams


@dataclass(frozen=True)
class Obstruction:
    corridor: CorridorConfig
    event_id: int
    bbox: tuple[int, int, int, int]
    area_px: int
    persistence_s: float
    confidence: float


@dataclass
class LatchedRegion:
    event: Obstruction
    mask: np.ndarray
    background: np.ndarray
    previous_contrast: float
    background_since: float | None = None
    removal_seen: bool = False


class ObstructionDetector:
    def __init__(self, corridors: tuple[CorridorConfig, ...], params: ObstructionParams = ObstructionParams()):
        self.corridors = corridors
        self.p = params
        self._long: np.ndarray | None = None
        self._short: np.ndarray | None = None
        self._foreground: np.ndarray | None = None
        self._masks: list[np.ndarray] = []
        self._evidence: list[np.ndarray] = []
        self._last_t: float | None = None
        self._next_id = 1
        self._latched: list[LatchedRegion] = []

    @property
    def active(self) -> list[Obstruction]:
        return [r.event for r in self._latched]

    def pause(self, camera_moving: bool = False) -> None:
        for evidence in self._evidence:
            evidence.fill(0)
        for region in self._latched:
            region.background_since = None
            region.removal_seen = False
        self._last_t = None
        if camera_moving:
            self._long = self._short = self._foreground = None

    def _initialize(self, frame: np.ndarray, t: float) -> None:
        if self._masks and self._masks[0].shape != frame.shape:
            raise ValueError("corridor image size changed; restart with calibrated polygons")
        if not self._masks:
            for corridor in self.corridors:
                mask = np.zeros(frame.shape, np.uint8)
                cv2.fillPoly(mask, [np.asarray(corridor.polygon_px, dtype=np.int32)], 1)
                self._masks.append(mask.astype(bool))
                self._evidence.append(np.zeros(frame.shape, np.float64))
        self._long = frame.astype(np.float32)
        self._short = self._long.copy()
        self._foreground = np.zeros(frame.shape, bool)
        self._last_t = t

    def _compensate(self, frame: np.ndarray) -> np.ndarray | None:
        current = frame[::4, ::4].astype(np.float64).ravel()
        background = self._long[::4, ::4].astype(np.float64).ravel()
        usable = (~self._foreground[::4, ::4]).ravel() & (current > 2) & (current < 253) & (background > 2) & (background < 253)
        if usable.sum() < 16:
            return None
        x, y = current[usable], background[usable]
        xp, yp = np.percentile(x, (10, 90)), np.percentile(y, (10, 90))
        gain = float(np.clip(np.ptp(yp) / np.ptp(xp), 0.25, 4)) if np.ptp(xp) > 1 else 1.0
        offset = float(np.median(y - gain * x))
        for _ in range(3):
            residual = y - (gain * x + offset)
            center = np.median(residual)
            tolerance = max(2.0, 3 * 1.4826 * float(np.median(np.abs(residual - center))))
            inliers = np.abs(residual - center) <= tolerance
            if inliers.sum() < 16:
                return None
            a, b = x[inliers], y[inliers]
            da, db = a - a.mean(), b - b.mean()
            variance = float(da @ da)
            gain = float(np.clip((da @ db) / variance, 0.25, 4)) if variance > len(a) else 1.0
            offset = float(np.median(b - gain * a))
        return frame.astype(np.float32) * gain + offset

    def _update_latches(self, compensated: np.ndarray, t: float) -> None:
        kept = []
        for region in self._latched:
            residual = np.abs(compensated[region.mask] - region.background)
            contrast = float(np.median(residual))
            is_background = float(np.mean(residual <= self.p.foreground_threshold)) >= 0.95
            abrupt_removal = region.previous_contrast > self.p.foreground_threshold and contrast < region.previous_contrast * 0.5
            if is_background and abrupt_removal:
                region.removal_seen = True
            region.previous_contrast = contrast
            if not is_background:
                region.removal_seen = False
                region.background_since = None
            elif region.removal_seen:
                if region.background_since is None:
                    region.background_since = t
                if t - region.background_since + 1e-9 >= region.event.corridor.clear_s:
                    for evidence in self._evidence:
                        evidence[region.mask] = 0
                    continue
            kept.append(region)
        self._latched = kept

    def process(self, frame: np.ndarray, t: float, paused: bool = False, camera_moving: bool = False) -> list[Obstruction]:
        if not self.corridors:
            return []
        if paused or camera_moving:
            self.pause(camera_moving)
            return []
        if self._long is None:
            self._initialize(frame, t)
            return []
        if frame.shape != self._long.shape:
            raise ValueError("corridor image size changed; restart with calibrated polygons")
        if self._last_t is None:
            self._last_t = t
            return []
        dt = t - self._last_t
        if dt <= 0:
            return []
        self._last_t = t
        compensated = self._compensate(frame)
        if compensated is None:
            self.pause()
            return []
        long_foreground = np.abs(compensated - self._long) > self.p.foreground_threshold
        self._short += -math.expm1(-dt / self.p.short_term_s) * (compensated - self._short)
        short_foreground = np.abs(compensated - self._short) > self.p.foreground_threshold
        candidate = long_foreground & ~short_foreground
        self._update_latches(compensated, t)
        events = []
        for corridor, mask, evidence in zip(self.corridors, self._masks, self._evidence, strict=True):
            static = candidate & mask
            evidence[:] = np.where(static, evidence + dt, np.maximum(0, evidence - dt * self.p.decay_rate))
            ready = (evidence + 1e-9 >= corridor.alarm_s) & static
            count, labels, stats, _ = cv2.connectedComponentsWithStats(ready.astype(np.uint8), connectivity=8)
            for label in range(1, count):
                x, y, w, h, area = (int(v) for v in stats[label])
                if area < corridor.min_area_px:
                    continue
                region_mask = labels == label
                if any(r.event.corridor.id == corridor.id and np.any(r.mask & region_mask) for r in self._latched):
                    continue
                event = Obstruction(corridor, self._next_id, (x, y, w, h), area, float(np.median(evidence[region_mask])), area / (w * h))
                self._next_id += 1
                self._latched.append(
                    LatchedRegion(
                        event, region_mask, self._long[region_mask].copy(), float(np.median(np.abs(compensated[region_mask] - self._long[region_mask])))
                    )
                )
                events.append(event)
        frozen = long_foreground.copy()
        for region in self._latched:
            frozen |= region.mask
        alpha = -math.expm1(-dt / self.p.long_term_s)
        self._long[~frozen] += alpha * (compensated[~frozen] - self._long[~frozen])
        self._foreground = frozen | short_foreground
        return events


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
