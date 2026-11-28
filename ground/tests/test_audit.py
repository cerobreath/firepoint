import hashlib
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone

import pytest

from firepoint_ground.audit import (
    GENESIS_HASH,
    Anchor,
    ChainEntry,
    ReviewFilter,
    ReviewRecord,
    audit_timestamp,
    canonical_json,
    chain_hash,
    link,
    paginate,
    review_page_query,
    verify_chain,
)
from firepoint_ground.db import applied_after

T0 = datetime(2026, 11, 28, 9, 30, 15, 123456, tzinfo=UTC)


def record(seq: int, **overrides) -> ReviewRecord:
    base = ReviewRecord(
        seq=seq,
        candidate_key="6f1c3b8e-2a4d-4e8f-9b1a-0c2d3e4f5a6b",
        from_status="pending_review",
        to_status="confirmed",
        actor="operator",
        note=None,
        at=T0 + timedelta(seconds=seq),
    )
    return replace(base, **overrides)


def chain(length: int) -> list[ChainEntry]:
    entries, prev = [], GENESIS_HASH
    for seq in range(1, length + 1):
        entry = link(prev, record(seq))
        entries.append(entry)
        prev = entry.hash
    return entries


def test_rfc8785_string_and_literal_serialisation():
    value = {"string": '€$\x0f\nA\'B"\\\\"/', "literals": [None, True, False]}
    assert canonical_json(value) == '{"literals":[null,true,false],"string":"€$\\u000f\\nA\'B\\"\\\\\\\\\\"/"}'.encode()


def test_rfc8785_property_sorting_uses_utf16_code_units():
    value = {
        "€": "Euro Sign",
        "\r": "Carriage Return",
        "\ufb33": "Hebrew Letter Dalet With Dagesh",
        "1": "One",
        "😀": "Emoji: Grinning Face",
        "\x80": "Control",
        "ö": "Latin Small Letter O With Diaeresis",
    }
    expected = (
        '{"\\r":"Carriage Return","1":"One","\x80":"Control","ö":"Latin Small Letter O With Diaeresis",'
        '"€":"Euro Sign","😀":"Emoji: Grinning Face","\ufb33":"Hebrew Letter Dalet With Dagesh"}'
    )
    assert canonical_json(value) == expected.encode()


def test_canonical_json_escapes_control_characters_in_lowercase_hex():
    assert canonical_json({"note": "\x1f\x00"}) == b'{"note":"\\u001f\\u0000"}'


@pytest.mark.parametrize("value", [1.5, 2**53, {1: "x"}, b"raw"])
def test_canonical_json_refuses_values_outside_the_record_shape(value):
    with pytest.raises((TypeError, ValueError)):
        canonical_json({"v": value} if not isinstance(value, dict) else value)


def test_audit_timestamp_is_utc_with_milliseconds():
    kyiv = T0.astimezone(timezone(timedelta(hours=2)))
    assert audit_timestamp(kyiv) == "2026-11-28T09:30:15.123Z"


def test_record_fields_are_the_au3_shape():
    assert canonical_json(record(1, note="smoke seen").fields()) == (
        b'{"actor":"operator","at":"2026-11-28T09:30:16.123Z","candidate_key":"6f1c3b8e-2a4d-4e8f-9b1a-0c2d3e4f5a6b",'
        b'"event_type":"review","from_status":"pending_review","note":"smoke seen","seq":1,"to_status":"confirmed"}'
    )


def test_chain_hash_is_sha256_of_prev_hash_and_canonical_record():
    first = record(1)
    expected = hashlib.sha256(GENESIS_HASH + canonical_json(first.fields())).digest()
    assert chain_hash(GENESIS_HASH, first) == expected
    entries = chain(2)
    assert entries[1].prev_hash == entries[0].hash
    assert entries[1].hash == hashlib.sha256(entries[0].hash + canonical_json(record(2).fields())).digest()


def test_intact_chain_verifies():
    verdict = verify_chain(chain(5))
    assert (verdict.ok, verdict.checked, verdict.first_bad_seq) == (True, 5, None)


def test_empty_chain_verifies():
    verdict = verify_chain([])
    assert (verdict.ok, verdict.checked, verdict.first_bad_seq) == (True, 0, None)


def test_modified_middle_record_is_detected():
    entries = chain(5)
    entries[2] = ChainEntry(replace(entries[2].record, to_status="rejected"), entries[2].prev_hash, entries[2].hash)
    verdict = verify_chain(entries)
    assert (verdict.ok, verdict.checked, verdict.first_bad_seq) == (False, 2, 3)


def test_rehashed_middle_record_breaks_the_next_link():
    entries = chain(5)
    forged = link(entries[1].hash, replace(entries[2].record, actor="intruder"))
    entries[2] = forged
    verdict = verify_chain(entries)
    assert (verdict.ok, verdict.first_bad_seq) == (False, 4)


def test_deleted_record_is_detected():
    entries = chain(5)
    del entries[1]
    verdict = verify_chain(entries)
    assert (verdict.ok, verdict.checked, verdict.first_bad_seq) == (False, 1, 3)


def rows(seqs):
    return [{"seq": s} for s in seqs]


def test_page_with_more_rows_points_at_its_oldest_seq():
    assert paginate(rows([10, 9, 8, 7]), 3) == {"items": rows([10, 9, 8]), "next_before": 8}


def test_exactly_full_last_page_has_no_next():
    assert paginate(rows([3, 2, 1]), 3) == {"items": rows([3, 2, 1]), "next_before": None}


def test_empty_page_has_no_next():
    assert paginate([], 100) == {"items": [], "next_before": None}


def test_page_query_seeks_by_seq_and_fetches_one_extra_row():
    sql, args = review_page_query(ReviewFilter(before=500, actor="ivan", candidate="6f1c3b8e-2a4d-4e8f-9b1a-0c2d3e4f5a6b", to_status="rejected"), 100)
    assert "r.seq < $1" in sql and "r.actor = $2" in sql and "r.candidate_key = $3::uuid" in sql and "r.to_status = $4" in sql
    assert "ORDER BY r.seq DESC LIMIT $5" in sql and "OFFSET" not in sql
    assert args == [500, "ivan", "6f1c3b8e-2a4d-4e8f-9b1a-0c2d3e4f5a6b", "rejected", 101]


def test_first_page_query_has_no_where_clause():
    sql, args = review_page_query(ReviewFilter(), 1)
    assert "WHERE" not in sql
    assert args == [2]


def test_anchor_matching_the_chain_verifies():
    entries = chain(5)
    verdict = verify_chain(entries, Anchor(3, entries[2].hash))
    assert (verdict.ok, verdict.checked, verdict.first_bad_seq) == (True, 5, None)


def test_truncated_tail_is_detected_against_an_external_anchor():
    entries = chain(5)
    anchor = Anchor(5, entries[4].hash)
    verdict = verify_chain(entries[:3], anchor)
    assert (verdict.ok, verdict.checked, verdict.first_bad_seq) == (False, 3, 4)


def test_rewritten_history_is_detected_against_an_external_anchor():
    entries = chain(5)
    anchor = Anchor(4, entries[3].hash)
    rewritten, prev = [], GENESIS_HASH
    for entry in entries:
        forged = link(prev, replace(entry.record, actor="intruder") if entry.record.seq == 2 else entry.record)
        rewritten.append(forged)
        prev = forged.hash
    assert verify_chain(rewritten).ok
    verdict = verify_chain(rewritten, anchor)
    assert (verdict.ok, verdict.first_bad_seq) == (False, 4)


def test_out_of_order_migrations_are_reported():
    assert applied_after("004_entra.sql", {"001_init.sql", "005_audit_chain.sql", "006_device_heartbeat.sql"}) == [
        "005_audit_chain.sql",
        "006_device_heartbeat.sql",
    ]
    assert applied_after("007_audit_no_truncate.sql", {"001_init.sql", "006_device_heartbeat.sql"}) == []
