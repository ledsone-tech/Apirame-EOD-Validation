/**
 * Yarl PH - Team 18: the 15:00 EOD validation checkpoint.
 *
 * The afternoon counterpart to team18_0900_checkpoint.gs. Add it as a THIRD
 * file in the same Apps Script project: it reuses that file's readers
 * (sources_, readMyWork_, classifyKind_, classifyUpdate_, writeBlock_,
 * appendRow_, isWorkingDay_, cutoffFor_), so install the 09:00 file first.
 *
 * It asks a different question from the morning run, and the two must never
 * be mixed:
 *
 *   09:00  is this person set up to work today?
 *   15:00  what can be evidenced about the work by the cutoff?
 *
 * Rules enforced here, not merely described:
 *
 *   - a DONE claim in column A is a CLAIM. It never becomes verified work,
 *     whatever is in column K. Only an authorised verifier can do that, and
 *     this job is not one.
 *   - PARTIAL, BLOCKED and NOT_DONE without an explanation in column J are
 *     reported as missing their reason, not as refusals to work.
 *   - a feed that cannot be read gives SOURCE_UNAVAILABLE, never
 *     NO_UPDATE. A broken sheet is not a silent employee.
 *   - the My Work feed carries no per-task update timestamp (column B is
 *     the feed refresh, one value for the whole sheet), so nothing is ever
 *     reported as updated before the cutoff. Every row says
 *     AS_OF_TIME_NOT_VERIFIABLE.
 *   - a sub-team lead's "your team's tasks to check" rows belong to the
 *     member, not the lead, and are excluded from the lead's own result.
 *   - no score, no PASS, no FAIL.
 *
 * ENTRY POINTS
 *   runEodCheckDryRun()   logs what it would write, writes nothing
 *   runEodCheck()         writes the tab, trace, archive and audit rows
 *   installEodTrigger_()  run by hand, only after approval
 */

var TAB_EOD = '15-00 EOD Validation';
var TAB_EOD_TRACE = '15-00 Task Trace';
var TAB_EOD_AUDIT = '15-00 Run Log';

// From the GENERATED team18_checkpoint_config.gs - see the note in
// team18_0900_checkpoint.gs. TZ comes from there too: one Apps Script
// project is one global namespace, however many files it holds.
var EOD_HOUR = TEAM18_CHECKPOINT_CONFIG_().eodHour;
var EOD_MIN = TEAM18_CHECKPOINT_CONFIG_().eodMin;

var EOD_HEADERS = [
  'Work Date', 'Cutoff At', 'Employee', 'Staff ID', 'Tasks In Scope',
  'Done Claimed', 'Proof Provided', 'Proof Checked', 'Verified Completed',
  'Partial', 'Blocked', 'Not Done', 'In Progress', 'No Update',
  'Missing Reason', 'Source Unavailable', 'System Closed',
  "Team Oversight (others' tasks)", 'Unresolved Overdue', 'Update Time',
  'Feed Health', 'EOD Decision', 'Exact Error / Reason'
];

var EOD_TRACE_HEADERS = [
  'Work Date', 'Task ID', 'Employee', 'Staff ID', 'Priority', 'Due',
  'Overdue', 'Employee Update (col A)', 'Read As', 'Category', 'Evidence',
  'Reason Given (col J)', 'Proof Link (col K)', 'Update Time',
  'System Status (col I)', 'Source Sheet ID', 'Source Row'
];

// Categories, kept apart on purpose.
var C_DONE = 'DONE_CLAIMED';
var C_PARTIAL = 'PARTIAL';
var C_BLOCKED = 'BLOCKED';
var C_NOT_DONE = 'NOT_DONE';
var C_IN_PROGRESS = 'IN_PROGRESS';
var C_NO_UPDATE = 'NO_UPDATE';
var C_SYSTEM_CLOSED = 'SYSTEM_CLOSED';
var C_SOURCE = 'SOURCE_UNAVAILABLE';

var EV_NONE = 'NONE';
var EV_PROVIDED = 'PROVIDED_NOT_CHECKED';
var EV_CHECKED = 'CHECKED';

// ---------------------------------------------------------------------------

/**
 * The logical EOD cutoff on `isoDate`, in the configured zone.
 *
 * The mirror of `cutoffFor_` in team18_0900_checkpoint.gs, and separated
 * out of `executeEod_` for the same reason: it is the one calculation in
 * this file that a configuration change has to move, so it is the one a
 * test has to be able to call. `pad2_` comes from the 09:00 script - one
 * Apps Script project, one global namespace.
 */
function eodCutoffFor_(isoDate) {
  var p = isoDate.split('-');
  // Build the date in the sheet's zone by formatting a wall-clock string,
  // exactly as the 09:00 script does.
  return new Date(Utilities.formatDate(
    new Date(Number(p[0]), Number(p[1]) - 1, Number(p[2]),
             EOD_HOUR, EOD_MIN, 0), TZ, 'yyyy/MM/dd HH:mm:ss'));
}

/** `15:00` from the configured hour and minute. */
function eodLabel_() {
  return pad2_(EOD_HOUR) + ':' + pad2_(EOD_MIN);
}

function runEodCheck() { return executeEod_(false); }

function runEodCheckDryRun() { return executeEod_(true); }

/** Re-run a past work date, e.g. rebuildEodFor_('2026-11-16'). */
function rebuildEodFor_(isoDate) { return executeEod_(false, isoDate); }

function executeEod_(dryRun, isoDateOpt) {
  var startedAt = new Date();
  var ss = SpreadsheetApp.getActive();
  if (ss.getSpreadsheetTimeZone() !== TZ) { ss.setSpreadsheetTimeZone(TZ); }

  var workDate = isoDateOpt || Utilities.formatDate(startedAt, TZ,
                                                    'yyyy-MM-dd');
  var runKey = workDate + ':EOD_1500:T' + TEAM_ID;

  if (!isWorkingDay_(workDate)) {
    return finishEod_(dryRun, runKey, startedAt, 'SKIPPED_NOT_WORKDAY',
                      workDate + ' is not an approved working day', null);
  }

  // The logical cutoff, never the moment the trigger happened to fire.
  var cutoff = eodCutoffFor_(workDate);
  var cutoffAt = Utilities.formatDate(cutoff, TZ,
                                      "yyyy-MM-dd'T'HH:mm:ssXXX");

  var alreadyArchived = hasArchiveRow_(ss, runKey);
  var lock = LockService.getDocumentLock();
  if (!lock.tryLock(30000)) {
    return finishEod_(dryRun, runKey, startedAt, 'FAILED',
                      'another run holds the document lock', null);
  }

  try {
    var srcs = sources_();
    var results = [];
    var failures = 0;
    for (var i = 0; i < srcs.length; i++) {
      var read = readWithRetry_(srcs[i], 3);
      if (read.feedHealth !== 'OK') { failures++; }
      results.push(eodForEmployee_(read, cutoff));
    }
    results.sort(function (a, b) { return a.staffId - b.staffId; });

    var rows = [], trace = [], totalTasks = 0;
    for (var j = 0; j < results.length; j++) {
      rows.push(eodRow_(results[j], workDate, cutoffAt));
      totalTasks += results[j].tasksInScope;
      for (var k = 0; k < results[j].outcomes.length; k++) {
        trace.push(eodTraceRow_(results[j].outcomes[k], workDate));
      }
    }

    if (dryRun) {
      Logger.log('DRY RUN ' + runKey);
      Logger.log(rows.map(function (r) { return r.join(' | '); }).join('\n'));
      return finishEod_(true, runKey, startedAt, 'OK',
                        'dry run: nothing written',
                        { employees: results.length, tasks: totalTasks,
                          failures: failures });
    }

    writeBlock_(ss, TAB_EOD, EOD_HEADERS, rows, workDate, cutoffAt);
    writeBlock_(ss, TAB_EOD_TRACE, EOD_TRACE_HEADERS, trace, workDate,
                cutoffAt);

    if (!alreadyArchived) {
      appendRow_(ss, TAB_ARCHIVE, ARCHIVE_HEADERS, [
        runKey, workDate, 'EOD_1500',
        Utilities.formatDate(startedAt, TZ, 'yyyy-MM-dd HH:mm'),
        totalTasks, countEodUpdates_(results), results.length, 'OK',
        failures + ' feed(s) unavailable'
      ]);
    }

    return finishEod_(false, runKey, startedAt, 'OK',
                      alreadyArchived
                        ? 'refreshed; archive row already existed'
                        : 'written and archived',
                      { employees: results.length, tasks: totalTasks,
                        failures: failures });
  } catch (err) {
    return finishEod_(dryRun, runKey, startedAt, 'FAILED',
                      String(err && err.message ? err.message : err), null);
  } finally {
    lock.releaseLock();
  }
}

function finishEod_(dryRun, runKey, startedAt, outcome, detail, stats) {
  var finishedAt = new Date();
  if (!dryRun) {
    var ss = SpreadsheetApp.getActive();
    var attempt = countEodAudit_(ss, runKey) + 1;
    appendRow_(ss, TAB_EOD_AUDIT, AUDIT_HEADERS, [
      runKey, attempt,
      Utilities.formatDate(startedAt, TZ, 'yyyy-MM-dd HH:mm:ss'),
      Utilities.formatDate(finishedAt, TZ, 'yyyy-MM-dd HH:mm:ss'),
      outcome, stats ? stats.employees : '', stats ? stats.tasks : '',
      stats ? stats.failures : '', detail
    ]);
  }
  var msg = runKey + ' -> ' + outcome + ' (' + detail + ')';
  Logger.log(msg);
  return msg;
}

function countEodAudit_(ss, runKey) {
  var sh = ss.getSheetByName(TAB_EOD_AUDIT);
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
// The check
// ---------------------------------------------------------------------------

function classifyEvidence_(task, checkedRefs) {
  if (!task.proof) { return EV_NONE; }
  if (checkedRefs && checkedRefs[task.bpRef]) { return EV_CHECKED; }
  return EV_PROVIDED;
}

/** One task's position at the cutoff. Exactly one category. */
function eodOutcome_(task, feedOk) {
  var ev = classifyEvidence_(task, null);
  var base = {
    bpRef: task.bpRef, employee: task.employee, staffId: task.staffId,
    priority: task.priority || '', dueLabel: task.dueLabel || '',
    overdue: !!task.overdue, updateRaw: task.updateRaw,
    readAs: task.updateRead, evidence: ev, note: task.note,
    proof: task.proof, systemStatus: task.systemStatus,
    sheetId: task.sheetId, rowNumber: task.rowNumber,
    missingReason: false, category: C_NO_UPDATE, detail: ''
  };

  if (task.kind === 'COMPLETED') {
    base.category = C_SYSTEM_CLOSED;
    base.detail = 'closed by the system, not credited to the employee';
    return base;
  }

  if (!feedOk && task.updateRead === 'NO_UPDATE') {
    base.category = C_SOURCE;
    base.detail = 'no update could be read because the feed was unavailable';
    return base;
  }

  switch (task.updateRead) {
    case 'DONE':
      base.category = C_DONE;
      base.detail = (ev === EV_NONE)
        ? 'claimed done with no proof link; stays under review and is '
          + 'never credited automatically'
        : 'claimed done with a proof link that has not been independently '
          + 'checked';
      return base;
    case 'PARTIAL':
      base.category = C_PARTIAL;
      base.missingReason = !task.note;
      base.detail = task.note
        ? String(task.note).substring(0, 160)
        : 'reported partial without the required explanation';
      return base;
    case 'BLOCKED':
      base.category = C_BLOCKED;
      base.missingReason = !task.note;
      base.detail = task.note
        ? String(task.note).substring(0, 160)
        : 'reported blocked without saying what is blocking it';
      return base;
    case 'STARTED':
      base.category = C_IN_PROGRESS;
      base.detail = 'reported as still running at the cutoff';
      return base;
    case 'VALIDATED':
      base.category = C_NO_UPDATE;
      base.detail = 'task acknowledged, but no progress reported by the '
                  + 'cutoff';
      return base;
    case 'CHALLENGE':
      base.category = C_NO_UPDATE;
      base.detail = 'the employee challenged this task; a lead needs to '
                  + 'decide. Not a refusal to work.';
      return base;
    case 'UNREADABLE':
      base.category = C_NO_UPDATE;
      base.detail = 'column A says "' + task.updateRaw + '", which is not '
                  + 'one of DONE / 50% / STARTED / BLOCKED';
      return base;
    default:
      base.category = C_NO_UPDATE;
      base.detail = 'no status update found at or before the cutoff. This '
                  + 'is not evidence that no work was done.';
      return base;
  }
}

function eodForEmployee_(read, cutoff) {
  var out = {
    staffId: read.staffId, employee: read.employee, sheetId: read.sheetId,
    feedHealth: read.feedHealth, outcomes: [], tasksInScope: 0,
    counts: {}, missingReason: 0, teamOversight: 0, unresolvedOverdue: 0,
    withUpdate: 0, decision: '', reason: ''
  };
  var cats = [C_DONE, C_PARTIAL, C_BLOCKED, C_NOT_DONE, C_IN_PROGRESS,
              C_NO_UPDATE, C_SYSTEM_CLOSED, C_SOURCE];
  for (var i = 0; i < cats.length; i++) { out.counts[cats[i]] = 0; }
  out.counts.proofProvided = 0;
  out.counts.proofChecked = 0;
  out.counts.verified = 0;

  var feedOk = read.feedHealth === 'OK';

  if (!feedOk) {
    out.decision = 'SOURCE_UNAVAILABLE';
    out.reason = read.detail + ' No conclusion about this person\'s work '
               + 'can be drawn.';
    return out;
  }

  var rows = read.rows || [];
  for (var r = 0; r < rows.length; r++) {
    var t = rows[r];
    if (t.teamOversight) { out.teamOversight++; continue; }
    if (t.kind === 'NOTICE') { continue; }
    if (!t.actionable && t.kind !== 'COMPLETED') { continue; }

    var o = eodOutcome_(t, feedOk);
    out.outcomes.push(o);
    out.counts[o.category] = (out.counts[o.category] || 0) + 1;
    if (o.category !== C_SYSTEM_CLOSED) { out.tasksInScope++; }
    if (o.evidence === EV_PROVIDED) { out.counts.proofProvided++; }
    if (o.evidence === EV_CHECKED) { out.counts.proofChecked++; }
    if (o.missingReason) { out.missingReason++; }
    if (t.updateRead !== 'NO_UPDATE') { out.withUpdate++; }
    if (o.overdue && o.category !== C_SYSTEM_CLOSED
        && o.category !== C_DONE) { out.unresolvedOverdue++; }
  }

  var reasons = [];
  if (out.counts[C_DONE]) {
    reasons.push(out.counts[C_DONE] + ' claimed done without checked proof');
  }
  if (out.counts[C_PARTIAL]) { reasons.push(out.counts[C_PARTIAL] + ' partial'); }
  if (out.counts[C_BLOCKED]) { reasons.push(out.counts[C_BLOCKED] + ' blocked'); }
  if (out.counts[C_NOT_DONE]) { reasons.push(out.counts[C_NOT_DONE] + ' not done'); }
  if (out.missingReason) {
    reasons.push(out.missingReason + ' reported without the required reason');
  }
  if (out.counts[C_IN_PROGRESS]) {
    reasons.push(out.counts[C_IN_PROGRESS] + ' still in progress');
  }
  if (out.counts[C_NO_UPDATE]) {
    reasons.push(out.counts[C_NO_UPDATE] + ' of ' + out.tasksInScope
                 + ' tasks with no update by the cutoff');
  }

  var tail = out.counts[C_SYSTEM_CLOSED]
    ? ' ' + out.counts[C_SYSTEM_CLOSED] + ' closed by the system, not '
      + 'credited.' : '';
  var stamp = ' ' + out.withUpdate + ' of ' + out.tasksInScope
    + ' tasks carry an update in column A, but the sheet has no per-task '
    + 'timestamp, so none can be confirmed as made before 15:00 ('
    + AS_OF_NOT_VERIFIABLE + ').';

  if (!out.tasksInScope) {
    out.decision = 'NO TASK IN SCOPE';
    out.reason = 'no actionable task at the cutoff. This is not the same '
               + 'as no work.' + tail;
  } else if (!reasons.length) {
    out.decision = 'NOTHING TO REVIEW';
    out.reason = 'every task in scope has a readable update and nothing is '
               + 'unresolved. This is not an approval.' + tail + stamp;
  } else if (out.counts[C_NO_UPDATE] === out.tasksInScope) {
    out.decision = 'NO UPDATE FOUND';
    out.reason = reasons.join('; ') + '.' + tail + stamp;
  } else {
    out.decision = 'REVIEW NEEDED';
    out.reason = reasons.join('; ') + '.' + tail + stamp;
  }
  return out;
}

function countEodUpdates_(results) {
  var n = 0;
  for (var i = 0; i < results.length; i++) { n += results[i].withUpdate; }
  return n;
}

function eodRow_(r, workDate, cutoffAt) {
  return [workDate, cutoffAt, r.employee, r.staffId, r.tasksInScope,
          r.counts[C_DONE] || 0, r.counts.proofProvided || 0,
          r.counts.proofChecked || 0, r.counts.verified || 0,
          r.counts[C_PARTIAL] || 0, r.counts[C_BLOCKED] || 0,
          r.counts[C_NOT_DONE] || 0, r.counts[C_IN_PROGRESS] || 0,
          r.counts[C_NO_UPDATE] || 0, r.missingReason,
          r.counts[C_SOURCE] || 0, r.counts[C_SYSTEM_CLOSED] || 0,
          r.teamOversight, r.unresolvedOverdue, AS_OF_NOT_VERIFIABLE,
          r.feedHealth, r.decision, r.reason];
}

function eodTraceRow_(o, workDate) {
  return [workDate, o.bpRef, o.employee, o.staffId, o.priority, o.dueLabel,
          o.overdue ? 'yes' : '', o.updateRaw, o.readAs, o.category,
          o.evidence, String(o.note).substring(0, 300), o.proof,
          AS_OF_NOT_VERIFIABLE, o.systemStatus, o.sheetId, o.rowNumber];
}

// ---------------------------------------------------------------------------
// Trigger - run by hand, only after approval
// ---------------------------------------------------------------------------

/**
 * Apps Script fires a time-driven trigger inside an hour-long window, not
 * on the minute, so this asks for "between 15 and 16" and the report stays
 * pinned to the 15:00 cutoff whenever it actually runs.
 */
function installEodTrigger_() {
  removeEodTriggers_();
  ScriptApp.newTrigger('runEodCheck')
    .timeBased().atHour(15).nearMinute(10).everyDays(1)
    .inTimezone(TZ).create();
  return 'Daily trigger installed for ~' + eodLabel_() + ' ' + TZ
       + '. The weekend is skipped by isWorkingDay_.';
}

function removeEodTriggers_() {
  var all = ScriptApp.getProjectTriggers();
  var n = 0;
  for (var i = 0; i < all.length; i++) {
    if (all[i].getHandlerFunction() === 'runEodCheck') {
      ScriptApp.deleteTrigger(all[i]); n++;
    }
  }
  return 'removed ' + n + ' trigger(s)';
}
