# Data issues injected on purpose

Real exports are never clean. `src/generate_data.py` puts these problems in the
synthetic data so the pipeline has to deal with them. The numbers are for the
run that ends on **2026-12-04** (`python -m src.generate_data --end-date 2026-12-04`).

| # | Problem | Where | How many | Caught by (`src/checks.py`) | What the pipeline does |
|---|---------|-------|----------|-----------------------------|------------------------|
| 1 | Duplicate tickets (export ran over overlapping pages) | helpdesk_tickets.csv | 171 rows (~1%) | `remove_duplicate_tickets` | Keeps 1 row per `ticket_id`, reports how many were removed |
| 2 | Missing End Time (timer never stopped) | clockify_time_entries.csv | 8 shifts | `fill_missing_end_times` | End = start + the agent's usual length for that entry type |
| 3 | Overlapping entries (timer started twice, last 45 min logged twice) | clockify_time_entries.csv | 18 entries | `trim_overlapping_entries` | Trims the overlap so the time is counted once; row is kept |
| 4 | Names with different casing / spaces (`daniel hughes`, `SERGEY KUZNETSOV`, `Anna  Ozola`, ` Kristaps Vitols `) | clockify_time_entries.csv | 572 rows | `check_name_spelling` | Matched by email, never by name; HR spelling used in reports |
| 4b | Emails with capital letters (`Irina.Pavlova@Supportco.Example`) | helpdesk_tickets.csv | 2 agents | `load.clean_email` | Emails are trimmed and lower-cased before matching |
| 5 | One agent changed email (`j.berzins@` -> `janis.berzins@`) in week 7 | all three activity files | 799 rows | `check_old_email_addresses` | `config/email_aliases.csv` maps the old address to the same `agent_id` |
| 6 | One agent joined in week 5 (Maxim Orlov, RU) | agents.csv `start_date` | 1 agent | `metrics.workday_calendar` | Contracted hours only count from the start date, so utilisation is fair |
| 7 | One agent on leave for a week (Laura Collins, week 9 = 2026-W45) | no rows at all that week | 1 agent-week | `check_agents_without_hours` | Agent still appears with 0 hours and is flagged "check leave calendar" |
| 8 | Timestamps in two formats: `2026-09-07T08:15:32` and `Mon, 07 Sep 2026 08:15:32` | mailbox_log.csv | 2,373 rows (~10%) | `check_timestamp_formats` | Parsed with a second format; anything still unreadable is reported |
| 9 | Different date styles between files: `07/09/2026` + `08:15` (Clockify) vs `2026-09-07 08:15:00` (helpdesk) | all files | every row | `load.py` | Each file is parsed with its own explicit format |
| 10 | Different column names for the same thing (`Email`, `assignee_email`, `agent_address`, `work_email`) | all files | every row | `load.py` | Mapped to one clean schema with `agent_id` + `team` |

## Checks that currently find 0 rows (and should)

These run every time so that a future problem in the real exports is not missed:

- **Email not found in HR list**: a new agent was not added to HR, or an alias is missing.
- **Timestamp could not be read**: a third date format appeared.
- **Solved date missing or before created date**: helpdesk data is inconsistent.
- **Activity before HR start date**: wrong start date in the HR list.

## The performance "story" in the data

So that the report has something real to say:

- **Star**: Olivia Bennett (EN) solves about 2.2 tickets per hour with fast replies and high CSAT.
- **Struggling**: Martins Liepins (LV) is slow, often leaves early (~70% of contracted hours) and has lower CSAT.
- **Rising backlog**: from week 8 the RU team gets slightly more tickets every week and takes longer to resolve them.
  Open backlog and first-reply time grow, and SLA % falls.
- Random 2% sick days, so a few other agents dip below 80% in some weeks.
