"""Data-quality checks on tiny hand-made examples."""
import pytest

from src.checks import fill_missing_end_times, remove_duplicate_tickets, trim_overlapping_entries
from tests.conftest import make_data


def test_duplicates_removed_exactly_once():
    tickets = [
        (1, "2026-11-23 09:00", None, 10, None),
        (1, "2026-11-23 09:00", None, 10, None),  # copy of ticket 1
        (2, "2026-11-23 10:00", None, 10, None),
        (3, "2026-11-23 11:00", None, 10, None),
        (3, "2026-11-23 11:00", None, 10, None),  # two copies of ticket 3
        (3, "2026-11-23 11:00", None, 10, None),
    ]
    data = make_data(ticket_rows=tickets)
    result = remove_duplicate_tickets(data)
    assert result["rows_affected"] == 3
    assert sorted(data["tickets"]["ticket_id"]) == [1, 2, 3]  # every ticket kept once
    # Running it again finds nothing: duplicates are not removed twice
    assert remove_duplicate_tickets(data)["rows_affected"] == 0
    assert len(data["tickets"]) == 3


def test_overlapping_entries_counted_once():
    rows = [
        ("shift", "2026-11-23 08:00", "2026-11-23 17:00"),
        ("shift", "2026-11-23 16:15", "2026-11-23 17:00"),  # timer started twice
        ("break", "2026-11-23 12:00", "2026-11-23 13:00"),  # a break inside a shift is NOT an overlap
    ]
    data = make_data(time_rows=rows)
    result = trim_overlapping_entries(data)
    assert result["rows_affected"] == 1
    assert len(data["time"]) == 3  # row kept, only trimmed
    shift_hours = data["time"].loc[data["time"]["kind"] == "shift", "hours"].sum()
    assert shift_hours == pytest.approx(9.0)


def test_missing_end_time_uses_usual_length():
    rows = [
        ("shift", "2026-11-23 08:00", "2026-11-23 17:00"),
        ("shift", "2026-11-24 08:00", "2026-11-24 17:00"),
        ("shift", "2026-11-25 08:00", None),  # timer never stopped
    ]
    data = make_data(time_rows=rows)
    assert fill_missing_end_times(data)["rows_affected"] == 1
    assert data["time"]["hours"].tolist() == pytest.approx([9.0, 9.0, 9.0])
