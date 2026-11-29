from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import cv2
import numpy as np

MAX_STILL_ROTATION_DEG = 1.0
MAX_STILL_ZOOM_LOG = 0.02


@dataclass
class CameraMotion:
    unstable: bool = False
    transform: np.ndarray | None = None
    displacement: float = 0.0
    stats: dict = field(default_factory=dict)


@lru_cache(maxsize=8)
def _motion_window(width: int, height: int) -> np.ndarray:
    return cv2.createHanningWindow((width, height), cv2.CV_32F)


def _photometric_match(previous: np.ndarray, current: np.ndarray) -> tuple[np.ndarray, float, float]:
    before = np.percentile(previous[::2, ::2], (10, 50, 90))
    after = np.percentile(current[::2, ::2], (10, 50, 90))
    gain = float(np.clip((before[2] - before[0]) / max(0.05, after[2] - after[0]), 1 / 32, 32))
    offset = float(before[1] - gain * after[1])
    return current * gain + offset, gain, float(before[1])


def _tile_features(image: np.ndarray, mask: np.ndarray, regions: list[tuple[slice, slice]]) -> np.ndarray | None:
    found = []
    for rows, cols in regions:
        corners = cv2.goodFeaturesToTrack(image[rows, cols], mask=mask[rows, cols], maxCorners=8, qualityLevel=0.05, minDistance=5, blockSize=5)
        if corners is not None:
            found.append(corners + np.array([cols.start, rows.start], dtype=np.float32))
    return np.concatenate(found) if found else None


def _static_tiles(points: np.ndarray, flow_px: np.ndarray, width: int, height: int) -> int:
    tiles = np.minimum(3, (points[:, 0] * 4 / width).astype(int)) + 4 * np.minimum(2, (points[:, 1] * 3 / height).astype(int))
    tracked = np.bincount(tiles, minlength=12)
    still = np.bincount(tiles, weights=flow_px < 0.3, minlength=12)
    return int(np.sum((still >= 2) & (still >= 0.5 * tracked)))


def _static_votes(previous: np.ndarray, current: np.ndarray, matrix: np.ndarray, regions: list[tuple[slice, slice]]) -> int:
    height, width = current.shape
    moved = cv2.warpAffine(previous, matrix.astype(np.float32), (width, height), borderMode=cv2.BORDER_REPLICATE)
    raw, aligned = np.abs(current - previous), np.abs(current - moved)
    floor = max(1.0, 2 * float(np.median(np.minimum(raw, aligned))))
    pad = int(np.ceil(np.abs(matrix[:, 2]).max())) + 1
    votes = 0
    for rows, cols in regions:
        inner = (slice(max(rows.start, pad), min(rows.stop, height - pad)), slice(max(cols.start, pad), min(cols.stop, width - pad)))
        if inner[0].stop <= inner[0].start or inner[1].stop <= inner[1].start:
            continue
        before, after = float(raw[inner].mean()), float(aligned[inner].mean())
        votes += after > 2 * before and after - before > floor
    return votes


def estimate_motion(
    previous: np.ndarray,
    current: np.ndarray,
    scale: float,
    threshold_px: float,
    tile_support: float = 0.6,
    foreground: np.ndarray | None = None,
) -> CameraMotion:
    ratio = min(1.0, 160 / current.shape[1], 128 / current.shape[0])
    if ratio < 1:
        size = (round(current.shape[1] * ratio), round(current.shape[0] * ratio))
        previous = cv2.resize(previous, size, interpolation=cv2.INTER_AREA)
        current = cv2.resize(current, size, interpolation=cv2.INTER_AREA)
        if foreground is not None:
            foreground = cv2.resize(foreground.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST).astype(bool)
    scale *= ratio
    prev = cv2.GaussianBlur(previous.astype(np.float32), (5, 5), 0.8)
    cur = cv2.GaussianBlur(current.astype(np.float32), (5, 5), 0.8)
    height, width = cur.shape
    normalized, gain, median = _photometric_match(prev, cur)
    spread = max(1.0, float(np.median(np.abs(prev[::2, ::2] - median))))
    changed = np.abs(normalized - prev) > max(5.0, spread * 0.3)
    regions = [(slice(y * height // 3, (y + 1) * height // 3), slice(x * width // 4, (x + 1) * width // 4)) for y in range(3) for x in range(4)]
    tiles = np.array([changed[region].mean() for region in regions])
    hot_limit = median + max(8.0, 4 * spread)
    background = (prev < hot_limit) & (normalized < hot_limit)
    if foreground is not None:
        background &= ~foreground
    window = _motion_window(width, height)
    (dx, dy), response = cv2.phaseCorrelate(prev.copy(), normalized.copy(), window)
    stats = {
        "phase_response": float(response),
        "phase_shift_px": float(np.hypot(dx, dy) / scale),
        "changed_fraction": float(changed.mean()),
        "changed_tiles": float((tiles > 0.4).mean()),
        "motion_tiles": 0.0,
        "photometric_gain": gain,
        "least_changed_tile": float(tiles.min()),
    }
    prev_u8 = np.clip(prev, 0, 255).astype(np.uint8)
    cur_u8 = np.clip(normalized, 0, 255).astype(np.uint8)
    points = (
        _tile_features(prev_u8, background.astype(np.uint8), regions)
        if changed.mean() > 0.025 or (response > 0.15 and np.hypot(dx, dy) / scale > 0.7)
        else None
    )
    matrix = None
    static_scene = False
    if points is not None and len(points) >= 8:
        following, valid, _ = cv2.calcOpticalFlowPyrLK(
            prev_u8,
            cur_u8,
            points,
            None,
            winSize=(15, 15),
            maxLevel=2,
            criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 12, 0.03),
        )
        if following is not None:
            usable = valid.ravel() != 0
            a, b = points[usable].reshape(-1, 2), following[usable].reshape(-1, 2)
            static_tiles = _static_tiles(a, np.linalg.norm(b - a, axis=1) / scale, width, height)
            stats["static_tiles"] = static_tiles
            static_scene = static_tiles >= 2
            if len(a) >= 8 and not static_scene:
                fitted, inliers = cv2.estimateAffinePartial2D(a, b, method=cv2.RANSAC, ransacReprojThreshold=0.8, maxIters=100, confidence=0.98, refineIters=5)
                if fitted is not None:
                    selected = inliers.ravel() != 0
                    located = a[selected]
                    moving = located[np.linalg.norm(b[selected] - located, axis=1) / scale > 0.7]
                    occupied = {(min(3, int(x * 4 / width)), min(2, int(y * 3 / height))) for x, y in moving}
                    support = len(occupied) / len(regions)
                    stats["motion_tiles"] = support
                    stats["affine_inlier_fraction"] = float(selected.mean())
                    if len(located) >= 8 and selected.mean() >= 0.65 and support >= tile_support:
                        matrix = fitted
    if matrix is None and not static_scene and response > 0.15 and np.hypot(dx, dy) / scale > 0.7:
        moved = cv2.warpAffine(prev, np.array([[1, 0, dx], [0, 1, dy]], dtype=np.float32), (width, height), borderMode=cv2.BORDER_REPLICATE)
        raw, aligned = np.abs(normalized - prev), np.abs(normalized - moved)
        noise = max(1.0, 3 * float(np.median(aligned[background]))) if background.any() else 1.0
        better: int | np.integer = 0
        for region in regions:
            mask = background[region]
            if mask.mean() < 0.5:
                continue
            before, after = raw[region][mask].mean(), aligned[region][mask].mean()
            better += before > noise and after < 0.7 * before
        support = better / len(regions)
        stats["motion_tiles"] = max(stats["motion_tiles"], support)
        if support >= tile_support:
            matrix = np.array([[1, 0, dx], [0, 1, dy]], dtype=np.float64)
    if matrix is not None:
        stats["static_votes"] = _static_votes(prev, normalized, matrix, regions)
    displacement = 0.0
    turned = False
    if matrix is not None:
        centre = np.array([[[width / 2, height / 2]]], dtype=np.float32)
        displacement = float(np.linalg.norm(cv2.transform(centre, matrix)[0, 0] - centre[0, 0]) / scale)
        rotation = float(np.degrees(np.arctan2(matrix[1, 0], matrix[0, 0])))
        zoom = float(np.hypot(matrix[0, 0], matrix[1, 0]))
        turned = abs(rotation) >= MAX_STILL_ROTATION_DEG or abs(np.log(zoom)) >= MAX_STILL_ZOOM_LOG
        stats["rotation_deg"], stats["scale"] = rotation, zoom
        matrix[:, 2] /= scale
    stats["displacement_px"] = displacement
    return CameraMotion(displacement >= threshold_px or turned, matrix, displacement, stats)
