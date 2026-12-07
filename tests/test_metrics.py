"""Metric definitions checked on tiny hand-made examples."""
from datetime import date

import pandas as pd
import pytest

from src.metrics import compute_metrics, key_for_date, period_bounds, previous_period
from tests.conftest import make_data

ONE_DAY = [
    ("shift", "2026-11-23 08:00", "2026-11-23 17:00"),    # 9 h
    ("break", "2026-11-23 12:00", "2026-11-23 13:00"),    # 1 h, not work
    ("meeting", "2026-11-23 09:00", "2026-11-23 09:30"),  # inside the shift: not added again
]


def test_working_hours_exclude_breaks():
    table = compute_metrics(make_data(time_rows=ONE_DAY), "week", "agent_id")
    assert table.loc[0, "working_hours"] == pytest.approx(8.0)


def test_sla_pct_on_tiny_example():
    tickets = [
        (1, "2026-11-23 09:00", "2026-11-23 10:00", 30, "good"),  # within 60 min
        (2, "2026-11-23 09:00", "2026-11-23 11:00", 60, "good"),  # exactly 60 = within
        (3, "2026-11-23 09:00", "2026-11-23 12:00", 61, "bad"),   # 1 minute late
        (4, "2026-11-23 09:00", None, None, None),                # no reply yet: not counted
    ]
    row = compute_metrics(make_data(time_rows=ONE_DAY, ticket_rows=tickets), "week", "agent_id").iloc[0]
    assert row["tickets_replied"] == 3
    assert row["replied_within_sla"] == 2
    assert row["sla_pct"] == pytest.approx(2 / 3)
    assert row["csat_pct"] == pytest.approx(2 / 3)
    assert row["tickets_per_hour"] == pytest.approx(3 / 8)
    assert row["backlog_end"] == 1  # ticket 4 is still open at the end of the week


@pytest.mark.parametrize("day, expected", [
    (date(2026, 11, 29), "2026-W48"),  # Sunday still belongs to the week that began on Monday
    (date(2026, 11, 30), "2026-W49"),  # Monday starts a new week
    (date(2026, 12, 31), "2026-W53"),  # 2026 has 53 ISO weeks
    (date(2027, 1, 1), "2026-W53"),    # Jan 1, 2027 is still in ISO year 2026
    (date(2027, 1, 4), "2027-W01"),
])
def test_iso_week_keys(day, expected):
    assert key_for_date(day, "week") == expected


def test_week_bounds_start_monday_and_end_exclusive():
    start, end = period_bounds("2026-W48", "week")
    assert start == pd.Timestamp("2026-11-23") and start.day_name() == "Monday"
    assert end == pd.Timestamp("2026-11-30")  # exclusive: Monday of the next week
    assert previous_period("2026-W01", "week") == "2025-W52"
    assert previous_period("2026-01", "month") == "2025-12"


def test_entry_on_sunday_night_counts_in_that_week():
    late = [("shift", "2026-11-29 23:00", "2026-11-29 23:30")]
    table = compute_metrics(make_data(time_rows=ONE_DAY + late), "week", "agent_id")
    assert table.loc[table["period"] == "2026-W48", "working_hours"].iloc[0] == pytest.approx(8.5)
