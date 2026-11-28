import json
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from firepoint_edge.store import Outbox
from firepoint_edge.sync import Syncer


@pytest.fixture
def rejecting_ground():
    state = {"code": 422, "accepted": {}, "requests": [], "omit_bad": False, "reject_all": False, "transient": set(), "per_item": False}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            items = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["items"]
            state["requests"].append([item["evidence_id"] for item in items])
            rejected = state["reject_all"] or any(item["evidence_id"] == "bad" for item in items)
            code = state["code"] if rejected and not state["omit_bad"] and not state["per_item"] else 200
            if not rejected and any(item["evidence_id"] in state["transient"] for item in items):
                code = 503
            if code == 200:
                accepted = [item for item in items if item["evidence_id"] != "bad"]
                state["accepted"].update((item["evidence_id"], item) for item in accepted)
                body = {"accepted": [item["evidence_id"] for item in accepted]}
                if state["per_item"]:
                    body["accepted"] = [item["evidence_id"] for item in items]
                    body["rejected"] = [{"evidence_id": "bad", "reason": "contract violation: required evidence field missing"}]
            else:
                body = {"detail": "item validation failed"}
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield state, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()
    thread.join(2)


@pytest.mark.parametrize("code", [400, 409, 413, 415, 422])
def test_poisoned_batch_is_bisected_good_items_sync_and_bad_item_persists(tmp_path, rejecting_ground, code):
    state, url = rejecting_ground
    state["code"] = code
    path = tmp_path / "outbox.sqlite"
    box = Outbox(path)
    try:
        for eid in ("first", "bad", "last"):
            box.put({"evidence_id": eid, "value": eid})
        sync = Syncer(box, url, "test")
        assert sync.flush_once() == 2
        assert set(state["accepted"]) == {"first", "last"}
        assert box.pending() == []
        bad = next(item for item in box.recent() if item["evidence_id"] == "bad")
        assert bad["_dead_letter_at"] is not None and str(code) in bad["_last_error"]
        assert bad["_synced_at"] is None and bad["_attempts"] >= 1
        assert box.counts() == {"total": 3, "pending": 0, "dead_letter": 1}
        assert not box.put({"evidence_id": "bad", "value": "replacement"})
    finally:
        box.close()
    reopened = Outbox(path)
    try:
        assert reopened.pending() == [] and reopened.counts()["dead_letter"] == 1
        assert next(item for item in reopened.recent() if item["evidence_id"] == "bad")["value"] == "bad"
        assert reopened.put({"evidence_id": "later"})
        assert Syncer(reopened, url, "test").flush_once() == 1
        assert set(state["accepted"]) == {"first", "last", "later"}
    finally:
        reopened.close()


@pytest.mark.parametrize("code", [401, 403, 404, 408, 429, 500, 503])
def test_auth_configuration_and_transient_errors_keep_items_pending(tmp_path, rejecting_ground, code):
    state, url = rejecting_ground
    state.update(code=code, reject_all=True)
    box = Outbox(tmp_path / "outbox.sqlite")
    try:
        box.put({"evidence_id": "first"})
        box.put({"evidence_id": "last"})
        with pytest.raises(RuntimeError, match=str(code)):
            Syncer(box, url, "test").flush_once()
        assert len(box.pending()) == 2
        assert len(state["requests"]) == 1
        assert all(item["_attempts"] == 1 and item["_dead_letter_at"] is None for item in box.recent())
    finally:
        box.close()


def test_partial_acknowledgement_preserves_progress_without_inventing_acceptance(tmp_path, rejecting_ground):
    state, url = rejecting_ground
    state["omit_bad"] = True
    box = Outbox(tmp_path / "outbox.sqlite")
    try:
        for eid in ("first", "bad", "last"):
            box.put({"evidence_id": eid})
        sync = Syncer(box, url, "test")
        assert sync.flush_once() == 2
        assert [row[0] for row in box.pending()] == ["bad"]
        state["omit_bad"] = False
        assert sync.flush_once() == 0
        assert box.pending() == [] and box.counts()["dead_letter"] == 1
    finally:
        box.close()


def test_existing_outbox_schema_migrates_without_losing_queued_evidence(tmp_path):
    path = tmp_path / "outbox.sqlite"
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE evidence (evidence_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL, "
            "crop_path TEXT, synced_at TEXT, attempts INTEGER NOT NULL DEFAULT 0, last_error TEXT)"
        )
        db.execute("INSERT INTO evidence(evidence_id, created_at, payload) VALUES (?, ?, ?)", ("old", "2026-11-28", '{"evidence_id":"old"}'))
    box = Outbox(path)
    try:
        assert [row[0] for row in box.pending()] == ["old"]
        box.mark_dead_letter(["old"], "HTTP 422: item rejected by ground")
        assert box.pending() == [] and box.recent()[0]["_last_error"].startswith("HTTP 422")
    finally:
        box.close()


def test_bisect_progress_survives_a_later_transient_failure(tmp_path, rejecting_ground):
    state, url = rejecting_ground
    state["transient"].add("last")
    box = Outbox(tmp_path / "outbox.sqlite")
    try:
        for eid in ("first", "bad", "last"):
            box.put({"evidence_id": eid})
        sync = Syncer(box, url, "test")
        with pytest.raises(RuntimeError, match="503"):
            sync.flush_once()
        assert set(state["accepted"]) == {"first"}
        assert [row[0] for row in box.pending()] == ["last"]
        assert box.counts()["dead_letter"] == 1 and sync.state["sent"] == 1
        state["transient"].clear()
        assert sync.flush_once() == 1
        assert box.pending() == [] and sync.state["sent"] == 2
        assert state["requests"].count(["first"]) == 1
    finally:
        box.close()


def test_ground_per_item_rejections_override_accepted_ids_and_keep_reason(tmp_path, rejecting_ground):
    state, url = rejecting_ground
    state["per_item"] = True
    box = Outbox(tmp_path / "outbox.sqlite")
    try:
        for eid in ("first", "bad", "last"):
            box.put({"evidence_id": eid})
        assert Syncer(box, url, "test").flush_once() == 2
        assert len(state["requests"]) == 1
        assert box.pending() == []
        bad = next(item for item in box.recent() if item["evidence_id"] == "bad")
        assert bad["_dead_letter_at"] is not None and bad["_synced_at"] is None
        assert bad["_last_error"] == "contract violation: required evidence field missing"
    finally:
        box.close()
