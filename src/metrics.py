"""Team-performance metrics per agent or per team, per ISO week or calendar month.

One function, compute_metrics(), does both levels: every clean table has an
`agent_id` and a `team` column, so we only change the column we group by.

Metric definitions (also shown in the README):
    working_hours     shift time minus breaks (meetings/training are inside the shift)
    contracted_hours  contracted hours per week / 5, for each workday since the start date
    utilisation       working_hours / contracted_hours
    tickets_solved    tickets with solved_at inside the period
    tickets_per_hour  tickets_solved / working_hours
    median_frt_min    median first reply time of tickets created in the period
    sla_pct           share of replied tickets whose first reply came within 60 minutes
    csat_pct          good ratings / all ratings, for tickets solved in the period
    outbound_emails   emails sent by the agent in the period
    backlog_end       tickets created before the period end and not solved by then
"""
from datetime import datetime, timedelta

import pandas as pd

SLA_MINUTES = 60

# Columns where "change vs previous period" is a % change (counts and hours) ...
PCT_CHANGE_COLUMNS = ["working_hours", "tickets_solved", "tickets_per_hour", "outbound_emails", "backlog_end"]
# ... and where it is a difference in percentage points (rates)
POINT_CHANGE_COLUMNS = ["utilisation", "sla_pct", "csat_pct"]

METRIC_COLUMNS = [
    "contracted_hours", "working_hours", "utilisation", "tickets_solved", "tickets_per_hour",
    "tickets_created", "tickets_replied", "replied_within_sla", "sla_pct", "median_frt_min",
    "csat_good", "csat_rated", "csat_pct", "outbound_emails", "backlog_end",
]


# --- Periods ----------------------------------------------------------------

def period_key(timestamps, freq):
    """Label each timestamp with its period: '2026-W48' (ISO week) or '2026-11' (month)."""
    if freq == "week":
        iso = timestamps.dt.isocalendar()  # ISO year/week: weeks start on Monday
        keys = iso["year"].astype(str) + "-W" + iso["week"].astype(str).str.zfill(2)
    else:
        keys = timestamps.dt.strftime("%Y-%m")
    return keys.where(timestamps.notna())  # no key for missing timestamps


def key_for_date(day, freq):
    """Period key for a single date."""
    return period_key(pd.Series([pd.Timestamp(day)]), freq).iloc[0]


def period_bounds(key, freq):
    """First moment of the period and first moment AFTER it (end is exclusive)."""
    if freq == "week":
        # %G = ISO year, %V = ISO week, %u = weekday (1 = Monday)
        start = pd.Timestamp(datetime.strptime(key + "-1", "%G-W%V-%u"))
        return start, start + pd.Timedelta(days=7)
    start = pd.Timestamp(key + "-01")
    return start, start + pd.DateOffset(months=1)


def previous_period(key, freq):
    start, _ = period_bounds(key, freq)
    return key_for_date(start - timedelta(days=1), freq)


# --- Building blocks --------------------------------------------------------

def safe_divide(numerator, denominator):
    """Division that gives NaN (empty) instead of an error/inf when dividing by 0."""
    return numerator / denominator.where(denominator > 0)


def workday_calendar(agents, first_day, last_day):
    """One row per agent per Monday-Friday they were employed, with contracted hours that day."""
    days = pd.DataFrame({"date": pd.bdate_range(first_day, last_day)})  # business days only
    calendar = agents.merge(days, how="cross")  # every agent x every day
    calendar = calendar[calendar["date"] >= calendar["start_date"]].copy()
    calendar["contracted_daily"] = calendar["contracted_hours"] / 5
    return calendar


def backlog_at_period_ends(tickets, periods, freq, by):
    """Open tickets at the end of each period: created before the end, not solved by then."""
    rows = []
    for period in periods:
        _, end = period_bounds(period, freq)
        is_open = (tickets["created_at"] < end) & (tickets["solved_at"].isna() | (tickets["solved_at"] >= end))
        for group, count in tickets[is_open].groupby(by).size().items():
            rows.append({by: group, "period": period, "backlog_end": count})
    return pd.DataFrame(rows, columns=[by, "period", "backlog_end"])


def add_changes(table, by):
    """Add <metric>_chg columns: change vs the previous period of the same agent/team."""
    table = table.sort_values([by, "period"]).copy()
    for col in PCT_CHANGE_COLUMNS + POINT_CHANGE_COLUMNS:
        previous = table.groupby(by)[col].shift()  # value one period earlier
        if col in PCT_CHANGE_COLUMNS:
            table[col + "_chg"] = safe_divide(table[col] - previous, previous)
        else:
            table[col + "_chg"] = table[col] - previous
    return table


# --- Main function ----------------------------------------------------------

def compute_metrics(data, freq, by):
    """Metrics for every period in the data. freq: 'week'/'month'; by: 'agent_id'/'team'."""
    agents, time, tickets, emails = data["agents"], data["time"], data["tickets"], data["emails"]
    keys = [by, "period"]

    # 1) Skeleton: every agent/team x period with contracted hours. Agents with no
    #    activity (e.g. on leave) still get a row, so nobody disappears from the report.
    calendar = workday_calendar(agents, time["start"].min().normalize(), time["start"].max().normalize())
    calendar["period"] = period_key(calendar["date"], freq)
    table = calendar.groupby(keys, as_index=False).agg(
        agents=("agent_id", "nunique"), contracted_hours=("contracted_daily", "sum"))

    # 2) Working hours = shift hours minus break hours
    time = time.assign(period=period_key(time["start"], freq))
    time["work"] = time["hours"].where(time["kind"] == "shift", 0) - time["hours"].where(time["kind"] == "break", 0)
    hours = time.groupby(keys, as_index=False).agg(working_hours=("work", "sum"))

    # 3) Solved tickets and CSAT, counted in the period the ticket was solved
    solved = tickets[tickets["solved_at"].notna()].copy()
    solved["period"] = period_key(solved["solved_at"], freq)
    solved["csat_good"] = solved["csat"] == "good"
    solved["csat_rated"] = solved["csat"].notna()
    solved_stats = solved.groupby(keys, as_index=False).agg(
        tickets_solved=("ticket_id", "count"), csat_good=("csat_good", "sum"), csat_rated=("csat_rated", "sum"))

    # 4) First reply and SLA, counted in the period the ticket was created
    created = tickets.assign(period=period_key(tickets["created_at"], freq))
    created["replied"] = created["first_reply_min"].notna()
    created["within_sla"] = created["first_reply_min"] <= SLA_MINUTES
    created_stats = created.groupby(keys, as_index=False).agg(
        tickets_created=("ticket_id", "count"), tickets_replied=("replied", "sum"),
        replied_within_sla=("within_sla", "sum"), median_frt_min=("first_reply_min", "median"))

    # 5) Outbound emails
    outbound = emails[emails["direction"] == "outbound"]
    outbound = outbound.assign(period=period_key(outbound["sent_at"], freq))
    email_stats = outbound.groupby(keys, as_index=False).agg(outbound_emails=("message_id", "count"))

    # 6) Open backlog at the end of each period
    backlog = backlog_at_period_ends(tickets, table["period"].unique(), freq, by)

    for part in (hours, solved_stats, created_stats, email_stats, backlog):
        table = table.merge(part, on=keys, how="left")  # left join: keep every skeleton row
    count_columns = ["working_hours", "tickets_solved", "csat_good", "csat_rated", "tickets_created",
                     "tickets_replied", "replied_within_sla", "outbound_emails", "backlog_end"]
    table[count_columns] = table[count_columns].fillna(0)

    # 7) Rates
    table["utilisation"] = safe_divide(table["working_hours"], table["contracted_hours"])
    table["tickets_per_hour"] = safe_divide(table["tickets_solved"], table["working_hours"])
    table["sla_pct"] = safe_divide(table["replied_within_sla"], table["tickets_replied"])
    table["csat_pct"] = safe_divide(table["csat_good"], table["csat_rated"])
    table["period_start"] = table["period"].map(lambda key: period_bounds(key, freq)[0].date())

    table = add_changes(table, by)
    change_columns = [c + "_chg" for c in PCT_CHANGE_COLUMNS + POINT_CHANGE_COLUMNS]
    if by == "agent_id":
        table = table.merge(agents[["agent_id", "name", "team"]], on="agent_id")
        id_columns = ["period", "period_start", "team", "agent_id", "name"]
    else:
        id_columns = ["period", "period_start", "team", "agents"]
    return table[id_columns + METRIC_COLUMNS + change_columns].sort_values(id_columns[:4]).reset_index(drop=True)


def overall_kpis(team_table, period):
    """Company-wide totals for one period, built from the team table."""
    rows = team_table[team_table["period"] == period]
    total = rows[["contracted_hours", "working_hours", "tickets_solved", "tickets_replied",
                  "replied_within_sla", "csat_good", "csat_rated", "backlog_end"]].sum()
    return {
        "working_hours": total["working_hours"],
        "utilisation": total["working_hours"] / total["contracted_hours"] if total["contracted_hours"] else None,
        "tickets_solved": total["tickets_solved"],
        "sla_pct": total["replied_within_sla"] / total["tickets_replied"] if total["tickets_replied"] else None,
        "csat_pct": total["csat_good"] / total["csat_rated"] if total["csat_rated"] else None,
        "backlog_end": total["backlog_end"],
    }
