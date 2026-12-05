"""Data-quality checks.

Each check looks at the loaded data, fixes what it safely can, and returns ONE
result row: which check, which file, how many rows were affected, and what
was done. Nothing is dropped silently: every change shows up in the
"Data quality" sheet and in output/data_quality.csv.

Checks change the `data` dict in place (e.g. data["tickets"] = deduplicated).
"""
import pandas as pd


def result(check, source, rows, action):
    return {"check": check, "source": source, "rows_affected": int(rows), "action": action}


# --- Matching people across files -------------------------------------------

def check_unmatched_emails(data):
    """Rows whose email is not in the HR list or the alias file."""
    unmatched = sum(int(data[name]["agent_id"].isna().sum()) for name in ("time", "tickets", "emails"))
    return result("Email not found in HR list", "all files", unmatched,
                  "Kept, but not counted for any agent - add the address to config/email_aliases.csv")


def check_old_email_addresses(data):
    """Rows that used an agent's previous email (matched through the alias file)."""
    rows = sum(int(data[name]["via_alias"].sum()) for name in ("time", "tickets", "emails"))
    return result("Agent used an old email address", "all files", rows,
                  "Matched to the same agent_id via config/email_aliases.csv")


def check_name_spelling(data):
    """Clockify names typed differently from the HR list (casing, extra spaces)."""
    time = data["time"]
    different = time["raw_name"] != time["name"]
    return result("Name spelled differently from HR list", "clockify_time_entries.csv",
                  (different & time["name"].notna()).sum(),
                  "Matched by email; HR spelling used in reports")


# --- Timestamps -------------------------------------------------------------

def check_timestamp_formats(data):
    emails = data["emails"]
    return result("Timestamp in non-standard format", "mailbox_log.csv",
                  (emails["ts_format"] == "email_style").sum(),
                  "Parsed with a second format ('Mon, 07 Sep 2026 08:15:32')")


def check_unparseable_timestamps(data):
    emails = data["emails"]
    tickets = data["tickets"]
    rows = emails["sent_at"].isna().sum() + tickets["created_at"].isna().sum()
    return result("Timestamp could not be read", "mailbox_log.csv, helpdesk_tickets.csv", rows,
                  "Kept, but left out of time-based metrics")


# --- Tickets ----------------------------------------------------------------

def remove_duplicate_tickets(data):
    """The same ticket_id exported twice: keep the last copy only."""
    tickets = data["tickets"]
    is_duplicate = tickets.duplicated(subset="ticket_id", keep="last")
    data["tickets"] = tickets[~is_duplicate].reset_index(drop=True)
    return result("Duplicate ticket rows", "helpdesk_tickets.csv", is_duplicate.sum(),
                  "Removed extra copies; 1 row kept per ticket_id")


def check_solved_without_date(data):
    tickets = data["tickets"]
    bad = ((tickets["status"] == "solved") & tickets["solved_at"].isna()) | (
        tickets["solved_at"] < tickets["created_at"])
    return result("Solved date missing or before created date", "helpdesk_tickets.csv", bad.sum(),
                  "Flagged for review; kept as is")


# --- Time entries -----------------------------------------------------------

def recompute_hours(time):
    time["hours"] = (time["end"] - time["start"]).dt.total_seconds() / 3600
    return time


def fill_missing_end_times(data):
    """Timer never stopped: use the agent's usual length for that kind of entry."""
    time = data["time"].copy()
    missing = time["end"].isna()
    usual_hours = time.groupby(["agent_id", "kind"])["hours"].transform("median")  # NaN ignored
    usual_minutes = (usual_hours[missing] * 60).round()  # whole minutes, like the export
    time.loc[missing, "end"] = time.loc[missing, "start"] + pd.to_timedelta(usual_minutes, unit="min")
    data["time"] = recompute_hours(time)
    return result("Time entry without End Time", "clockify_time_entries.csv", missing.sum(),
                  "End set to start + the agent's usual length for that entry type")


def trim_overlapping_entries(data):
    """Two entries of the same kind overlap (timer started twice): count the time once."""
    time = data["time"].sort_values(["agent_id", "kind", "start"]).copy()
    # The latest end time seen so far for this agent and kind, BEFORE this row
    latest_end_before = time.groupby(["agent_id", "kind"])["end"].transform(
        lambda ends: ends.cummax().shift())
    overlaps = time["start"] < latest_end_before
    # Move the start forward to where the earlier entry ended (row is kept)
    time.loc[overlaps, "start"] = latest_end_before[overlaps]
    # A fully covered entry would now end before it starts: make it 0 hours
    time["end"] = time[["start", "end"]].max(axis=1)
    data["time"] = recompute_hours(time).sort_index()
    return result("Overlapping time entries", "clockify_time_entries.csv", overlaps.sum(),
                  "Overlap trimmed so the time is counted once (rows kept)")


def check_activity_before_start(data):
    """Activity logged before the agent's start date in the HR list."""
    start = data["agents"].set_index("agent_id")["start_date"]
    time, tickets = data["time"], data["tickets"]
    rows = (time["start"] < time["agent_id"].map(start)).sum() + (
        tickets["created_at"] < tickets["agent_id"].map(start)).sum()
    return result("Activity before HR start date", "clockify_time_entries.csv, helpdesk_tickets.csv",
                  rows, "Flagged for review; kept as is")


def check_agents_without_hours(data, period_start, period_end):
    """Employed agents with no shift logged in the report period (leave? sick?)."""
    agents, time = data["agents"], data["time"]
    in_period = time[(time["start"] >= period_start) & (time["start"] < period_end) & (time["kind"] == "shift")]
    employed = agents[agents["start_date"] < period_end]
    missing = employed[~employed["agent_id"].isin(in_period["agent_id"])]
    names = ", ".join(missing["name"]) or "none"
    return result("Agent with no hours in this period", "clockify_time_entries.csv", len(missing),
                  f"Shown with 0 hours - check leave/sick calendar ({names})")


def run_all_checks(data, period_start, period_end):
    """Run every check in a fixed order. Returns a DataFrame with one row per check."""
    results = [
        check_unmatched_emails(data),
        check_old_email_addresses(data),
        check_name_spelling(data),
        check_timestamp_formats(data),
        check_unparseable_timestamps(data),
        remove_duplicate_tickets(data),
        check_solved_without_date(data),
        fill_missing_end_times(data),      # must run before the overlap check (needs end times)
        trim_overlapping_entries(data),
        check_activity_before_start(data),
        check_agents_without_hours(data, period_start, period_end),
    ]
    return pd.DataFrame(results)
