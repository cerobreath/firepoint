import json

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from firepoint_ground import api
from firepoint_ground.heartbeat import MAX_HEARTBEAT_BYTES, liveness
from firepoint_ground.schemas import Heartbeat
from firepoint_ground.settings import Settings

BEAT = {
    "device_id": "fp-edge-01",
    "version": "0.1.0",
    "fps": 9.8,
    "latency_ms_p95": 17.2,
    "link": "up",
    "queue_pending": 0,
    "camera_moves": 1,
    "active_tracks": 2,
    "last_frame_age_s": 0.1,
    "sync_online": True,
    "site": {"lat": 49.7425, "lon": 30.6771, "uncertainty_m": 150.0, "source": "fixed-site"},
    "platform": "fixed",
    "suppressed": {"repeats": 3, "residual_heat": 1, "reflection": 0, "weak": 4, "ground_repeats": 0},
}


@pytest.mark.parametrize(
    ("age_s", "state"),
    [(0.0, "online"), (29.9, "online"), (30.0, "degraded"), (49.9, "degraded"), (50.0, "offline"), (3600.0, "offline"), (None, "offline")],
)
def test_liveness_follows_missed_heartbeats(age_s, state):
    assert liveness(age_s, revoked=False) == state


def test_revoked_device_is_revoked_whatever_its_heartbeat():
    assert liveness(1.0, revoked=True) == "revoked"
    assert liveness(None, revoked=True) == "revoked"


def test_heartbeat_accepts_the_edge_status_subset():
    assert Heartbeat.model_validate(BEAT).suppressed.weak == 4


def test_heartbeat_accepts_a_node_that_has_not_measured_anything_yet():
    beat = {**BEAT, "fps": 0.0, "latency_ms_p95": None, "last_frame_age_s": None, "sync_online": None, "link": "?", "site": None}
    assert Heartbeat.model_validate(beat).latency_ms_p95 is None


@pytest.mark.parametrize(
    "beat",
    [
        {**BEAT, "unexpected": 1},
        {**BEAT, "suppressed": {**BEAT["suppressed"], "extra": 1}},
        {**BEAT, "site": {**BEAT["site"], "lat": 91}},
        {**BEAT, "link": "satellite"},
        {**BEAT, "queue_pending": -1},
        {**BEAT, "version": "v" * 65},
        {**BEAT, "last_frame_age_s": float("inf")},
        {**BEAT, "latency_ms_p95": float("nan")},
        {**BEAT, "version": "0.1\x00"},
        {**BEAT, "site": {**BEAT["site"], "source": "gnss\x00"}},
    ],
)
def test_heartbeat_rejects_unknown_or_out_of_range_fields(beat):
    with pytest.raises(ValidationError):
        Heartbeat.model_validate(beat)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "STATIC_DIR", tmp_path)
    return TestClient(api.create_app(Settings(_env_file=None)))


def test_oversized_heartbeat_is_refused_before_auth(client):
    body = json.dumps({**BEAT, "version": "x" * MAX_HEARTBEAT_BYTES})
    assert client.post("/api/v1/devices/heartbeat", content=body, headers={"content-type": "application/json"}).status_code == 413


def test_invalid_heartbeat_is_a_validation_error(client):
    reply = client.post("/api/v1/devices/heartbeat", json={**BEAT, "unexpected": 1})
    assert reply.status_code == 422
    assert reply.json()["detail"][0]["loc"] == ["unexpected"]


def test_device_id_header_must_match_the_body(client):
    reply = client.post("/api/v1/devices/heartbeat", json=BEAT, headers={"X-Device-Id": "someone-else"})
    assert reply.status_code == 400


def test_infinity_in_json_is_a_validation_error_not_a_database_error(client):
    body = json.dumps(BEAT).replace('"last_frame_age_s": 0.1', '"last_frame_age_s": Infinity')
    assert "Infinity" in body
    reply = client.post("/api/v1/devices/heartbeat", content=body, headers={"content-type": "application/json"})
    assert reply.status_code == 422


def test_nul_character_in_json_is_a_validation_error(client):
    reply = client.post("/api/v1/devices/heartbeat", json={**BEAT, "platform": "fixed\u0000"})
    assert reply.status_code == 422
