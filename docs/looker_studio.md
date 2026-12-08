# Looker Studio dashboard: click-by-click

Goal: a live dashboard on top of the Google Sheet that `src/sheets_push.py` fills.
No extra code is needed: Looker Studio reads the Sheet directly.

## Live dashboard

https://datastudio.google.com/reporting/86f0619a-8395-4025-99f5-8ec2ce784796

![Looker Studio dashboard](img/dashboard.png)

The Sheet behind it is filled by the GitHub Actions job, which generates fresh demo data on every
run, so these numbers differ from the Excel screenshots in the README.

---

## 1. Connect Python to a Google Sheet (one time)

1. Go to <https://console.cloud.google.com> -> create a project, e.g. `support-reporting`.
2. **APIs & Services -> Library**: enable **Google Sheets API** and **Google Drive API**.
3. **APIs & Services -> Credentials -> Create credentials -> Service account**. Name: `report-bot` -> **Create and close**.
4. Open the service account -> **Keys -> Add key -> Create new key -> JSON**. A file downloads.
   Save it in the project folder as **`credentials.json`**. It is in `.gitignore`, so never commit it.
5. Create an empty Google Sheet (e.g. *Support reporting data*). Copy its ID from the URL:
   `https://docs.google.com/spreadsheets/d/`**`THIS_PART`**`/edit`. Save it in **`sheet_id.txt`** (also git-ignored).
6. In the Sheet: **Share** -> paste the service account email (`report-bot@...iam.gserviceaccount.com`) -> **Editor**.
7. Run `python -m src.main`. The Sheet now has tabs `weekly_agent`, `weekly_team`, `monthly_team`, `data_quality`.
8. For GitHub Actions: repo **Settings -> Secrets and variables -> Actions -> New repository secret**:
   - `GOOGLE_CREDENTIALS` = the full text of `credentials.json`
   - `SHEET_ID` = the ID from step 5

## 2. Create the report and add data

1. Open <https://lookerstudio.google.com> -> **Create -> Report**.
2. Connector **Google Sheets** -> your sheet -> worksheet **`weekly_agent`** -> keep *Use first row as headers* -> **Add**.
3. **Resource -> Manage added data sources -> Edit** (`weekly_agent`). Check the field types:
   - `period_start` -> **Date (YYYYMMDD)**. This makes the date filter work.
   - `period`, `team`, `agent_id`, `name` -> **Text**
   - `utilisation`, `sla_pct`, `csat_pct` -> **Percent**
   - all other numbers -> **Number**, aggregation **Sum**
4. Still in the data source editor, **Add a field** (top left for me) and create these calculated fields.
   Percentages must be recalculated from counts, not averaged:
   - `SLA %` = `SUM(replied_within_sla) / SUM(tickets_replied)` -> type Percent
   - `CSAT %` = `SUM(csat_good) / SUM(csat_rated)` -> type Percent
   - `Utilisation %` = `SUM(working_hours) / SUM(contracted_hours)` -> type Percent
   - `Tickets per hour` = `SUM(tickets_solved) / SUM(working_hours)` -> Number, 2 decimals
   -> **Done**.
5. **Theme and layout** (right panel): choose a simple light theme. Canvas size 1200 x 900.

## 3. Header and filters

1. **Insert -> Text**: "Support team performance". Place it top left, font size 24.
2. **Add a control -> Date range control**. Place it top right. Default date range: **Advanced -> last 4 weeks** (or *Auto* for everything).
3. **Add a control -> Drop-down list**. Control field **`team`**. Place it next to the date control.
4. **Add a control -> Drop-down list**. Control field **`name`** (agent), optional.

All charts on the page follow these filters automatically.

## 4. KPI scorecards (top row)

**Add a chart -> Scorecard**, four times, side by side:

| Scorecard | Metric | Format |
|-----------|--------|--------|
| Working hours | `working_hours` (Sum) | Compact numbers |
| Tickets solved | `tickets_solved` (Sum) | Compact numbers |
| SLA % | `SLA %` (calculated field) | Percent, 0 decimals |
| CSAT % | `CSAT %` (calculated field) | Percent, 0 decimals |

For each scorecard: **Setup -> Date range dimension = `period_start`**. Then
**Comparison date range -> Previous period**. This shows the green/red change arrow.
For SLA % and CSAT %, set the **Style -> Compact numbers** off and **decimal precision 0**.

## 5. Weekly trend line

1. **Add a chart -> Time series**.
2. Dimension: `period_start`. Click the pencil icon -> **Type: ISO Year Week**.
3. Metrics: `working_hours`, `tickets_solved`.
4. **Style**: series 2 -> **Axis: Right**. Show points.
5. Size: two-thirds of the page width, under the scorecards.

## 6. Team comparison bar chart

1. **Add a chart -> Bar chart** (vertical columns).
2. Dimension: `team`. Metrics: `SLA %`, `Tickets per hour`.
3. **Style**: `Tickets per hour` -> Axis: Right. Data labels on.
4. Optional: **Add a reference line** -> Constant value `0.9`, label "SLA target", for `SLA %`.

## 7. Agent table with heatmap

1. **Add a chart -> Table with heatmap**.
2. Dimensions: `name`, `team`.
3. Metrics: `working_hours`, `Utilisation %`, `tickets_solved`, `Tickets per hour`, `median_frt_min` (aggregation: Average), `SLA %`, `CSAT %`, `backlog_end`.
4. Sort: `Tickets per hour`, descending. Rows per page: 25.
5. **Style -> Color**: heatmap on `Tickets per hour`, `SLA %`, `CSAT %`.
   For `median_frt_min`, a lower value is better: set its heatmap colour to reverse,
   or switch it to *Number* with *Conditional formatting* red when > 30.

## 8. Second page (optional): monthly + data quality

1. **Page -> New page**. **Resource -> Add data**: worksheets `monthly_team` and `data_quality`.
2. `monthly_team`: a **Bar chart** with dimension `period`, metric `tickets_solved`, breakdown `team`.
3. `data_quality`: a **Table** with `check`, `rows_affected`, `action`. Managers can then trust the numbers.

## 9. Share

1. **View** (top right) to check that the filters work.
2. **Share -> Manage access -> Anyone with the link can view** (or only the company domain).
3. **Copy link** -> paste it under *Live dashboard* at the top of this file and in the README.
4. Take a screenshot -> `docs/img/dashboard.png`.

Note: a scorecard's comparison is a **relative** change. If SLA goes from 86% to 82%, Looker shows
about -5%, not -4 pp. The Excel report shows rates as a difference in percentage points.

Data freshness: by default Looker Studio caches Sheets data for 15 minutes
(**Resource -> Manage added data sources -> Edit -> Data freshness**). The Monday 06:00 UTC run
is visible well before the team lead opens the dashboard.
