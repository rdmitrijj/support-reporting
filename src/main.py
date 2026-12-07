"""Build every output with one command.

    python -m src.main                          last full week
    python -m src.main --period month           last full month
    python -m src.main --date 2026-11-25        the week that contains this date
    python -m src.main --period month --date 2026-10
    python -m src.main --no-sheets              skip Google Sheets

Steps: load -> data-quality checks -> metrics -> insights -> Excel, CSVs, Google Sheets.
"""
import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

from src import checks, excel_report, insights, load, metrics, sheets_push

OUTPUT_DIR = Path("output")
REPORT_NAME = {"week": "weekly_report", "month": "monthly_report"}


def default_date(freq, today=None):
    """A day inside the last period that has fully ended (last week / last month)."""
    today = today or date.today()
    if freq == "week":
        return today - timedelta(days=today.weekday() + 1)  # Sunday of last week
    return today.replace(day=1) - timedelta(days=1)          # last day of last month


def parse_date(text, freq):
    """'2026-11-25' for a week; '2026-11' or '2026-11-25' for a month."""
    if freq == "month" and len(text) == 7:
        text += "-01"
    return date.fromisoformat(text)  # raises ValueError on a bad date


def tidy(table):
    """Table for CSV / Sheets: no *_chg columns (Looker computes changes itself), 4 decimals."""
    return table[[c for c in table.columns if not c.endswith("_chg")]].round(4)


def run(freq, day, raw_dir=load.RAW_DIR, out_dir=OUTPUT_DIR, push=True):
    """The whole pipeline. Returns the path of the Excel report."""
    period = metrics.key_for_date(day, freq)
    data = load.load_all(raw_dir)

    # Checks first: they fix the data in place (duplicates, overlaps, missing end times)
    start, end = metrics.period_bounds(period, freq)
    quality = checks.run_all_checks(data, start, end)

    weekly_agent = metrics.compute_metrics(data, "week", "agent_id")
    weekly_team = metrics.compute_metrics(data, "week", "team")
    monthly_agent = metrics.compute_metrics(data, "month", "agent_id")
    monthly_team = metrics.compute_metrics(data, "month", "team")
    agent_table, team_table = (weekly_agent, weekly_team) if freq == "week" else (monthly_agent, monthly_team)

    if period not in set(team_table["period"]):
        first, last = team_table["period"].min(), team_table["period"].max()
        raise ValueError(f"No data for {period}. The data covers {first} to {last}: use --date.")

    bullets = insights.build_insights(agent_table, team_table, period, freq)

    out_dir.mkdir(parents=True, exist_ok=True)
    report = excel_report.build_report(out_dir / f"{REPORT_NAME[freq]}_{period}.xlsx", freq, period,
                                       agent_table, team_table, weekly_team, bullets, quality)
    (out_dir / f"insights_{period}.txt").write_text(
        "\n".join(f"- {text}" for text in bullets), encoding="utf-8")

    tables = {
        "weekly_agent": tidy(weekly_agent),
        "weekly_team": tidy(weekly_team),
        "monthly_team": tidy(monthly_team),
        "data_quality": quality,
    }
    for name, table in tables.items():
        table.to_csv(out_dir / f"{name}.csv", index=False)
    if push:
        sheets_push.push_tables(tables)

    print(f"Report for {period}: {report}")
    print(f"Data quality: {(quality['rows_affected'] > 0).sum()} of {len(quality)} checks found something")
    print("Insights:")
    for text in bullets:
        print(f"  - {text}")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build the support team report.")
    parser.add_argument("--period", choices=["week", "month"], default="week")
    parser.add_argument("--date", help="week: any day in it (YYYY-MM-DD); month: YYYY-MM. "
                                       "Default: the last full week/month")
    parser.add_argument("--raw-dir", default=str(load.RAW_DIR), help="folder with the CSV exports")
    parser.add_argument("--out-dir", default=str(OUTPUT_DIR))
    parser.add_argument("--no-sheets", action="store_true", help="do not push to Google Sheets")
    args = parser.parse_args(argv)

    try:
        day = parse_date(args.date, args.period) if args.date else default_date(args.period)
        run(args.period, day, Path(args.raw_dir), Path(args.out_dir), push=not args.no_sheets)
    except FileNotFoundError as error:
        print(f"Error: {error}\nNo exports found. Run: python -m src.generate_data", file=sys.stderr)
        return 1  # exit code 1 -> GitHub Actions marks the run as failed
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
