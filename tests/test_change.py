from datetime import UTC, datetime

import numpy as np
import pytest
from affine import Affine
from shapely.geometry import Point

from firepoint_eo.cdse import S1Scene, _scenes_from_features
from firepoint_eo.change import detect_change, lee_filter
from firepoint_eo.pipeline import SelectionError, make_grid, select_scenes
from firepoint_eo.sites import Site
from firepoint_eo.zones import prioritise, vectorize

H = W = 120
ENL = 4.4


def speckle(rng, mean, n=None):
    shape = mean.shape if n is None else (n, *mean.shape)
    return (mean * rng.gamma(ENL, 1.0 / ENL, size=shape)).astype(np.float32)


def scene(rng, n_before=5):
    base = np.full((H, W), 10 ** (-8 / 10), dtype=np.float32)
    base[:, :15] = 10 ** (-24 / 10)
    bvv, bvh = speckle(rng, base, n_before), speckle(rng, base * 0.2, n_before)
    return base, bvv, bvh


def test_lee_reduces_speckle_and_keeps_nans():
    rng = np.random.default_rng(0)
    img = speckle(rng, np.ones((64, 64), np.float32))
    img[10, 10] = np.nan
    out = lee_filter(img, 5)
    assert np.isnan(out[10, 10])
    assert np.nanstd(out) < 0.6 * np.nanstd(img)
    assert abs(np.nanmean(out) - 1.0) < 0.05


def test_detects_collapse_block_and_ignores_noise():
    rng = np.random.default_rng(1)
    base, bvv, bvh = scene(rng)
    after = base.copy()
    after[50:62, 60:72] *= 10 ** (-8 / 10)
    r = detect_change(bvv, bvh, speckle(rng, after), speckle(rng, after * 0.2))
    assert r.mask[52:60, 62:70].mean() > 0.9
    outside = r.mask.copy()
    outside[45:67, 55:77] = False
    assert outside.sum() == 0, "speckle produced false zones"
    assert r.stats["zones"] == 1


def test_no_change_gives_no_zones():
    rng = np.random.default_rng(2)
    base, bvv, bvh = scene(rng)
    r = detect_change(bvv, bvh, speckle(rng, base), speckle(rng, base * 0.2))
    assert r.stats["zones"] == 0


def test_water_and_unstable_pixels_are_gated():
    rng = np.random.default_rng(3)
    base, bvv, bvh = scene(rng)
    for t in range(bvv.shape[0]):
        bvv[t, 80:95, 80:95] *= 10 ** ((6 if t % 2 else -6) / 10)
    after = base.copy()
    after[30:45, 0:12] *= 10
    after[80:95, 80:95] *= 10 ** (8 / 10)
    r = detect_change(bvv, bvh, speckle(rng, after), speckle(rng, after * 0.2))
    assert not r.mask[30:45, 0:12].any()
    assert not r.mask[82:93, 82:93].any()


def test_shape_validation():
    with pytest.raises(ValueError):
        detect_change(np.ones((5, 5)), np.ones((5, 5)), np.ones((5, 5)), np.ones((5, 5)))


def test_vectorize_and_priority_prefers_zone_near_site():
    labels = np.zeros((100, 100), np.int32)
    labels[10:20, 10:20] = 1
    labels[70:80, 70:80] = 2
    delta = np.where(labels > 0, -6.0, np.nan).astype(np.float32)
    z = np.where(labels > 0, 5.0, 0).astype(np.float32)
    tr = Affine(10, 0, 500000, 0, -10, 5600000)
    zones = vectorize(labels, delta, z, tr)
    assert len(zones) == 2 and all(abs(zz.area_m2 - 10000) < 1 for zz in zones)
    x, y = tr @ (75, 75)
    site = Site("substation", "energy", 0, 0, 0.9, "test")
    ranked = prioritise(zones, [(site, Point(x + 60, y))])
    assert ranked[0].zone_id == 2 and ranked[0].priority == 100.0
    assert ranked[0].nearest_site is site


def _s(day, track="ascending-r036"):
    return S1Scene(f"S1A_{day}", datetime(2026, 11, day, 4, 30, tzinfo=UTC), "S1A", track.split("-")[0], 36, track)


def test_select_scenes_single_track_and_split():
    scenes = [_s(d) for d in (1, 7, 13, 19, 25)] + [_s(d, "descending-r109") for d in (2, 26)]
    track, before, after = select_scenes(scenes, datetime(2026, 11, 20, tzinfo=UTC), 3, 6, 2, None)
    assert track == "ascending-r036"
    assert [s.acquired.day for s in before] == [1, 7, 13, 19]
    assert [s.acquired.day for s in after] == [25]
    with pytest.raises(SelectionError):
        select_scenes(scenes, datetime(2026, 11, 20, tzinfo=UTC), 3, 6, 2, "descending")


def test_catalog_parsing_dedupes_slices():
    def feat(i, t):
        return {"id": f"S1A_{i}", "properties": {"datetime": t, "platform": "sentinel-1a", "sat:orbit_state": "ascending", "sat:absolute_orbit": 56000}}

    scenes = _scenes_from_features([feat(1, "2026-11-01T04:30:00Z"), feat(2, "2026-11-01T04:30:25Z"), feat(3, "2026-11-13T04:30:10Z")])
    assert len(scenes) == 2
    assert scenes[0].relative_orbit == (56000 - 73) % 175 + 1


def test_grid_utm_and_limits():
    g = make_grid((31.00, 50.40, 31.10, 50.46), 10)
    assert g.epsg == 32636 and 0 < g.width < 2500
    with pytest.raises(ValueError):
        make_grid((30.0, 50.0, 31.0, 51.0), 10)


from firepoint_eo.pwtt import TrackStack, pwtt, welch_t  # noqa: E402


def _track(rng, name, n_pre, n_post, drop_db=0.0):
    base = np.full((H, W), 10 ** (-8 / 10), dtype=np.float32)
    post = base.copy()
    post[40:80, 40:80] *= 10 ** (drop_db / 10)
    return TrackStack(name, speckle(rng, base, n_pre), speckle(rng, base * 0.2, n_pre), speckle(rng, post, n_post), speckle(rng, post * 0.2, n_post))


def test_welch_t_zero_for_identical_distributions():
    rng = np.random.default_rng(7)
    pre = rng.normal(0, 1, (20, 30, 30))
    post = rng.normal(0, 1, (5, 30, 30))
    t, df = welch_t(pre, post)
    assert np.nanmedian(t) < 1.2 and np.all(df > 0)


def test_pwtt_flags_block_and_multi_orbit_boosts_signal():
    rng = np.random.default_rng(8)
    one = pwtt([_track(rng, "a", 8, 2, -6)])
    two = pwtt([_track(rng, "a", 8, 2, -6), _track(rng, "b", 8, 2, -6)])
    assert one["mask"][55:65, 55:65].mean() > 0.9
    assert one["mask"][:25, :25].sum() == 0
    assert np.nanmean(two["t_raw"][55:65, 55:65]) > np.nanmean(one["t_raw"][55:65, 55:65])


def test_pwtt_single_post_scene_still_works():
    rng = np.random.default_rng(9)
    r = pwtt([_track(rng, "a", 30, 1, -8)])
    assert r["mask"][55:65, 55:65].mean() > 0.8
    assert r["mask"][:25, :25].sum() == 0


def test_select_tracks_drops_partial_swath():
    from dataclasses import replace

    from firepoint_eo.pipeline import select_tracks

    full = [_s(d) for d in (1, 7, 13, 19, 25)]
    partial = [replace(_s(d, "ascending-r160"), coverage=0.15) for d in (2, 8, 14, 20, 26)]
    sel = select_tracks(full + partial, datetime(2026, 11, 20, tzinfo=UTC), 3, 15, 2, 0.95)
    assert [k for k, _, _ in sel] == ["ascending-r036"]


def test_coverage_unions_slices_of_one_pass():
    def feat(i, t, x0):
        return {
            "id": f"S1C_{i}",
            "properties": {"datetime": t, "platform": "sentinel-1c", "sat:orbit_state": "descending"},
            "geometry": {"type": "Polygon", "coordinates": [[[x0, 0], [x0 + 0.5, 0], [x0 + 0.5, 1], [x0, 1], [x0, 0]]]},
        }

    scenes = _scenes_from_features([feat(1, "2026-11-01T04:11:00Z", 0.0), feat(2, "2026-11-01T04:11:20Z", 0.5)], (0.0, 0.0, 1.0, 1.0))
    assert len(scenes) == 1 and abs(scenes[0].coverage - 1.0) < 1e-9
