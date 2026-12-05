"""Read the four raw exports and map them to one clean schema.

Every table gets an `agent_id` (from the HR list, matched by email) and a
`team`, so later steps can group by agent or by team the same way.

Clean schema
    agents:  agent_id, name, email, team, start_date, contracted_hours
    time:    agent_id, team, raw_name, name, kind, start, end, hours, via_alias
    tickets: ticket_id, agent_id, team, created_at, solved_at, channel, status,
             priority, first_reply_min, csat, via_alias
    emails:  message_id, agent_id, team, sent_at, ts_format, direction, thread_id, via_alias
"""
from pathlib import Path

import pandas as pd

RAW_DIR = Path("data/raw")
ALIAS_FILE = Path("config/email_aliases.csv")  # old email -> current email, kept by hand

ISO_FORMAT = "%Y-%m-%dT%H:%M:%S"           # 2026-09-07T08:15:32
EMAIL_STYLE_FORMAT = "%a, %d %b %Y %H:%M:%S"  # Mon, 07 Sep 2026 08:15:32


def clean_email(emails):
    """'  Irina.Pavlova@Supportco.Example ' -> 'irina.pavlova@supportco.example'"""
    return emails.str.strip().str.lower()


def load_agents(raw_dir=RAW_DIR):
    hr = pd.read_csv(raw_dir / "agents.csv")
    return pd.DataFrame({
        "agent_id": hr["agent_id"],
        "name": hr["full_name"].str.strip(),
        "email": clean_email(hr["work_email"]),
        "team": hr["team"],
        "start_date": pd.to_datetime(hr["start_date"]),
        "contracted_hours": hr["contracted_hours_per_week"],
    })


def build_email_lookup(agents, alias_file=ALIAS_FILE):
    """Dict email -> agent_id, including old addresses from the alias file."""
    lookup = dict(zip(agents["email"], agents["agent_id"]))
    aliases = {}
    if alias_file.exists():
        alias_table = pd.read_csv(alias_file)
        for old, new in zip(clean_email(alias_table["old_email"]), clean_email(alias_table["new_email"])):
            if new in lookup:
                aliases[old] = lookup[new]
    return lookup, aliases


def add_agent_columns(df, raw_emails, agents, lookup, aliases):
    """Add agent_id, team and name to any table that has an email column."""
    emails = clean_email(raw_emails)
    df["via_alias"] = emails.isin(aliases.keys())  # row used an old address
    df["agent_id"] = emails.map(lookup).fillna(emails.map(aliases))
    # Unknown emails keep agent_id = NaN; checks.py reports them
    info = agents.set_index("agent_id")
    df["team"] = df["agent_id"].map(info["team"])
    df["name"] = df["agent_id"].map(info["name"])
    return df


def load_time_entries(agents, lookup, aliases, raw_dir=RAW_DIR):
    raw = pd.read_csv(raw_dir / "clockify_time_entries.csv", dtype=str)
    time = pd.DataFrame({
        "raw_name": raw["User"],
        "kind": raw["Description"].str.strip().str.lower(),  # shift / break / meeting / training
        "start": pd.to_datetime(raw["Start Date"] + " " + raw["Start Time"], format="%d/%m/%Y %H:%M"),
        # Missing End Time becomes NaT (empty date) instead of crashing
        "end": pd.to_datetime(raw["End Date"] + " " + raw["End Time"], format="%d/%m/%Y %H:%M",
                              errors="coerce"),
    })
    # Hours come from the timestamps, not from the export's Duration column,
    # so fixes to start/end in checks.py are reflected automatically
    time["hours"] = (time["end"] - time["start"]).dt.total_seconds() / 3600
    return add_agent_columns(time, raw["Email"], agents, lookup, aliases)


def load_tickets(agents, lookup, aliases, raw_dir=RAW_DIR):
    raw = pd.read_csv(raw_dir / "helpdesk_tickets.csv", dtype=str)
    tickets = pd.DataFrame({
        "ticket_id": raw["ticket_id"].astype(int),
        "created_at": pd.to_datetime(raw["created_at"], format="%Y-%m-%d %H:%M:%S", errors="coerce"),
        "solved_at": pd.to_datetime(raw["solved_at"], format="%Y-%m-%d %H:%M:%S", errors="coerce"),
        "channel": raw["channel"],
        "status": raw["status"],
        "priority": raw["priority"],
        "first_reply_min": pd.to_numeric(raw["first_reply_time_min"]),
        "csat": raw["satisfaction"],  # "good", "bad" or NaN (not rated)
    })
    return add_agent_columns(tickets, raw["assignee_email"], agents, lookup, aliases)


def parse_mixed_timestamps(values):
    """Parse timestamps that come in two formats. Returns (timestamps, format_name)."""
    iso = pd.to_datetime(values, format=ISO_FORMAT, errors="coerce")
    email_style = pd.to_datetime(values, format=EMAIL_STYLE_FORMAT, errors="coerce")
    timestamps = iso.fillna(email_style)  # use ISO when it worked, else the other format
    fmt = pd.Series("iso", index=values.index)
    fmt[iso.isna() & email_style.notna()] = "email_style"
    fmt[timestamps.isna()] = "unparsed"
    return timestamps, fmt


def load_emails(agents, lookup, aliases, raw_dir=RAW_DIR):
    raw = pd.read_csv(raw_dir / "mailbox_log.csv", dtype=str)
    sent_at, fmt = parse_mixed_timestamps(raw["timestamp"])
    emails = pd.DataFrame({
        "message_id": raw["message_id"],
        "sent_at": sent_at,
        "ts_format": fmt,
        "direction": raw["direction"].str.strip().str.lower(),
        "thread_id": raw["thread_id"],
    })
    return add_agent_columns(emails, raw["agent_address"], agents, lookup, aliases)


def load_all(raw_dir=RAW_DIR, alias_file=ALIAS_FILE):
    """Load every export. Returns a dict of DataFrames: agents, time, tickets, emails."""
    raw_dir = Path(raw_dir)
    agents = load_agents(raw_dir)
    lookup, aliases = build_email_lookup(agents, Path(alias_file))
    return {
        "agents": agents,
        "time": load_time_entries(agents, lookup, aliases, raw_dir),
        "tickets": load_tickets(agents, lookup, aliases, raw_dir),
        "emails": load_emails(agents, lookup, aliases, raw_dir),
    }
