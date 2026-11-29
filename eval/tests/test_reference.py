import cv2
import numpy as np
import pytest

from firepoint_eval.events import (
    Background,
    Detection,
    EventParams,
    Linker,
    TrackBuild,
    bbox_to_frame,
    cumulative_warps,
    detect,
    robust_gain,
    stitch,
    to_reference,
)
from firepoint_eval.motion import IDENTITY, Preprocessor, decompose, gradient_image, register


def _scene(seed: int = 3, shape: tuple[int, int] = (512, 640)) -> np.ndarray:
    rng = np.random.default_rng(seed)
    img = cv2.GaussianBlur(rng.uniform(0, 255, (shape[0] // 8, shape[1] // 8)).astype(np.float32), (0, 0), 1.0)
    img = cv2.resize(img, (shape[1], shape[0]), interpolation=cv2.INTER_CUBIC)
    for _ in range(40):
        x, y = int(rng.integers(20, shape[1] - 60)), int(rng.integers(20, shape[0] - 60))
        cv2.rectangle(img, (x, y), (x + int(rng.integers(8, 40)), y + int(rng.integers(8, 40))), float(rng.uniform(0, 255)), -1)
    return np.clip(img, 0, 255).astype(np.uint8)


def _shift(img: np.ndarray, dx: float, dy: float, rot_deg: float = 0.0) -> np.ndarray:
    h, w = img.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), rot_deg, 1.0)
    m[:, 2] += (dx, dy)
    return cv2.warpAffine(img, m, (w, h), borderMode=cv2.BORDER_REFLECT)


def _register(a: np.ndarray, b: np.ndarray):
    pre = Preprocessor()
    return register(a, pre.features(a), gradient_image(a), b, pre.features(b), gradient_image(b))


@pytest.mark.parametrize(("dx", "dy", "rot"), [(0.0, 0.0, 0.0), (3.4, -1.7, 0.0), (-25.0, 12.0, 1.5)])
def test_register_recovers_known_motion(dx, dy, rot):
    a = _scene()
    reg = _register(a, _shift(a, dx, dy, rot))
    got_dx, got_dy, got_rot, _, _ = decompose(reg.warp, a.shape)
    assert got_dx == pytest.approx(dx, abs=0.15)
    assert got_dy == pytest.approx(dy, abs=0.15)
    assert abs(got_rot) == pytest.approx(rot, abs=0.05)


def test_register_ignores_agc_gain_and_offset():
    a = _scene()
    b = np.clip(_shift(a, 2.0, 1.0).astype(np.float32) * 0.7 + 40, 0, 255).astype(np.uint8)
    dx, dy, _, _, _ = decompose(_register(a, b).warp, a.shape)
    assert (dx, dy) == (pytest.approx(2.0, abs=0.15), pytest.approx(1.0, abs=0.15))


def test_register_follows_the_scene_not_a_large_mover():
    a = _scene()
    b = a.copy()
    b[100:300, 200:330] = _scene(9)[100:300, 220:350]
    _dx, _dy, _, _, disp = decompose(_register(a, b).warp, a.shape)
    assert disp < 0.3


def test_robust_gain_recovers_agc_with_a_hot_mover():
    a = _scene()
    b = a.astype(np.float32) * 0.8 + 20
    b[200:260, 300:330] = 255
    gain, offset = robust_gain(np.clip(b, 0, 255).astype(np.uint8), a)
    assert gain == pytest.approx(0.8, abs=0.02) and offset == pytest.approx(20, abs=2.5)


def test_cumulative_warps_and_box_mapping():
    w1 = IDENTITY.copy()
    w1[0, 2] = 2.0
    w2 = IDENTITY.copy()
    w2[1, 2] = -3.0
    cum = cumulative_warps([IDENTITY, w1, w2], 0, 2)
    assert np.allclose(cum[2][:, 2], [2.0, -3.0])
    assert bbox_to_frame((10, 10, 5, 5), cum[2]) == [12.0, 7.0, 5.0, 5.0]
    frame = _shift(_scene(), 2.0, -3.0)
    back = to_reference(frame, cum[2])
    assert np.abs(back[50:-50, 50:-50].astype(int) - _scene()[50:-50, 50:-50].astype(int)).mean() < 2.0


def _walker_clip(n: int = 120, agc_wobble: bool = True):
    rng = np.random.default_rng(5)
    base = _scene().astype(np.float32) * 0.7
    frames, times = [], []
    for k in range(n):
        t = k / 10
        img = base + rng.normal(0, 1.5, base.shape)
        if 30 <= k < 90:
            x = 100 + 5 * (k - 30)
            img[300:340, x : x + 14] += 45
        if agc_wobble:
            img = img * (1.0 + 0.05 * np.sin(k / 9)) + 5 * np.cos(k / 13)
        frames.append(np.clip(img, 0, 255).astype(np.uint8))
        times.append(t)
    return frames, times


def test_median_background_finds_one_moving_track():
    frames, times = _walker_clip()
    p = EventParams(bg_half_window_s=6.0)
    stack = np.stack(frames[::10])
    bg = Background(np.array(times[::10]), stack, p)
    mask = np.ones(frames[0].shape, bool)
    linker = Linker(p)
    for f, t in zip(frames, times, strict=True):
        median, sigma = bg.at(t)
        dets, _ = detect(f, mask, median, sigma, t, p)
        linker.update(dets, t)
    tracks = [tr for tr in linker.finish() if len(tr.dets) >= p.min_hits]
    assert len(tracks) == 1
    tr = tracks[0]
    assert tr.dets[0].t == pytest.approx(3.0, abs=0.25) and tr.dets[-1].t == pytest.approx(8.9, abs=0.25)
    assert tr.excursion() > 250
    assert 300 <= tr.dets[0].bbox[1] <= 305


def _piece(tid: int, t0: float, t1: float, x0: float, vx: float, y: float = 200.0) -> TrackBuild:
    dets = []
    for k in range(round((t1 - t0) * 10) + 1):
        t = round(t0 + k / 10, 3)
        x = x0 + vx * (t - t0)
        dets.append(Detection(t, (round(x) - 6, round(y) - 5, 12, 10), (x, y), 100, 40.0))
    return TrackBuild(tid, dets)


def test_stitch_joins_pieces_split_by_an_occluder():
    car = [_piece(0, 10.0, 11.0, 600.0, -70.0), _piece(1, 11.4, 12.4, 600.0 - 70 * 1.4, -70.0), _piece(2, 12.8, 13.5, 600.0 - 70 * 2.8, -70.0)]
    (joined,) = stitch(car, EventParams())
    assert joined.dets[0].t == 10.0 and joined.dets[-1].t == 13.5


def test_stitch_keeps_cars_passing_in_opposite_directions_apart():
    left = _piece(0, 10.0, 14.0, 600.0, -70.0)
    right = _piece(1, 10.0, 14.0, 320.0, 70.0, y=215.0)
    later = _piece(2, 14.5, 16.0, 100.0, 70.0)
    assert len(stitch([left, right, later], EventParams())) == 3


def test_stitch_merges_side_by_side_fragments():
    top = _piece(0, 10.0, 12.0, 300.0, 30.0, y=200.0)
    bottom = _piece(1, 10.0, 12.0, 300.0, 30.0, y=218.0)
    (joined,) = stitch([top, bottom], EventParams())
    assert len(joined.dets) == 21 and joined.dets[0].bbox[3] == 28
