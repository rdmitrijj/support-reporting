"""Push the tidy tables to Google Sheets (one tab per table).

Looker Studio and the Apps Script summary read from these tabs.

Credentials (a Google service account) are looked up in this order:
    1. environment variables GOOGLE_CREDENTIALS (the JSON key itself) and SHEET_ID
       -> used by GitHub Actions, filled from repository secrets
    2. files credentials.json and sheet_id.txt in the project folder
       -> handy on your own computer; both are git-ignored
If neither is there, the push is skipped with a message instead of crashing.
"""
import json
import os
from datetime import date, datetime
from pathlib import Path

import gspread

CREDENTIALS_FILE = Path("credentials.json")
SHEET_ID_FILE = Path("sheet_id.txt")


def read_config():
    """Return (service-account info dict, sheet id), or None when not configured."""
    creds_text, sheet_id = os.environ.get("GOOGLE_CREDENTIALS"), os.environ.get("SHEET_ID")
    if not creds_text and CREDENTIALS_FILE.exists():
        creds_text = CREDENTIALS_FILE.read_text(encoding="utf-8")
    if not sheet_id and SHEET_ID_FILE.exists():
        sheet_id = SHEET_ID_FILE.read_text(encoding="utf-8")
    if not creds_text or not sheet_id:
        return None
    return json.loads(creds_text), sheet_id.strip()


def to_cell(value):
    """One value -> something Google Sheets accepts (JSON: text, number or empty)."""
    if value is None or value != value:  # None or NaN -> empty cell
        return ""
    if isinstance(value, (date, datetime)):
        return value.isoformat()  # Sheets reads "2026-11-23" as a date (USER_ENTERED)
    if hasattr(value, "item"):
        return value.item()  # numpy int64/float64 -> plain Python number
    return value


def to_rows(df):
    """DataFrame -> list of rows, header first, the shape the Sheets API expects."""
    rows = [list(df.columns)]
    for record in df.itertuples(index=False):
        rows.append([to_cell(value) for value in record])
    return rows


def write_tab(spreadsheet, name, df):
    """Replace the content of one tab (create the tab if it is missing)."""
    rows = to_rows(df)
    try:
        sheet = spreadsheet.worksheet(name)
        sheet.clear()
    except gspread.WorksheetNotFound:
        sheet = spreadsheet.add_worksheet(title=name, rows=len(rows), cols=len(rows[0]))
    # USER_ENTERED = as if typed by hand: dates become dates and numbers become numbers
    sheet.update(values=rows, range_name="A1", value_input_option="USER_ENTERED")


def push_tables(tables):
    """Write every {tab name: DataFrame} to the Sheet. Returns a short status text."""
    config = read_config()
    if config is None:
        print("Google Sheets: skipped (no GOOGLE_CREDENTIALS/SHEET_ID and no "
              "credentials.json/sheet_id.txt; see docs/looker_studio.md)")
        return "skipped"
    info, sheet_id = config
    spreadsheet = gspread.service_account_from_dict(info).open_by_key(sheet_id)
    for name, df in tables.items():
        write_tab(spreadsheet, name, df)
    print(f"Google Sheets: wrote {len(tables)} tabs ({', '.join(tables)}) to {spreadsheet.title}")
    return "pushed"
