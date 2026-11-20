/**
 * Yarl PH - Team 18: the 09:00 assignment checkpoint.
 *
 * Reads the five employees' My Work Google Sheets, computes the 09:00
 * assignment QA, and writes it into this spreadsheet's
 * "09-00 Assignment QA" tab. It also appends one immutable snapshot row to
 * "Daily Archive Index" and writes a task-level trace keyed on the stable
 * BP id.
 *
 * WHAT IT NEVER DOES
 *   - it never writes to an employee's My Work sheet (openById + getValues
 *     only);
 *   - it never installs its own trigger (see installTrigger_ at the bottom,
 *     which you run by hand after approval);
 *   - it never overwrites a snapshot already recorded for the same run key;
 *   - it never claims an update happened before the cutoff, because the
 *     source has no per-task timestamp.
 *
 * HOW TO INSTALL
 *   1. Open the spreadsheet -> Extensions -> Apps Script.
 *   2. Add this as a second file (keep team18_sheet_setup.gs).
 *   3. Run `runAssignmentCheckDryRun` first. It writes nothing and logs
 *      what it would write.
 *   4. When the numbers look right, run `runAssignmentCheck`.
 *   5. Only after approval, run `installTrigger_` once.
 *
 * TIME
 *   The spreadsheet time zone must be the configured zone (Asia/Colombo
 *   today); `team18_sheet_setup.gs` sets it from
 *   `team18_checkpoint_config.gs`, which is generated from
 *   `config/team18_pilot.json`. Two different times are kept apart
 *   throughout:
 *     - the LOGICAL CUTOFF, always the configured checkpoint time (09:00)
 *       in that zone on the work date;
 *     - the ACTUAL EXECUTION TIME, whenever Apps Script got round to it.
 *   A time-driven trigger fires within an hour-long window, not on the
 *   minute, so the report is pinned to the cutoff and the execution time is
 *   recorded beside it as evidence.
 */

// The checkpoint configuration, from config/team18_pilot.json via the
// GENERATED team18_checkpoint_config.gs. These four were literals here, and
// a literal in a spreadsheet script is the copy nobody remembers to change:
// the Python checkpoint would move to 09:30 and this one would still pin its
// snapshot to 09:00, with both claiming to be the 09:00 reading.
//
// Calling the function is safe at top level however the editor orders the
// files - Apps Script hoists function declarations across the whole project
// before any file's top-level statement runs.
var TEAM18_CFG = TEAM18_CHECKPOINT_CONFIG_();
var TZ = TEAM18_CFG.tz;
var TEAM_ID = TEAM18_CFG.teamId;
var CUTOFF_HOUR = TEAM18_CFG.cutoffHour;
var CUTOFF_MIN = TEAM18_CFG.cutoffMin;

var TAB_QA = '09-00 Assignment QA';
var TAB_DETAIL = '09-00 Detail';
var TAB_TRACE = '09-00 Task Trace';
var TAB_ARCHIVE = 'Daily Archive Index';
var TAB_AUDIT = '09-00 Run Log';

var HEAD_ROW = 4;
var DATA_ROW = 5;

/**
 * The five sources, read from Script Properties.
 *
 * The sheet ids are NOT in this file on purpose: CLAUDE.md forbids
 * committing spreadsheet ids, and this script lives in the repository.
 * They are held in the script project's own properties instead, which are
 * not version controlled.
 *
 * SET THEM ONCE, before the first run:
 *   Apps Script editor -> Project Settings -> Script Properties -> Add,
 *   or just run `setSources_` below after filling in the ids.
 *
 * Property key is `mywork.<staffId>` and the value is the sheet id.
 *
 * staff_id comes from staging_ai.ph_holder_staff_map, where every row still
 * has confirmed_at NULL (B-07). These are good enough to READ a sheet; they
 * do not authorise any write or notification.
 */
var ROSTER = [
  { staffId: 85,  employee: 'Arudchelvi' },
  { staffId: 122, employee: 'Abinayaa' },
  { staffId: 136, employee: 'Utharsika' },
  { staffId: 325, employee: 'Jathisha' },
  { staffId: 356, employee: 'SATHIYASIVAM YATHUSHAN' }
];

/** Fill these in, run once, then clear them out again and save. */
function setSources_() {
  var ids = {
    85:  '',   // My Work - Arudchelvi
    122: '',   // My Work - Abinayaa
    136: '',   // My Work - Utharsika
    325: '',   // My Work - Jathisha
    356: ''    // My Work - SATHIYASIVAM YATHUSHAN
  };
  var props = PropertiesService.getScriptProperties();
  var set = 0;
  Object.keys(ids).forEach(function (k) {
    if (String(ids[k]).trim()) {
      props.setProperty('mywork.' + k, String(ids[k]).trim());
      set++;
    }
  });
  return 'stored ' + set + ' sheet id(s). Now blank them in setSources_ '
       + 'and save, so they are not left in the script body.';
}

function sources_() {
  var props = PropertiesService.getScriptProperties();
  var missing = [];
  var out = ROSTER.map(function (m) {
    var id = props.getProperty('mywork.' + m.staffId);
    if (!id) { missing.push(m.employee + ' (' + m.staffId + ')'); }
    return { staffId: m.staffId, employee: m.employee, sheetId: id || '' };
  });
  if (missing.length) {
    throw new Error('No sheet id in Script Properties for: '
      + missing.join(', ') + '. Run setSources_ first (see its comment).');
  }
  return out;
}

/** Approved non-working days, ISO yyyy-MM-dd. Add real holidays here. */
var HOLIDAYS = [];

/**
 * The tab leads with a verdict anyone can read without training, then the
 * detail. "New Assignments Today" is NOT countable from the My Work feed -
 * it has no assignment date - so it comes from the database via
 * ASSIGNMENT_FACTS below, and says NOT_VERIFIABLE when that is absent
 * rather than printing a 0 that reads as a measurement.
 */
/** The 09:00 tab answers ONE question. Five columns, nothing else. */
/* The fifteen approved columns of the 09:00 Assignment QA tab, in order.
   'Snapshot At' is when the feeds were READ, not the 09:00 cutoff: a report
   rebuilt at 10:46 must say 10:46. The cutoff is in the tab banner and on the
   detail tab as 'Cutoff At'. Keep this list in step with as_row() in
   04_Build/collector/checks_0900_mywork.py. */
/* The first four columns are frozen: Work Date, Snapshot At, Employee,
   Staff ID stay on screen while the reader scrolls through the rest. */
var QA_FROZEN_COLS = 4;

var QA_HEADERS = [
  'Work Date', 'Snapshot At', 'Employee', 'Staff ID',
  'Total Tasks in Scope', 'New Assignments Today',
  'Open Actionable Tasks', 'Overdue Tasks', 'Completed Rows',
  'Escalated To Them', 'Highest Priority', 'Work on First Task ID',
  'Updates Verified by 09:00', 'Feed Health', 'Assignment QA Result'
];

/** Everything the short tab leaves out, on its own tab. */
var DETAIL_HEADERS = [
  'Work Date', 'Employee', '9am Check', 'What It Means',
  'New By 09:00', 'New After 09:00', 'Open Tasks', 'Overdue',
  'Needs Fixing', 'Feed',
  'Cutoff At', 'Staff ID', 'Total Tasks in Scope',
  'New Assignments Today', 'Blocked Before Delivery',
  'Assignment Evidence', 'Structured Tasks', 'Unstructured Tasks',
  'Notices To Read', "Team Oversight (others' tasks)", 'Completed Rows',
  'Escalated To Them', 'Highest Priority', 'Work on First Task ID',
  'Updates Verified by 09:00', 'No Update / Unknown Timestamp',
  'Assignment QA Result', 'Exact Error / Reason'
];

var NOT_VERIFIABLE = 'NOT_VERIFIABLE';

/**
 * Assignment counts per staff id, from the database.
 *
 * Paste the result of collector/assignment_facts.ASSIGNMENT_COUNTS_SQL for
 * the work date, or leave it empty. Empty means the column reports
 * NOT_VERIFIABLE, which is honest; a 0 would not be.
 *
 * Shape: { '<workDate>': { <staffId>: {newToday, before, after, held} } }
 */
var ASSIGNMENT_FACTS = {};

function assignmentFacts_(workDate, staffId) {
  var day = ASSIGNMENT_FACTS[workDate];
  var f = day ? day[staffId] : null;
  if (!f) {
    return { verified: false, newToday: 0, before: 0, after: 0, held: 0 };
  }
  return { verified: true,
           newToday: f.newToday || 0, before: f.before || 0,
           after: f.after || 0, held: f.held || 0 };
}

/** One glanceable verdict: was this person given work by 09:00? */
function simpleAnswer_(r) {
  if (r.result === 'SOURCE_UNAVAILABLE') {
    if (r.facts.verified && r.facts.newToday > 0) {
      return 'TASK GIVEN BUT UNSEEN (' + r.facts.newToday + ')';
    }
    return 'CANNOT CHECK - feed down';
  }
  if (!r.facts.verified) { return 'NOT CHECKED - no assignment record'; }
  if (r.facts.before > 0) {
    return 'NEW TASK BY 09:00 (' + r.facts.before + ')';
  }
  if (r.openActionable > 0) { return 'NO NEW TASK - has older work'; }
  return 'NO TASK AT ALL';
}

/** One sentence a manager can act on. */
function plainEnglish_(r) {
  if (r.result === 'SOURCE_UNAVAILABLE') {
    if (r.facts.verified && r.facts.newToday > 0) {
      return r.employee + ' was given ' + r.facts.newToday
        + ' new task(s) today but CANNOT SEE them: the feed is down. '
        + 'Fix the feed first.';
    }
    return r.employee + "'s task feed could not be read, so the sheet "
      + 'cannot show what they were given. Fix the feed, not the person.';
  }
  if (!r.facts.verified) {
    return 'The sheet does not record when a task was assigned, so this '
      + 'was not checked. Supply the database counts to answer it.';
  }
  var bits = [];
  if (r.facts.before) {
    bits.push(r.facts.before + ' new task(s) given before 09:00');
  }
  if (r.facts.after) {
    bits.push(r.facts.after + ' more arrived after 09:00');
  }
  if (!r.facts.newToday) { bits.push('no new task today'); }
  bits.push(r.openActionable + ' open (' + r.overdue + ' overdue)');
  if (r.facts.held) {
    bits.push(r.facts.held + ' new task(s) blocked before reaching them');
  }
  return bits.join('; ') + '.';
}

var TRACE_HEADERS = [
  'Work Date', 'Task ID', 'Employee', 'Staff ID', 'Kind', 'Priority', 'Due',
  'Overdue', 'Description', 'Employee Update (col A)', 'Update Read As',
  'Update Time', 'System Status (col I)', 'Note (col J)',
  'Proof Link (col K)', 'Source Sheet ID', 'Source Row'
];

var AUDIT_HEADERS = [
  'Run Key', 'Attempt', 'Started At', 'Finished At', 'Outcome',
  'Employees', 'Tasks', 'Feeds Unavailable', 'Detail'
];

var ARCHIVE_HEADERS = [
  'Run Key', 'Work Date', 'Checkpoint', 'Generated At', 'Tasks', 'Updates',
  'People', 'Status', 'Notes'
];

var AS_OF_NOT_VERIFIABLE = 'AS_OF_TIME_NOT_VERIFIABLE';

// ---------------------------------------------------------------------------
// Entry points
// ---------------------------------------------------------------------------

function runAssignmentCheck() { return execute_(false); }

function runAssignmentCheckDryRun() { return execute_(true); }

/** Re-run a past work date, e.g. rebuildFor_('2026-11-16'). */
function rebuildFor_(isoDate) { return execute_(false, isoDate); }

function execute_(dryRun, isoDateOpt) {
  var startedAt = new Date();
  var ss = SpreadsheetApp.getActive();
  if (ss.getSpreadsheetTimeZone() !== TZ) { ss.setSpreadsheetTimeZone(TZ); }

  var workDate = isoDateOpt || logicalWorkDate_(startedAt);
  var runKey = workDate + ':ASSIGNMENT_0900:T' + TEAM_ID;
  var cutoff = cutoffFor_(workDate);

  if (!isWorkingDay_(workDate)) {
    return finish_(dryRun, runKey, startedAt, 'SKIPPED_NOT_WORKDAY',
                   workDate + ' is not an approved working day', null);
  }

  // Duplicate prevention. A second run on the same key refreshes the QA tab
  // but must not append a second archive or audit snapshot.
  var alreadyArchived = hasArchiveRow_(ss, runKey);

  var lock = LockService.getDocumentLock();
  if (!lock.tryLock(30000)) {
    return finish_(dryRun, runKey, startedAt, 'FAILED',
                   'another run holds the document lock', null);
  }

  try {
    var results = [];
    var failures = 0;
    var srcs = sources_();
    for (var i = 0; i < srcs.length; i++) {
      var r = readWithRetry_(srcs[i], 3);
      if (r.feedHealth !== 'OK') { failures++; }
      results.push(r);
    }
    results.sort(function (a, b) { return a.staffId - b.staffId; });

    var snapshotAt = Utilities.formatDate(cutoff, TZ, "yyyy-MM-dd'T'HH:mm:ssXXX");
    // When this run actually read the feeds. Equal to the cutoff only for a
    // run that happens at 09:00; later for anything rebuilt afterwards.
    var readAt = Utilities.formatDate(startedAt, TZ, "yyyy-MM-dd'T'HH:mm:ssXXX");
    var qaRows = [];
    var detailRows = [];
    var traceRows = [];
    var totalTasks = 0;
    for (var j = 0; j < results.length; j++) {
      var res = results[j];
      qaRows.push(qaRow_(res, workDate, readAt));
      detailRows.push(detailRow_(res, workDate, snapshotAt));
      totalTasks += res.tasksInScope;
      for (var k = 0; k < res.rows.length; k++) {
        traceRows.push(traceRow_(res.rows[k], workDate));
      }
    }

    if (dryRun) {
      Logger.log('DRY RUN ' + runKey);
      Logger.log(qaRows.map(function (r) { return r.join(' | '); }).join('\n'));
      return finish_(true, runKey, startedAt, 'OK',
                     'dry run: nothing written', {
                       employees: results.length, tasks: totalTasks,
                       failures: failures, qaRows: qaRows
                     });
    }

    // Work Date, Snapshot At, Employee, Staff ID stay in view when the
    // reader scrolls right through the other eleven columns.
    writeBlock_(ss, TAB_QA, QA_HEADERS, qaRows, workDate, snapshotAt,
                QA_FROZEN_COLS);
    writeBlock_(ss, TAB_DETAIL, DETAIL_HEADERS, detailRows, workDate,
                snapshotAt);
    writeBlock_(ss, TAB_TRACE, TRACE_HEADERS, traceRows, workDate, snapshotAt);

    if (!alreadyArchived) {
      appendRow_(ss, TAB_ARCHIVE, ARCHIVE_HEADERS, [
        runKey, workDate, 'ASSIGNMENT_0900',
        Utilities.formatDate(startedAt, TZ, 'yyyy-MM-dd HH:mm'),
        totalTasks, countUpdates_(results), results.length, 'OK',
        failures + ' feed(s) unavailable'
      ]);
    }

    return finish_(false, runKey, startedAt, 'OK',
                   alreadyArchived
                     ? 'refreshed; archive row already existed for this key'
                     : 'written and archived',
                   { employees: results.length, tasks: totalTasks,
                     failures: failures, qaRows: qaRows });
  } catch (err) {
    return finish_(dryRun, runKey, startedAt, 'FAILED',
                   String(err && err.message ? err.message : err), null);
  } finally {
    lock.releaseLock();
  }
}

function finish_(dryRun, runKey, startedAt, outcome, detail, stats) {
  var finishedAt = new Date();
  var ss = SpreadsheetApp.getActive();
  if (!dryRun) {
    var attempt = countAudit_(ss, runKey) + 1;
    appendRow_(ss, TAB_AUDIT, AUDIT_HEADERS, [
      runKey, attempt,
      Utilities.formatDate(startedAt, TZ, 'yyyy-MM-dd HH:mm:ss'),
      Utilities.formatDate(finishedAt, TZ, 'yyyy-MM-dd HH:mm:ss'),
      outcome,
      stats ? stats.employees : '', stats ? stats.tasks : '',
      stats ? stats.failures : '', detail
    ]);
  }
  var msg = runKey + ' -> ' + outcome + ' (' + detail + ')';
  Logger.log(msg);
  return msg;
}

// ---------------------------------------------------------------------------
// Time
// ---------------------------------------------------------------------------

/**
 * The work date this run belongs to.
 *
 * Before 12:00 the run is the morning checkpoint for today. From 12:00 it
 * is a late or manual re-run and still belongs to today. A weekend run
 * belongs to the day it fell on and is then skipped, rather than being
 * silently relabelled as Friday.
 */
function logicalWorkDate_(now) {
  return Utilities.formatDate(now, TZ, 'yyyy-MM-dd');
}

/** `09:00` from the configured hour and minute, for messages and labels. */
function cutoffLabel_() {
  return pad2_(CUTOFF_HOUR) + ':' + pad2_(CUTOFF_MIN);
}

/** `9` -> `09`. */
function pad2_(n) {
  return (n < 10 ? '0' : '') + n;
}

function cutoffFor_(isoDate) {
  var p = isoDate.split('-');
  // Build the date in the sheet's zone by formatting a wall-clock string.
  return new Date(Utilities.formatDate(
    new Date(Number(p[0]), Number(p[1]) - 1, Number(p[2]),
             CUTOFF_HOUR, CUTOFF_MIN, 0), TZ, "yyyy/MM/dd HH:mm:ss"));
}

function isWorkingDay_(isoDate) {
  if (HOLIDAYS.indexOf(isoDate) !== -1) { return false; }
  var p = isoDate.split('-');
  var d = new Date(Number(p[0]), Number(p[1]) - 1, Number(p[2]));
  var dow = d.getDay();            // 0 Sun .. 6 Sat
  return dow >= 1 && dow <= 5;
}

// ---------------------------------------------------------------------------
// Reading an employee's My Work sheet
// ---------------------------------------------------------------------------

function readWithRetry_(source, attempts) {
  var last = null;
  for (var i = 1; i <= attempts; i++) {
    try {
      var r = readMyWork_(source);
      if (r.feedHealth === 'OK' || i === attempts) { return r; }
      last = r;
      Utilities.sleep(1500 * i);
    } catch (err) {
      last = emptyResult_(source, 'ERROR',
                          'could not open the sheet: ' +
                          String(err && err.message ? err.message : err));
      Utilities.sleep(1500 * i);
    }
  }
  return last;
}

function emptyResult_(source, health, detail) {
  return {
    staffId: source.staffId, employee: source.employee,
    sheetId: source.sheetId, feedHealth: health, detail: detail,
    result: 'SOURCE_UNAVAILABLE',
    reason: detail + ' Nothing can be concluded about this person\'s ' +
            'assignments from this source.',
    tasksInScope: 0, newToday: 0, openActionable: 0, overdue: 0,
    structured: 0, unstructured: 0, notices: 0, completed: 0, escalated: 0,
    highestPriority: '', workFirst: '', updatesVerified: 0, noUpdate: 0,
    withUpdate: 0, rows: []
  };
}

function readMyWork_(source) {
  var sh = SpreadsheetApp.openById(source.sheetId).getSheets()[0];
  var values = sh.getDataRange().getValues();

  var hdrIdx = findHeader_(values);
  if (hdrIdx === -1) {
    var flat = values.slice(0, 8).map(function (r) {
      return r.join(' ');
    }).join(' ');
    if (/loading|#n\/?a|#ref|#error/i.test(flat)) {
      return emptyResult_(source, 'LOADING',
        'the feed is still rendering: the sheet shows "Loading..." and no ' +
        'task table. This is a source fault, not a finding about the ' +
        'employee.');
    }
    return emptyResult_(source, 'EMPTY',
      'no task table found in ' + values.length + ' rows.');
  }

  var cols = columnMap_(values[hdrIdx]);
  var required = ['aUpdate', 'cRef', 'jNote', 'kProof'];
  for (var i = 0; i < required.length; i++) {
    if (cols[required[i]] === undefined) {
      return emptyResult_(source, 'LAYOUT_CHANGED',
        'the sheet no longer has the ' + required[i] + ' column. Refusing ' +
        'to read it rather than guess which column is which.');
    }
  }

  var rows = [];
  for (var r = hdrIdx + 1; r < values.length; r++) {
    var ref = String(cell_(values[r], cols.cRef)).trim();
    if (!/^BP-\d+$/i.test(ref)) { continue; }
    var colour = String(cell_(values[r], cols.dColour)).trim();
    var kind = classifyKind_(colour);
    var when = String(cell_(values[r], cols.hWhen)).trim();
    var due = classifyDue_(when);
    var rawA = String(cell_(values[r], cols.aUpdate)).trim();
    rows.push({
      bpRef: ref.toUpperCase(),
      staffId: source.staffId,
      employee: source.employee,
      sheetId: source.sheetId,
      rowNumber: r + 1,
      kind: kind.kind,
      priority: kind.code,
      priorityRaw: colour,
      description: String(cell_(values[r], cols.fWhat)).trim(),
      whenRaw: when,
      dueLabel: due.label,
      overdue: due.overdue,
      systemStatus: String(cell_(values[r], cols.iStatus)).trim(),
      updateRaw: rawA,
      updateRead: classifyUpdate_(rawA),
      note: String(cell_(values[r], cols.jNote)).trim(),
      proof: String(cell_(values[r], cols.kProof)).trim(),
      sourceLabel: String(cell_(values[r], cols.eSource)).trim(),
      // Column E is headed "No" but carries where the row came from. A
      // sub-team lead's feed includes their members' tasks to approve,
      // marked "your team's tasks to check". Those belong to the member in
      // the database, so they are not the lead's own work.
      teamOversight: /team/i.test(
        String(cell_(values[r], cols.eSource)).trim()),
      actionable: (kind.kind === 'TASK' || kind.kind === 'ESCALATED')
        && !/team/i.test(String(cell_(values[r], cols.eSource)).trim())
    });
  }

  if (!rows.length) {
    return emptyResult_(source, 'EMPTY',
      'the task table is present but holds no BP rows.');
  }
  return summarise_(source, rows);
}

function findHeader_(values) {
  for (var i = 0; i < Math.min(values.length, 20); i++) {
    var joined = values[i].join(' ').toUpperCase();
    if (joined.indexOf('MY UPDATE') !== -1 && /\bREF\b/.test(joined)) {
      return i;
    }
  }
  return -1;
}

function columnMap_(header) {
  var want = {
    aUpdate: /MY UPDATE/i, bRefreshed: /^\s*Updated\s*$/i, cRef: /^\s*Ref\s*$/i,
    dColour: /^\s*Colour\s*$/i, eSource: /^\s*No\s*$/i,
    fWhat: /What to do/i, hWhen: /^\s*When\s*$/i,
    iStatus: /^\s*Status\s*$/i, jNote: /MY NOTE/i, kProof: /PROOF/i
  };
  var out = {};
  Object.keys(want).forEach(function (key) {
    for (var j = 0; j < header.length; j++) {
      if (want[key].test(String(header[j]).trim())) { out[key] = j; break; }
    }
  });
  return out;
}

function cell_(row, idx) {
  return (idx === undefined || idx >= row.length) ? '' : row[idx];
}

/**
 * Column D is the row KIND, not a priority column. Verified against all 137
 * live rows on 2026-11-16. Reading "NOTICE" as a task with a missing
 * priority marked 39 real rows unstructured, which would have been a false
 * finding against four real people.
 */
function classifyKind_(colour) {
  if (!colour) { return { kind: 'UNKNOWN', code: '' }; }
  if (/BLUE|COMPLETED/i.test(colour))        { return { kind: 'COMPLETED', code: '' }; }
  if (/NOTICE/i.test(colour))                { return { kind: 'NOTICE', code: '' }; }
  if (/ESCALATED/i.test(colour))             { return { kind: 'ESCALATED', code: '' }; }
  if (/LIGHT RED|AFTER RED/i.test(colour))   { return { kind: 'TASK', code: 'P0' }; }
  if (/AMBER|DUE SOON/i.test(colour))        { return { kind: 'TASK', code: 'P1' }; }
  if (/YELLOW|NEEDS TO BE DONE/i.test(colour)) { return { kind: 'TASK', code: 'P2' }; }
  if (/GREEN|LOW|LATER/i.test(colour))       { return { kind: 'TASK', code: 'P3' }; }
  return { kind: 'UNKNOWN', code: '' };
}

function classifyDue_(when) {
  if (!when) { return { label: '', overdue: false }; }
  var m = /OVERDUE\s*\(([^)]*)\)/i.exec(when);
  if (m) { return { label: 'OVERDUE (' + m[1].trim() + ')', overdue: true }; }
  if (/\bTODAY\b/i.test(when))      { return { label: 'TODAY', overdue: false }; }
  if (/THIS WEEK/i.test(when))      { return { label: when, overdue: false }; }
  if (/THIS MONTH/i.test(when))     { return { label: 'THIS MONTH', overdue: false }; }
  return { label: when, overdue: false };
}

/** Only column A counts as the employee speaking. */
function classifyUpdate_(raw) {
  if (!raw) { return 'NO_UPDATE'; }
  if (/\bdone\b|\bcompleted?\b|\bfinish(ed)?\b/i.test(raw)) { return 'DONE'; }
  if (/\b\d{1,2}\s*%|\bpartial\b|\bhalf\b/i.test(raw))      { return 'PARTIAL'; }
  if (/\bblocked?\b|\bstuck\b|\bwaiting\b/i.test(raw))      { return 'BLOCKED'; }
  if (/\bstarted\b|\bin\s*progress\b|\bworking\b/i.test(raw)) { return 'STARTED'; }
  if (/\bvalidated?\b|\bok\b|\bapproved?\b/i.test(raw))     { return 'VALIDATED'; }
  if (/\bchallenge\b|\breject(ed)?\b|\bnot\s*mine\b/i.test(raw)) { return 'CHALLENGE'; }
  return 'UNREADABLE';
}

var RANK = { P0: 0, P1: 1, P2: 2, P3: 3 };

function summarise_(source, rows) {
  var actionable = rows.filter(function (r) { return r.actionable; });
  var notices = rows.filter(function (r) { return r.kind === 'NOTICE'; });
  var oversight = rows.filter(function (r) { return r.teamOversight; });
  var completed = rows.filter(function (r) { return r.kind === 'COMPLETED'; });
  var escalated = actionable.filter(function (r) { return r.kind === 'ESCALATED'; });
  var overdue = actionable.filter(function (r) { return r.overdue; });
  var unstructured = actionable.filter(function (r) {
    if (!r.description || !r.dueLabel) { return true; }
    return r.kind === 'TASK' && !r.priority;
  });
  var withUpdate = actionable.filter(function (r) {
    return r.updateRead !== 'NO_UPDATE';
  });

  var ordered = actionable.slice().sort(function (a, b) {
    if (a.overdue !== b.overdue) { return a.overdue ? -1 : 1; }
    var ra = RANK[a.priority] === undefined ? 9 : RANK[a.priority];
    var rb = RANK[b.priority] === undefined ? 9 : RANK[b.priority];
    if (ra !== rb) { return ra - rb; }
    if ((a.dueLabel === 'TODAY') !== (b.dueLabel === 'TODAY')) {
      return a.dueLabel === 'TODAY' ? -1 : 1;
    }
    return a.bpRef < b.bpRef ? -1 : 1;
  });
  var highest = '';
  for (var i = 0; i < ordered.length; i++) {
    if (ordered[i].priority) { highest = ordered[i].priority; break; }
  }

  var stamp = withUpdate.length + ' of ' + actionable.length +
    ' rows carry an employee update in column A, but the sheet has no ' +
    'per-task timestamp, so none can be confirmed as made before 09:00 (' +
    AS_OF_NOT_VERIFIABLE + ').';

  var result, reason;
  if (!actionable.length) {
    result = 'NO_ACTIONABLE_WORK';
    reason = 'the feed was readable and listed no actionable task. ' +
             'Recorded, not raised: the 09:00 compliance rule is not ' +
             'approved (Phase 0 Q6).';
  } else if (unstructured.length) {
    result = 'UNSTRUCTURED';
    reason = unstructured.length + ' of ' + actionable.length +
      ' tasks are missing required fields. ' + actionable.length +
      ' open and actionable, ' + overdue.length + ' overdue. ' + stamp;
  } else {
    result = 'ASSIGNED';
    reason = actionable.length + ' open and actionable, ' + overdue.length +
      ' overdue. Work ' + (ordered.length ? ordered[0].bpRef : '-') +
      ' first. ' + stamp;
  }

  return {
    staffId: source.staffId, employee: source.employee,
    sheetId: source.sheetId, feedHealth: 'OK',
    detail: rows.length + ' rows read',
    result: result, reason: reason,
    tasksInScope: actionable.length,
    newToday: 0,                     // the feed carries no assignment date
    openActionable: actionable.length, overdue: overdue.length,
    structured: actionable.length - unstructured.length,
    unstructured: unstructured.length,
    notices: notices.length, completed: completed.length,
    escalated: escalated.length, teamOversight: oversight.length,
    highestPriority: highest,
    workFirst: ordered.length ? ordered[0].bpRef : '',
    updatesVerified: 0,              // never verifiable: see the docstring
    noUpdate: actionable.length,
    withUpdate: withUpdate.length,
    rows: rows
  };
}

function countUpdates_(results) {
  var n = 0;
  for (var i = 0; i < results.length; i++) { n += results[i].withUpdate; }
  return n;
}

// ---------------------------------------------------------------------------
// Writing
// ---------------------------------------------------------------------------

/** YES / NO / NOT CHECKED - the only question the short tab answers. */
function givenBy9am_(r) {
  if (!r.facts.verified) { return 'NOT CHECKED'; }
  if (r.facts.before > 0) { return 'YES'; }
  if (r.result === 'SOURCE_UNAVAILABLE' && r.facts.newToday > 0) {
    return 'YES';
  }
  return 'NO';
}

/** One short line, only when it changes what somebody should do. */
function shortNote_(r) {
  if (!r.facts.verified) {
    return 'no assignment record was supplied, so this was not checked';
  }
  if (r.result === 'SOURCE_UNAVAILABLE') {
    return r.facts.newToday > 0
      ? 'but cannot see it - feed is down. Fix the feed first.'
      : 'feed is down, so nothing could be read. Fix the feed.';
  }
  if (r.facts.before > 0) { return ''; }
  var bits = [];
  if (r.openActionable) {
    bits.push(r.openActionable + ' older task(s) still open');
  }
  if (r.facts.held) {
    bits.push(r.facts.held + ' new task(s) blocked before reaching them');
  }
  return bits.join('; ');
}

function qaRow_(r, workDate, readAt) {
  r.facts = assignmentFacts_(workDate, r.staffId);
  return [workDate, readAt, r.employee, r.staffId, r.tasksInScope,
          r.facts.verified ? r.facts.newToday : NOT_VERIFIABLE,
          r.openActionable, r.overdue, r.completed, r.escalated,
          r.highestPriority, r.workFirst, r.updatesVerified,
          r.feedHealth, r.result];
}

function detailRow_(r, workDate, snapshotAt) {
  r.facts = assignmentFacts_(workDate, r.staffId);
  return [workDate, r.employee, simpleAnswer_(r), plainEnglish_(r),
          r.facts.verified ? r.facts.before : NOT_VERIFIABLE,
          r.facts.verified ? r.facts.after : NOT_VERIFIABLE,
          r.openActionable, r.overdue, r.unstructured, r.feedHealth,
          snapshotAt, r.staffId, r.tasksInScope,
          r.facts.verified ? r.facts.newToday : NOT_VERIFIABLE,
          r.facts.verified ? r.facts.held : NOT_VERIFIABLE,
          r.facts.verified ? 'VERIFIED' : NOT_VERIFIABLE,
          r.structured, r.unstructured, r.notices, r.teamOversight,
          r.completed, r.escalated, r.highestPriority, r.workFirst,
          r.updatesVerified, r.noUpdate, r.result, r.reason];
}

function traceRow_(t, workDate) {
  return [workDate, t.bpRef, t.employee, t.staffId, t.kind,
          t.priority || '', t.dueLabel || '', t.overdue ? 'yes' : '',
          String(t.description).substring(0, 300), t.updateRaw,
          t.updateRead, AS_OF_NOT_VERIFIABLE, t.systemStatus,
          String(t.note).substring(0, 300), t.proof, t.sheetId,
          t.rowNumber];
}

/**
 * Write a bounded block: banner, header, rows, then blank only the rows a
 * previous run left behind. No sheet is ever cleared, so anything a lead
 * typed outside the block survives.
 */
function writeBlock_(ss, title, headers, rows, workDate, snapshotAt,
                     frozenCols) {
  var sh = ss.getSheetByName(title) || ss.insertSheet(title);
  var width = headers.length;

  sh.getRange(1, 1, 1, width).clearContent();
  sh.getRange(1, 1).setValue(
    'Yarl PH - Team 18 | ' + title + ' | work date ' + workDate +
    ' | cutoff ' + snapshotAt + ' | written ' +
    Utilities.formatDate(new Date(), TZ, 'yyyy-MM-dd HH:mm'));
  sh.getRange(2, 1).setValue(
    'NOT VERIFIED. Read from the employees\' My Work sheets. A source ' +
    'failure is never a finding about an employee. The feed carries no ' +
    'per-task update time, so no update is counted as made before 09:00. ' +
    'No score, PASS or FAIL is issued.');
  sh.getRange(HEAD_ROW, 1, 1, width).setValues([headers])
    .setFontWeight('bold').setBackground('#2F5496').setFontColor('#FFFFFF');

  var lastWritten = Number(
    PropertiesService.getDocumentProperties()
      .getProperty('rows:' + title) || 0);

  if (rows.length) {
    sh.getRange(DATA_ROW, 1, rows.length, width).setValues(rows);
  }
  var extra = lastWritten - rows.length;
  if (extra > 0) {
    sh.getRange(DATA_ROW + rows.length, 1, extra, width).clearContent();
  }
  PropertiesService.getDocumentProperties()
    .setProperty('rows:' + title, String(rows.length));

  sh.setFrozenRows(HEAD_ROW);
  // Keep the identifying columns in view when the reader scrolls right.
  if (frozenCols) { sh.setFrozenColumns(frozenCols); }
  return sh;
}

/** Append one row, never overwriting what is already there. */
function appendRow_(ss, title, headers, row) {
  var sh = ss.getSheetByName(title) || ss.insertSheet(title);
  if (!String(sh.getRange(HEAD_ROW, 1).getValue()).trim()) {
    sh.getRange(1, 1).setValue(
      'Yarl PH - Team 18 | ' + title + ' | APPEND ONLY');
    sh.getRange(HEAD_ROW, 1, 1, headers.length).setValues([headers])
      .setFontWeight('bold').setBackground('#2F5496')
      .setFontColor('#FFFFFF');
    sh.setFrozenRows(HEAD_ROW);
  }
  var last = Math.max(sh.getLastRow(), HEAD_ROW);
  sh.getRange(last + 1, 1, 1, row.length).setValues([row]);
}

function hasArchiveRow_(ss, runKey) {
  var sh = ss.getSheetByName(TAB_ARCHIVE);
  if (!sh || sh.getLastRow() <= HEAD_ROW) { return false; }
  var vals = sh.getRange(DATA_ROW, 1, sh.getLastRow() - HEAD_ROW, 1)
    .getValues();
  for (var i = 0; i < vals.length; i++) {
    if (String(vals[i][0]).trim() === runKey) { return true; }
  }
  return false;
}

function countAudit_(ss, runKey) {
  var sh = ss.getSheetByName(TAB_AUDIT);
  if (!sh || sh.getLastRow() <= HEAD_ROW) { return 0; }
  var vals = sh.getRange(DATA_ROW, 1, sh.getLastRow() - HEAD_ROW, 1)
    .getValues();
  var n = 0;
  for (var i = 0; i < vals.length; i++) {
    if (String(vals[i][0]).trim() === runKey) { n++; }
  }
  return n;
}

// ---------------------------------------------------------------------------
// Trigger - run by hand, only after approval
// ---------------------------------------------------------------------------

/**
 * Install the daily trigger. NOT called by anything; run it yourself once
 * the output has been approved.
 *
 * Apps Script fires a time-driven trigger inside an hour-long window, so
 * this asks for "between 9 and 10" and the report is pinned to the 09:00
 * cutoff regardless of when it actually runs.
 */
function installTrigger_() {
  removeTriggers_();
  ScriptApp.newTrigger('runAssignmentCheck')
    .timeBased().atHour(9).nearMinute(5).everyDays(1)
    .inTimezone(TZ).create();
  return 'Daily trigger installed for ~' + cutoffLabel_() + ' ' + TZ +
         '. The weekend is skipped by isWorkingDay_.';
}

function removeTriggers_() {
  var all = ScriptApp.getProjectTriggers();
  var n = 0;
  for (var i = 0; i < all.length; i++) {
    if (all[i].getHandlerFunction() === 'runAssignmentCheck') {
      ScriptApp.deleteTrigger(all[i]); n++;
    }
  }
  return 'removed ' + n + ' trigger(s)';
}
