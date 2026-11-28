from datetime import UTC, datetime, timedelta

from firepoint_ground.feeds import FeedExpectation, expectations_from, feed_items, feed_state
from firepoint_ground.settings import Settings

NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)
S1 = FeedExpectation(expected_revisit_h=144, timeliness_h=3)


def test_never_seen_is_unknown():
    assert feed_state(None, NOW, S1) == "unknown"


def test_age_up_to_revisit_plus_timeliness_is_ok():
    assert feed_state(NOW - timedelta(hours=147), NOW, S1) == "ok"


def test_age_beyond_revisit_plus_timeliness_is_overdue():
    assert feed_state(NOW - timedelta(hours=147, seconds=1), NOW, S1) == "overdue"


def test_default_expectations_match_the_documented_sources():
    expected = expectations_from(Settings(_env_file=None))
    assert expected["sentinel-1"] == FeedExpectation(144, 3)
    assert expected["sentinel-2"] == FeedExpectation(120, 8)
    assert expected["sentinel-3"] == FeedExpectation(24, 3)


def test_every_satellite_sensor_is_listed_even_without_evidence():
    rows = {
        "sentinel-2": {
            "last_observed_at": NOW - timedelta(hours=200),
            "last_import_at": NOW - timedelta(hours=190),
            "observations_in_window": 7,
        }
    }
    items = feed_items(rows, NOW, expectations_from(Settings(_env_file=None)))
    assert [i["sensor"] for i in items] == ["sentinel-1", "sentinel-2", "sentinel-3"]
    assert [i["state"] for i in items] == ["unknown", "overdue", "unknown"]
    s2 = items[1]
    assert s2 == {
        "sensor": "sentinel-2",
        "last_observed_at": "2026-11-20T04:00:00+00:00",
        "observations_in_window": 7,
        "last_import_at": "2026-11-20T14:00:00+00:00",
        "expected_revisit_h": 120,
        "timeliness_h": 8,
        "state": "overdue",
    }
    assert items[0]["observations_in_window"] == 0
