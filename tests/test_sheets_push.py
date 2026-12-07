"""Google Sheets push: must skip cleanly without credentials (no network in tests)."""
from datetime import date

import pandas as pd

from src import sheets_push


def test_skips_without_credentials(monkeypatch, tmp_path):
    monkeypatch.delenv("GOOGLE_CREDENTIALS", raising=False)
    monkeypatch.delenv("SHEET_ID", raising=False)
    monkeypatch.chdir(tmp_path)  # an empty folder: no credentials.json / sheet_id.txt
    assert sheets_push.push_tables({"x": pd.DataFrame({"a": [1]})}) == "skipped"


def test_rows_have_no_nan_and_dates_as_text():
    df = pd.DataFrame({"period_start": [date(2026, 11, 23)], "sla_pct": [float("nan")], "n": [5]})
    assert sheets_push.to_rows(df) == [["period_start", "sla_pct", "n"], ["2026-11-23", "", 5]]
