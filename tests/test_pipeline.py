"""End-to-end tests on the full generated dataset."""
import pandas as pd
from openpyxl import load_workbook

from src import checks, excel_report, generate_data, insights, load, metrics

PERIOD = "2026-W48"


def load_and_check(folder):
    data = load.load_all(folder)
    start, end = metrics.period_bounds(PERIOD, "week")
    quality = checks.run_all_checks(data, start, end)
    return data, quality


def test_changed_email_is_one_person(raw_dir):
    folder, _ = raw_dir
    data, _ = load_and_check(folder)
    agent = generate_data.CHANGED_EMAIL
    raw = pd.read_csv(folder / "mailbox_log.csv")
    old_rows = (raw["agent_address"] == generate_data.OLD_EMAIL).sum()
    assert old_rows > 0  # the old address really is in the export
    # Every row from either address maps to the same agent_id
    assert data["emails"]["agent_id"].isna().sum() == 0
    assert data["emails"]["via_alias"].sum() == old_rows
    assert set(data["emails"].loc[data["emails"]["via_alias"], "agent_id"]) == {agent}
    # ... and the agent appears once per week, not twice
    weekly = metrics.compute_metrics(data, "week", "agent_id")
    assert not weekly.duplicated(subset=["agent_id", "period"]).any()


def test_generated_duplicates_removed(raw_dir):
    folder, stats = raw_dir
    raw_rows = len(pd.read_csv(folder / "helpdesk_tickets.csv"))
    data, quality = load_and_check(folder)
    removed = quality.set_index("check").loc["Duplicate ticket rows", "rows_affected"]
    assert removed == stats["duplicate_tickets"]
    assert len(data["tickets"]) == raw_rows - removed
    assert data["tickets"]["ticket_id"].is_unique


def test_no_agent_lost_between_raw_data_and_report(raw_dir, tmp_path):
    folder, _ = raw_dir
    hr_ids = set(pd.read_csv(folder / "agents.csv")["agent_id"])
    data, quality = load_and_check(folder)
    agent_table = metrics.compute_metrics(data, "week", "agent_id")
    team_table = metrics.compute_metrics(data, "week", "team")
    assert set(agent_table.loc[agent_table["period"] == PERIOD, "agent_id"]) == hr_ids

    bullets = insights.build_insights(agent_table, team_table, PERIOD, "week")
    path = excel_report.build_report(tmp_path / "report.xlsx", "week", PERIOD, agent_table,
                                     team_table, team_table, bullets, quality)
    sheet = load_workbook(path)["Agents"]
    names_in_excel = {sheet.cell(row=r, column=1).value for r in range(2, 2 + len(hr_ids))}
    assert names_in_excel == set(data["agents"]["name"])


def test_agent_on_leave_shows_zero_hours_not_missing(raw_dir):
    folder, _ = raw_dir
    data, _ = load_and_check(folder)
    weekly = metrics.compute_metrics(data, "week", "agent_id")
    leave = weekly[weekly["agent_id"] == generate_data.ON_LEAVE]
    assert (leave["working_hours"] == 0).sum() == 1  # exactly one week with 0 hours
    assert len(leave) == 13                          # but still a row for every week
