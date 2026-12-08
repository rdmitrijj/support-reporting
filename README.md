# Support team reporting, automated

I built this project to show how I would automate the weekly report for a customer support team.

Every Monday, someone in a support team usually does the same thing by hand: they download time
logs from Clockify, tickets from the helpdesk and a mailbox log, paste everything into Excel,
fix the mess and build a report for the team lead. It takes hours, and it is easy to make mistakes.

My pipeline does all of that with one command:

```powershell
python -m src.main
```

It reads the exports, cleans them, calculates the metrics, writes a few plain-English insights and
builds an Excel report. It can also push the tables to Google Sheets for a Looker Studio dashboard.
GitHub Actions runs it every Monday (and on the 1st of every month for the monthly report) by itself,
so nobody has to remember.

> **Note:** all data here is fake. I wrote a generator (`src/generate_data.py`) that creates
> 25 agents in 3 teams (EN, RU, LV) over 13 weeks. I put real-life problems into it on purpose,
> so the pipeline has something to clean.

## What the report looks like

**Summary sheet:** KPI cards with the change vs last week, the top insights, and two charts.

![Excel summary sheet](docs/img/excel_summary.png)

**Agents sheet:** one row per agent. In *Tickets/hour*, *Median first reply* and *SLA %*, green or red
means the agent is at least 10% better or worse than the median of their own team. *Utilisation*
below 80% is red. *Utilisation* and *Tickets/hour* are live Excel formulas, so if a team lead fixes
someone's hours, the numbers update.

![Excel agents sheet](docs/img/excel_agents.png)

There is also a **Data quality** sheet that lists every problem the checks found and what was done
about it. I didn't want anything to be deleted or changed without a trace.

### Live dashboard

**Looker Studio:** https://datastudio.google.com/reporting/86f0619a-8395-4025-99f5-8ec2ce784796

![Looker Studio dashboard](docs/img/dashboard.png)

A date range and a team filter at the top, scorecards with the change vs the previous period, hours
and tickets by week, SLA % and tickets per hour by team, and a table of all 25 agents. It reads the
Google Sheet that the GitHub Actions job fills. That job creates fresh demo data on every run, so the
dashboard numbers are not the same as in the Excel screenshots above. How to build it:
[docs/looker_studio.md](docs/looker_studio.md).

## How it works

```mermaid
flowchart LR
    A[Clockify<br>time entries] --> L
    B[Helpdesk<br>tickets] --> L
    C[Mailbox<br>log] --> L
    D[HR list<br>of agents] --> L
    L[load.py<br>one clean schema] --> Q[checks.py<br>11 data-quality checks]
    Q --> M[metrics.py<br>per agent and team,<br>week or month]
    M --> I[insights.py<br>top 5 bullets]
    M --> X[Excel report]
    I --> X
    M --> CSV[CSV files]
    M --> GS[Google Sheets]
    GS --> LS[Looker Studio<br>dashboard]
    GS --> AS[Apps Script<br>Summary tab]
    GH[GitHub Actions<br>every Monday + 1st of month] -. runs .-> L
```

Step by step:

1. **Load** (`src/load.py`). Each export has its own column names and date format. I rename
   everything into one schema and give every row an `agent_id` and a `team`. I match people by
   **email, not by name**, because names are typed by hand and are spelled in different ways.
   When someone changes their email, `config/email_aliases.csv` maps the old address to the same person.
2. **Check and fix** (`src/checks.py`). 11 checks run every time. Each one fixes what is safe to
   fix (for example, removes duplicate tickets) and writes one line about it: what it found, how
   many rows, what it did.
3. **Calculate** (`src/metrics.py`). One function calculates all metrics for agents or for teams,
   by ISO week or by month. Every agent gets a row for every week since their start date, even with
   0 hours, so nobody quietly disappears from the report (for example, someone on leave).
4. **Explain** (`src/insights.py`). Simple if-rules turn the numbers into sentences like
   *"RU team backlog grew 77% week over week"*. Each rule gives a score, and I keep the 5 most important.
   No AI here on purpose: a team lead should be able to see exactly why a sentence is there.
5. **Output** (`src/excel_report.py`, `src/sheets_push.py`). The Excel file with native charts,
   CSVs, and optionally Google Sheets. If there are no Google credentials, that step is skipped
   with a message instead of crashing.

`src/main.py` runs these steps in order. The main function, `run()`, is under 50 lines and the easiest place to start reading.

## Quick start

You need Python 3.13. In PowerShell, in the project folder:

```powershell
python -m venv venv; venv\Scripts\activate     # once: create and turn on a virtual environment
```

Then 3 commands:

```powershell
pip install -r requirements.txt
python -m src.generate_data --end-date 2026-12-04
python -m src.main --date 2026-11-25 --no-sheets
```

Open `output\weekly_report_2026-W48.xlsx`. With these dates you get the same numbers as in the
screenshots.

More options:

```powershell
python -m src.main                         # last full week
python -m src.main --period month          # last full month
python -m src.main --period month --date 2026-10
pytest -q                                  # run the 18 tests
```

What you get in `output\`:

| File | What it is |
|------|------------|
| `weekly_report_<week>.xlsx` / `monthly_report_<month>.xlsx` | The report for the team lead |
| `insights_<period>.txt` | The insight bullets as plain text, easy to paste into Slack or email |
| `weekly_agent.csv`, `weekly_team.csv`, `monthly_team.csv` | Tidy tables, the same ones that go to Google Sheets |
| `data_quality.csv` | What each check found and did |

## Metric definitions

These are the definitions I used. I wrote them down because the same word can mean different
things to different people ("hours" with or without breaks, for example).

| Metric | How I calculate it |
|--------|--------------------|
| **Working hours** | Shift time minus breaks. Meetings and training happen inside the shift, so they are not added again. |
| **Contracted hours** | Contracted hours per week / 5, for each workday since the agent's start date. A new joiner is not punished for weeks before they started. |
| **Utilisation** | Working hours / contracted hours. Below 80% is flagged. |
| **Tickets solved** | Tickets with a solved date inside the period. |
| **Tickets per hour** | Tickets solved / working hours. |
| **Median first reply** | Median minutes to the first reply, for tickets created in the period. I use the median because one ticket that waited all weekend would ruin an average. |
| **SLA %** | Share of replied tickets that got the first reply within 60 minutes. Target: 90%. |
| **CSAT %** | Good ratings / all ratings, for tickets solved in the period. |
| **Outbound emails** | Emails the agent sent in the period. |
| **Open backlog** | Tickets created before the end of the period and not solved by then. |
| **Change vs previous** | Hours and counts: % change. Rates (SLA, CSAT, utilisation): difference in percentage points. |

Weeks are **ISO weeks**: they start on Monday, and a week belongs to the year that has its Thursday.
So 1 January 2027 is in week 2026-W53. There is a test for this.

When I total SLA % or CSAT % for a team or for the whole company, I add up the counts first and
divide once. I never average the percentages, because a small team would count as much as a big one.

## Data problems I had to handle

Real exports are never clean, so I put these problems into the fake data and made the pipeline deal with them:

- **Duplicate tickets**: 171 rows, from an export that ran over overlapping pages. Removed, one row kept per ticket.
- **Timer never stopped**: 8 shifts without an end time. Filled with the agent's usual shift length.
- **Timer started twice**: 18 overlapping entries. Trimmed, so the time is counted only once.
- **Names spelled differently**: `daniel hughes`, `SERGEY KUZNETSOV`, `Anna  Ozola`. Doesn't matter, because I match by email.
- **An agent changed email** in week 7: 799 rows with the old address, mapped to the same person.
- **Two timestamp formats** in the mailbox log: `2026-09-07T08:15:32` and `Mon, 07 Sep 2026 08:15:32`.
- **A new joiner, and an agent on leave for a week**: both still show up correctly in the report.

The full list, with row counts and which check catches each problem, is in
[docs/data_issues.md](docs/data_issues.md).

## Automation

- **GitHub Actions** (`.github/workflows/weekly_report.yml`) runs the tests and builds the report at
  06:00 UTC every Monday (weekly report for last week) and on the 1st of every month (monthly report
  for last month). In Riga that is 08:00 in winter and 09:00 in summer. The Excel file, the insights
  and `data_quality.csv` can be downloaded from the run for 90 days. You can also start it by hand with
  the **Run workflow** button. This is a demo, so the job first generates fake exports that end yesterday;
  with real data it would download them from the tools' APIs.
- **Google Sheets + Looker Studio**: if the secrets `GOOGLE_CREDENTIALS` and `SHEET_ID` are set, the
  tables are pushed to a Google Sheet and the dashboard updates. Setup: [docs/looker_studio.md](docs/looker_studio.md).
- **Apps Script** (`apps_script/summary.gs`): for people who live in Google Sheets. It adds a
  **Reports -> Refresh summary** menu that builds a Summary tab with `SUMIFS` and `QUERY` formulas.
  Setup: [docs/apps_script.md](docs/apps_script.md).

Secrets are never in the code. Locally they go in `credentials.json` and `sheet_id.txt`, which are git-ignored.

## Tests

`pytest -q` runs 18 tests:

- metric definitions on tiny hand-made examples (breaks are not work, a reply at exactly 60 minutes
  is within SLA and 61 is not, ISO week edges)
- the data fixes (duplicates removed exactly once, overlaps counted once, missing end times filled)
- the whole pipeline on generated data (no agent is lost between the HR list and the Excel file,
  the agent who changed email is still one person)
- the Google Sheets step skips cleanly without credentials

## Project structure

```
src/
  generate_data.py   fake exports with problems put in on purpose
  load.py            read the 4 exports into one clean schema
  checks.py          11 data-quality checks
  metrics.py         all metrics, per agent or team, per week or month
  insights.py        rule-based sentences for management
  excel_report.py    the Excel report (charts, formulas, colours)
  sheets_push.py     push tables to Google Sheets
  main.py            runs everything
tests/               pytest tests
apps_script/         Google Apps Script for the Sheets summary
config/              email aliases (old email -> current email)
docs/                data issues, setup guides, screenshots
.github/workflows/   the scheduled GitHub Actions job
```

## What I would do next with real data

- Download the exports straight from the Clockify, Zendesk and Gmail APIs instead of reading CSV files.
- Read leave and sick days from the HR calendar, so a 0-hour week says *why*.
- Send the insights to the team's Slack channel automatically on Monday morning.

## License

MIT, see [LICENSE](LICENSE).
