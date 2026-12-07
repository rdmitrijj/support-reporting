"""Shared test helpers (pytest loads this file automatically)."""
from datetime import date

import pandas as pd
import pytest

from src import generate_data

END_DATE = date(2026, 12, 4)  # fixed, so the generated data is the same on every run


@pytest.fixture(scope="session")
def raw_dir(tmp_path_factory):
    """Generate the full synthetic dataset once into a temporary folder."""
    folder = tmp_path_factory.mktemp("raw")
    stats = generate_data.generate(END_DATE, folder)
    return folder, stats


def make_data(time_rows=(), ticket_rows=(), email_rows=()):
    """A tiny hand-made dataset with one agent, in the clean schema from load.py."""
    agents = pd.DataFrame({
        "agent_id": ["A001"], "name": ["Test Agent"], "email": ["test@x.example"], "team": ["EN"],
        "start_date": [pd.Timestamp("2020-01-01")], "contracted_hours": [40],
    })
    time = pd.DataFrame(list(time_rows), columns=["kind", "start", "end"])
    time["start"] = pd.to_datetime(time["start"])
    time["end"] = pd.to_datetime(time["end"])
    time["hours"] = (time["end"] - time["start"]).dt.total_seconds() / 3600
    time["agent_id"], time["team"] = "A001", "EN"

    tickets = pd.DataFrame(list(ticket_rows), columns=["ticket_id", "created_at", "solved_at", "first_reply_min", "csat"])
    tickets["created_at"] = pd.to_datetime(tickets["created_at"])
    tickets["solved_at"] = pd.to_datetime(tickets["solved_at"])
    tickets["first_reply_min"] = pd.to_numeric(tickets["first_reply_min"])
    tickets["agent_id"], tickets["team"] = "A001", "EN"

    emails = pd.DataFrame(list(email_rows), columns=["message_id", "sent_at", "direction"])
    emails["sent_at"] = pd.to_datetime(emails["sent_at"])
    emails["agent_id"], emails["team"] = "A001", "EN"
    return {"agents": agents, "time": time, "tickets": tickets, "emails": emails}
