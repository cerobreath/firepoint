import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from conftest import STATIC_TOKEN
from test_audit import record

from firepoint_eo.contract import Evidence, EvidenceKind, Sensor, stable_id
from firepoint_ground import api, service
from firepoint_ground.audit import EVENT_TYPE_PASSABILITY, GENESIS_HASH, ReviewFilter, canonical_json, chain_hash, review_page_query
from firepoint_ground.cli import sites_only_import
from firepoint_ground.evidence import ACCESS_OBSTRUCTION, parse_evidence
from firepoint_ground.schemas import PassabilityIn, PassabilityOut

CANDIDATE = "8d1f6c2e-5a4b-4c3d-9e8f-7a6b5c4d3e2f"
BEARER = {"Authorization": f"Bearer {STATIC_TOKEN}"}
SITES_FILE = Path(__file__).resolve().parents[2] / "configs" / "designated-sites-demo.geojson"


def obstruction(**overrides) -> dict:
    item = {
        "kind": ACCESS_OBSTRUCTION,
        "sensor": "thermal-ground",
        "observed_at": "2026-11-27T21:40:00Z",
        "geometry": {"type": "Point", "coordinates": [31.1229, 50.4512]},
        "centroid": [31.1229, 50.4512],
        "position_uncertainty_m": 25.0,
        "confidence": 0.7,
        "magnitude": 34.0,
        "magnitude_unit": "s",
        "attrs": {
            "corridor_id": "north-gate",
            "corridor_name": "North gate driveway",
            "site_name": "Aid delivery point A (demo)",
            "position_source": "fixed-site",
            "relative_only": True,
            "persistence_s": 34.0,
            "latched": True,
        },
    }
    item.update(overrides)
    return item


def test_access_obstruction_parses_whether_or_not_the_contract_enum_knows_it():
    ev = parse_evidence(obstruction())
    assert str(ev.kind) == ACCESS_OBSTRUCTION
    assert ev.attrs["corridor_name"] == "North gate driveway"
    assert ev.to_dict()["kind"] == ACCESS_OBSTRUCTION


def test_derived_evidence_id_hashes_the_real_kind():
    ev = parse_evidence(obstruction())
    expected = stable_id(ACCESS_OBSTRUCTION, Sensor.THERMAL_GROUND, "2026-11-27T21:40:00Z", 31.1229, 50.4512, ())
    assert ev.evidence_id == expected


def test_supplied_evidence_id_is_kept_verbatim():
    assert parse_evidence(obstruction(evidence_id="b5b0c3a8-0000-4000-8000-000000000001")).evidence_id == "b5b0c3a8-0000-4000-8000-000000000001"


def test_access_obstruction_from_a_satellite_is_refused():
    with pytest.raises(ValueError, match="thermal-ground"):
        parse_evidence(obstruction(sensor="sentinel-2"))


def test_unknown_kinds_are_still_contract_violations():
    with pytest.raises(ValueError, match="contract violation"):
        service.validate_item(obstruction(kind="road_blocked"), allowed_sensors=None, max_crop_bytes=1000)


def test_device_ingest_validation_accepts_access_obstruction():
    ev, ts, crop = service.validate_item(obstruction(), allowed_sensors={str(Sensor.THERMAL_GROUND)}, max_crop_bytes=1000)
    assert str(ev.kind) == ACCESS_OBSTRUCTION and ts == datetime(2026, 11, 27, 21, 40, tzinfo=UTC) and crop is None


def test_contract_kinds_still_parse_as_enum_members():
    raw = Evidence(
        kind=EvidenceKind.THERMAL_ANOMALY,
        sensor=Sensor.THERMAL_GROUND,
        observed_at="2026-11-27T21:40:00Z",
        geometry={"type": "Point", "coordinates": [30.5, 50.4]},
        centroid=(30.5, 50.4),
        position_uncertainty_m=10,
        confidence=0.5,
        magnitude=2.0,
        magnitude_unit="z",
    ).to_dict()
    assert parse_evidence(raw).kind is EvidenceKind.THERMAL_ANOMALY


def test_review_records_keep_their_historical_hash():
    plain = record(1)
    assert b'"event_type":"review"' in canonical_json(plain.fields())


def test_passability_record_is_chained_under_its_own_event_type():
    review = record(1, from_status="unassessed", to_status="not_passable")
    assessed = replace(review, event_type=EVENT_TYPE_PASSABILITY)
    assert b'"event_type":"passability"' in canonical_json(assessed.fields())
    assert chain_hash(GENESIS_HASH, assessed) != chain_hash(GENESIS_HASH, review)


def test_audit_page_can_be_filtered_by_event_type():
    sql, args = review_page_query(ReviewFilter(event_type=EVENT_TYPE_PASSABILITY), 50)
    assert "r.event_type = $1" in sql and "r.event_type," in sql
    assert args == [EVENT_TYPE_PASSABILITY, 51]


def test_history_splits_status_reviews_from_passability_assessments():
    entries = [
        {"event_type": "review", "from_status": "pending_review", "to_status": "confirmed", "actor": "ivan", "note": None, "at": "t1"},
        {"event_type": "passability", "from_status": "unassessed", "to_status": "not_passable", "actor": "ivan", "note": "truck", "at": "t2"},
    ]
    split = service.split_history(entries)
    assert split["reviews"] == [{"from_status": "pending_review", "to_status": "confirmed", "actor": "ivan", "note": None, "at": "t1"}]
    assert split["passability_history"] == [{"from_status": "unassessed", "to_status": "not_passable", "actor": "ivan", "note": "truck", "at": "t2"}]


@pytest.mark.parametrize("value", ["passable", "passable_with_difficulties", "not_passable", None])
def test_passability_input_accepts_the_three_grades_and_a_reset(value):
    assert PassabilityIn.model_validate({"passability": value, "expected_revision": 3}).passability == value


@pytest.mark.parametrize(
    "body", [{"passability": "blocked", "expected_revision": 1}, {"expected_revision": 1}, {"passability": "passable", "expected_revision": 0}]
)
def test_passability_input_rejects_anything_else(body):
    with pytest.raises(ValueError):
        PassabilityIn.model_validate(body)


def test_passability_endpoint_passes_the_operator_to_the_service(harness, monkeypatch):
    calls = []

    async def fake(pool, key, passability, note, expected_revision, actor):
        calls.append((key, passability, note, expected_revision, actor))
        return PassabilityOut(candidate_key=key, passability=passability, revision=expected_revision + 1, passability_changed_at=datetime.now(UTC))

    monkeypatch.setattr(api.service, "set_passability", fake)
    body = {"passability": "not_passable", "note": "parked truck", "expected_revision": 4}
    response = harness.client.post(f"/api/v1/candidates/{CANDIDATE}/passability", json=body, headers=BEARER)
    assert response.status_code == 200
    assert response.json()["revision"] == 5 and response.json()["passability"] == "not_passable"
    assert calls == [(CANDIDATE, "not_passable", "parked truck", 4, "ops")]


@pytest.mark.parametrize(
    ("error", "code"),
    [(service.ConflictError("revision is 5, expected 4"), 409), (service.NotFoundError(CANDIDATE), 404), (service.NotApplicableError("no obstruction"), 422)],
)
def test_passability_endpoint_maps_service_errors(harness, monkeypatch, error, code):
    async def fake(*args):
        raise error

    monkeypatch.setattr(api.service, "set_passability", fake)
    body = {"passability": "passable", "expected_revision": 4}
    assert harness.client.post(f"/api/v1/candidates/{CANDIDATE}/passability", json=body, headers=BEARER).status_code == code


def test_passability_endpoint_requires_a_writer(harness):
    body = {"passability": "passable", "expected_revision": 1}
    assert harness.client.post(f"/api/v1/candidates/{CANDIDATE}/passability", json=body).status_code in (401, 403)


def test_designated_demo_sites_are_labelled_civilian_points_near_the_bench_rig():
    sites = json.loads(SITES_FILE.read_text())
    assert sites["type"] == "FeatureCollection" and len(sites["features"]) >= 3
    for feature in sites["features"]:
        lon, lat = feature["geometry"]["coordinates"]
        props = feature["properties"]
        assert feature["geometry"]["type"] == "Point"
        assert abs(lat - 50.4510) < 0.01 and abs(lon - 31.1226) < 0.01
        assert props["kind"] in {"aid_delivery", "emergency", "health"}
        assert props["name"].endswith("(demo)") and props["weight"] == 1.0


def test_sites_file_imports_through_the_screen_import_path():
    body = sites_only_import(SITES_FILE, None)
    rows = service._site_rows(body["sites"])
    assert body["run_name"] == "sites-designated-sites-demo"
    assert body["candidates"] == {"type": "FeatureCollection", "features": []}
    assert {r[1] for r in rows} >= {"Aid delivery point A (demo)", "First-aid post D (demo)"}
    assert all(r[3] == 1.0 for r in rows)
