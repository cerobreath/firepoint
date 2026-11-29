import pytest

from firepoint_eval.events import Detection, EventParams
from firepoint_eval.labeller import unscored_reason
from firepoint_eval.labels import Interval

SHAPE = (512, 640)


def _dets(t0: float, t1: float, x0: float, y: float = 250.0, size: tuple[int, int] = (20, 12), peak: float = 80.0, step: float = 7.0) -> list[Detection]:
    out = []
    n = round((t1 - t0) * 10) + 1
    for k in range(n):
        x = x0 + step * k
        out.append(Detection(round(t0 + k / 10, 3), (round(x), round(y), *size), (x + size[0] / 2, y + size[1] / 2), size[0] * size[1], peak))
    return out


@pytest.mark.parametrize(
    ("dets", "reason"),
    [
        (_dets(20.0, 25.0, 100.0), None),
        (_dets(20.0, 21.5, 100.0), "short"),
        (_dets(10.5, 15.0, 100.0), "present_when_camera_settled"),
        (_dets(20.0, 25.0, 50.0, size=(300, 200), step=1.0), "large"),
        (_dets(20.0, 25.0, 100.0, peak=20.0), "faint"),
        (_dets(20.0, 25.0, 100.0, y=1.0), "frame_edge"),
    ],
)
def test_unscored_reasons(dets, reason):
    assert unscored_reason(dets, Interval(10.0, 100.0), SHAPE, EventParams()) == reason
