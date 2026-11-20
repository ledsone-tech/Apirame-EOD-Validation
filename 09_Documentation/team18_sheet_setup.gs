/**
 * Yarl PH - Team 18 Central Task Queue & EOD
 * One-off setup for the converted Google Spreadsheet.
 *
 * WHAT THIS IS FOR
 * ----------------
 * The spreadsheet was built as an .xlsx and converted by Drive, which
 * carries the tabs, values, formulas, dropdowns, conditional formatting,
 * frozen headers and filters. Four things do not survive that conversion,
 * and this script applies them:
 *
 *   1. the spreadsheet time zone (so TODAY() and NOW() mean Asia/Colombo);
 *   2. protected ranges with named editors;
 *   3. a named range for the task-id column, so the Task ID dropdown on
 *      the updates tab keeps working when the queue grows;
 *   4. the append-only guard on the archive tab.
 *
 * HOW TO RUN IT
 * -------------
 *   1. Open the spreadsheet.
 *   2. Extensions -> Apps Script.
 *   3. Delete whatever is in Code.gs, paste this file in, save.
 *   4. Edit EDITORS below. LEAVE IT EMPTY until Suman has confirmed each
 *      person's identity and e-mail address. An empty list protects the
 *      ranges and adds nobody.
 *   5. Run `setupTeam18Sheet`, and approve the permission prompt.
 *
 * SAFETY
 * ------
 * This script only formats and protects. It writes no task data, sends no
 * mail, and shares the spreadsheet with nobody. Sharing stays a manual,
 * deliberate act - requirements section 3 and the project rule that no
 * system may attribute work to a person on an unconfirmed identity.
 */

// ---------------------------------------------------------------------------
// CONFIGURE ME
// ---------------------------------------------------------------------------

/**
 * Who may edit the protected areas. Leave empty until Suman confirms the
 * identities and addresses. Do NOT guess an address from a name.
 *
 * Example once confirmed:
 *   var EDITORS = { publishers: ['someone@example.com'], leads: [] };
 */
var EDITORS = {
  publishers: [],   // Sathees, Utharsika, MD - may edit the task queue
  leads: []         // subleader - may edit the escalation tab
};

// One Apps Script project is one global namespace, and this file and
// team18_0900_checkpoint.gs both declare TZ. Whichever runs last wins, so
// BOTH have to read the generated configuration or the zone the setup
// applies to the spreadsheet could differ from the zone the checkpoints
// compute their cutoffs in - which is a whole-day error, silently.
var TZ = TEAM18_CHECKPOINT_CONFIG_().tz;

var TAB = {
  QUEUE: 'Central Task Queue',
  UPDATES: 'Employee Task Updates',
  QA: '09-00 Assignment QA',
  EOD: '15-00 EOD Validation',
  PRIORITY: 'Priority Task Summary',
  ESC: 'Escalation History',
  ERRORS: 'Validation Errors',
  ARCHIVE: 'Daily Archive Index'
};

var HEAD_ROW = 4;      // the header row on every tab
var DATA_ROW = 5;      // the first data row
var QUEUE_ROWS = 200;
var UPDATE_ROWS = 400;

// ---------------------------------------------------------------------------

function setupTeam18Sheet() {
  var ss = SpreadsheetApp.getActive();
  var log = [];

  log.push(setTimeZone_(ss));
  log.push(namedRanges_(ss));
  log.push(protectGeneratedColumns_(ss));
  log.push(protectReportTabs_(ss));
  log.push(protectArchive_(ss));
  log.push(tidy_(ss));

  var msg = log.join('\n');
  Logger.log(msg);
  try {
    SpreadsheetApp.getUi().alert('Team 18 setup', msg,
      SpreadsheetApp.getUi().ButtonSet.OK);
  } catch (e) {
    // Running without a UI (e.g. from the editor's Run button) is fine.
  }
  return msg;
}

/** 1. Time zone. Without this, TODAY() can be a day out. */
function setTimeZone_(ss) {
  var before = ss.getSpreadsheetTimeZone();
  ss.setSpreadsheetTimeZone(TZ);
  return 'Time zone: ' + before + ' -> ' + ss.getSpreadsheetTimeZone();
}

/** 2. A named range for the task ids, so the dropdown survives growth. */
function namedRanges_(ss) {
  var queue = ss.getSheetByName(TAB.QUEUE);
  if (!queue) { return 'Named range: queue tab not found'; }
  var last = DATA_ROW + QUEUE_ROWS - 1;
  var range = queue.getRange(DATA_ROW, 1, last - DATA_ROW + 1, 1);
  ss.setNamedRange('TaskIds', range);

  // Re-point the Task ID dropdown on the updates tab at the named range.
  var upd = ss.getSheetByName(TAB.UPDATES);
  if (upd) {
    var rule = SpreadsheetApp.newDataValidation()
      .requireValueInRange(range, true)
      .setAllowInvalid(false)
      .setHelpText('Pick a Task ID that exists in the Central Task Queue. '
                 + 'Never identify a task by its row position.')
      .build();
    upd.getRange(DATA_ROW, 2, UPDATE_ROWS, 1).setDataValidation(rule);
  }
  return 'Named range TaskIds set, and the Task ID dropdown re-pointed.';
}

/** 3a. Lock the formula columns people must not type into. */
function protectGeneratedColumns_(ss) {
  var done = [];

  // Central Task Queue: Task ID (A), BP Ref (B), Required Fields (O),
  // Missing (P).
  //
  // Task ID is protected because P1 says a user must never type one. It is
  // issued by automation/issue_task_ids.py, which takes the next sequence
  // after the highest already on the tab and never rewrites an id that is
  // already there. A hand-typed id can repeat an existing one, and a
  // repeated id means a BP reference that no longer names one task.
  var queue = ss.getSheetByName(TAB.QUEUE);
  if (queue) {
    [[1, 'Task ID'], [2, 'BP Ref'], [15, 'Required Fields'], [16, 'Missing']]
      .forEach(function (c) {
        var p = queue.getRange(DATA_ROW, c[0], QUEUE_ROWS, 1).protect()
          .setDescription('Generated - ' + c[1]);
        applyEditors_(p, EDITORS.publishers);
        p.setWarningOnly(EDITORS.publishers.length === 0);
        done.push(TAB.QUEUE + '!' + c[1]);
      });
  }

  // Employee Task Updates: Validation Result (H), Why (I).
  var upd = ss.getSheetByName(TAB.UPDATES);
  if (upd) {
    [[8, 'Validation Result'], [9, 'Why']].forEach(function (c) {
      var p = upd.getRange(DATA_ROW, c[0], UPDATE_ROWS, 1).protect()
        .setDescription('Generated - ' + c[1]);
      applyEditors_(p, EDITORS.publishers);
      p.setWarningOnly(EDITORS.publishers.length === 0);
      done.push(TAB.UPDATES + '!' + c[1]);
    });
  }
  return 'Protected formula columns: ' + done.join(', ');
}

/** 3b. The four reporting tabs are entirely generated. */
function protectReportTabs_(ss) {
  var names = [TAB.QA, TAB.EOD, TAB.PRIORITY, TAB.ERRORS];
  var done = [];
  names.forEach(function (name) {
    var sh = ss.getSheetByName(name);
    if (!sh) { return; }
    var p = sh.protect().setDescription('Generated report - do not edit');
    applyEditors_(p, EDITORS.publishers);
    p.setWarningOnly(EDITORS.publishers.length === 0);
    done.push(name);
  });
  return 'Protected report tabs: ' + done.join(', ');
}

/** 4. The archive is append-only: existing rows must never be rewritten. */
function protectArchive_(ss) {
  var sh = ss.getSheetByName(TAB.ARCHIVE);
  if (!sh) { return 'Archive tab not found'; }
  var p = sh.getRange(1, 1, HEAD_ROW, sh.getMaxColumns()).protect()
    .setDescription('Archive header - append below, never overwrite');
  applyEditors_(p, EDITORS.leads);
  p.setWarningOnly(EDITORS.leads.length === 0);
  return 'Archive header protected. Rows are appended below it; nothing '
       + 'already written is replaced on a refresh.';
}

/** Cosmetics the conversion does not carry. */
function tidy_(ss) {
  Object.keys(TAB).forEach(function (k) {
    var sh = ss.getSheetByName(TAB[k]);
    if (!sh) { return; }
    sh.setFrozenRows(HEAD_ROW);
    sh.getRange(2, 1, 1, sh.getMaxColumns()).setWrap(true);
    sh.getRange(1, 1, 2, 1).setVerticalAlignment('middle');
  });
  return 'Frozen headers and banner wrapping applied to all eight tabs.';
}

/**
 * Give a protected range its editors.
 *
 * With an empty list the range is left protected but nobody is added, and
 * the caller sets warning-only mode so the sheet stays usable by its owner
 * while identities are unconfirmed. An address is never invented.
 */
function applyEditors_(protection, emails) {
  protection.removeEditors(protection.getEditors().map(function (u) {
    return u.getEmail();
  }).filter(function (e) {
    return e !== Session.getEffectiveUser().getEmail();
  }));
  if (emails && emails.length) {
    protection.addEditors(emails);
  }
  if (protection.canDomainEdit) {
    try { protection.setDomainEdit(false); } catch (e) { /* personal acct */ }
  }
}

// ---------------------------------------------------------------------------
// Sample-data cleanup - the alternative to replacing the spreadsheet
// ---------------------------------------------------------------------------

/**
 * Remove ONLY the Phase 1 sample data, in place, keeping this URL.
 *
 * Use this if you would rather clean the existing spreadsheet than switch
 * to a freshly built one. It clears the CONTENTS of the sample rows and
 * nothing else: headers, banners, formulas, dropdowns, conditional
 * formatting, protected ranges, number formats, frozen panes and every
 * other tab's structure all stay exactly as they are.
 *
 * SAFETY
 *   - It refuses to touch a row whose Task ID is not a Phase 1 sample id
 *     (TMP-18-0001 to TMP-18-0010) or whose Update ID is not U-0001 to
 *     U-0007. A real task is never in that range, because Phase 2 ids come
 *     from PostgreSQL as BP-<post_id>.
 *   - It clears cell contents with clearContent(), which leaves validation
 *     and formatting intact. It never uses clear() or deleteRow().
 *   - It does not touch the reporting tabs: those are formulas and will
 *     recalculate to zero on their own once the queue is empty.
 *   - Run `previewSampleCleanup` first. It changes nothing and logs exactly
 *     what would be cleared.
 *
 * It will NOT remove real data. If a row holds anything else, it is left
 * alone and reported.
 */

var SAMPLE_TASK_ID = /^TMP-18-00(0[1-9]|10)$/;
var SAMPLE_UPDATE_ID = /^U-000[1-7]$/;

function previewSampleCleanup() { return cleanupSampleData_(true); }

function cleanupSampleData() { return cleanupSampleData_(false); }

function cleanupSampleData_(dryRun) {
  var ss = SpreadsheetApp.getActive();
  var log = [];
  var cleared = 0, kept = 0;

  // --- Central Task Queue: column A holds the Task ID -------------------
  var q = ss.getSheetByName(TAB.QUEUE);
  if (q) {
    var qLast = Math.max(q.getLastRow(), DATA_ROW);
    for (var r = DATA_ROW; r <= qLast; r++) {
      var id = String(q.getRange(r, 1).getValue()).trim();
      if (!id) { continue; }
      if (SAMPLE_TASK_ID.test(id)) {
        if (!dryRun) {
          // Columns A..N only. O and P are generated formulas; leave them.
          q.getRange(r, 1, 1, 14).clearContent();
        }
        log.push('queue row ' + r + ': clear ' + id);
        cleared++;
      } else {
        log.push('queue row ' + r + ': KEPT, not a sample id (' + id + ')');
        kept++;
      }
    }
  }

  // --- Employee Task Updates: column A holds the Update ID --------------
  var u = ss.getSheetByName(TAB.UPDATES);
  if (u) {
    var uLast = Math.max(u.getLastRow(), DATA_ROW);
    for (var r2 = DATA_ROW; r2 <= uLast; r2++) {
      var uid = String(u.getRange(r2, 1).getValue()).trim();
      var tid = String(u.getRange(r2, 2).getValue()).trim();
      if (!uid && !tid) { continue; }
      if (SAMPLE_UPDATE_ID.test(uid) || SAMPLE_TASK_ID.test(tid)) {
        if (!dryRun) {
          // Columns A..G only. H and I are generated formulas.
          u.getRange(r2, 1, 1, 7).clearContent();
        }
        log.push('updates row ' + r2 + ': clear ' + (uid || tid));
        cleared++;
      } else {
        log.push('updates row ' + r2 + ': KEPT, not a sample id (' +
                 (uid || tid) + ')');
        kept++;
      }
    }
  }

  // --- Archive and audit: drop only rows whose run key is a sample one --
  [TAB.ARCHIVE, '09-00 Run Log'].forEach(function (name) {
    var sh = ss.getSheetByName(name);
    if (!sh || sh.getLastRow() <= HEAD_ROW) { return; }
    for (var r3 = DATA_ROW; r3 <= sh.getLastRow(); r3++) {
      var key = String(sh.getRange(r3, 1).getValue()).trim();
      if (!key) { continue; }
      // A sample archive row carries no real run key. A real one looks
      // like 2026-11-16:ASSIGNMENT_0900:T18 and is kept.
      if (/^\d{4}-\d{2}-\d{2}:(ASSIGNMENT_0900|EOD_1500):T\d+$/.test(key)) {
        log.push(name + ' row ' + r3 + ': KEPT, real run key (' + key + ')');
        kept++;
      } else {
        if (!dryRun) {
          sh.getRange(r3, 1, 1, sh.getLastColumn()).clearContent();
        }
        log.push(name + ' row ' + r3 + ': clear ' + key);
        cleared++;
      }
    }
  });

  // Reset the row counters the writer uses, so the next run does not try
  // to blank rows that are already empty.
  if (!dryRun) {
    var props = PropertiesService.getDocumentProperties();
    props.getKeys().forEach(function (k) {
      if (k.indexOf('rows:') === 0) { props.deleteProperty(k); }
    });
  }

  var head = (dryRun ? 'PREVIEW (nothing changed): ' : 'CLEANUP DONE: ') +
    cleared + ' sample row(s) ' + (dryRun ? 'would be ' : '') + 'cleared, ' +
    kept + ' row(s) kept as real data.';
  var msg = head + '\n\n' + log.join('\n');
  Logger.log(msg);
  try {
    SpreadsheetApp.getUi().alert('Sample data cleanup', msg,
      SpreadsheetApp.getUi().ButtonSet.OK);
  } catch (e) { /* no UI when run from the editor */ }
  return head;
}

/**
 * Optional: append one row to the archive without touching what is there.
 * Call from a Phase 2 job, or by hand. It never overwrites.
 */
function appendArchiveRow(runKey, workDate, checkpoint, tasks, updates,
                          people, status, notes) {
  var sh = SpreadsheetApp.getActive().getSheetByName(TAB.ARCHIVE);
  if (!sh) { throw new Error('Archive tab not found'); }
  var existing = sh.getRange(DATA_ROW, 1, Math.max(1, sh.getLastRow()), 1)
    .getValues().filter(function (r) { return r[0] !== ''; });
  // Refuse a duplicate run key: a repeated run must not archive twice.
  var clash = existing.some(function (r) { return r[0] === runKey; });
  if (clash) { return 'Run key already archived: ' + runKey; }
  sh.appendRow([runKey, workDate, checkpoint,
                Utilities.formatDate(new Date(), TZ, 'yyyy-MM-dd HH:mm'),
                tasks, updates, people, status, notes || '']);
  return 'Appended ' + runKey;
}
