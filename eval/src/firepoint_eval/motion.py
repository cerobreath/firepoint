from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import cast

import cv2
import numpy as np
from numpy.typing import NDArray

IDENTITY = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32)
MIN_RANSAC_INLIERS = 20
ECC_AGREEMENT_PX = 2.0
GRID = 5


@dataclass(frozen=True)
class Registration:
    warp: np.ndarray
    method: str
    inliers: int
    ecc_rho: float

    @property
    def reliable(self) -> bool:
        return self.ecc_rho >= 0.35 or self.inliers >= 2 * MIN_RANSAC_INLIERS


@dataclass(frozen=True)
class MotionSample:
    t: float
    dx: float
    dy: float
    rot_deg: float
    scale: float
    disp_px: float
    method: str
    inliers: int
    ecc_rho: float
    reliable: bool


class Preprocessor:
    def __init__(self) -> None:
        self.clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
        self.orb = cv2.ORB.create(nfeatures=3000, scaleFactor=1.2, nlevels=8, edgeThreshold=15, fastThreshold=5)

    def features(self, gray: np.ndarray) -> tuple[Sequence[cv2.KeyPoint], np.ndarray | None]:
        return self.orb.detectAndCompute(self.clahe.apply(gray), None)


def gradient_image(gray: np.ndarray) -> np.ndarray:
    g = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), 1.2)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
    mag = cv2.magnitude(gx, gy)
    scale = float(np.percentile(mag, 99)) or 1.0
    return np.clip(mag / scale, 0.0, 1.5)


def ransac_similarity(kp_a, des_a, kp_b, des_b) -> tuple[np.ndarray | None, int]:
    if des_a is None or des_b is None or len(kp_a) < 8 or len(kp_b) < 8:
        return None, 0
    matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
    pairs = matcher.knnMatch(des_a, des_b, k=2)
    good = [p[0] for p in pairs if len(p) == 2 and p[0].distance < 0.8 * p[1].distance]
    if len(good) < 8:
        return None, 0
    src = np.array([kp_a[m.queryIdx].pt for m in good], dtype=np.float32)
    dst = np.array([kp_b[m.trainIdx].pt for m in good], dtype=np.float32)
    warp, mask = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=2.0, maxIters=4000, confidence=0.999)
    if warp is None:
        return None, 0
    return warp.astype(np.float32), int(mask.sum())


def ecc_refine(grad_a: np.ndarray, grad_b: np.ndarray, init: np.ndarray, levels: int = 1) -> tuple[np.ndarray | None, float]:
    warp = init.copy()
    criteria = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 40, 1e-4)
    pyramid = [(grad_a, grad_b)]
    for _ in range(levels - 1):
        a, b = pyramid[-1]
        pyramid.append((cv2.pyrDown(a), cv2.pyrDown(b)))
    rho = 0.0
    scale = 2.0 ** (levels - 1)
    warp[:, 2] /= scale
    for a, b in reversed(pyramid):
        try:
            rho, refined = cv2.findTransformECC(a, b, warp, cv2.MOTION_AFFINE, criteria, None)
            warp = cast(NDArray[np.float32], refined)
        except cv2.error:
            return None, 0.0
        if a is not grad_a:
            warp[:, 2] *= 2.0
    return warp, float(rho)


def grid_points(shape: tuple[int, int]) -> np.ndarray:
    h, w = shape
    xs = np.linspace(0.1 * w, 0.9 * w, GRID)
    ys = np.linspace(0.1 * h, 0.9 * h, GRID)
    return np.array([[x, y] for y in ys for x in xs], dtype=np.float32)


def mean_displacement(warp: np.ndarray, shape: tuple[int, int]) -> float:
    pts = grid_points(shape)
    moved = pts @ warp[:, :2].T + warp[:, 2]
    return float(np.linalg.norm(moved - pts, axis=1).mean())


def warp_disagreement(a: np.ndarray, b: np.ndarray, shape: tuple[int, int]) -> float:
    pts = grid_points(shape)
    pa = pts @ a[:, :2].T + a[:, 2]
    pb = pts @ b[:, :2].T + b[:, 2]
    return float(np.linalg.norm(pa - pb, axis=1).max())


def phase_init(grad_a: np.ndarray, grad_b: np.ndarray) -> np.ndarray:
    win = cv2.createHanningWindow(grad_a.shape[::-1], cv2.CV_32F)
    (dx, dy), _ = cv2.phaseCorrelate(grad_a, grad_b, win)
    warp = IDENTITY.copy()
    warp[0, 2], warp[1, 2] = dx, dy
    return warp


def register(prev_gray, prev_feat, prev_grad, gray, feat, grad) -> Registration:
    shape = gray.shape
    ransac, inliers = ransac_similarity(prev_feat[0], prev_feat[1], feat[0], feat[1])
    have_ransac = ransac is not None and inliers >= MIN_RANSAC_INLIERS
    if have_ransac:
        assert ransac is not None
        init = ransac
    else:
        init = phase_init(prev_grad, grad)
    ecc, rho = ecc_refine(prev_grad, grad, init, levels=2 if have_ransac else 3)
    if ecc is None:
        if have_ransac:
            assert ransac is not None
            return Registration(ransac, "ransac", inliers, 0.0)
        return Registration(init, "phase", inliers, 0.0)
    if have_ransac and inliers >= 2 * MIN_RANSAC_INLIERS:
        assert ransac is not None
        if warp_disagreement(ecc, ransac, shape) > ECC_AGREEMENT_PX:
            return Registration(ransac, "ransac", inliers, rho)
    return Registration(ecc, "ransac+ecc" if have_ransac else "phase+ecc", inliers, rho)


def decompose(warp: np.ndarray, shape: tuple[int, int]) -> tuple[float, float, float, float, float]:
    h, w = shape
    centre = np.array([w / 2.0, h / 2.0], dtype=np.float32)
    moved = warp[:, :2] @ centre + warp[:, 2]
    dx, dy = (moved - centre).tolist()
    a, b = float(warp[0, 0]), float(warp[1, 0])
    rot = float(np.degrees(np.arctan2(b, a)))
    scale = float(np.hypot(a, b))
    return dx, dy, rot, scale, mean_displacement(warp, shape)


def compose(first: np.ndarray, second: np.ndarray) -> np.ndarray:
    a = np.vstack([first, [0.0, 0.0, 1.0]])
    b = np.vstack([second, [0.0, 0.0, 1.0]])
    return (b @ a)[:2].astype(np.float32)


def invert(warp: np.ndarray) -> np.ndarray:
    return cv2.invertAffineTransform(warp).astype(np.float32)
