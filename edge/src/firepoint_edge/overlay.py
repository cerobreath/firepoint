from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .obstruction import Obstruction
from .tracker import Track


@dataclass
class OverlayItem:
    bbox: tuple[int, int, int, int]
    text: str = ""
    color: tuple[int, int, int] = (195, 220, 230)
    width: int = 2
    label_box: tuple[int, int, int, int] | None = None


def overlaps(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return min(a[0] + a[2], b[0] + b[2]) > max(a[0], b[0]) and min(a[1] + a[3], b[1] + b[3]) > max(a[1], b[1])


def layout_labels(items: list[OverlayItem], shape: tuple[int, ...]) -> list[OverlayItem]:
    height, width = shape[:2]
    occupied = [(0, 0, width, 22)]
    for item in items:
        if not item.text:
            continue
        (tw, th), baseline = cv2.getTextSize(item.text, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)
        lw, lh = tw + 8, th + baseline + 6
        x, y, _, h = item.bbox
        positions = [(x, y - lh - 2), (x, y + h + 2)]
        positions.extend((px, py) for py in range(24, height - lh, lh + 2) for px in range(4, width - lw, lw + 4))
        for px, py in positions:
            box = (max(0, min(px, width - lw)), py, lw, lh)
            if lw <= width and py >= 22 and py + lh <= height and not any(overlaps(box, old) for old in occupied):
                item.label_box = box
                occupied.append(box)
                break
    return items


def alert_items(tracks: list[Track], raised: set[int], pending: set[int], obstructions: list[Obstruction]) -> list[OverlayItem]:
    items = []
    for tr in tracks:
        if tr.misses:
            continue
        if tr.track_id in raised:
            kind = "Moving" if tr.label == "warm_moving" else "Hotspot"
            items.append(OverlayItem(tr.bbox, f"{kind} {tr.peak_z:.1f} sigma"))
        elif tr.confirmed and tr.track_id in pending:
            items.append(OverlayItem(tr.bbox, color=(150, 150, 150), width=1))
    items.extend(OverlayItem(event.bbox, f"Obstruction {event.persistence_s:.0f} s") for event in obstructions)
    return items


def draw_items(image: np.ndarray, items: list[OverlayItem]) -> None:
    for item in layout_labels(items, image.shape):
        x, y, w, h = item.bbox
        cv2.rectangle(image, (x, y), (x + w, y + h), item.color, item.width)
        if item.label_box is None:
            continue
        lx, ly, lw, lh = item.label_box
        cv2.rectangle(image, (lx, ly), (lx + lw, ly + lh), (12, 12, 12), -1)
        cv2.putText(image, item.text, (lx + 4, ly + lh - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.45, item.color, 1, cv2.LINE_AA)
