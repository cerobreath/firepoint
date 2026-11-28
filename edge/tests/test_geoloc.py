import math
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from firepoint_edge.config import CameraConfig, ConfigError, EdgeConfig, PlatformConfig, SiteConfig
from firepoint_edge.geoloc import ErrorModel, Geolocator, Mount, Pose, offset_to_latlon
from firepoint_edge.locate import Locator
from firepoint_edge.node import _ground_distance_m, make_evidence
from firepoint_edge.pose import ClockSync, MavlinkPoseSource, PoseBuffer, PoseLog, interpolate, load_pose_log
from firepoint_edge.tracker import Track

W, H = 640, 512
LAT, LON = 51.4982, 31.2893


def _ne(lat0, lon0, lat, lon):
    n = (lat - lat0) / (offset_to_latlon(lat0, lon0, 1.0, 0.0)[0] - lat0)
    e = (lon - lon0) / (offset_to_latlon(lat0, lon0, 0.0, 1.0)[1] - lon0)
    return n, e


def _pose(**kw):
    base = dict(t=0.0, lat=LAT, lon=LON, alt_agl_m=100.0, roll_deg=0.0, pitch_deg=0.0, yaw_deg=0.0)
    base.update(kw)
    return Pose(**base)


def _geo(pitch=-90.0, yaw=0.0, hfov=50.0, **err):
    return Geolocator(hfov, None, Mount(0.0, pitch, yaw), ErrorModel(**err))


def _centre_box(u=W / 2, v=H / 2, s=2):
    return (int(u - s / 2), int(v - s / 2), s, s)


def test_nadir_centre_pixel_is_under_the_vehicle():
    fix = _geo().locate(_pose(), _centre_box(), (W, H))
    n, e = _ne(LAT, LON, fix.lat, fix.lon)
    assert abs(n) < 0.05 and abs(e) < 0.05
    assert fix.slant_range_m == pytest.approx(100.0, abs=0.1)
    assert fix.depression_deg == pytest.approx(90.0, abs=0.1)


def test_nadir_right_edge_is_east_and_top_edge_is_forward():
    geo = _geo(hfov=50.0)
    right = geo.locate(_pose(), (W - 2, H // 2 - 1, 2, 2), (W, H))
    n, e = _ne(LAT, LON, right.lat, right.lon)
    assert e == pytest.approx(100 * math.tan(math.radians(25)) * (W / 2 - 1) / (W / 2), rel=0.01)
    assert abs(n) < 0.1
    top = geo.locate(_pose(), (W // 2 - 1, 0, 2, 2), (W, H))
    n, e = _ne(LAT, LON, top.lat, top.lon)
    assert n > 30 and abs(e) < 0.1


def test_oblique_camera_projects_along_heading():
    geo = _geo(pitch=-45.0)
    north = geo.locate(_pose(), _centre_box(), (W, H))
    n, e = _ne(LAT, LON, north.lat, north.lon)
    assert n == pytest.approx(100.0, abs=0.2) and abs(e) < 0.2
    east = geo.locate(_pose(yaw_deg=90.0), _centre_box(), (W, H))
    n, e = _ne(LAT, LON, east.lat, east.lon)
    assert e == pytest.approx(100.0, abs=0.2) and abs(n) < 0.2


def test_vehicle_pitch_composes_with_the_mount():
    fix = _geo(pitch=-25.0).locate(_pose(pitch_deg=-20.0), _centre_box(), (W, H))
    n, _ = _ne(LAT, LON, fix.lat, fix.lon)
    assert n == pytest.approx(100.0, abs=0.3)


def test_earth_frame_gimbal_ignores_vehicle_attitude():
    geo = _geo()
    a = geo.locate(_pose(roll_deg=15, pitch_deg=-10, yaw_deg=70, gimbal_earth=(0.0, -45.0, 0.0)), _centre_box(), (W, H))
    n, e = _ne(LAT, LON, a.lat, a.lon)
    assert n == pytest.approx(100.0, abs=0.2) and abs(e) < 0.2


def test_rays_at_or_above_the_horizon_and_beyond_range_are_refused():
    assert _geo(pitch=0.0).locate(_pose(), _centre_box(), (W, H)) is None
    assert _geo(pitch=10.0).locate(_pose(), _centre_box(), (W, H)) is None
    far = Geolocator(50.0, None, Mount(0, -6.0, 0), ErrorModel(), min_depression_deg=5.0, max_range_m=500.0)
    assert far.locate(_pose(), _centre_box(), (W, H)) is None


def test_uncertainty_grows_with_obliqueness_and_is_elongated_along_the_ray():
    nadir = _geo(pitch=-90.0).locate(_pose(), _centre_box(), (W, H))
    oblique = _geo(pitch=-20.0).locate(_pose(), _centre_box(), (W, H))
    assert oblique.uncertainty_m > 3 * nadir.uncertainty_m
    assert oblique.sigma_major_m == pytest.approx(22.8, abs=0.5) and oblique.sigma_minor_m == pytest.approx(15.5, abs=0.5)
    assert oblique.major_azimuth_deg < 10 or oblique.major_azimuth_deg > 170


def test_nadir_error_budget_matches_hand_calculation():
    fix = _geo(h_pos_m=2.0, alt_m=5.0, att_deg=0.0, yaw_deg=0.0, mount_deg=0.0, time_s=0.0).locate(_pose(), _centre_box(), (W, H))
    assert fix.uncertainty_m == pytest.approx(2.4477 * 2.0, abs=0.05)
    fix = _geo(h_pos_m=0.0, alt_m=0.0, att_deg=1.0, yaw_deg=0.0, mount_deg=0.0, time_s=0.0).locate(_pose(), _centre_box(), (W, H))
    assert fix.sigma_major_m == pytest.approx(1.745, abs=0.01)


def test_receiver_accuracy_overrides_the_default_and_velocity_adds_time_skew():
    geo = _geo(att_deg=0.0, yaw_deg=0.0, mount_deg=0.0, alt_m=0.0, time_s=0.1)
    a = geo.locate(_pose(h_acc_m=0.5), _centre_box(), (W, H))
    b = geo.locate(_pose(h_acc_m=0.5, vn=20.0), _centre_box(), (W, H))
    assert a.sigma_major_m == pytest.approx(0.5, abs=0.01)
    assert b.sigma_major_m == pytest.approx(math.hypot(0.5, 2.0), abs=0.01)


def test_footprint_polygon_contains_the_centroid():
    from shapely.geometry import Point, shape

    fix = _geo(pitch=-60.0).locate(_pose(), (300, 240, 40, 30), (W, H))
    poly = shape(fix.footprint)
    assert poly.is_valid and poly.contains(Point(fix.lon, fix.lat))


def test_pose_interpolation_takes_the_short_way_round_north():
    a, b = _pose(t=0.0, yaw_deg=359.0), _pose(t=1.0, yaw_deg=1.0)
    assert interpolate(a, b, 0.5).yaw_deg == pytest.approx(0.0, abs=1e-9)
    assert abs(interpolate(a, b, 0.25).yaw_deg - (-0.5)) < 1e-9


def test_pose_buffer_refuses_gaps_stale_and_pre_history():
    buf = PoseBuffer(max_gap_s=0.3, max_extrapolate_s=0.1)
    assert buf.at(1.0) is None
    for t in (1.0, 1.1, 1.2, 2.0):
        buf.push(_pose(t=t, lat=LAT + t * 1e-5))
    assert buf.at(1.15).lat == pytest.approx(LAT + 1.15e-5)
    assert buf.at(1.5) is None
    assert buf.at(0.5) is None
    assert buf.at(2.05) is not None and buf.at(2.5) is None
    buf.push(_pose(t=1.9))
    assert buf.out_of_order == 1
    assert buf.misses == {"empty": 1, "before": 1, "gap": 1, "stale": 1}


def test_clock_sync_takes_the_least_delayed_packet_and_resets_on_reboot():
    c = ClockSync(window_s=30)
    c.observe(10.0, 1000.30)
    c.observe(10.1, 1000.15)
    c.observe(10.2, 1000.40)
    assert c.offset == pytest.approx(990.05)
    c.observe(0.5, 2000.0)
    assert c.resets == 1 and c.offset == pytest.approx(1999.5)


def _msg(kind, **f):
    return SimpleNamespace(get_type=lambda: kind, **f)


def test_mavlink_handler_builds_poses_only_with_a_3d_fix():
    buf = PoseBuffer()
    src = MavlinkPoseSource("udpin:0.0.0.0:0", buf, use_gimbal=True)
    att = dict(time_boot_ms=5000, roll=0.0, pitch=0.0, yaw=math.radians(90.0))
    src.handle(_msg("GLOBAL_POSITION_INT", time_boot_ms=4950, lat=int(LAT * 1e7), lon=int(LON * 1e7), relative_alt=120_000, vx=1000, vy=0), 100.0)
    assert src.handle(_msg("ATTITUDE", **att), 100.05) is None and src.counts["no_fix"] == 1
    src.handle(_msg("GPS_RAW_INT", time_boot_ms=4990, fix_type=3, h_acc=1800), 100.04)
    src.handle(
        _msg("GIMBAL_DEVICE_ATTITUDE_STATUS", time_boot_ms=4995, q=(math.cos(math.radians(-45) / 2), 0.0, math.sin(math.radians(-45) / 2), 0.0), flags=0),
        100.045,
    )
    p = src.handle(_msg("ATTITUDE", **att), 100.05)
    assert p is not None and buf.latest() is p
    assert p.alt_agl_m == pytest.approx(120.0) and p.h_acc_m == pytest.approx(1.8)
    assert p.yaw_deg == pytest.approx(90.0)
    assert p.gimbal_earth == pytest.approx((0.0, -45.0, 90.0), abs=1e-6)
    n, _ = _ne(LAT, LON, p.lat, p.lon)
    assert n == pytest.approx(10.0 * 0.05, abs=0.01)
    assert p.t == pytest.approx(5.0 + src.clock.offset)


def test_pose_log_round_trip(tmp_path):
    log = PoseLog(tmp_path / "p.jsonl", min_interval_s=0.0)
    for t in (10.0, 10.1, 10.2):
        log.write(_pose(t=t, gimbal_earth=(0.0, -30.0, 5.0)))
    log.close()
    poses = load_pose_log(tmp_path / "p.jsonl", offset_s=3.0)
    assert [p.t for p in poses] == pytest.approx([3.0, 3.1, 3.2])
    assert poses[0].gimbal_earth == (0.0, -30.0, 5.0) and poses[0].source == "replay"


def _drone_cfg(tmp_path, **pl):
    return EdgeConfig(
        device_id="d1",
        source="none",
        site=SiteConfig(LAT, LON, 150.0, "fixed-site", "launch"),
        data_dir=tmp_path,
        platform=PlatformConfig(kind="drone", **{"frame_latency_ms": 0.0, **pl}),
        camera=CameraConfig(hfov_deg=50.0),
    )


def test_drone_config_requires_the_lens_fov_and_valid_enums():
    with pytest.raises(ConfigError):
        EdgeConfig(device_id="d", source="x", site=SiteConfig(0, 0), platform=PlatformConfig(kind="drone"))
    with pytest.raises(ConfigError):
        PlatformConfig(kind="balloon")


def test_locator_fallback_chain_labels_every_position(tmp_path):
    cfg = _drone_cfg(tmp_path, max_range_m=1500.0)
    buf = PoseBuffer()
    loc = Locator(cfg, buf)
    assert loc.place(_centre_box(), (W, H), 1.0).source == "launch-site"
    buf.push(_pose(t=10.0))
    buf.push(_pose(t=10.1))
    p = loc.place(_centre_box(), (W, H), 10.05)
    assert p.source == "drone-projected" and p.precise and p.uncertainty_m < 15
    sky = Locator(_drone_cfg(tmp_path, mount_pitch_deg=10.0), buf).place(_centre_box(), (W, H), 10.05)
    assert sky.source == "drone-position" and sky.uncertainty_m == 1500.0
    gap = loc.place(_centre_box(), (W, H), 15.0)
    assert gap.source == "drone-last-pose" and gap.attrs["pose_age_s"] == pytest.approx(4.9)
    fixed = Locator(EdgeConfig(device_id="f", source="x", site=SiteConfig(LAT, LON)), None).place(_centre_box(), (W, H), 0.0)
    assert fixed.source == "fixed-site" and fixed.uncertainty_m == 150.0


def test_frame_latency_shifts_the_pose_lookup(tmp_path):
    buf = PoseBuffer()
    buf.push(_pose(t=0.0, yaw_deg=0.0))
    buf.push(_pose(t=0.2, yaw_deg=90.0))
    loc = Locator(_drone_cfg(tmp_path, mount_pitch_deg=-45.0, frame_latency_ms=200.0), buf)
    p = loc.place(_centre_box(), (W, H), 0.2)
    n, e = _ne(LAT, LON, p.centroid[1], p.centroid[0])
    assert n == pytest.approx(100.0, abs=0.5) and abs(e) < 0.5


def _track(bbox=(310, 246, 20, 20), t=10.05):
    tr = Track(track_id=7, bbox=bbox, label="hot", first_t=t - 1, last_t=t, hits=12, confirmed=True, peak_z=9.0, peak_bbox=bbox, peak_t=t)
    return tr


def test_drone_evidence_carries_footprint_and_geo_attrs(tmp_path):
    cfg = _drone_cfg(tmp_path)
    buf = PoseBuffer()
    buf.push(_pose(t=10.0))
    buf.push(_pose(t=10.1))
    tr = _track()
    pl = Locator(cfg, buf).place(tr.peak_bbox, (W, H), tr.peak_t)
    ev = make_evidence(tr, cfg, (H, W), datetime.now(UTC), None, "static", pl)
    assert ev.geometry["type"] == "Polygon" and ev.position_uncertainty_m < 15
    assert ev.attrs["position_source"] == "drone-projected" and ev.attrs["platform"] == "drone"
    assert ev.attrs["geo"]["vehicle"]["alt_agl_m"] == 100.0
    assert ev.to_dict()["geometry"]["type"] == "Polygon"


def test_ground_dedup_suppresses_the_same_spot_after_a_camera_move(tmp_path):
    from firepoint_edge.node import EdgeNode

    node = EdgeNode(_drone_cfg(tmp_path))
    for t in (10.0, 10.1, 30.0, 30.1):
        node.poses.push(_pose(t=t, lat=LAT + (2e-5 if t > 20 else 0.0)))
    gray = __import__("numpy").zeros((H, W), dtype="uint8")
    assert len(node._alert(_track(t=10.05), gray, datetime.now(UTC), 10.05, "static")) == 1
    node.regions.clear()
    assert node._alert(_track(bbox=(330, 250, 20, 20), t=30.05), gray, datetime.now(UTC), 30.05, "static") == []
    assert node.suppressed_ground == 1
    node.outbox.close()


def test_ground_distance_helper():
    a = (LON, LAT)
    lat2, lon2 = offset_to_latlon(LAT, LON, 30.0, 40.0)
    assert _ground_distance_m(a, (lon2, lat2)) == pytest.approx(50.0, rel=0.005)


def test_replayed_flight_longer_than_the_live_horizon_is_kept(tmp_path):
    from firepoint_edge.node import EdgeNode

    log = PoseLog(tmp_path / "flight.jsonl", min_interval_s=0.0)
    for i in range(1500):
        log.write(_pose(t=i * 0.1))
    log.close()
    node = EdgeNode(_drone_cfg(tmp_path, replay_pose=str(tmp_path / "flight.jsonl")))
    node.start_pose_source(t0_mono=0.0)
    assert node.poses.at(5.0) is not None and node.poses.at(149.0) is not None
    node.outbox.close()
