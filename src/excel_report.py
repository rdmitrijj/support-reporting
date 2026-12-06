"""Build the Excel report a team lead opens on Monday morning.

Sheets
    Summary       KPI cards, insight bullets, 2 native Excel charts, team + trend tables
    Agents        one row per agent: Excel table, filters, formulas, colour rules
    Data quality  what the checks found and what was done about it
"""
from datetime import date

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.filters import AutoFilter, FilterColumn
from openpyxl.worksheet.table import Table, TableStyleInfo

from src.metrics import overall_kpis, period_bounds, previous_period

NAVY = "1F3864"
GREY = "7F7F7F"
GREEN = "1E7B34"
RED = "C00000"
CARD_FILL = PatternFill("solid", fgColor="F2F5FA")
# Conditional-format fills need BOTH colours set: Excel reads bgColor for them
GREEN_FILL = PatternFill("solid", fgColor="C6EFCE", bgColor="C6EFCE")
RED_FILL = PatternFill("solid", fgColor="FFC7CE", bgColor="FFC7CE")
AMBER_FILL = PatternFill("solid", fgColor="FFEB9C", bgColor="FFEB9C")
THIN = Side(style="thin", color="D9D9D9")

# (label, key, number format, is a higher value good?, change shown as % or pp)
KPI_CARDS = [
    ("Working hours", "working_hours", "#,##0", True, "pct"),
    ("Utilisation", "utilisation", "0%", True, "pp"),
    ("Tickets solved", "tickets_solved", "#,##0", True, "pct"),
    ("SLA (reply <= 60 min)", "sla_pct", "0%", True, "pp"),
    ("CSAT", "csat_pct", "0%", True, "pp"),
    ("Open backlog", "backlog_end", "#,##0", False, "pct"),
]


def none_if_nan(value):
    """openpyxl cannot write NaN; an empty cell is what we want instead."""
    return None if value != value else value  # NaN is the only value not equal to itself


def period_title(period, freq):
    start, end = period_bounds(period, freq)
    if freq == "month":
        return start.strftime("%B %Y")
    last_day = end - pd.Timedelta(days=1)
    return f"Week {start.isocalendar().week}, {start.year} ({start:%d %b} - {last_day:%d %b %Y})"


def write_table(ws, top, left, headers, rows, name, formats, style="TableStyleMedium2", filter_buttons=True):
    """Write headers + rows as a real Excel table (banded rows, filter buttons)."""
    for j, header in enumerate(headers):
        ws.cell(row=top, column=left + j, value=header)
    for i, row in enumerate(rows, start=1):
        for j, value in enumerate(row):
            cell = ws.cell(row=top + i, column=left + j, value=none_if_nan(value))
            if headers[j] in formats:
                cell.number_format = formats[headers[j]]
    last_row = top + len(rows)
    ref = f"{get_column_letter(left)}{top}:{get_column_letter(left + len(headers) - 1)}{last_row}"
    table = Table(displayName=name, ref=ref)
    table.tableStyleInfo = TableStyleInfo(name=style, showRowStripes=True)
    if not filter_buttons:  # small summary tables look cleaner without the arrows
        table.autoFilter = AutoFilter(ref=ref, filterColumn=[
            FilterColumn(colId=i, hiddenButton=True) for i in range(len(headers))])
    ws.add_table(table)
    return last_row


def change_text(now, before, kind, good_when_up, label):
    """'▲ 4% vs prev week' plus the colour: green = good news, red = bad news."""
    if now is None or before is None or before == 0:
        return "no previous data", GREY
    if kind == "pct":
        change = (now - before) / before
        text = f"{abs(change):.0%}"
    else:
        change = (now - before) * 100
        text = f"{abs(change):.0f} pp"
    if round(change, 3) == 0:
        return f"= {label}", GREY
    arrow = "▲" if change > 0 else "▼"
    good = (change > 0) == good_when_up
    return f"{arrow} {text} {label}", GREEN if good else RED


def print_on_one_page_wide(ws, pages_tall=0):
    """Landscape, all columns on one page - so 'Print' gives something readable."""
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = pages_tall  # 0 = as many pages tall as needed
    ws.sheet_properties.pageSetUpPr.fitToPage = True


# --- Summary sheet ----------------------------------------------------------

def add_kpi_cards(ws, team_table, period, freq):
    now = overall_kpis(team_table, period)
    before = overall_kpis(team_table, previous_period(period, freq))
    label = f"vs prev {freq}"
    for n, (title, key, fmt, good_when_up, kind) in enumerate(KPI_CARDS):
        col = 2 + n * 2  # each card is 2 columns wide: B:C, D:E, ...
        for row in (4, 5, 6):
            ws.merge_cells(start_row=row, start_column=col, end_row=row, end_column=col + 1)
            for c in (col, col + 1):
                cell = ws.cell(row=row, column=c)
                cell.fill = CARD_FILL
                cell.border = Border(left=THIN if c == col else None, right=THIN if c == col + 1 else None,
                                     top=THIN if row == 4 else None, bottom=THIN if row == 6 else None)
        text, colour = change_text(now[key], before[key], kind, good_when_up, label)
        ws.cell(row=4, column=col, value=title).font = Font(size=9, color=GREY)
        value = ws.cell(row=5, column=col, value=now[key])
        value.number_format = fmt
        value.font = Font(size=20, bold=True, color=NAVY)
        ws.cell(row=6, column=col, value=text).font = Font(size=9, color=colour)
        for row in (4, 5, 6):
            ws.cell(row=row, column=col).alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[5].height = 34


def add_trend_chart(ws, header_row, last_row, anchor):
    """Bars = working hours (left axis), line = tickets solved (right axis)."""
    bars = BarChart()  # no chart title: the heading is in the cell above (avoids overlaps)
    bars.add_data(Reference(ws, min_col=3, min_row=header_row, max_row=last_row), titles_from_data=True)
    bars.set_categories(Reference(ws, min_col=2, min_row=header_row + 1, max_row=last_row))
    bars.y_axis.scaling.min = 0  # start at 0 so small changes don't look dramatic
    bars.y_axis.majorGridlines = None
    bars.series[0].graphicalProperties.solidFill = "8EA9DB"

    line = LineChart()
    line.add_data(Reference(ws, min_col=4, min_row=header_row, max_row=last_row), titles_from_data=True)
    line.y_axis.axId = 200            # a second y-axis ...
    line.y_axis.crosses = "max"       # ... drawn on the right side
    line.y_axis.scaling.min = 0
    line.series[0].graphicalProperties.line.solidFill = NAVY
    line.series[0].graphicalProperties.line.width = 28000  # in EMU, about 2.2 pt

    bars += line
    for axis in (bars.x_axis, bars.y_axis, line.y_axis):
        axis.delete = False  # newer Excel versions hide axes unless this is set
    bars.legend.position = "t"
    bars.width, bars.height = 16, 7.5  # cm
    ws.add_chart(bars, anchor)


def add_sla_chart(ws, header_row, last_row, sla_col, anchor):
    chart = BarChart()
    chart.add_data(Reference(ws, min_col=sla_col, min_row=header_row, max_row=last_row), titles_from_data=True)
    chart.set_categories(Reference(ws, min_col=2, min_row=header_row + 1, max_row=last_row))
    chart.y_axis.scaling.min = 0
    chart.y_axis.scaling.max = 1
    chart.y_axis.numFmt = "0%"
    chart.y_axis.majorGridlines = None
    chart.series[0].graphicalProperties.solidFill = NAVY
    chart.dataLabels = DataLabelList()
    chart.dataLabels.showVal = True        # show only the value ...
    chart.dataLabels.showSerName = False   # ... not the series name
    chart.dataLabels.showCatName = False   # ... or the team name
    chart.dataLabels.showLegendKey = False
    chart.x_axis.delete = False
    chart.y_axis.delete = False
    chart.legend = None
    chart.width, chart.height = 12, 7.5
    ws.add_chart(chart, anchor)


def build_summary(ws, freq, period, team_table, weekly_team_table, insights, quality):
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 2
    for col in range(2, 14):
        ws.column_dimensions[get_column_letter(col)].width = 13

    ws["B1"] = f"Support team report - {period_title(period, freq)}"
    ws["B1"].font = Font(size=18, bold=True, color=NAVY)
    ws["B2"] = (f"Generated {date.today():%d %b %Y} automatically from Clockify, helpdesk and mailbox "
                f"exports. Changes are vs the previous {freq}.")
    ws["B2"].font = Font(size=9, color=GREY)

    add_kpi_cards(ws, team_table, period, freq)

    ws["B8"] = "Key insights"
    ws["B8"].font = Font(size=13, bold=True, color=NAVY)
    for i, text in enumerate(insights):
        row = 9 + i
        ws.merge_cells(start_row=row, start_column=2, end_row=row, end_column=13)
        ws.cell(row=row, column=2, value=f"•  {text}").font = Font(size=11)
    issues = quality[quality["rows_affected"] > 0]
    note_row = 9 + len(insights)
    ws.cell(row=note_row, column=2,
            value=f"Data quality: {len(quality)} automatic checks, {len(issues)} found something to fix "
                  f"- see the 'Data quality' sheet.").font = Font(size=9, italic=True, color=GREY)

    # Team table (also feeds the SLA chart)
    teams = team_table[team_table["period"] == period]
    team_top = 32
    ws.cell(row=team_top - 1, column=2, value="Teams").font = Font(size=13, bold=True, color=NAVY)
    headers = ["Team", "Agents", "Working h", "Utilisation", "Tickets solved", "Tickets/h",
               "SLA %", "CSAT %", "Median reply (min)", "Open backlog", "Backlog vs prev"]
    rows = teams[["team", "agents", "working_hours", "utilisation", "tickets_solved", "tickets_per_hour",
                  "sla_pct", "csat_pct", "median_frt_min", "backlog_end", "backlog_end_chg"]].values.tolist()
    team_last = write_table(ws, team_top, 2, headers, rows, "Teams", {
        "Working h": "#,##0", "Utilisation": "0%", "Tickets solved": "#,##0", "Tickets/h": "0.00", "SLA %": "0%",
        "CSAT %": "0%", "Median reply (min)": "0.0", "Backlog vs prev": "+0%;-0%;0%"},
        filter_buttons=False)

    # Weekly trend table (feeds the trend chart): weeks that ended by the end of this period
    _, period_end = period_bounds(period, freq)
    week_ends = pd.to_datetime(weekly_team_table["period_start"]) + pd.Timedelta(days=7)
    weekly = weekly_team_table[week_ends <= period_end]
    trend = weekly.groupby("period", as_index=False)[["working_hours", "tickets_solved"]].sum().tail(13)
    trend["period"] = trend["period"].str[5:]  # "2026-W48" -> "W48": short labels fit under the chart
    for cell in ws[team_top]:
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    ws.row_dimensions[team_top].height = 30
    trend_top = team_last + 3
    ws.cell(row=trend_top - 1, column=2, value="Weekly trend (all teams)").font = Font(size=13, bold=True, color=NAVY)
    trend_last = write_table(ws, trend_top, 2, ["Week", "Working hours", "Tickets solved"],
                             trend.values.tolist(), "Trend", {"Working hours": "#,##0", "Tickets solved": "#,##0"},
                             filter_buttons=False)

    # Charts sit between the insights and the tables, with headings in the cells above
    ws["B15"] = "Working hours (bars) & tickets solved (line) by week"
    ws["I15"] = "SLA % by team - target 90%"
    for ref in ("B15", "I15"):
        ws[ref].font = Font(size=13, bold=True, color=NAVY)
    add_trend_chart(ws, trend_top, trend_last, "B16")
    add_sla_chart(ws, team_top, team_last, sla_col=8, anchor="I16")

    print_on_one_page_wide(ws, pages_tall=1)  # the whole summary on one page


# --- Agents sheet -----------------------------------------------------------

def team_median_rule(col, last_row, better, worse, higher_is_better=True):
    """Colour a cell green/red when it is 10% better/worse than its team's median.

    MEDIAN(IF(team = this row's team, values)) is the median of the same team only.
    """
    median = f"MEDIAN(IF($B$2:$B${last_row}=$B2,${col}$2:${col}${last_row}))"
    high, low = f"{col}2>=1.1*{median}", f"{col}2<=0.9*{median}"
    good, bad = (high, low) if higher_is_better else (low, high)
    return [FormulaRule(formula=[f"AND(ISNUMBER({col}2),{good})"], fill=better),
            FormulaRule(formula=[f"AND(ISNUMBER({col}2),{bad})"], fill=worse)]


def build_agents(ws, agent_table, period):
    agents = agent_table[agent_table["period"] == period].sort_values(["team", "name"])
    headers = ["Agent", "Team", "Contracted h", "Working h", "Utilisation", "Tickets solved",
               "Tickets/hour", "Median first reply (min)", "SLA %", "CSAT %", "Outbound emails",
               "Open backlog", "Hours vs prev", "Tickets vs prev"]
    rows = []
    for r, (_, a) in enumerate(agents.iterrows(), start=2):  # r = Excel row number
        rows.append([
            a["name"], a["team"], a["contracted_hours"], a["working_hours"],
            f'=IF(C{r}>0,D{r}/C{r},"")',  # live formula: utilisation
            a["tickets_solved"],
            f'=IF(D{r}>0,F{r}/D{r},"")',  # live formula: tickets per working hour
            a["median_frt_min"], a["sla_pct"], a["csat_pct"], a["outbound_emails"],
            a["backlog_end"],
            round(a["working_hours_chg"], 2), round(a["tickets_solved_chg"], 2),  # avoids "-0%"
        ])
    last = write_table(ws, 1, 1, headers, rows, "Agents", {
        "Contracted h": "0.0", "Working h": "0.0", "Utilisation": "0.0%", "Tickets/hour": "0.00",
        "Median first reply (min)": "0.0", "SLA %": "0%", "CSAT %": "0%",
        "Hours vs prev": "+0%;-0%;0%", "Tickets vs prev": "+0%;-0%;0%"})

    rules = ws.conditional_formatting
    for rule in team_median_rule("G", last, GREEN_FILL, RED_FILL):                    # tickets/hour
        rules.add(f"G2:G{last}", rule)
    for rule in team_median_rule("H", last, GREEN_FILL, RED_FILL, higher_is_better=False):  # reply time
        rules.add(f"H2:H{last}", rule)
    for rule in team_median_rule("I", last, GREEN_FILL, RED_FILL):                    # SLA
        rules.add(f"I2:I{last}", rule)
    rules.add(f"E2:E{last}", CellIsRule(operator="lessThan", formula=["0.8"], fill=RED_FILL))

    widths = [20, 9, 14, 13, 13, 11, 13, 14, 9, 10, 12, 10, 12, 12]
    for col, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.row_dimensions[1].height = 32
    for cell in ws[1]:
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    ws.freeze_panes = "B2"  # header row and agent name stay visible when scrolling

    notes = ["How to read the colours:",
             "Green / red = at least 10% better / worse than the agent's own team median.",
             "Utilisation in red = below 80% of contracted hours.",
             "Utilisation and Tickets/hour are Excel formulas: change the hours and they update."]
    for i, text in enumerate(notes):
        ws.cell(row=last + 2 + i, column=1, value=text).font = Font(size=9, italic=True, color=GREY, bold=i == 0)
    print_on_one_page_wide(ws)


# --- Data quality sheet -----------------------------------------------------

def build_quality(ws, quality):
    headers = ["Check", "Source file", "Rows affected", "Action taken"]
    rows = quality[["check", "source", "rows_affected", "action"]].values.tolist()
    last = write_table(ws, 1, 1, headers, rows, "DataQuality", {"Rows affected": "#,##0"},
                       style="TableStyleMedium9")
    ws.conditional_formatting.add(f"C2:C{last}", CellIsRule(operator="greaterThan", formula=["0"], fill=AMBER_FILL))
    for col, width in zip("ABCD", [42, 44, 14, 90]):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"
    print_on_one_page_wide(ws)
    ws.cell(row=last + 2, column=1,
            value="Every check runs automatically. Nothing is deleted silently: each fix is listed here.").font = Font(
        italic=True, color=GREY)


def build_report(path, freq, period, agent_table, team_table, weekly_team_table, insights, quality):
    """Create the workbook and save it to `path`."""
    wb = Workbook()
    summary = wb.active
    summary.title = "Summary"
    build_summary(summary, freq, period, team_table, weekly_team_table, insights, quality)
    build_agents(wb.create_sheet("Agents"), agent_table, period)
    build_quality(wb.create_sheet("Data quality"), quality)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path
