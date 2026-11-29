import asyncio
import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import pytest
from conftest import STATIC_TOKEN
from fastapi import HTTPException
from test_db import MemoryStore, scratch_database, store

from firepoint_eo.contract import Evidence, EvidenceKind, Sensor
from firepoint_eo.fusion import FusionParams
from firepoint_ground import api
from firepoint_ground.auth import Principal
from firepoint_ground.db import create_pool, migrate
from firepoint_ground.fusion import refuse
from firepoint_ground.service import list_candidates
from firepoint_ground.tasks import camera_tasks

BEARER = {"Authorization": f"Bearer {STATIC_TOKEN}"}
T = "2026-11-28T09:00:00+00:00"

ROAD_TASK = {
    "task_id": "road-seg-1",
    "kind": "road_check",
    "segment_id": "seg-1",
    "road": "Khreshchatyk (osm way 1)",
    "look_at": [31.1236, 50.4501],
    "road_bearing_deg": 312.0,
    "corridor": {"type": "Polygon", "coordinates": [[[31.123, 50.450], [31.124, 50.450], [31.124, 50.451], [31.123, 50.450]]]},
    "obstruction_likelihood": 0.45,
    "indication": "possible_obstruction",
    "criticality": 1.0,
    "sites": ["Aid delivery point A (demo)"],
    "check_for": ["debris, a stopped vehicle, a crater or surface damage across the carriageway"],
    "priority": 0.9,
}


def item(sensor, kind, attrs=None, observed=T):
    return {"sensor": sensor, "kind": kind, "observed_at": observed, "attrs": attrs or {}}


def candidate(key, rank, evidence, status="pending_review"):
    return {
        "type": "Feature",
        "properties": {
            "candidate_key": key,
            "rank": rank,
            "status": status,
            "confidence": 0.5,
            "centroid": [31.12, 50.45],
            "position_uncertainty_m": 30.0,
            "evidence": evidence,
        },
    }


def test_road_task_comes_from_satellite_evidence_and_keeps_rank_order():
    features = [
        candidate("b", 2, [item("sentinel-3", "frp_hotspot")]),
        candidate("a", 1, [item("sentinel-2", "road_surface_change", {"camera_task": ROAD_TASK})]),
    ]
    out = camera_tasks(features, 10)
    assert [t["candidate_key"] for t in out] == ["a", "b"]
    assert out[0]["kind"] == "road_check" and out[0]["look_at"] == ROAD_TASK["look_at"] and out[0]["corridor"]["type"] == "Polygon"
    assert out[1]["kind"] == "site_check" and out[1]["radius_m"] == 30.0
    assert out[1]["check_for"] == ["active fire or hot ground within the satellite pixel"]


def test_thermal_only_candidates_need_no_camera_task_and_camera_progress_is_reported():
    features = [
        candidate("cam", 1, [item("thermal-ground", "thermal_anomaly")]),
        candidate(
            "sat",
            2,
            [
                item("sentinel-1", "backscatter_change", {"camera_task": ROAD_TASK}),
                item("thermal-ground", "access_obstruction", observed="2026-11-28T10:00:00+00:00"),
            ],
        ),
    ]
    out = camera_tasks(features, 10)
    assert [t["candidate_key"] for t in out] == ["sat"]
    assert out[0]["camera_evidence"] == 1 and out[0]["camera_last_observed"] == "2026-11-28T10:00:00+00:00"


def test_one_task_per_road_segment_and_limit():
    features = [candidate(str(i), i, [item("sentinel-2", "road_surface_change", {"camera_task": ROAD_TASK})]) for i in range(1, 4)]
    assert len(camera_tasks(features, 10)) == 1
    many = [candidate(str(i), i, [item("sentinel-3", "frp_hotspot")]) for i in range(1, 6)]
    assert len(camera_tasks(many, 2)) == 2


def queue_with(features):
    async def fake(pool, store, status, bbox, limit):
        assert status == "pending_review"
        return {"type": "FeatureCollection", "features": features}

    return fake


def test_operator_endpoint_lists_tasks(harness, monkeypatch):
    harness.client.app.state.store = None
    monkeypatch.setattr(
        api.service, "list_candidates", queue_with([candidate("a", 1, [item("sentinel-2", "road_surface_change", {"camera_task": ROAD_TASK})])])
    )
    r = harness.client.get("/api/v1/camera-tasks", headers=BEARER)
    assert r.status_code == 200
    assert r.json()["tasks"][0]["task_id"] == "road-seg-1"


class FakePool:
    @asynccontextmanager
    async def acquire(self):
        yield None


def test_device_endpoint_requires_the_device_token(harness, monkeypatch):
    harness.client.app.state.pool = FakePool()
    harness.client.app.state.store = None
    monkeypatch.setattr(api.service, "list_candidates", queue_with([candidate("a", 1, [item("sentinel-3", "frp_hotspot")])]))

    async def verify(conn, device_id, token):
        if token != "device-token-placeholder":
            raise HTTPException(401, "invalid token")
        return Principal("device", device_id)

    monkeypatch.setattr(harness.client.app.state.device_auth, "verify", verify)
    assert harness.client.get("/api/v1/devices/pi-01/camera-tasks").status_code == 401
    r = harness.client.get("/api/v1/devices/pi-01/camera-tasks", headers={"Authorization": "Bearer device-token-placeholder"})
    assert r.status_code == 200 and r.json()["tasks"][0]["kind"] == "site_check"


@pytest.mark.parametrize("limit", [0, 201])
def test_limit_is_bounded(harness, limit):
    assert harness.client.get(f"/api/v1/camera-tasks?limit={limit}", headers=BEARER).status_code == 422


def stored_evidence(sensor, kind, lon, lat, attrs, minutes_ago, unc=15.0, conf=0.45):
    return Evidence(
        kind=kind,
        sensor=sensor,
        observed_at=(datetime.now(UTC) - timedelta(minutes=minutes_ago)).isoformat(),
        geometry={"type": "Point", "coordinates": [lon, lat]},
        centroid=(lon, lat),
        position_uncertainty_m=unc,
        confidence=conf,
        magnitude=6.0,
        magnitude_unit="z",
        attrs=attrs,
    )


@pytest.fixture
def db_url():
    with scratch_database() as url:
        asyncio.run(migrate(url))
        yield url


@pytest.mark.skipif(not os.environ.get("FP_TEST_DATABASE_URL"), reason="set FP_TEST_DATABASE_URL to a throwaway PostGIS server to run database tests")
def test_satellite_road_evidence_survives_ingest_and_fusion_as_a_camera_task(db_url):
    access = {
        "segments": [{"road": ROAD_TASK["road"]}],
        "obstruction_likelihood": 0.45,
        "indication": "possible_obstruction",
        "criticality": 1.0,
        "sites": ROAD_TASK["sites"],
        "status": "unverified_satellite_indication",
    }
    items = [
        stored_evidence(Sensor.S2, EvidenceKind.ROAD_SURFACE_CHANGE, 31.1236, 50.4501, {"access": access, "camera_task": ROAD_TASK}, 30),
        stored_evidence(Sensor.S3, EvidenceKind.FRP_HOTSPOT, 30.70, 50.30, {}, 40, unc=1000.0),
        stored_evidence(Sensor.THERMAL_GROUND, EvidenceKind.THERMAL_ANOMALY, 30.90, 50.20, {"position_source": "fixed-site"}, 10, unc=150.0),
    ]

    async def scenario():
        pool = await create_pool(db_url, 1, 4)
        try:
            for ev in items:
                await store(pool, ev)
            await refuse(pool, 30, FusionParams())
            fc = await list_candidates(pool, MemoryStore(), "pending_review", None, 50)
            return fc, camera_tasks(fc["features"], 10)
        finally:
            await pool.close()

    fc, out = asyncio.run(scenario())
    assert len(fc["features"]) == 3
    assert [t["kind"] for t in out] == ["road_check", "site_check"]
    road = out[0]
    assert road["task_id"] == "road-seg-1" and road["rank"] == 1
    top = next(f["properties"] for f in fc["features"] if f["properties"]["rank"] == 1)
    assert any("possible obstruction on Khreshchatyk" in line for line in top["rationale"])


@pytest.mark.skipif(not os.environ.get("FP_TEST_DATABASE_URL"), reason="set FP_TEST_DATABASE_URL to a throwaway PostGIS server to run database tests")
def test_reimporting_a_screen_run_adds_road_context_to_evidence_already_stored(db_url):
    from firepoint_ground.service import import_screen

    plain = stored_evidence(Sensor.S2, EvidenceKind.ROAD_SURFACE_CHANGE, 31.1236, 50.4501, {"scope": "road"}, 30)
    enriched = Evidence.from_dict({**plain.to_dict(), "attrs": {"scope": "road", "camera_task": ROAD_TASK}})
    assert enriched.evidence_id == plain.evidence_id

    def run(ev):
        return {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": ev.geometry, "properties": {"evidence": [ev.to_dict()]}}]}

    class Store:
        async def put(self, *a):
            return None

        def presign(self, key):
            return key

    async def scenario():
        pool = await create_pool(db_url, 1, 4)
        try:
            first = await import_screen(pool, Store(), "run", run(plain), None, None, "ops", 1_000_000)
            second = await import_screen(pool, Store(), "run", run(enriched), None, None, "ops", 1_000_000)
            third = await import_screen(pool, Store(), "run", run(plain), None, None, "ops", 1_000_000)
            attrs = await pool.fetchval("SELECT payload->'attrs' FROM evidence")
            outbox = await pool.fetch("SELECT payload FROM event_outbox ORDER BY id")
            return first, second, third, attrs, [r["payload"] for r in outbox]
        finally:
            await pool.close()

    first, second, third, attrs, events = asyncio.run(scenario())
    assert (first.evidence_new, second.evidence_new, third.evidence_new) == (1, 0, 0)
    assert attrs["camera_task"]["task_id"] == "road-seg-1" and attrs["scope"] == "road"
    assert [e.get("reason") for e in events] == [None, "road_context"]
