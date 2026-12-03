/**
 * GENERATED FILE - DO NOT EDIT.
 *
 * Derived from 09_Documentation/team18_queue_validation.gs by
 * automation/generate_dm_apps_script.py.
 *
 * The Team 18 file is the one place these rules live;
 * 06_QA/tests/test_queue_rules_gs_parity.py polices it against
 * collector.queue_rules. A hand-edit here would give Digital Marketing
 * different rules from Utharsika without anything failing, so
 * 06_QA/tests/test_dm_apps_script.py regenerates this file and compares.
 *
 * To change a rule: change it in Python first, then
 * 09_Documentation/team18_queue_validation.gs, then run this generator.
 */

/**
 * Yarl PH - Digital Marketing Central Task Queue
 * Mandatory-field validation for the person entering a task.
 *
 * WHAT THIS IS FOR
 * ----------------
 * Utharsika types a task onto the `Central Task Queue` tab and publishes
 * it. Between those two acts there was nothing: the tab's own `Required
 * Fields` formula says OK or INCOMPLETE and nothing else, and everything
 * that could still be wrong - an objective outside the three the gate
 * accepts, a deadline before the assignment date, a priority label the
 * publisher cannot map - was found hours later by a schedule, or not at
 * all. BP-294275 was lost exactly that way: it passed the sheet, reached
 * PostgreSQL, was held by the quality gate the same instant, and never
 * appeared on the employee's My Work sheet. Nothing failed loudly.
 *
 * This adds a menu that answers, before publishing, the same question the
 * backend will ask after: may this row go out, and if not, which cell.
 *
 *   Task Queue -> Validate Selected Task      one row, in a dialog
 *   Task Queue -> Validate All Pending Tasks  every open row, in a sidebar
 *   Task Queue -> Clear Validation Highlights removes this script's marks
 *
 * WHAT IT DOES NOT DO
 * -------------------
 * It writes no cell value. Not a Task ID, not a BP Ref, not a Sync Status,
 * not a Current Status, not a task field, not an employee record. The only
 * things it changes anywhere in the spreadsheet are cell *backgrounds* and
 * cell *notes* beginning `[VALIDATION]`, and only in the twelve mandatory
 * columns - `qvDecorate_` refuses any other column outright. The formulas
 * in `Required Fields` and `Missing` are read, never written.
 *
 * It also publishes nothing and submits nothing. READY_TO_PUBLISH is a
 * verdict on the row's contents, not an approval to send: who may publish
 * stays with `task_queue.resolve_publisher`, and the submission stays with
 * the 17:45 pass.
 *
 * ONE DEFINITION OF THE RULES
 * ---------------------------
 * Every rule in QV_RULES below is mirrored from
 * `04_Build/collector/queue_rules.py`, which imports its thresholds from
 * `collector.task_delivery` - the live engine config. The two copies
 * cannot drift unnoticed: `06_QA/tests/test_queue_rules_gs_parity.py`
 * parses this file and fails if any value here differs from the Python
 * one. If you change a rule, change it in the Python module and run the
 * tests; they will tell you to update this block.
 *
 * HOW TO INSTALL
 * --------------
 * Installation is a deliberate, human act and is written up in
 * `09_Documentation/DM_QUEUE_VALIDATION.md`. In short: Extensions ->
 * Apps Script, add a NEW file called `dm_queue_validation`, paste this
 * in, save. Do not delete or overwrite whatever is already in Code.gs.
 */

// ===========================================================================
// THE RULES - mirrored from collector/queue_rules.py. Do not edit by hand
// without changing the Python module; a test compares the two.
// ===========================================================================

var QV_RULES = {

  // The twelve required fields, in the order the `Missing` cell lists
  // them, with the word that cell uses for each. From
  // collector.queue_validation.REQUIRED.
  required: [
    ['Assigned To',         'assignee'],
    ['Publisher',           'publisher'],
    ['Task Title',          'title'],
    ['Instructions',        'instructions'],
    ['Deliverable',         'deliverable'],
    ['Acceptance Criteria', 'acceptance criteria'],
    ['Priority',            'priority'],
    ['Objective',           'objective (OBJ-1/OBJ-2/BOTH)'],
    ['Objective How',       'objective how'],
    ['Value £/week',   'value £/week'],
    ['Assignment Date',     'assigned date'],
    ['Deadline',            'deadline']
  ],

  // MD-094 Q19.
  validObjectives: ['OBJ-1', 'OBJ-2', 'BOTH'],
  minObjectiveHow: 20,

  // MD-067 Q1, on Instructions + Deliverable + Acceptance Criteria
  // together. A warning, never a block - see qvGatePreview_.
  minDetailChars: 80,

  // Every label GoogleQueueReader.PRIORITY_MAP can map. A label outside
  // this list is published as an ordinary TASK however urgent it reads.
  priorityValues: [
    '🔴 URGENT',
    '🟠 DUE SOON',
    '🟡 NEEDS TO BE DONE',
    '🟢 LATER',
    'P0', 'P1', 'P2', 'P3'
  ],

  // MD-067 Q2: what the gate accepts instead of a number.
  valueTextPattern: '(NOT_MEASURED|not measured|\\d+\\s*(min|mins|minutes|hour|hours|hrs)\\b|time sav|saves you)',

  // engine_config.quality_action_regex - a task must ask for an action.
  actionPattern: '\\b(check|verify|update|fix|create|add|remove|pause|stop|change|review|send|upload|confirm|reply|answer|complete|finish|order|list|edit|set|reduce|increase|raise|lower|prepare|write|call|contact|follow up|investigate|correct|delete|approve|submit|publish|move|transfer|resolve)\\b',

  // engine_config.quality_system_language_regex, trimmed.
  systemLanguagePattern: '(≠|IF_DO|IF_DONT|MYWORK_30S|\\[OM PASS\\]|\\bstaff_id\\b|\\bpost_id\\b|\\{[^}]*\\}|\\b(staging_ai|registry|local_ai|bot_discord|discord_relay|supplier|listing_generator|blos|public|pc_sync|tech_team_outputs)\\.[A-Za-z_]+|\\bMDI?-[0-9]{3}[0-9-]*)',

  // Sheet statuses that close a row - queue_reconcile.CLOSED_STATUSES.
  closedStatuses: ['VERIFIED_COMPLETED', 'CANCELLED', 'SYSTEM_CLOSED'],

  // task_identity.SYNC_STATES, and the two that mean "already sent".
  syncStates: ['PENDING_SYNC', 'SYNCED', 'SYNC_FAILED', 'SUPERSEDED'],
  publishedStates: ['SYNCED', 'SUPERSEDED'],

  // task_identity._TMP
  taskIdPattern: '^\\s*TMP-([0-9]+|[A-Za-z][A-Za-z0-9]*)-(\\d{4,})\\s*$'
};

// ===========================================================================
// SHEET FACTS. Found by reading the tab, never by remembering its shape -
// the three gate columns were appended to the right-hand end of this tab
// after it was built, which is how the old formula came to check nine of
// twelve fields while reporting a confident OK.
// ===========================================================================

var QV_TAB = 'Central Task Queue';
var QV_TASK_ID_HEADER = 'Task ID';
var QV_MAX_HEADER_SEARCH = 12;

/** The only columns this script may ever decorate. */
var QV_WRITABLE_HEADERS = (function () {
  var out = [];
  for (var i = 0; i < QV_RULES.required.length; i++) {
    out.push(QV_RULES.required[i][0]);
  }
  return out;
})();

var QV_NOTE_MARK = '[VALIDATION]';
var QV_FAIL_BG = '#fce8e6';   // light red
var QV_WARN_BG = '#fef7e0';   // light amber

// --- verdicts --------------------------------------------------------------
var QV_READY = 'READY_TO_PUBLISH';
var QV_INCOMPLETE = 'INCOMPLETE';
var QV_INVALID = 'INVALID';
var QV_PUBLISHED = 'ALREADY_PUBLISHED';
var QV_CLOSED = 'CLOSED';
var QV_BLANK = 'BLANK';

// ===========================================================================
// MENU
// ===========================================================================

/**
 * Add the Task Queue menu to an existing menu bar.
 *
 * This is a plain function and not `onOpen` on purpose. A second `onOpen`
 * in the same script project silently replaces the first, so if Code.gs
 * already has one, nothing of this script would be installed and nothing
 * would say so. Call this from whatever `onOpen` the project has - see
 * `dm_queue_validation_menu.gs` for the one-line version to use when
 * there is no `onOpen` yet.
 */
function qvAddMenu(ui) {
  var target = ui || SpreadsheetApp.getUi();
  var menu = target.createMenu('Task Queue')
    .addItem('Validate Selected Task', 'qvValidateSelected')
    .addItem('Validate All Pending Tasks', 'qvValidateAllPending');

  // The publishing client is a separate file. Add its three items only when
  // that file is actually in the project - see qvPublishClientPresent_.
  if (qvPublishClientPresent_()) {
    menu.addSeparator()
      .addItem('Test API Connection', 'prqWorkerCheck')
      .addItem('Check Selected Task (no publish)', 'prqCheckSelected')
      .addSeparator()
      .addItem('Publish Selected Task', 'prqRequestSelected');
  }

  menu.addSeparator()
    .addItem('Clear Validation Highlights', 'qvClearHighlights')
    .addSeparator()
    .addItem('About this validation', 'qvAbout')
    .addToUi();
}

/**
 * Is dm_queue_publish.gs in this script project?
 *
 * WHY THIS GUARD EXISTS
 * An `addItem` target is only a STRING. Apps Script does not resolve it when
 * the menu is built, so a name that matches nothing looks perfectly healthy
 * until somebody clicks it and gets "Script function ... could not be found".
 *
 * That is not hypothetical: the menu this replaces offered
 * `Publish Selected Task` wired to `publishSelectedTask`, a function that is
 * defined in no file of this project. Every click of it failed.
 *
 * So the three publishing items are offered only when the functions behind
 * them exist. With the publish file absent the menu quietly falls back to the
 * four validation items, which all work, instead of showing three that cannot.
 *
 * `typeof` on an undeclared identifier is the one reference that does not
 * throw in JavaScript, which is what makes the check itself safe. Apps Script
 * shares one global scope across every file in a project, so a function
 * declared in dm_queue_publish.gs is visible here.
 */
function qvPublishClientPresent_() {
  return typeof prqWorkerCheck === 'function' &&
         typeof prqCheckSelected === 'function' &&
         typeof prqRequestSelected === 'function';
}

/**
 * Wiring self-check. Run from the Apps Script editor; publishes NOTHING.
 *
 * Confirms that every menu target resolves to a real function, so the
 * dangling-reference failure above cannot return unnoticed. It calls none of
 * them - it only asks whether they exist.
 *
 * Deliberately NOT a menu item: the queue menu is specified as seven entries
 * and this is a developer tool, not an operator one.
 */
function qvCheckMenuWiring() {
  // Each target is probed by a DIRECT `typeof`, not by a dynamic lookup such as
  // this[name] or globalThis[name]. Under the V8 runtime a top-level function
  // declaration is not necessarily a property of the global object, so a dynamic
  // lookup can report a perfectly healthy function as missing - a self-check that
  // lies is worse than none.
  var expected = [
    ['Validate Selected Task', 'qvValidateSelected', typeof qvValidateSelected],
    ['Validate All Pending Tasks', 'qvValidateAllPending', typeof qvValidateAllPending],
    ['Test API Connection', 'prqWorkerCheck', typeof prqWorkerCheck],
    ['Check Selected Task (no publish)', 'prqCheckSelected', typeof prqCheckSelected],
    ['Publish Selected Task', 'prqRequestSelected', typeof prqRequestSelected],
    ['Clear Validation Highlights', 'qvClearHighlights', typeof qvClearHighlights],
    ['About this validation', 'qvAbout', typeof qvAbout]
  ];

  var lines = [];
  var missing = 0;
  for (var i = 0; i < expected.length; i++) {
    var present = (expected[i][2] === 'function');
    if (!present) { missing++; }
    lines.push((present ? 'OK      ' : 'MISSING ') +
               expected[i][0] + '  ->  ' + expected[i][1] + '()');
  }

  var header = missing === 0
    ? 'All 7 menu targets resolve.'
    : missing + ' of 7 menu targets do NOT exist. Those items would fail on click.';

  var detail =
    header + '\n\n' + lines.join('\n') +
    '\n\npublishing client present : ' + qvPublishClientPresent_() +
    '\n\nIf the three prq* entries are MISSING, dm_queue_request.gs has ' +
    'not been added to this project. The menu hides those items until it is.' +
    '\n\nThis check published nothing and called no menu action.';

  Logger.log(detail);
  try {
    SpreadsheetApp.getUi().alert(detail);
  } catch (e) {
    // No UI when run straight from the editor with no sheet bound; the log is
    // the result in that case.
  }
  return detail;
}

/**
 * Is dm_queue_publish.gs in this script project?
 *
 * WHY THIS GUARD EXISTS
 * An `addItem` target is only a STRING. Apps Script does not resolve it when
 * the menu is built, so a name that matches nothing looks perfectly healthy
 * until somebody clicks it and gets "Script function ... could not be found".
 *
 * That is not hypothetical: the menu this replaces offered
 * `Publish Selected Task` wired to `publishSelectedTask`, a function that is
 * defined in no file of this project. Every click of it failed.
 *
 * So the three publishing items are offered only when the functions behind
 * them exist. With the publish file absent the menu quietly falls back to the
 * four validation items, which all work, instead of showing three that cannot.
 *
 * `typeof` on an undeclared identifier is the one reference that does not
 * throw in JavaScript, which is what makes the check itself safe. Apps Script
 * shares one global scope across every file in a project, so a function
 * declared in dm_queue_publish.gs is visible here.
 */
function qvPublishClientPresent_() {
  return typeof prqWorkerCheck === 'function' &&
         typeof prqCheckSelected === 'function' &&
         typeof prqRequestSelected === 'function';
}

/**
 * Wiring self-check. Run from the Apps Script editor; publishes NOTHING.
 *
 * Confirms that every menu target resolves to a real function, so the
 * dangling-reference failure above cannot return unnoticed. It calls none of
 * them - it only asks whether they exist.
 *
 * Deliberately NOT a menu item: the queue menu is specified as seven entries
 * and this is a developer tool, not an operator one.
 */
function qvCheckMenuWiring() {
  // Each target is probed by a DIRECT `typeof`, not by a dynamic lookup such as
  // this[name] or globalThis[name]. Under the V8 runtime a top-level function
  // declaration is not necessarily a property of the global object, so a dynamic
  // lookup can report a perfectly healthy function as missing - a self-check that
  // lies is worse than none.
  var expected = [
    ['Validate Selected Task', 'qvValidateSelected', typeof qvValidateSelected],
    ['Validate All Pending Tasks', 'qvValidateAllPending', typeof qvValidateAllPending],
    ['Test API Connection', 'prqWorkerCheck', typeof prqWorkerCheck],
    ['Check Selected Task (no publish)', 'prqCheckSelected', typeof prqCheckSelected],
    ['Publish Selected Task', 'prqRequestSelected', typeof prqRequestSelected],
    ['Clear Validation Highlights', 'qvClearHighlights', typeof qvClearHighlights],
    ['About this validation', 'qvAbout', typeof qvAbout]
  ];

  var lines = [];
  var missing = 0;
  for (var i = 0; i < expected.length; i++) {
    var present = (expected[i][2] === 'function');
    if (!present) { missing++; }
    lines.push((present ? 'OK      ' : 'MISSING ') +
               expected[i][0] + '  ->  ' + expected[i][1] + '()');
  }

  var header = missing === 0
    ? 'All 7 menu targets resolve.'
    : missing + ' of 7 menu targets do NOT exist. Those items would fail on click.';

  var detail =
    header + '\n\n' + lines.join('\n') +
    '\n\npublishing client present : ' + qvPublishClientPresent_() +
    '\n\nIf the three prq* entries are MISSING, dm_queue_request.gs has ' +
    'not been added to this project. The menu hides those items until it is.' +
    '\n\nThis check published nothing and called no menu action.';

  Logger.log(detail);
  try {
    SpreadsheetApp.getUi().alert(detail);
  } catch (e) {
    // No UI when run straight from the editor with no sheet bound; the log is
    // the result in that case.
  }
  return detail;
}

// ===========================================================================
// MENU ACTIONS
// ===========================================================================

/** Validate the row the cursor is on, and show the result in a dialog. */
function qvValidateSelected() {
  var ui = SpreadsheetApp.getUi();
  var sheet = SpreadsheetApp.getActiveSheet();
  if (sheet.getName() !== QV_TAB) {
    ui.alert('Validate Selected Task',
      'Open the "' + QV_TAB + '" tab and put the cursor on the task row '
      + 'you want to check. This sheet is "' + sheet.getName() + '".',
      ui.ButtonSet.OK);
    return;
  }

  var grid = qvGrid_(sheet);
  var rowNumber = sheet.getActiveRange().getRow();
  if (rowNumber < grid.firstDataRow) {
    ui.alert('Validate Selected Task',
      'Row ' + rowNumber + ' is a heading, not a task. Put the cursor on '
      + 'row ' + grid.firstDataRow + ' or below.', ui.ButtonSet.OK);
    return;
  }

  var result = qvValidateRow_(grid, rowNumber);
  qvDecorate_(grid, result);
  SpreadsheetApp.getUi().showModalDialog(
    HtmlService.createHtmlOutput(qvDialogHtml_(result))
      .setWidth(560).setHeight(520),
    'Task validation - row ' + rowNumber);
}

/** Validate every open row and list the results in a sidebar. */
function qvValidateAllPending() {
  var sheet = SpreadsheetApp.getActive().getSheetByName(QV_TAB);
  if (!sheet) {
    SpreadsheetApp.getUi().alert('No "' + QV_TAB + '" tab in this '
      + 'spreadsheet, so there is nothing to validate.');
    return;
  }
  SpreadsheetApp.getUi().showSidebar(
    HtmlService.createHtmlOutput(qvValidateAllHtml())
      .setTitle('Task Queue validation'));
}

/**
 * Re-run every row and return the sidebar's body. Called by the sidebar's
 * own Re-validate button, so a lead can fix a field and look again
 * without reopening the menu.
 */
function qvValidateAllHtml() {
  var sheet = SpreadsheetApp.getActive().getSheetByName(QV_TAB);
  var grid = qvGrid_(sheet);
  var results = [];
  for (var r = grid.firstDataRow; r <= grid.lastRow; r++) {
    var result = qvValidateRow_(grid, r);
    if (result.verdict === QV_BLANK) { continue; }
    qvDecorate_(grid, result);
    results.push(result);
  }
  return qvSidebarHtml_(results);
}

/**
 * Remove every mark this script has made: the backgrounds and the notes
 * that begin with the marker. A note anybody else wrote is left alone.
 */
function qvClearHighlights() {
  var sheet = SpreadsheetApp.getActive().getSheetByName(QV_TAB);
  if (!sheet) { return; }
  var grid = qvGrid_(sheet);
  var cleared = 0;
  for (var r = grid.firstDataRow; r <= grid.lastRow; r++) {
    cleared += qvClearRow_(grid, r);
  }
  SpreadsheetApp.getUi().alert('Clear Validation Highlights',
    'Cleared the validation marks on ' + cleared + ' cell(s). No cell '
    + 'value was changed.', SpreadsheetApp.getUi().ButtonSet.OK);
}

function qvAbout() {
  var ui = SpreadsheetApp.getUi();
  ui.alert('About this validation',
    'It checks the ' + QV_RULES.required.length + ' mandatory fields, the '
    + 'allowed values for Assigned To, Publisher, Priority and Objective, '
    + 'both dates, and that the deadline is not before the assignment '
    + 'date.\n\n'
    + 'It also previews what the PostgreSQL quality gate will say, as '
    + 'warnings.\n\n'
    + 'It never changes a cell value - not a Task ID, a BP Ref, a Sync '
    + 'Status or an employee record. It only colours cells and leaves '
    + 'notes marked ' + QV_NOTE_MARK + '.\n\n'
    + 'READY_TO_PUBLISH means the row is complete and valid. It is not an '
    + 'approval to publish: the 17:45 pass still checks who may publish, '
    + 'and the backend validates every rule again before submitting.',
    ui.ButtonSet.OK);
}

// ===========================================================================
// onEdit - the optional lightweight check
// ===========================================================================

/**
 * Mark or unmark one row as it is typed. Deliberately small: it colours
 * the row's own cells and writes its notes, shows no dialog, and never
 * interrupts. Install it from `dm_queue_validation_menu.gs`, or call
 * it from an `onEdit` the project already has.
 *
 * Every failure is swallowed. A simple trigger that throws shows the
 * editor a red error bar on an unrelated keystroke, which would teach her
 * to distrust the whole sheet; the menu actions report properly.
 */
function qvOnEdit(e) {
  try {
    if (!e || !e.range) { return; }
    var sheet = e.range.getSheet();
    if (sheet.getName() !== QV_TAB) { return; }

    var grid = qvGrid_(sheet);
    var first = e.range.getRow();
    var last = first + e.range.getNumRows() - 1;
    if (last < grid.firstDataRow) { return; }

    // Only react to an edit that touched a column we judge. An edit to
    // Current Status or a comment column is none of our business.
    var touched = false;
    for (var c = e.range.getColumn();
         c < e.range.getColumn() + e.range.getNumColumns(); c++) {
      var header = grid.headerAt[c];
      if (header && QV_WRITABLE_HEADERS.indexOf(header) !== -1) {
        touched = true;
      }
    }
    if (!touched) { return; }

    for (var r = Math.max(first, grid.firstDataRow); r <= last; r++) {
      var result = qvValidateRow_(grid, r);
      qvDecorate_(grid, result);
    }
  } catch (err) {
    // Intentionally silent. See the comment above.
  }
}

// ===========================================================================
// READING THE TAB
// ===========================================================================

/**
 * Everything about the tab's shape, read once: where the header row is,
 * which column each header sits in, and what the dropdowns allow.
 */
function qvGrid_(sheet) {
  var lastColumn = sheet.getLastColumn();
  var probe = sheet.getRange(1, 1, Math.min(QV_MAX_HEADER_SEARCH,
    sheet.getLastRow()), lastColumn).getDisplayValues();

  var headerRow = -1;
  for (var i = 0; i < probe.length; i++) {
    for (var j = 0; j < probe[i].length; j++) {
      if (String(probe[i][j]).trim() === QV_TASK_ID_HEADER) {
        headerRow = i + 1;
        break;
      }
    }
    if (headerRow > 0) { break; }
  }
  if (headerRow < 0) {
    throw new Error('No "' + QV_TASK_ID_HEADER + '" header found in the '
      + 'first ' + QV_MAX_HEADER_SEARCH + ' rows of "' + QV_TAB + '". '
      + 'Refusing to guess where the columns are.');
  }

  var headers = probe[headerRow - 1];
  var columnOf = {};
  var headerAt = {};
  for (var k = 0; k < headers.length; k++) {
    var name = String(headers[k]).trim();
    if (!name) { continue; }
    columnOf[name] = k + 1;
    headerAt[k + 1] = name;
  }

  // Refuse to give a verdict the tab cannot support. A validator that
  // cannot see a required column must not report the row as valid.
  var absent = [];
  for (var m = 0; m < QV_RULES.required.length; m++) {
    if (!columnOf[QV_RULES.required[m][0]]) {
      absent.push(QV_RULES.required[m][0]);
    }
  }
  if (absent.length) {
    throw new Error('The "' + QV_TAB + '" tab has no column(s): '
      + absent.join(', ') + '. Refusing to validate rows against fields '
      + 'that are not on the sheet.');
  }

  return {
    sheet: sheet,
    headerRow: headerRow,
    firstDataRow: headerRow + 1,
    lastRow: Math.max(sheet.getLastRow(), headerRow + 1),
    lastColumn: lastColumn,
    columnOf: columnOf,
    headerAt: headerAt,
    allowed: qvAllowedValues_(sheet, columnOf, headerRow)
  };
}

/**
 * What the tab's own dropdowns allow, for Assigned To and Publisher.
 *
 * Read from the sheet rather than listed here. Who may be given work and
 * who may send it are decisions about real people; this script is not
 * where that list should live, and a copy of it in a repository would be
 * a second roster able to drift from the first. If a column has no
 * dropdown, its allowed list is null and the value is not judged - an
 * unknown answer is never read as "anything goes" and never as a failure.
 */
function qvAllowedValues_(sheet, columnOf, headerRow) {
  var out = { 'Assigned To': null, 'Publisher': null, 'Priority': null };
  var names = Object.keys(out);
  for (var i = 0; i < names.length; i++) {
    var column = columnOf[names[i]];
    if (!column) { continue; }
    try {
      var rule = sheet.getRange(headerRow + 1, column).getDataValidation();
      if (!rule) { continue; }
      if (rule.getCriteriaType() !==
          SpreadsheetApp.DataValidationCriteria.VALUE_IN_LIST) { continue; }
      var values = rule.getCriteriaValues()[0];
      if (values && values.length) {
        out[names[i]] = values.map(function (v) {
          return String(v).trim();
        });
      }
    } catch (err) {
      out[names[i]] = null;
    }
  }
  return out;
}

/** One row's cells, keyed by header: the raw value and the shown text. */
function qvReadRow_(grid, rowNumber) {
  var raw = grid.sheet.getRange(rowNumber, 1, 1, grid.lastColumn)
    .getValues()[0];
  var shown = grid.sheet.getRange(rowNumber, 1, 1, grid.lastColumn)
    .getDisplayValues()[0];
  var cells = {};
  for (var c = 1; c <= grid.lastColumn; c++) {
    var header = grid.headerAt[c];
    if (!header) { continue; }
    cells[header] = { raw: raw[c - 1], text: String(shown[c - 1]).trim() };
  }
  return cells;
}

function qvText_(cells, header) {
  var cell = cells[header];
  return cell ? cell.text : '';
}

function qvRaw_(cells, header) {
  var cell = cells[header];
  return cell ? cell.raw : '';
}

// ===========================================================================
// THE CHECKS - the same rules as collector/queue_rules.py, in the same
// order: what is empty, then what is unusable, then what the gate will say.
// ===========================================================================

function qvProblem_(field, label, rule, detail, blocking) {
  return { field: field, label: label, rule: rule, detail: detail,
           blocking: blocking !== false };
}

function qvMissingProblems_(cells) {
  var out = [];
  for (var i = 0; i < QV_RULES.required.length; i++) {
    var header = QV_RULES.required[i][0];
    var label = QV_RULES.required[i][1];
    if (!qvText_(cells, header)) {
      out.push(qvProblem_(header, label, 'MISSING',
        header + ' is empty. It is one of the ' + QV_RULES.required.length
        + ' required fields, and the task cannot be published without '
        + 'it.'));
    }
  }
  return out;
}

function qvValueProblems_(cells, allowed) {
  var out = [];

  function checkAllowed(header, label, permitted, what) {
    var raw = qvText_(cells, header);
    if (!raw || !permitted) { return; }
    if (permitted.indexOf(raw) === -1) {
      out.push(qvProblem_(header, label, 'NOT_ALLOWED',
        header + ' reads "' + raw + '", which is not one of the '
        + permitted.length + ' ' + what + '. Pick one from the '
        + 'dropdown.'));
    }
  }

  checkAllowed('Assigned To', 'assignee', allowed['Assigned To'],
    'Digital Marketing members');
  checkAllowed('Publisher', 'publisher', allowed['Publisher'],
    'approved publishers');

  // Priority is judged against the publisher's own map, not only the
  // dropdown: a label the map does not know is sent as an ordinary TASK
  // however urgent it reads on the tab.
  var priority = qvText_(cells, 'Priority');
  if (priority && QV_RULES.priorityValues.indexOf(priority) === -1) {
    out.push(qvProblem_('Priority', 'priority', 'NOT_ALLOWED',
      'Priority reads "' + priority + '", which the publisher\'s priority '
      + 'map does not know, so the task would be sent as an ordinary TASK '
      + 'however urgent it is. Pick a band from the dropdown.'));
  }

  var objective = qvText_(cells, 'Objective').toUpperCase();
  if (objective && QV_RULES.validObjectives.indexOf(objective) === -1) {
    out.push(qvProblem_('Objective', 'objective (OBJ-1/OBJ-2/BOTH)',
      'NOT_ALLOWED',
      'Objective reads "' + objective + '". MD-094 Q19 accepts only '
      + QV_RULES.validObjectives.join(', ') + '; anything else is held at '
      + 'the gate and never reaches the employee.'));
  }

  var how = qvText_(cells, 'Objective How');
  if (how && how.length < QV_RULES.minObjectiveHow) {
    out.push(qvProblem_('Objective How', 'objective how', 'TOO_SHORT',
      'Objective How is ' + how.length + ' characters. MD-094 Q19 needs '
      + 'at least ' + QV_RULES.minObjectiveHow + ' saying how this task '
      + 'serves the objective.'));
  }

  var valueHeader = 'Value £/week';
  var valueText = qvText_(cells, valueHeader);
  if (valueText && !qvValueStated_(qvRaw_(cells, valueHeader), valueText)) {
    out.push(qvProblem_(valueHeader, 'value £/week', 'NO_VALUE',
      valueHeader + ' reads "' + valueText + '", which MD-067 Q2 does not '
      + 'read as a value. Give an amount above zero, state the minutes or '
      + 'hours saved, or write an honest NOT_MEASURED.'));
  }

  var assignedText = qvText_(cells, 'Assignment Date');
  var deadlineText = qvText_(cells, 'Deadline');
  var assigned = qvParseDate_(qvRaw_(cells, 'Assignment Date'), assignedText);
  var deadline = qvParseDate_(qvRaw_(cells, 'Deadline'), deadlineText);

  if (assignedText && !assigned) {
    out.push(qvProblem_('Assignment Date', 'assigned date', 'NOT_A_DATE',
      'Assignment Date reads "' + assignedText + '", which is not a date '
      + 'this system can read. Use yyyy-mm-dd.'));
  }
  if (deadlineText && !deadline) {
    out.push(qvProblem_('Deadline', 'deadline', 'NOT_A_DATE',
      'Deadline reads "' + deadlineText + '", which is not a date this '
      + 'system can read. Use yyyy-mm-dd.'));
  }
  if (assigned && deadline && deadline.getTime() < assigned.getTime()) {
    out.push(qvProblem_('Deadline', 'deadline before assignment',
      'DEADLINE_BEFORE_ASSIGNMENT',
      'The deadline (' + qvIso_(deadline) + ') is before the assignment '
      + 'date (' + qvIso_(assigned) + '), so the task is overdue the '
      + 'moment it is published.'));
  }

  return out;
}

/**
 * What the PostgreSQL quality gate will say. Warnings, never blocks.
 *
 * These judge the three instruction fields together, and the title, which
 * is why they do not withhold READY_TO_PUBLISH: no per-field threshold has
 * been approved for any one of them. They are the gate's own rules run on
 * the exact string the publisher will submit, so a warning here is a real
 * prediction that the task would be accepted into person_board_post and
 * closed the same instant with QUALITY_HOLD - the BP-294275 failure.
 */
function qvGatePreview_(cells) {
  var out = [];
  var detail = qvComposedDetail_(cells);
  var title = qvText_(cells, 'Task Title');

  if (detail && detail.length < QV_RULES.minDetailChars) {
    out.push(qvProblem_('Instructions', 'detail too short', 'GATE_Q1',
      'Instructions, Deliverable and Acceptance Criteria together come to '
      + detail.length + ' characters. MD-067 Q1 wants at least '
      + QV_RULES.minDetailChars + ', explaining what was found, what it '
      + 'costs or unlocks, and why this person. Below that the task is '
      + 'held at the gate and the employee never sees it.', false));
  }

  if (title && !new RegExp(QV_RULES.actionPattern, 'i').test(title)) {
    out.push(qvProblem_('Task Title', 'no action asked for', 'GATE_ACTION',
      'The title does not ask for an action the gate recognises (check, '
      + 'update, review, fix, confirm and so on), so it may be held as a '
      + 'notice rather than sent as a task.', false));
  }

  var fields = ['Task Title', 'Instructions', 'Deliverable',
                'Acceptance Criteria'];
  var jargon = new RegExp(QV_RULES.systemLanguagePattern);
  for (var i = 0; i < fields.length; i++) {
    var text = qvText_(cells, fields[i]);
    var hit = text ? jargon.exec(text) : null;
    if (hit) {
      out.push(qvProblem_(fields[i], 'internal wording',
        'GATE_SYSTEM_LANGUAGE',
        fields[i] + ' contains "' + hit[0] + '", which is internal '
        + 'wording staff should not be shown. The gate holds a task whose '
        + 'own line carries it.', false));
    }
  }

  return out;
}

/**
 * The detail the publisher will build from this row - exactly
 * GoogleQueueReader.pending_rows' composition, so the gate preview judges
 * the string that will actually be submitted.
 */
function qvComposedDetail_(cells) {
  var instructions = qvText_(cells, 'Instructions');
  var deliverable = qvText_(cells, 'Deliverable');
  var acceptance = qvText_(cells, 'Acceptance Criteria');
  var parts = [];
  if (instructions) { parts.push(instructions); }
  if (deliverable) { parts.push('Expected deliverable: ' + deliverable); }
  if (acceptance) { parts.push('Done when: ' + acceptance); }
  return parts.join(' ');
}

/** MD-067 Q2: a number above zero, or one of the escapes it allows. */
function qvValueStated_(raw, text) {
  if (typeof raw === 'number') { return raw > 0; }
  var s = String(text || '').trim();
  if (!s) { return false; }
  var cleaned = s.replace(/£/g, '').replace(/,/g, '').trim();
  if (cleaned !== '' && !isNaN(Number(cleaned))) {
    return Number(cleaned) > 0;
  }
  return new RegExp(QV_RULES.valueTextPattern, 'i').test(s);
}

/**
 * The date this cell holds, or null.
 *
 * A real Date is used as given - a dated column hands one over. A string
 * is accepted only year-first: 03/04/2026 cannot be told from 04/03/2026,
 * and choosing one would silently move somebody's deadline.
 */
function qvParseDate_(raw, text) {
  if (raw instanceof Date && !isNaN(raw.getTime())) {
    return new Date(raw.getFullYear(), raw.getMonth(), raw.getDate());
  }
  var s = String(text || '').trim();
  if (!s) { return null; }
  var m = /^(\d{4})[-\/](\d{1,2})[-\/](\d{1,2})([ T].*)?$/.exec(s);
  if (!m) { return null; }
  var year = Number(m[1]), month = Number(m[2]), day = Number(m[3]);
  if (month < 1 || month > 12 || day < 1 || day > 31) { return null; }
  var d = new Date(year, month - 1, day);
  if (d.getFullYear() !== year || d.getMonth() !== month - 1
      || d.getDate() !== day) { return null; }
  return d;
}

function qvIso_(d) {
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-'
    + pad(d.getDate());
}

// ===========================================================================
// ONE ROW, JUDGED
// ===========================================================================

/**
 * The verdict on one row, and every problem behind it.
 *
 * A row that has already been published is reported as such and is never
 * called READY_TO_PUBLISH, whatever its fields say. That is this script's
 * part of preventing a duplicate: it cannot invite a second publish of a
 * task that already has a BP Ref. The guard that actually prevents one is
 * the idempotency key `DM-QUEUE-<Task ID>`, which
 * `task_delivery.existing_submission` looks up before every submission.
 */
/**
 * This workbook's Task ID namespace, from the generated checkpoint config.
 *
 * Read through a function, like prqTz_, because the config file may be
 * absent in a project this file was installed into on its own. There is
 * deliberately NO fallback prefix: guessing one would mean guessing
 * another team, and a Task ID is the thread tying a queue row to an
 * employee board. An empty answer turns the check below off instead.
 */
function qvNamespace_() {
  if (typeof DM_CHECKPOINT_CONFIG_ === 'function') {
    var cfg = DM_CHECKPOINT_CONFIG_();
    return {
      prefix: cfg.taskIdPrefix || '',
      issuing: cfg.taskIdIssuing || ''
    };
  }
  return { prefix: '', issuing: '' };
}


/**
 * What is wrong with the Task ID cell, in one sentence, or ''.
 *
 * ADVISORY ONLY, and that is the design rather than a shortcut. Task ID
 * is not one of QV_WRITABLE_HEADERS, so qvDecorate_ cannot colour it and
 * qvAssertWritable_ would throw if this returned a problem object. The
 * guard stays as it is: a validator that may write a background onto the
 * identity column is one edit away from writing a value there. So the
 * answer goes in the dialog and the sidebar, where a human reads it.
 *
 * Three things are caught, each of which reads as an id to someone
 * scanning the column while matching nothing in code:
 *
 *  - a nearly-right id - TMP-DM-1, or the retired DM-TSK-0001,
 *  - another team's id, which names a task on another queue,
 *  - a missing id on a queue whose ids are typed by hand, where nothing
 *    will come along later and fill it in.
 *
 * A BOT- row is left alone. It mirrors a task that already exists, it is
 * never published from this queue, and it is meant to fail the temporary
 * id shape.
 */
function qvTaskIdNote_(taskId) {
  var ns = qvNamespace_();
  if (!ns.prefix) { return ''; }
  var id = String(taskId || '').trim();
  var manual = ns.issuing === 'MANUAL_ONLY';

  if (!id) {
    return manual
      ? 'No Task ID. On this queue a Task ID is typed by hand, so nothing '
        + 'will issue one later: type the next unused ' + ns.prefix
        + 'NNNN before publishing.'
      : '';
  }
  if (id.toUpperCase().indexOf('BOT-') === 0) { return ''; }

  var shape = new RegExp(QV_RULES.taskIdPattern, 'i');
  if (!shape.test(id)) {
    return 'Task ID "' + id + '" is not a task reference. The form is '
      + ns.prefix + 'NNNN, with at least four digits. It is left exactly '
      + 'as typed - nothing here rewrites it - so correct it by hand.';
  }
  if (id.toUpperCase().indexOf(ns.prefix.toUpperCase()) !== 0) {
    return 'Task ID "' + id + '" belongs to another queue. This workbook '
      + 'issues ' + ns.prefix + 'NNNN, and the two are separate '
      + 'sequences, so this one names a task on somebody else board.';
  }
  return '';
}


function qvValidateRow_(grid, rowNumber) {
  var cells = qvReadRow_(grid, rowNumber);

  var taskId = qvText_(cells, QV_TASK_ID_HEADER);
  var bpRef = qvText_(cells, 'BP Ref (Phase 2)');
  var status = qvText_(cells, 'Current Status').toUpperCase();
  var sync = qvText_(cells, 'Sync Status').toUpperCase();

  var result = {
    row: rowNumber,
    taskId: taskId,
    bpRef: bpRef,
    assignee: qvText_(cells, 'Assigned To'),
    title: qvText_(cells, 'Task Title'),
    priority: qvText_(cells, 'Priority'),
    currentStatus: status,
    syncStatus: sync,
    verdict: QV_BLANK,
    note: '',
    taskIdNote: '',
    problems: [],
    warnings: [],
    cells: cells
  };

  var problems = qvMissingProblems_(cells);
  var anyFilled = problems.length < QV_RULES.required.length;

  if (!anyFilled && !taskId) {
    result.verdict = QV_BLANK;
    result.note = 'No required field is filled, so this is not a task row.';
    return result;
  }

  problems = problems.concat(qvValueProblems_(cells, grid.allowed));
  result.problems = problems;
  result.warnings = qvGatePreview_(cells);
  result.taskIdNote = qvTaskIdNote_(taskId);

  if (QV_RULES.closedStatuses.indexOf(status) !== -1) {
    result.verdict = QV_CLOSED;
    result.note = 'The row reads ' + status + ', so nothing is owed on it. '
      + 'Its fields are listed below for the record only.';
    return result;
  }

  if (bpRef || QV_RULES.publishedStates.indexOf(sync) !== -1) {
    result.verdict = QV_PUBLISHED;
    result.note = 'This task has already been published'
      + (bpRef ? ' as ' + bpRef : '')
      + (sync ? ' (Sync Status ' + sync + ')' : '')
      + '. Do not publish it again: a second submission would be a '
      + 'duplicate task on the employee\'s sheet. To change the task, '
      + 'raise a new row with its own Task ID.';
    return result;
  }

  if (sync && QV_RULES.syncStates.indexOf(sync) === -1) {
    result.problems.push(qvProblem_('Sync Status', 'sync status',
      'NOT_ALLOWED',
      'Sync Status reads "' + sync + '", which is not one of '
      + QV_RULES.syncStates.join(', ') + '. Nothing can act on it.'));
  }

  var missingCount = 0;
  for (var i = 0; i < result.problems.length; i++) {
    if (result.problems[i].rule === 'MISSING') { missingCount++; }
  }
  var blockingCount = 0;
  for (var j = 0; j < result.problems.length; j++) {
    if (result.problems[j].blocking) { blockingCount++; }
  }

  if (missingCount > 0) {
    result.verdict = QV_INCOMPLETE;
    result.note = missingCount + ' of the ' + QV_RULES.required.length
      + ' required fields ' + (missingCount === 1 ? 'is' : 'are')
      + ' empty. Fill them in and validate again.';
  } else if (blockingCount > 0) {
    result.verdict = QV_INVALID;
    result.note = 'Every required field is filled, but ' + blockingCount
      + ' of them ' + (blockingCount === 1 ? 'holds' : 'hold')
      + ' a value the rest of the system cannot act on. Correct '
      + (blockingCount === 1 ? 'it' : 'them') + ' and validate again.';
  } else {
    result.verdict = QV_READY;
    result.note = 'All ' + QV_RULES.required.length + ' required fields '
      + 'are present and valid'
      + (result.warnings.length
          ? ', with ' + result.warnings.length + ' gate warning(s) below'
          : '')
      + '. '
      + (taskId
          ? 'This row may be published.'
          : (qvNamespace_().issuing === 'MANUAL_ONLY'
              ? 'A Task ID is still needed, and on this queue it is typed '
                + 'by hand: no pass will issue one.'
              : 'A Task ID will be issued by the queue pass before it is '
                + 'published.'));
  }
  return result;
}

// ===========================================================================
// MARKING THE SHEET - backgrounds and notes only, in the twelve mandatory
// columns only. Nothing here writes a cell value.
// ===========================================================================

/**
 * Colour the offending cells and leave a note on each saying why.
 *
 * The guard is not a comment but a check: a header outside
 * QV_WRITABLE_HEADERS throws rather than being written. That is what
 * keeps a future edit to this file away from Task ID, BP Ref, Sync
 * Status, Current Status and the two formula columns.
 */
function qvDecorate_(grid, result) {
  if (result.verdict === QV_BLANK) { return 0; }
  qvClearRow_(grid, result.row);

  var worst = {};
  var all = result.problems.concat(result.warnings);
  var notes = {};

  for (var i = 0; i < all.length; i++) {
    var p = all[i];
    if (QV_WRITABLE_HEADERS.indexOf(p.field) === -1) {
      // Not a column this script may touch (for example Sync Status).
      // The problem is still reported in the dialog; it is only the
      // colouring that is refused.
      continue;
    }
    var column = grid.columnOf[p.field];
    if (!column) { continue; }
    if (p.blocking || !worst[column]) {
      worst[column] = p.blocking ? QV_FAIL_BG : (worst[column] || QV_WARN_BG);
    }
    notes[column] = (notes[column] ? notes[column] + '\n' : '')
      + (p.blocking ? 'FAIL: ' : 'WARN: ') + p.detail;
  }

  var marked = 0;
  var columns = Object.keys(notes);
  for (var k = 0; k < columns.length; k++) {
    var c = Number(columns[k]);
    qvAssertWritable_(grid, c);
    var cell = grid.sheet.getRange(result.row, c);
    cell.setBackground(worst[c] || QV_WARN_BG);
    cell.setNote(QV_NOTE_MARK + ' ' + notes[c]);
    marked++;
  }
  return marked;
}

/** Remove this script's marks from one row. Returns cells cleared. */
function qvClearRow_(grid, rowNumber) {
  var cleared = 0;
  for (var i = 0; i < QV_WRITABLE_HEADERS.length; i++) {
    var column = grid.columnOf[QV_WRITABLE_HEADERS[i]];
    if (!column) { continue; }
    var cell = grid.sheet.getRange(rowNumber, column);
    var note = cell.getNote();
    var hadNote = note && note.indexOf(QV_NOTE_MARK) === 0;
    var background = cell.getBackground();
    var hadColour = background === QV_FAIL_BG || background === QV_WARN_BG;
    if (hadNote) { cell.clearNote(); }
    if (hadColour) { cell.setBackground(null); }
    if (hadNote || hadColour) { cleared++; }
  }
  return cleared;
}

/** Throw unless this column is one of the twelve mandatory fields. */
function qvAssertWritable_(grid, column) {
  var header = grid.headerAt[column];
  if (QV_WRITABLE_HEADERS.indexOf(header) === -1) {
    throw new Error('Refusing to mark column ' + column + ' ("'
      + header + '"): this script may only decorate the '
      + QV_WRITABLE_HEADERS.length + ' mandatory task fields.');
  }
}

// ===========================================================================
// WHAT THE LEAD SEES
// ===========================================================================

var QV_STYLE = ''
  + 'body{font:13px/1.5 Roboto,Arial,sans-serif;color:#202124;margin:0;'
  + 'padding:14px}'
  + 'h2{font-size:15px;margin:0 0 2px}'
  + '.sub{color:#5f6368;font-size:12px;margin:0 0 12px}'
  + '.badge{display:inline-block;padding:4px 10px;border-radius:3px;'
  + 'font-weight:700;letter-spacing:.3px;font-size:12px}'
  + '.ready{background:#e6f4ea;color:#137333}'
  + '.fail{background:#fce8e6;color:#c5221f}'
  + '.pub{background:#e8f0fe;color:#1967d2}'
  + '.closed{background:#f1f3f4;color:#5f6368}'
  + '.note{margin:10px 0;padding:9px 11px;background:#f8f9fa;'
  + 'border-left:3px solid #dadce0;border-radius:2px}'
  + 'table{border-collapse:collapse;width:100%;margin-top:6px}'
  + 'th,td{text-align:left;padding:6px 7px;border-bottom:1px solid #e8eaed;'
  + 'vertical-align:top;font-size:12px}'
  + 'th{color:#5f6368;font-weight:600;background:#f8f9fa}'
  + '.f{color:#c5221f;font-weight:600;white-space:nowrap}'
  + '.w{color:#b06000;font-weight:600;white-space:nowrap}'
  + '.cell{font-weight:600;white-space:nowrap}'
  + 'h3{font-size:12px;text-transform:uppercase;letter-spacing:.6px;'
  + 'color:#5f6368;margin:16px 0 0}'
  + 'button{font:13px Roboto,Arial,sans-serif;padding:7px 14px;'
  + 'border:1px solid #dadce0;background:#fff;border-radius:3px;'
  + 'cursor:pointer}'
  + 'button:hover{background:#f1f3f4}'
  + '.row{border-bottom:1px solid #e8eaed;padding:9px 0}'
  + '.rowhead{font-weight:600}'
  + '.small{color:#5f6368;font-size:11px}';

function qvEscape_(s) {
  return String(s === null || s === undefined ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function qvBadgeClass_(verdict) {
  if (verdict === QV_READY) { return 'ready'; }
  if (verdict === QV_PUBLISHED) { return 'pub'; }
  if (verdict === QV_CLOSED) { return 'closed'; }
  return 'fail';
}

/** The one-row dialog. */
function qvDialogHtml_(result) {
  var h = ['<!DOCTYPE html><html><head><meta charset="utf-8">'
    + '<style>' + QV_STYLE + '</style></head><body>'];

  h.push('<h2>Row ' + result.row + ' &mdash; '
    + qvEscape_(result.title || '(no title)') + '</h2>');
  h.push('<p class="sub">'
    + qvEscape_(result.taskId || 'no Task ID yet') + ' &middot; '
    + qvEscape_(result.assignee || 'nobody assigned') + ' &middot; '
    + qvEscape_(result.priority || 'no priority') + '</p>');
  h.push('<span class="badge ' + qvBadgeClass_(result.verdict) + '">'
    + qvEscape_(result.verdict) + '</span>');
  h.push('<div class="note">' + qvEscape_(result.note) + '</div>');

  if (result.taskIdNote) {
    h.push('<div class="note">' + qvEscape_(result.taskIdNote) + '</div>');
  }

  if (result.problems.length) {
    h.push('<h3>Must be fixed</h3><table><tr><th>Field</th>'
      + '<th>Problem</th></tr>');
    for (var i = 0; i < result.problems.length; i++) {
      var p = result.problems[i];
      h.push('<tr><td class="cell">' + qvEscape_(p.field)
        + '<br><span class="' + (p.blocking ? 'f' : 'w') + '">'
        + qvEscape_(p.rule) + '</span></td><td>'
        + qvEscape_(p.detail) + '</td></tr>');
    }
    h.push('</table>');
  }

  if (result.warnings.length) {
    h.push('<h3>Quality gate warnings (do not block publishing)</h3>'
      + '<table><tr><th>Field</th><th>What the gate will say</th></tr>');
    for (var j = 0; j < result.warnings.length; j++) {
      var w = result.warnings[j];
      h.push('<tr><td class="cell">' + qvEscape_(w.field)
        + '<br><span class="w">' + qvEscape_(w.rule) + '</span></td><td>'
        + qvEscape_(w.detail) + '</td></tr>');
    }
    h.push('</table>');
  }

  if (!result.problems.length && !result.warnings.length) {
    h.push('<h3>Nothing to fix</h3><p>Every mandatory field is present, '
      + 'every value is one the publisher and the quality gate accept, and '
      + 'the deadline is not before the assignment date.</p>');
  }

  h.push('<p class="small">The offending cells have been coloured and '
    + 'given a note beginning ' + qvEscape_(QV_NOTE_MARK) + '. No cell '
    + 'value was changed. Task Queue &rarr; Clear Validation Highlights '
    + 'removes the marks.</p>');
  h.push('</body></html>');
  return h.join('');
}

/** The all-rows sidebar. */
function qvSidebarHtml_(results) {
  var counts = {};
  for (var i = 0; i < results.length; i++) {
    counts[results[i].verdict] = (counts[results[i].verdict] || 0) + 1;
  }

  var h = ['<!DOCTYPE html><html><head><meta charset="utf-8">'
    + '<style>' + QV_STYLE + '</style></head><body>'];
  h.push('<h2>' + results.length + ' task row'
    + (results.length === 1 ? '' : 's') + '</h2>');

  var order = [QV_READY, QV_INCOMPLETE, QV_INVALID, QV_PUBLISHED, QV_CLOSED];
  var summary = [];
  for (var k = 0; k < order.length; k++) {
    if (counts[order[k]]) {
      summary.push(counts[order[k]] + ' ' + order[k]);
    }
  }
  h.push('<p class="sub">' + qvEscape_(summary.join(' &middot; ')
    || 'nothing on the tab yet') + '</p>');
  h.push('<button onclick="rerun()">Re-validate</button>'
    + '<span id="busy" class="small"></span>');

  for (var r = 0; r < results.length; r++) {
    var row = results[r];
    h.push('<div class="row"><div class="rowhead">Row ' + row.row + ' '
      + '<span class="badge ' + qvBadgeClass_(row.verdict) + '">'
      + qvEscape_(row.verdict) + '</span></div>');
    h.push('<div class="small">'
      + qvEscape_(row.taskId || 'no Task ID') + ' &middot; '
      + qvEscape_(row.assignee || 'nobody') + ' &middot; '
      + qvEscape_(row.title || '(no title)') + '</div>');
    var lines = [];
    for (var p = 0; p < row.problems.length; p++) {
      lines.push('<span class="'
        + (row.problems[p].blocking ? 'f' : 'w') + '">'
        + qvEscape_(row.problems[p].field) + '</span> '
        + qvEscape_(row.problems[p].rule));
    }
    for (var w = 0; w < row.warnings.length; w++) {
      lines.push('<span class="w">'
        + qvEscape_(row.warnings[w].field) + '</span> '
        + qvEscape_(row.warnings[w].rule));
    }
    if (lines.length) {
      h.push('<div class="small">' + lines.join('<br>') + '</div>');
    }
    h.push('</div>');
  }

  h.push('<p class="small">Open a row and use Task Queue &rarr; Validate '
    + 'Selected Task for the full explanation of each problem. This '
    + 'sidebar changes no cell value.</p>');
  h.push('<script>function rerun(){'
    + 'document.getElementById("busy").textContent=" checking...";'
    + 'google.script.run.withSuccessHandler(function(html){'
    + 'document.open();document.write(html);document.close();})'
    + '.withFailureHandler(function(e){'
    + 'document.getElementById("busy").textContent=" "+e.message;})'
    + '.qvValidateAllHtml();}</script>');
  h.push('</body></html>');
  return h.join('');
}
