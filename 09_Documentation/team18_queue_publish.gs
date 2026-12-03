/**
 * Team 18 Central Task Queue - Publish Selected Task (Apps Script client)
 *
 * A THIRD file to add alongside team18_queue_validation.gs and its
 * triggers file. Add it; delete nothing.
 *
 * THE MENU LIVES IN team18_queue_validation.gs
 * This file defines the three publishing ACTIONS. It does not build a menu.
 * `qvAddMenu` offers them inside the single `Task Queue` menu, and only when
 * this file is present in the project (`qvPublishClientPresent_`), so the menu
 * can never advertise an action that is not installed.
 *
 * This file deliberately contains NO validation rules. The rule mirror
 * lives in team18_queue_validation.gs (QV_RULES), which
 * 06_QA/tests/test_queue_rules_gs_parity.py keeps in step with
 * collector.queue_rules. Duplicating a single rule here would create a
 * third copy that nothing tests. All this file does is talk HTTP.
 *
 * It writes no cell value. The BP Ref and Sync Status write-back is done
 * server-side by the Python chain (sync_queue_to_board.write_back), where
 * the audit log and the idempotency key already live. Apps Script only
 * reads the selected row's Task ID and shows what the server said.
 *
 * Two Script Properties are required:
 *
 *   PH_PUBLISH_API_URL     https://<host>  - no trailing slash, HTTPS only
 *   PH_PUBLISH_API_TOKEN   the bearer token
 *
 * The token is never written to a cell, never logged, and never shown in
 * a dialog. getProperty returns it straight into the request header.
 *
 * NOTHING IS DEPLOYED YET. Until PH_PUBLISH_API_URL points at a reviewed,
 * publicly-trusted HTTPS host, "Test API Connection" will fail and that
 * is the correct behaviour - it is not evidence of a bug in this file.
 */

var PUB_PROP_URL = 'PH_PUBLISH_API_URL';
var PUB_PROP_TOKEN = 'PH_PUBLISH_API_TOKEN';
var PUB_TASK_ID_HEADER = 'Task ID';
var PUB_TIMEOUT_NOTE = 'The API did not answer. Nothing was published.';


/**
 * RETIRED - deliberately does nothing. Do not delete.
 *
 * This used to build a second top-level menu called `Task Publish`. Its three
 * items now live in the single `Task Queue` menu, built by `qvAddMenu` in
 * team18_queue_validation.gs, which is what the lead was asking for: one menu,
 * in the order validate -> test -> check -> publish.
 *
 * It is kept as a no-op rather than removed because an `onOpen` somewhere in
 * this project may already call it. Deleting it would turn that into
 * "Script function pubOnOpen could not be found" at every file open - and an
 * error thrown from a simple trigger puts a red bar in front of whoever opened
 * the sheet, for a function that no longer needs to do anything. Emptying it
 * makes the call harmless instead.
 *
 * The three menu actions below are unchanged and are now reached from
 * `Task Queue`.
 */
function pubOnOpen() {
  // Intentionally empty. qvAddMenu() owns the menu.
}


/** Both properties, or a dialog naming exactly what is missing. */
function pubConfig_() {
  var props = PropertiesService.getScriptProperties();
  var url = (props.getProperty(PUB_PROP_URL) || '').trim();
  var token = (props.getProperty(PUB_PROP_TOKEN) || '').trim();

  var missing = [];
  if (!url) { missing.push(PUB_PROP_URL); }
  if (!token) { missing.push(PUB_PROP_TOKEN); }
  if (missing.length) {
    throw new Error(
      'Not configured. Set ' + missing.join(' and ') + ' under\n' +
      'Extensions > Apps Script > Project Settings > Script Properties.\n\n' +
      'Nothing was sent.');
  }

  // A bearer token must never travel in clear text. Apps Script will
  // happily POST to http://, so this is checked here rather than hoped for.
  if (url.toLowerCase().indexOf('https://') !== 0) {
    throw new Error(
      PUB_PROP_URL + ' is not HTTPS:\n  ' + url + '\n\n' +
      'The token would be sent unencrypted. Refusing.\n' +
      'Nothing was sent.');
  }
  while (url.charAt(url.length - 1) === '/') {
    url = url.substring(0, url.length - 1);
  }
  return { url: url, token: token };
}


/** One request. Returns {code, body}. The token stays in the header. */
function pubCall_(method, path, payload) {
  var cfg = pubConfig_();
  var options = {
    method: method,
    contentType: 'application/json',
    headers: { Authorization: 'Bearer ' + cfg.token },
    muteHttpExceptions: true,
    validateHttpsCertificates: true,
    followRedirects: false
  };
  if (payload) { options.payload = JSON.stringify(payload); }

  var res;
  try {
    res = UrlFetchApp.fetch(cfg.url + path, options);
  } catch (err) {
    // err.message can contain the URL but never the header, so this is
    // safe to show. Do not append the token to it.
    throw new Error(PUB_TIMEOUT_NOTE + '\n\n' + err.message);
  }
  var code = res.getResponseCode();
  var text = res.getContentText();
  var body;
  try {
    body = JSON.parse(text);
  } catch (e) {
    body = { error: 'the API returned a non-JSON response', raw: text.substring(0, 500) };
  }
  return { code: code, body: body };
}


/** The Task ID of the selected row, or null. Reads only. */
function pubSelectedTaskId_() {
  var sheet = SpreadsheetApp.getActiveSheet();
  var row = sheet.getActiveRange().getRow();
  var headers = sheet.getRange(1, 1, Math.min(10, sheet.getLastRow()),
                               sheet.getLastColumn()).getValues();
  var headerRow = -1, col = -1;
  for (var r = 0; r < headers.length; r++) {
    for (var c = 0; c < headers[r].length; c++) {
      if (String(headers[r][c]).trim() === PUB_TASK_ID_HEADER) {
        headerRow = r + 1; col = c + 1; break;
      }
    }
    if (col > 0) { break; }
  }
  if (col < 0) {
    throw new Error('No "' + PUB_TASK_ID_HEADER + '" column found on this tab.');
  }
  if (row <= headerRow) {
    throw new Error('Select a task row first (you are on the header).');
  }
  var id = String(sheet.getRange(row, col).getValue() || '').trim();
  return { id: id, row: row };
}


/** /health only. Publishes nothing, reads no task. THE SAFE TEST. */
function pubTestConnection() {
  var ui = SpreadsheetApp.getUi();
  try {
    var r = pubCall_('get', '/health', null);
    if (r.code === 401) {
      ui.alert('Connection reached the API, but the token was rejected.\n\n' +
               'Check PH_PUBLISH_API_TOKEN. Nothing was published.');
      return;
    }
    if (r.code !== 200) {
      ui.alert('API answered ' + r.code + '\n\n' +
               (r.body.error || '') + '\n\nNothing was published.');
      return;
    }
    var b = r.body;
    ui.alert(
      'API CONNECTION OK\n\n' +
      'service              : ' + b.service + '\n' +
      'server time          : ' + b.time + '\n' +
      'TLS                  : ' + b.tls + '\n' +
      'publishing enabled   : ' + b.publishing_enabled + '\n' +
      'writes permitted     : ' + b.delivery_writes_permitted + '\n' +
      'approved publishers  : ' + (b.approved_publishers || []).join(', ') + '\n' +
      'publish cutoff       : ' + b.publish_cutoff + '\n\n' +
      'blockers:\n  ' + (b.delivery_blockers || ['none']).join('\n  ') + '\n\n' +
      'This test publishes nothing.');
  } catch (err) {
    ui.alert(String(err.message || err));
  }
}


/** Full server-side verdict for the selected row. Submits nothing. */
function pubValidateSelected() {
  var ui = SpreadsheetApp.getUi();
  try {
    var sel = pubSelectedTaskId_();
    if (!sel.id) {
      ui.alert('Row ' + sel.row + ' has no Task ID yet, so nothing can be ' +
               'published against it.\n\nThe 08:30 pass issues one, or run ' +
               'issue_task_ids.py.');
      return;
    }
    var r = pubCall_('post', '/validate', { temp_ref: sel.id });
    if (r.code !== 200) {
      ui.alert('API answered ' + r.code + '\n\n' + (r.body.error || '') +
               '\n\nNothing was published.');
      return;
    }
    ui.alert(pubVerdictText_(sel.id, r.body.verdict) +
             '\n\nThis check publishes nothing.');
  } catch (err) {
    ui.alert(String(err.message || err));
  }
}


function pubVerdictText_(id, v) {
  if (!v) { return id + ': the API returned no verdict.'; }
  if (!v.found) {
    return id + '\n\nNot found on the queue tab.';
  }
  var lines = [
    id,
    '',
    'publishable        : ' + v.publishable,
    'eligible           : ' + v.eligible,
    'gate pre-flight ok : ' + v.gate_preflight_ok,
    'publisher          : ' + v.publisher_label +
      ' (approved: ' + v.publisher_approved + ')',
    'sync status        : ' + (v.sync_status || '(blank)'),
    'BP Ref on sheet    : ' + (v.bp_ref_on_sheet || '(none)'),
    'idempotency key    : ' + v.source_ref
  ];
  if ((v.missing_fields || []).length) {
    lines.push('', 'missing fields     : ' + v.missing_fields.join(', '));
  }
  if ((v.invalid_fields || []).length) {
    lines.push('invalid fields     : ' + v.invalid_fields.join(', '));
  }
  if ((v.reasons || []).length) {
    lines.push('', 'why not publishable:');
    for (var i = 0; i < v.reasons.length; i++) {
      lines.push('  - ' + v.reasons[i]);
    }
  }
  if ((v.gate_needs_live_check || []).length) {
    lines.push('', 'only the live gate can judge:');
    for (var j = 0; j < v.gate_needs_live_check.length; j++) {
      lines.push('  - ' + v.gate_needs_live_check[j]);
    }
  }
  return lines.join('\n');
}


/**
 * Publish. Validates first, shows the verdict, and asks before sending.
 * A task that reaches an employee is not something a stray click should do.
 */
function pubPublishSelected() {
  var ui = SpreadsheetApp.getUi();
  try {
    var sel = pubSelectedTaskId_();
    if (!sel.id) {
      ui.alert('Row ' + sel.row + ' has no Task ID. Nothing to publish.');
      return;
    }

    var check = pubCall_('post', '/validate', { temp_ref: sel.id });
    if (check.code !== 200) {
      ui.alert('API answered ' + check.code + ' on the pre-check.\n\n' +
               (check.body.error || '') + '\n\nNothing was published.');
      return;
    }
    var v = check.body.verdict || {};
    if (!v.publishable) {
      ui.alert(pubVerdictText_(sel.id, v) +
               '\n\nNOT PUBLISHED - the checks above have to pass first.');
      return;
    }

    var ok = ui.alert(
      'Publish ' + sel.id + '?',
      pubVerdictText_(sel.id, v) +
      '\n\nThis sends the task to the employee. It cannot be unsent.',
      ui.ButtonSet.YES_NO);
    if (ok !== ui.Button.YES) {
      ui.alert('Cancelled. Nothing was published.');
      return;
    }

    var r = pubCall_('post', '/publish',
                     { temp_ref: sel.id, publisher: Session.getActiveUser().getEmail() });
    var b = r.body || {};
    if (r.code === 200 && b.submitted) {
      ui.alert('PUBLISHED\n\n' + sel.id + '  ->  ' + b.bp_ref + '\n' +
               'state: ' + b.state + '\n\n' + (b.reason || '') +
               '\n\nThe BP Ref was written back by the server. Refresh the ' +
               'tab to see it.');
    } else if (r.code === 200 && b.recovered) {
      ui.alert('ALREADY PUBLISHED\n\n' + sel.id + ' already has ' +
               b.bp_ref + '. Nothing was sent a second time ' +
               '(idempotency key ' + (v.source_ref || '') + ').');
    } else if (r.code === 200 && b.would_submit) {
      ui.alert('DRY RUN\n\nEvery check passed, but the server is running ' +
               'without publishing enabled, so nothing was sent.\n\n' +
               (b.note || ''));
    } else {
      ui.alert('NOT PUBLISHED (' + r.code + ')\n\n' +
               (b.error || '') + '\n' + (b.detail || '') + '\n\n' +
               pubVerdictText_(sel.id, b.verdict));
    }
  } catch (err) {
    ui.alert(String(err.message || err));
  }
}
