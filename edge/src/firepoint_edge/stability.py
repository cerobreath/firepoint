from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np


@dataclass
class CameraMotion:
    unstable: bool = False
    transform: np.ndarray | None = None
    displacement: float = 0.0
    stats: dict = field(default_factory=dict)


def estimate_motion(previous: np.ndarray, current: np.ndarray, scale: float, threshold_px: float, tile_support: float = 0.6) -> CameraMotion:
    prev = cv2.GaussianBlur(previous.astype(np.float32), (5, 5), 0.8)
    cur = cv2.GaussianBlur(current.astype(np.float32), (5, 5), 0.8)
    window = cv2.createHanningWindow(cur.shape[::-1], cv2.CV_32F)
    (dx, dy), response = cv2.phaseCorrelate(prev.copy(), cur.copy(), window)
    height, width = cur.shape
    prev_med, cur_med = np.median(prev), np.median(cur)
    spread = max(1.0, float(np.median(np.abs(prev - prev_med))))
    cur_spread = max(1.0, float(np.median(np.abs(cur - cur_med))))
    normalized = (cur - cur_med) * np.clip(spread / cur_spread, 0.5, 2) + prev_med
    changed = np.abs(normalized - prev) > max(5.0, spread * 0.3)
    tiles = np.array([changed[y * height // 4 : (y + 1) * height // 4, x * width // 4 : (x + 1) * width // 4].mean() for y in range(4) for x in range(4)])
    stats = {
        "phase_response": float(response),
        "phase_shift_px": float(np.hypot(dx, dy) / scale),
        "changed_fraction": float(changed.mean()),
        "changed_tiles": float((tiles > 0.4).mean()),
        "motion_tiles": 0.0,
    }
    points = cv2.goodFeaturesToTrack(prev.astype(np.uint8), maxCorners=160, qualityLevel=0.02, minDistance=8, blockSize=5) if changed.mean() > 0.025 else None
    matrix = None
    support = 0.0
    if points is not None and len(points) >= 8:
        following, valid, _ = cv2.calcOpticalFlowPyrLK(
            prev.astype(np.uint8),
            cur.astype(np.uint8),
            points,
            None,
            winSize=(19, 19),
            maxLevel=2,
            criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 12, 0.03),
        )
        if following is not None:
            usable = valid.ravel() != 0
            a, b = points[usable].reshape(-1, 2), following[usable].reshape(-1, 2)
            if len(a) >= 8:
                fitted, inliers = cv2.estimateAffinePartial2D(a, b, method=cv2.RANSAC, ransacReprojThreshold=1.2, maxIters=120, confidence=0.98, refineIters=5)
                if fitted is not None:
                    selected = inliers.ravel() != 0
                    located = a[selected]
                    moving = located[np.linalg.norm(b[selected] - located, axis=1) / scale > 0.7]
                    occupied = {(min(3, int(x * 4 / width)), min(3, int(y * 4 / height))) for x, y in moving}
                    support = len(occupied) / 16
                    stats["motion_tiles"] = support
                    stats["affine_inlier_fraction"] = float(selected.mean())
                    if len(located) >= 8 and selected.mean() >= 0.65 and support >= tile_support * 0.625:
                        matrix = fitted
    if matrix is None and response > 0.15 and np.hypot(dx, dy) / scale > 0.7:
        moved = cv2.warpAffine(prev, np.float32([[1, 0, dx], [0, 1, dy]]), (width, height), borderMode=cv2.BORDER_REPLICATE)
        raw, aligned = np.abs(normalized - prev), np.abs(normalized - moved)
        noise = max(1.0, 3 * float(np.median(aligned)))
        better = 0
        for y in range(4):
            for x in range(4):
                region = (slice(y * height // 4, (y + 1) * height // 4), slice(x * width // 4, (x + 1) * width // 4))
                before, after = raw[region].mean(), aligned[region].mean()
                better += before > noise and after < 0.7 * before
        support = better / 16
        stats["motion_tiles"] = max(stats["motion_tiles"], support)
        if support >= tile_support:
            matrix = np.float64([[1, 0, dx], [0, 1, dy]])
    displacement = 0.0
    if matrix is not None:
        corners = np.float32([[0, 0], [width, 0], [width, height], [0, height]])
        displacement = float(np.linalg.norm(cv2.transform(corners[None], matrix)[0] - corners, axis=1).max() / scale)
        stats["rotation_deg"] = float(np.degrees(np.arctan2(matrix[1, 0], matrix[0, 0])))
        stats["scale"] = float(np.hypot(matrix[0, 0], matrix[1, 0]))
        matrix[:, 2] /= scale
    widespread = changed.mean() > 0.65 and (tiles > 0.4).mean() >= 0.75
    unstable = displacement >= min(threshold_px, 1.0) or widespread
    return CameraMotion(bool(unstable), matrix, displacement, stats)
