/**
 * GENERATED FILE - DO NOT EDIT.
 *
 * Derived from 09_Documentation/team18_queue_request.gs by
 * automation/generate_team_apps_script.py --team team23.
 *
 * The Team 18 file is the one place these rules live;
 * 06_QA/tests/test_queue_rules_gs_parity.py polices it against
 * collector.queue_rules. A hand-edit here would give Team 23
 * different rules from Team 18 without anything failing, so
 * 06_QA/tests/test_team_apps_script.py regenerates this file and
 * compares.
 *
 * To change a rule: change it in Python first, then
 * 09_Documentation/team18_queue_request.gs, then run this generator.
 *
 * NOT DEPLOYED. Pasting this into Team 23's workbook is a human act and
 * installing a trigger is a separate one.
 *
 * collector.publish_profile has an entry for team23, and
 * config/team23_pilot.json carries 1 publisher entry. The committed
 * file approves NOBODY; a standing approval lives only in
 * ~/.eod_secrets/team23_publishers.json on the PC it was given on, and
 * publish_request_worker.py re-checks that same approval before
 * anything reaches the database.
 */

/**
 * Team 23 — Publish Selected Task, as a REQUEST (Apps Script)
 *
 * A FOURTH file to add to the Apps Script project. Add it; delete nothing.
 *
 * WHAT THIS REPLACES AND WHY
 * team23_queue_publish.gs talks to an HTTPS API. That API is not deployed
 * and should not be: the only database credential available is
 * write-capable on every table, including the one that stores the
 * publisher authorisation itself, so putting it behind a public URL would
 * let anyone with the bearer token approve themselves and publish.
 *
 * So the click and the submission are separated. This file appends a
 * PUBLISH_REQUESTED row to the `Publish Requests` tab. A Python worker on
 * the authorised Windows PC — where the credential already lives — polls
 * that tab, runs the existing validation, authorisation, Prime gate and
 * `source_ref` idempotency chain, calls `staging_ai.fn_task_submit`, and
 * only then writes the real BP Ref and `SYNCED` back.
 *
 * WHAT THIS FILE DOES NOT DO, DELIBERATELY
 *   * it does not say the task was published. A click is a request.
 *     The dialog says PUBLISH_REQUESTED and tells the lead to re-check.
 *   * it never writes Task ID, BP Ref, Sync Status, Current Status or the
 *     O/P formulas. It writes ONE row, on ONE other tab. The queue tab's
 *     own columns stay out of reach exactly as
 *     team23_queue_validation.gs guarantees.
 *   * it holds no credential, no DSN and no URL.
 *   * it contains no validation rules. It calls qvValidateRow_ from
 *     team23_queue_validation.gs, so the rule mirror that
 *     06_QA/tests/test_queue_rules_gs_parity.py polices stays the only
 *     copy. A second copy here is how the two would drift.
 *
 * DUPLICATE PROTECTION, at this layer
 *   An open request (PUBLISH_REQUESTED / PROCESSING / FAILED) for the
 *   same Task ID blocks a second one, so a double-click queues once. That
 *   is a convenience. The load-bearing guard is `source_ref` checked in
 *   `person_board_post` before every submission, which lives in Python
 *   and is not reimplemented here.
 */

var PRQ_TAB = 'Publish Requests';
var PRQ_COLUMNS = ['Request ID', 'Task ID', 'Requested By', 'Requested At',
                   'State', 'Attempts', 'BP Ref', 'Processed At',
                   'Worker Run', 'Detail'];
var PRQ_REQUESTED = 'PUBLISH_REQUESTED';
var PRQ_PROCESSING = 'PROCESSING';
var PRQ_FAILED = 'FAILED';
/** States that mean a request is still in play for its Task ID. */
var PRQ_OPEN = [PRQ_REQUESTED, PRQ_PROCESSING, PRQ_FAILED];
/* Mirrored from collector.publish_requests - keep in step. */
var PRQ_HEARTBEAT_CELL = 'L1';
var PRQ_HEARTBEAT_STALE_SECONDS = 180;


/** The request tab, or a dialog explaining how to create it. */
function prqTab_() {
  var ss = SpreadsheetApp.getActive();
  var sheet = ss.getSheetByName(PRQ_TAB);
  if (!sheet) {
    throw new Error(
      'The "' + PRQ_TAB + '" tab does not exist yet.\n\n' +
      'On the Windows PC, run:\n' +
      '  python automation\\publish_request_worker.py --setup-tab --live\n\n' +
      'Nothing was requested.');
  }
  var lastCol = Math.max(sheet.getLastColumn(), PRQ_COLUMNS.length);
  var header = sheet.getRange(1, 1, 1, lastCol).getValues()[0];
  var index = {};
  for (var i = 0; i < header.length; i++) {
    index[String(header[i]).trim()] = i + 1;
  }
  for (var j = 0; j < PRQ_COLUMNS.length; j++) {
    if (!index[PRQ_COLUMNS[j]]) {
      throw new Error(
        'The "' + PRQ_TAB + '" tab has no "' + PRQ_COLUMNS[j] + '" column.\n' +
        'Refusing to write a row by guessing column positions.\n\n' +
        'Nothing was requested.');
    }
  }
  return { sheet: sheet, index: index, lastCol: lastCol };
}


/** Every request row already on the tab. */
function prqRead_(tab) {
  var last = tab.sheet.getLastRow();
  if (last < 2) { return []; }
  var values = tab.sheet.getRange(2, 1, last - 1, tab.lastCol).getValues();
  var out = [];
  for (var i = 0; i < values.length; i++) {
    var row = values[i];
    var rec = {};
    for (var k = 0; k < PRQ_COLUMNS.length; k++) {
      var name = PRQ_COLUMNS[k];
      rec[name] = String(row[tab.index[name] - 1] || '').trim();
    }
    rec._row = i + 2;
    var any = false;
    for (var n = 0; n < PRQ_COLUMNS.length; n++) {
      if (rec[PRQ_COLUMNS[n]]) { any = true; break; }
    }
    if (any) { out.push(rec); }
  }
  return out;
}


function prqIsOpen_(state) {
  for (var i = 0; i < PRQ_OPEN.length; i++) {
    if (PRQ_OPEN[i] === state) { return true; }
  }
  return false;
}


/** `<work date>:REQ:<Task ID>:<n>` — must match collector.publish_requests. */
function prqRequestId_(workDate, taskId, seq) {
  return workDate + ':REQ:' + taskId + ':' + seq;
}


function prqNextSequence_(requests, workDate, taskId) {
  var prefix = workDate + ':REQ:' + taskId + ':';
  var max = 0;
  for (var i = 0; i < requests.length; i++) {
    var id = requests[i]['Request ID'];
    if (id.indexOf(prefix) === 0) {
      var n = parseInt(id.substring(prefix.length), 10);
      if (!isNaN(n) && n > max) { max = n; }
    }
  }
  return max + 1;
}


/** Today in the configured zone, as the worker's work date. */
function prqWorkDate_() {
  return Utilities.formatDate(new Date(), prqTz_(), 'yyyy-MM-dd');
}


function prqTimestamp_() {
  return Utilities.formatDate(new Date(), prqTz_(),
                              "yyyy-MM-dd'T'HH:mm:ssXXX");
}


/**
 * The configured zone, from the generated team23_checkpoint_config.gs.
 *
 * Read through a function rather than the shared `TZ` global because this
 * file is installed on its own in some projects, where `TZ` is not
 * declared. The fallback is the generated value's own default, so a
 * project missing the config file still records a Colombo work date
 * instead of a UTC one - which would put an evening request on the wrong
 * day.
 */
function prqTz_() {
  if (typeof TEAM23_CHECKPOINT_CONFIG_ === 'function') {
    return TEAM23_CHECKPOINT_CONFIG_().tz;
  }
  return (typeof TZ === 'string' && TZ) ? TZ : 'Asia/Colombo';
}


/**
 * The Task ID of the selected row, as `{ id: ..., row: ... }`. Reads only.
 *
 * THIS FILE OWNS IT. It used to call `pubSelectedTaskId_`, which is
 * declared in team23_queue_publish.gs - a file the Digital Marketing
 * project deliberately does not get, because the HTTPS API it calls is
 * not deployed and should not be. The request/worker split exists to
 * REPLACE that file, so depending on a helper inside it made the
 * replacement incomplete in the one way nothing caught:
 *
 *   - `qvPublishClientPresent_` probes only prqWorkerCheck,
 *     prqCheckSelected and prqRequestSelected, all of which the DM
 *     project has, so the menu offered "Publish Selected Task";
 *   - `qvCheckMenuWiring` probes the same three menu TARGETS, and they
 *     all resolved;
 *   - the dangling reference was one level down, inside those targets,
 *     and only surfaced when a lead clicked the item and Apps Script
 *     answered `pubSelectedTaskId_ is not defined`.
 *
 * A menu self-check that only looks at menu targets cannot see this. The
 * fix is not a better probe but no cross-file call to see: this file now
 * depends on the validator file alone, which it already needed.
 */
function prqSelectedTaskId_() {
  var header = (typeof QV_TASK_ID_HEADER === 'string' && QV_TASK_ID_HEADER)
    ? QV_TASK_ID_HEADER : 'Task ID';
  var maxSearch = (typeof QV_MAX_HEADER_SEARCH === 'number'
                   && QV_MAX_HEADER_SEARCH > 0) ? QV_MAX_HEADER_SEARCH : 12;

  var sheet = SpreadsheetApp.getActiveSheet();
  var row = sheet.getActiveRange().getRow();
  var depth = Math.min(maxSearch, sheet.getLastRow());
  if (depth < 1) {
    throw new Error('This tab is empty.');
  }
  var headers = sheet.getRange(1, 1, depth, sheet.getLastColumn())
    .getValues();

  var headerRow = -1, col = -1;
  for (var r = 0; r < headers.length; r++) {
    for (var c = 0; c < headers[r].length; c++) {
      if (String(headers[r][c]).trim() === header) {
        headerRow = r + 1; col = c + 1; break;
      }
    }
    if (col > 0) { break; }
  }
  if (col < 0) {
    throw new Error('No "' + header + '" column found on this tab.');
  }
  if (row <= headerRow) {
    throw new Error('Select a task row first (you are on the header).');
  }
  var id = String(sheet.getRange(row, col).getValue() || '').trim();
  return { id: id, row: row };
}


/**
 * Queue a publish request for the selected row.
 *
 * Validates first using the validator file's own rules, refuses anything
 * it would refuse, and writes one row. It never reports success.
 */
function prqRequestSelected() {
  var ui = SpreadsheetApp.getUi();
  try {
    var sheet = SpreadsheetApp.getActiveSheet();
    if (typeof QV_TAB !== 'undefined' && sheet.getName() !== QV_TAB) {
      ui.alert('Publish Selected Task',
        'Open the "' + QV_TAB + '" tab and put the cursor on the task row.\n' +
        'This sheet is "' + sheet.getName() + '".\n\nNothing was requested.',
        ui.ButtonSet.OK);
      return;
    }

    var sel = prqSelectedTaskId_();
    if (!sel.id) {
      ui.alert('Publish Selected Task',
        'Row ' + sel.row + ' has no Task ID, so nothing could tie a\n' +
        'submission back to it.\n\n' +
        'The 08:30 pass issues one, or run issue_task_ids.py.\n\n' +
        'Nothing was requested.', ui.ButtonSet.OK);
      return;
    }

    // The validator's own rules, not a second copy of them. Its result
    // carries `.verdict` and `.note` - read them by those exact names. An
    // earlier draft of this file read `.state` and `.summary`, which are
    // both undefined, so `undefined !== 'READY_TO_PUBLISH'` would have
    // been true for EVERY row and no request could ever be queued. The
    // same class of mistake as the menu item wired to a function that
    // did not exist.
    if (typeof qvValidateRow_ === 'function' && typeof qvGrid_ === 'function') {
      var ready = (typeof QV_READY !== 'undefined') ? QV_READY
                                                    : 'READY_TO_PUBLISH';
      var verdict = qvValidateRow_(qvGrid_(sheet), sel.row);
      if (!verdict || verdict.verdict !== ready) {
        var problems = [];
        var list = (verdict && verdict.problems) || [];
        for (var p = 0; p < list.length; p++) {
          problems.push('  - ' + (list[p].label || list[p].field || '')
                        + ': ' + (list[p].detail || ''));
        }
        ui.alert('Publish Selected Task',
          sel.id + ' is ' + ((verdict && verdict.verdict) || 'unreadable')
          + ', not ' + ready + '.\n\n'
          + ((verdict && verdict.note) ? verdict.note + '\n' : '')
          + (problems.length ? problems.join('\n') + '\n' : '')
          + '\nRun "Validate Selected Task" for the full detail.\n\n'
          + 'Nothing was requested.', ui.ButtonSet.OK);
        return;
      }
    } else {
      // Fail closed. The worker validates again regardless, but a lead
      // must never be told a request was queued as validated when this
      // file could not validate it.
      ui.alert('Publish Selected Task',
        'The validator file (team23_queue_validation.gs) is not in this\n' +
        'script project, so this row cannot be checked before queuing.\n\n' +
        'Install it first. Nothing was requested.', ui.ButtonSet.OK);
      return;
    }

    var tab = prqTab_();
    var requests = prqRead_(tab);

    for (var i = 0; i < requests.length; i++) {
      if (requests[i]['Task ID'] === sel.id
          && prqIsOpen_(requests[i]['State'])) {
        ui.alert('Already requested',
          sel.id + ' already has an open request:\n\n' +
          '  ' + requests[i]['Request ID'] + '\n' +
          '  state: ' + requests[i]['State'] + '\n' +
          '  asked: ' + requests[i]['Requested At'] + '\n\n' +
          'The worker will process it. Nothing was requested again.',
          ui.ButtonSet.OK);
        return;
      }
    }

    var workDate = prqWorkDate_();
    var requestId = prqRequestId_(workDate, sel.id,
                                  prqNextSequence_(requests, workDate, sel.id));
    var who = '';
    try { who = Session.getActiveUser().getEmail() || ''; } catch (e) { who = ''; }

    var confirmed = ui.alert(
      'Publish ' + sel.id + '?',
      'This asks the local worker to submit the task to the database.\n\n' +
      '  Task ID   : ' + sel.id + '\n' +
      '  row       : ' + sel.row + '\n' +
      '  requester : ' + (who || '(unknown account)') + '\n\n' +
      'It is NOT published yet. The worker validates it again, applies the\n' +
      'Prime quality gate, and submits only if every check passes. Watch the\n' +
      '"' + PRQ_TAB + '" tab, or re-check this row in a minute.',
      ui.ButtonSet.YES_NO);
    if (confirmed !== ui.Button.YES) {
      ui.alert('Cancelled. Nothing was requested.');
      return;
    }

    // ONE row, on the request tab. No queue column is touched.
    var row = [];
    for (var c = 0; c < PRQ_COLUMNS.length; c++) {
      switch (PRQ_COLUMNS[c]) {
        case 'Request ID':   row.push(requestId); break;
        case 'Task ID':      row.push(sel.id); break;
        case 'Requested By': row.push(who); break;
        case 'Requested At': row.push(prqTimestamp_()); break;
        case 'State':        row.push(PRQ_REQUESTED); break;
        case 'Attempts':     row.push(0); break;
        default:             row.push(''); break;
      }
    }
    tab.sheet.appendRow(row);
    SpreadsheetApp.flush();

    ui.alert('PUBLISH_REQUESTED',
      sel.id + ' has been queued.\n\n' +
      '  request : ' + requestId + '\n' +
      '  state   : ' + PRQ_REQUESTED + '\n\n' +
      'IT IS NOT PUBLISHED YET. The local worker polls every 15-30 seconds.\n' +
      'When it finishes, this row\'s BP Ref and Sync Status will change, and\n' +
      'the "' + PRQ_TAB + '" tab will show SUBMITTED with the real BP Ref.\n\n' +
      'If it shows REJECTED, open that tab for the reason.',
      ui.ButtonSet.OK);
  } catch (err) {
    ui.alert(String(err.message || err));
  }
}


/** What happened to the selected row's requests. Reads only. */
function prqStatusSelected() {
  var ui = SpreadsheetApp.getUi();
  try {
    var sel = prqSelectedTaskId_();
    if (!sel.id) {
      ui.alert('Row ' + sel.row + ' has no Task ID.');
      return;
    }
    var mine = [];
    var requests = prqRead_(prqTab_());
    for (var i = 0; i < requests.length; i++) {
      if (requests[i]['Task ID'] === sel.id) { mine.push(requests[i]); }
    }
    if (!mine.length) {
      ui.alert(sel.id + ' has no publish request on the "' + PRQ_TAB +
               '" tab.');
      return;
    }
    var lines = [sel.id, ''];
    for (var j = 0; j < mine.length; j++) {
      var r = mine[j];
      lines.push(r['Request ID']);
      lines.push('  state     : ' + r['State']);
      lines.push('  attempts  : ' + r['Attempts']);
      lines.push('  BP Ref    : ' + (r['BP Ref'] || '(none yet)'));
      lines.push('  processed : ' + (r['Processed At'] || '(not yet)'));
      if (r['Detail']) { lines.push('  detail    : ' + r['Detail']); }
      lines.push('');
    }
    lines.push('A BP Ref appears only after the database confirms it.');
    ui.alert('Publish request status', lines.join('\n'), ui.ButtonSet.OK);
  } catch (err) {
    ui.alert(String(err.message || err));
  }
}


/**
 * "Test API Connection" - repointed at what now does the work.
 *
 * There is no HTTPS API and there will not be one: the only database
 * credential is write-capable on every table, so it stays on the Windows
 * PC. The question this item used to answer - "can the sheet reach the
 * thing that publishes?" - is still the right one, so it now reads the
 * worker's heartbeat from the request tab.
 *
 * Reads only. Publishes nothing, requests nothing.
 */
function prqWorkerCheck() {
  var ui = SpreadsheetApp.getUi();
  try {
    var tab = prqTab_();
    var stamp = String(tab.sheet.getRange(PRQ_HEARTBEAT_CELL)
                                .getValue() || '').trim();
    if (!stamp) {
      ui.alert('Worker connection',
        'The "' + PRQ_TAB + '" tab exists, but the worker has never\n' +
        'stamped a heartbeat.\n\n' +
        'On the Windows PC, start it:\n' +
        '  python automation\\publish_request_worker.py --live\n\n' +
        'Until it runs, a Publish request stays at ' + PRQ_REQUESTED + '.',
        ui.ButtonSet.OK);
      return;
    }

    /* "WORKER HEARTBEAT | <iso> | run <id> | <mode>" */
    var parts = stamp.split('|');
    var when = (parts[1] || '').trim();
    var ageText = 'unknown';
    var stale = true;
    var parsed = when ? new Date(when) : null;
    if (parsed && !isNaN(parsed.getTime())) {
      var secs = Math.round((new Date().getTime() - parsed.getTime()) / 1000);
      ageText = secs + 's ago';
      stale = secs > PRQ_HEARTBEAT_STALE_SECONDS;
    }

    var requests = prqRead_(tab);
    var waiting = 0;
    for (var i = 0; i < requests.length; i++) {
      if (prqIsOpen_(requests[i]['State'])) { waiting++; }
    }

    ui.alert(stale ? 'Worker NOT responding' : 'Worker connection OK',
      (stale
        ? 'The last heartbeat is older than ' + PRQ_HEARTBEAT_STALE_SECONDS
          + ' seconds, so the worker is probably NOT running.\n\n'
        : 'The worker is polling.\n\n')
      + '  last heartbeat : ' + (when || '(unreadable)')
      + '  (' + ageText + ')\n'
      + '  run            : ' + ((parts[2] || '').trim() || '?') + '\n'
      + '  mode           : ' + ((parts[3] || '').trim() || '?') + '\n'
      + '  open requests  : ' + waiting + '\n\n'
      + 'A heartbeat in DRY RUN mode means the worker is alive but will\n'
      + 'not submit anything.\n\n'
      + 'This check publishes nothing.', ui.ButtonSet.OK);
  } catch (err) {
    ui.alert(String(err.message || err));
  }
}


/**
 * "Check Selected Task (no publish)" - the validation verdict plus any
 * request history for the selected row. Reads only; submits nothing.
 */
function prqCheckSelected() {
  var ui = SpreadsheetApp.getUi();
  try {
    var sheet = SpreadsheetApp.getActiveSheet();
    var sel = prqSelectedTaskId_();
    var lines = [];

    if (typeof qvValidateRow_ === 'function' && typeof qvGrid_ === 'function') {
      var ready = (typeof QV_READY !== 'undefined') ? QV_READY
                                                    : 'READY_TO_PUBLISH';
      var v = qvValidateRow_(qvGrid_(sheet), sel.row);
      lines.push('VALIDATION');
      lines.push('  verdict : ' + ((v && v.verdict) || 'unreadable'));
      lines.push('  ready   : ' + (!!(v && v.verdict === ready)));
      if (v && v.note) { lines.push('  note    : ' + v.note); }
      var probs = (v && v.problems) || [];
      for (var i = 0; i < probs.length; i++) {
        lines.push('  - ' + (probs[i].label || probs[i].field || '') + ': '
                   + (probs[i].detail || ''));
      }
    } else {
      lines.push('VALIDATION  unavailable: team23_queue_validation.gs is '
                 + 'not installed');
    }

    lines.push('');
    lines.push('PUBLISH REQUESTS');
    if (!sel.id) {
      lines.push('  this row has no Task ID, so it can carry no request');
    } else {
      var mine = [];
      var all = prqRead_(prqTab_());
      for (var j = 0; j < all.length; j++) {
        if (all[j]['Task ID'] === sel.id) { mine.push(all[j]); }
      }
      if (!mine.length) { lines.push('  none for ' + sel.id); }
      for (var k = 0; k < mine.length; k++) {
        var r = mine[k];
        lines.push('  ' + r['Request ID']);
        lines.push('    state     : ' + r['State']);
        lines.push('    attempts  : ' + r['Attempts']);
        lines.push('    BP Ref    : ' + (r['BP Ref'] || '(none yet)'));
        lines.push('    processed : ' + (r['Processed At'] || '(not yet)'));
        if (r['Detail']) {
          lines.push('    detail    : '
                     + String(r['Detail']).substring(0, 160));
        }
      }
    }
    lines.push('');
    lines.push('A BP Ref appears only after the database confirms it.');
    lines.push('This check publishes nothing.');
    ui.alert('Check Selected Task', lines.join('\n'), ui.ButtonSet.OK);
  } catch (err) {
    ui.alert(String(err.message || err));
  }
}
