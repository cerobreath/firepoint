from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .video import frames_at

TILE_W, TILE_H = 320, 256
COLUMNS = 4


@dataclass
class Tile:
    t: float
    caption: str
    boxes: list[tuple[int, int, int, int]] = field(default_factory=list)


def render_tile(gray: np.ndarray, tile: Tile) -> np.ndarray:
    img = cv2.applyColorMap(gray, cv2.COLORMAP_BONE)
    for x, y, w, h in tile.boxes:
        cv2.rectangle(img, (x, y), (x + w, y + h), (0, 0, 255), 2)
    img = cv2.resize(img, (TILE_W, TILE_H), interpolation=cv2.INTER_AREA)
    for k, line in enumerate(tile.caption.split("\n")):
        y = 16 + 16 * k
        cv2.putText(img, line, (4, y), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(img, line, (4, y), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (80, 255, 80), 1, cv2.LINE_AA)
    return img


def contact_sheet(video: Path, tiles: list[Tile], out: Path) -> Path | None:
    if not tiles:
        return None
    frames = frames_at(video, [t.t for t in tiles])
    rendered = [render_tile(frames[t.t], t) for t in tiles if t.t in frames]
    if not rendered:
        return None
    blank = np.zeros_like(rendered[0])
    while len(rendered) % COLUMNS:
        rendered.append(blank)
    rows = [np.hstack(rendered[k : k + COLUMNS]) for k in range(0, len(rendered), COLUMNS)]
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 85])
    return out


def motion_timeline(
    t: np.ndarray, step_px: np.ndarray, motion: list[tuple[float, float]], static: list[tuple[float, float]], events: list[tuple[float, float]], out: Path
) -> Path:
    width, plot_h, band_h, margin = 1800, 260, 14, 40
    height = plot_h + 3 * band_h + 2 * margin
    img = np.full((height, width, 3), 255, np.uint8)
    t_max = max(float(t[-1]), 1.0)
    x_of = lambda s: int(margin + (width - 2 * margin) * s / t_max)
    lo, hi = -2.0, 2.7
    y_of = lambda v: int(margin + plot_h * (1 - (np.log10(max(v, 10**lo)) - lo) / (hi - lo)))
    for a, b in motion:
        cv2.rectangle(img, (x_of(a), margin), (max(x_of(b), x_of(a) + 1), margin + plot_h), (200, 200, 255), -1)
    for level in (0.01, 0.1, 1.0, 10.0, 100.0):
        y = y_of(level)
        cv2.line(img, (margin, y), (width - margin, y), (220, 220, 220), 1)
        cv2.putText(img, f"{level:g}", (2, y + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (90, 90, 90), 1, cv2.LINE_AA)
    pts = np.array([[x_of(a), y_of(b)] for a, b in zip(t, step_px, strict=True)], np.int32)
    cv2.polylines(img, [pts], False, (40, 40, 40), 1, cv2.LINE_AA)
    rows = [(static, (80, 170, 80)), (motion, (60, 60, 220)), (events, (200, 120, 40))]
    for k, (spans, colour) in enumerate(rows):
        y0 = margin + plot_h + 6 + k * band_h
        for a, b in spans:
            cv2.rectangle(img, (x_of(a), y0), (max(x_of(b), x_of(a) + 1), y0 + band_h - 4), colour, -1)
    for s in range(0, int(t_max) + 1, 30 if t_max > 120 else 10):
        cv2.putText(img, f"{s}s", (x_of(s) - 8, height - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (60, 60, 60), 1, cv2.LINE_AA)
    cv2.putText(img, "step px per 0.1 s (log); bands: static / motion / events", (margin, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), img)
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="firepoint-eval-sheet", description="evenly spaced contact sheet of a clip")
    p.add_argument("video", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--start", type=float, default=0.0)
    p.add_argument("--end", type=float, required=True)
    p.add_argument("--count", type=int, default=12)
    a = p.parse_args(argv)
    times = [round(float(t), 2) for t in np.linspace(a.start, a.end, a.count)]
    contact_sheet(a.video, [Tile(t, f"{t:.1f}s") for t in times], a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
