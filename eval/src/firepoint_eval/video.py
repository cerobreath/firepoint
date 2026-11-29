from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

NOMINAL_FPS = 50.0


@dataclass(frozen=True)
class Frame:
    index: int
    t: float
    gray: np.ndarray


def source_fps(path: Path) -> float:
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS)
    cap.release()
    return fps if 0 < fps < float("inf") else NOMINAL_FPS


def sampled_frames(path: Path, out_fps: float, limit_s: float | None = None) -> Iterator[Frame]:
    fps = source_fps(path)
    out = min(fps, out_fps)
    cap = cv2.VideoCapture(str(path))
    next_sample = 0
    i = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                return
            t = i / fps
            if limit_s is not None and t > limit_s:
                return
            i += 1
            if t + 1e-9 < next_sample / out:
                continue
            next_sample += 1
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
            yield Frame(i - 1, t, gray)
    finally:
        cap.release()


def frames_at(path: Path, times: list[float]) -> dict[float, np.ndarray]:
    fps = source_fps(path)
    wanted = {round(t * fps): t for t in times}
    last = max(wanted) if wanted else -1
    cap = cv2.VideoCapture(str(path))
    found: dict[float, np.ndarray] = {}
    i = 0
    try:
        while i <= last:
            ok, frame = cap.read()
            if not ok:
                break
            if i in wanted:
                found[wanted[i]] = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
            i += 1
    finally:
        cap.release()
    return found
