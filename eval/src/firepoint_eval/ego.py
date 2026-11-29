from __future__ import annotations

from pathlib import Path

import numpy as np

from .motion import IDENTITY, MotionSample, Preprocessor, decompose, gradient_image, register
from .video import sampled_frames


def motion_series(video: Path, sample_fps: float, limit_s: float | None = None) -> tuple[list[MotionSample], list[np.ndarray], tuple[int, int] | None]:
    pre = Preprocessor()
    samples: list[MotionSample] = []
    warps: list[np.ndarray] = []
    prev = None
    shape = None
    for frame in sampled_frames(video, sample_fps, limit_s):
        gray = frame.gray
        feat = pre.features(gray)
        grad = gradient_image(gray)
        if prev is None or prev[0].shape != gray.shape:
            reg_warp, method, inliers, rho, reliable = IDENTITY.copy(), "first", 0, 1.0, True
        else:
            reg = register(prev[0], prev[1], prev[2], gray, feat, grad)
            reg_warp, method, inliers, rho, reliable = reg.warp, reg.method, reg.inliers, reg.ecc_rho, reg.reliable
        shape = gray.shape
        dx, dy, rot, scale, disp = decompose(reg_warp, gray.shape)
        samples.append(MotionSample(round(frame.t, 3), dx, dy, rot, scale, disp, method, inliers, rho, reliable))
        warps.append(reg_warp)
        prev = (gray, feat, grad)
    return samples, warps, shape
