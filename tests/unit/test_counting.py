"""Unit tests for the line crossing logic."""

import pytest

from app.services.counting import LineCounter


@pytest.fixture
def counter():
    return LineCounter((0, 100), (200, 100), ["car", "person"], dead_band=4.0)


def test_crossing_downward_counts_in(counter):
    assert counter.update(1, "car", (100, 80), 0.0) is None
    event = counter.update(1, "car", (100, 120), 1.0)
    assert event["direction"] == "in"
    assert event["track_id"] == 1
    assert counter.totals["car"] == {"in": 1, "out": 0}


def test_crossing_upward_counts_out(counter):
    counter.update(1, "person", (100, 120), 0.0)
    event = counter.update(1, "person", (100, 80), 1.0)
    assert event["direction"] == "out"
    assert counter.totals["person"] == {"in": 0, "out": 1}


def test_object_first_seen_on_one_side_is_not_counted(counter):
    assert counter.update(1, "car", (100, 120), 0.0) is None
    assert counter.totals["car"] == {"in": 0, "out": 0}


def test_track_is_counted_only_once(counter):
    counter.update(1, "car", (100, 80), 0.0)
    counter.update(1, "car", (100, 120), 1.0)
    counter.update(1, "car", (100, 80), 2.0)
    counter.update(1, "car", (100, 120), 3.0)
    assert counter.totals["car"] == {"in": 1, "out": 0}
    assert len(counter.events) == 1


def test_dead_band_ignores_jitter_on_the_line(counter):
    counter.update(1, "car", (100, 80), 0.0)
    assert counter.update(1, "car", (100, 102), 1.0) is None
    assert counter.update(1, "car", (100, 98), 2.0) is None
    assert counter.totals["car"] == {"in": 0, "out": 0}
    assert counter.update(1, "car", (100, 120), 3.0) is not None


def test_crossing_outside_the_segment_is_ignored(counter):
    counter.update(1, "car", (300, 80), 0.0)
    assert counter.update(1, "car", (300, 120), 1.0) is None
    assert counter.totals["car"] == {"in": 0, "out": 0}


def test_classes_and_tracks_are_counted_separately(counter):
    counter.update(1, "car", (50, 80), 0.0)
    counter.update(2, "person", (150, 120), 0.0)
    counter.update(1, "car", (50, 120), 1.0)
    counter.update(2, "person", (150, 80), 1.0)
    assert counter.totals["car"] == {"in": 1, "out": 0}
    assert counter.totals["person"] == {"in": 0, "out": 1}


def test_event_time_is_rounded_to_two_decimals(counter):
    counter.update(1, "car", (100, 80), 0.0)
    event = counter.update(1, "car", (100, 120), 1.2345)
    assert event["time_seconds"] == 1.23