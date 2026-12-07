/**
 * Support reports - Google Apps Script (paste into Extensions -> Apps Script).
 *
 * Adds a menu "Reports -> Refresh summary" that builds a "Summary" tab from the
 * "weekly_team" tab (written by src/sheets_push.py). The Summary uses FORMULAS
 * (SUMIFS and QUERY), not pasted values, so it updates by itself whenever the
 * Python pipeline writes new data. Setup steps: docs/apps_script.md
 */

const SOURCE_TAB = 'weekly_team';
const SUMMARY_TAB = 'Summary';

/** Runs automatically when the spreadsheet is opened: adds the custom menu. */
function onOpen() {
  SpreadsheetApp.getUi()
    .createMenu('Reports')
    .addItem('Refresh summary', 'refreshSummary')
    .addToUi();
}

/** 1 -> A, 2 -> B, ... 27 -> AA */
function columnLetter_(number) {
  let letters = '';
  while (number > 0) {
    const rest = (number - 1) % 26;
    letters = String.fromCharCode(65 + rest) + letters;
    number = Math.floor((number - 1) / 26);
  }
  return letters;
}

/**
 * Find columns by their header name instead of hard-coding letters,
 * so the script keeps working if Python adds or reorders columns.
 * Returns e.g. { team: 'C', working_hours: 'F', ... }
 */
function findColumns_(sheet, names) {
  const headers = sheet.getRange(1, 1, 1, sheet.getLastColumn()).getValues()[0];
  const letters = {};
  names.forEach(function (name) {
    const index = headers.indexOf(name);
    if (index === -1) throw new Error('Column "' + name + '" not found in tab ' + SOURCE_TAB);
    letters[name] = columnLetter_(index + 1);
  });
  return letters;
}

/** Build (or rebuild) the Summary tab. */
function refreshSummary() {
  const spreadsheet = SpreadsheetApp.getActive();
  const source = spreadsheet.getSheetByName(SOURCE_TAB);
  if (!source) throw new Error('Tab "' + SOURCE_TAB + '" not found - run the Python pipeline first.');

  const col = findColumns_(source, ['period_start', 'team', 'working_hours', 'tickets_solved',
    'tickets_replied', 'replied_within_sla', 'csat_good', 'csat_rated', 'backlog_end',
    'sla_pct', 'csat_pct', 'tickets_per_hour']);
  // Whole-column reference like 'weekly_team'!F:F
  const range = function (name) { return "'" + SOURCE_TAB + "'!" + col[name] + ':' + col[name]; };
  // SUMIFS(metric column, week-start column, the week in cell weekCell)
  const sumFor = function (name, weekCell) {
    return 'SUMIFS(' + range(name) + ',' + range('period_start') + ',' + weekCell + ')';
  };

  const summary = spreadsheet.getSheetByName(SUMMARY_TAB) || spreadsheet.insertSheet(SUMMARY_TAB, 0);
  summary.clear();

  summary.getRange('A1').setValue('Support team summary').setFontSize(16).setFontWeight('bold');
  summary.getRange('A2:B3').setValues([['Latest week starts', ''], ['Previous week starts', '']]);
  summary.getRange('B2').setFormula('=MAX(' + range('period_start') + ')');  // newest week in the data
  summary.getRange('B3').setFormula('=B2-7');
  summary.getRange('B2:B3').setNumberFormat('yyyy-mm-dd');

  // KPI block: this week vs previous week, all built with SUMIFS
  const kpis = [
    ['Working hours', sumFor('working_hours', '$B$2'), sumFor('working_hours', '$B$3'), '#,##0'],
    ['Tickets solved', sumFor('tickets_solved', '$B$2'), sumFor('tickets_solved', '$B$3'), '#,##0'],
    // Rates are recalculated from counts (never average percentages)
    ['SLA % (reply <= 60 min)',
      sumFor('replied_within_sla', '$B$2') + '/' + sumFor('tickets_replied', '$B$2'),
      sumFor('replied_within_sla', '$B$3') + '/' + sumFor('tickets_replied', '$B$3'), '0%'],
    ['CSAT %', sumFor('csat_good', '$B$2') + '/' + sumFor('csat_rated', '$B$2'),
      sumFor('csat_good', '$B$3') + '/' + sumFor('csat_rated', '$B$3'), '0%'],
    ['Open backlog', sumFor('backlog_end', '$B$2'), sumFor('backlog_end', '$B$3'), '#,##0'],
  ];
  summary.getRange('A5:D5').setValues([['Metric', 'This week', 'Previous week', 'Change']]).setFontWeight('bold');
  kpis.forEach(function (kpi, i) {
    const row = 6 + i;
    summary.getRange(row, 1).setValue(kpi[0]);
    summary.getRange(row, 2).setFormula('=IFERROR(' + kpi[1] + ',"")');
    summary.getRange(row, 3).setFormula('=IFERROR(' + kpi[2] + ',"")');
    summary.getRange(row, 4).setFormula('=IFERROR(B' + row + '/C' + row + '-1,"")');
    summary.getRange(row, 2, 1, 2).setNumberFormat(kpi[3]);
    summary.getRange(row, 4).setNumberFormat('+0%;-0%;0%');
  });

  // Team table for the latest week with QUERY (like a small SQL query)
  summary.getRange('A12').setValue('By team - latest week').setFontWeight('bold');
  const query = 'select ' + [col.team, col.working_hours, col.tickets_solved, col.tickets_per_hour,
    col.sla_pct, col.csat_pct, col.backlog_end].join(', ') +
    " where " + col.period_start + " = date '\"&TEXT(B2,\"yyyy-mm-dd\")&\"' order by " + col.team +
    " label " + col.team + " 'Team', " + col.working_hours + " 'Hours', " + col.tickets_solved +
    " 'Solved', " + col.tickets_per_hour + " 'Tickets/h', " + col.sla_pct + " 'SLA %', " +
    col.csat_pct + " 'CSAT %', " + col.backlog_end + " 'Backlog'";
  summary.getRange('A13').setFormula('=QUERY(\'' + SOURCE_TAB + '\'!A:Z,"' + query + '",1)');
  summary.getRange('B14:B20').setNumberFormat('#,##0');
  summary.getRange('D14:D20').setNumberFormat('0.00');
  summary.getRange('E14:F20').setNumberFormat('0%');

  summary.getRange('A22').setValue('Built by Apps Script on ' + new Date().toLocaleString() +
    '. Numbers are live formulas over the weekly_team tab.').setFontStyle('italic').setFontColor('#7f7f7f');
  summary.autoResizeColumns(1, 7);
}

/**
 * Run ONCE by hand (select it in the editor and press Run) to rebuild the
 * Summary every Monday between 08:00 and 09:00 (script time zone), after
 * the GitHub Actions job has pushed fresh data at 06:00 UTC.
 */
function createWeeklyTrigger() {
  // Remove old triggers for this function first, so it never runs twice
  ScriptApp.getProjectTriggers().forEach(function (trigger) {
    if (trigger.getHandlerFunction() === 'refreshSummary') ScriptApp.deleteTrigger(trigger);
  });
  ScriptApp.newTrigger('refreshSummary')
    .timeBased()
    .onWeekDay(ScriptApp.WeekDay.MONDAY)
    .atHour(8)
    .create();
}
