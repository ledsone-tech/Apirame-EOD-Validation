/**
 * Runs each GENERATED team's Apps Script against the in-memory sheet in
 * `fake_sheet.js` and asserts what it decides.
 *
 *   node 06_QA/tests/gs/test_team_queue_validation_gs.js
 *
 * `test_queue_validation_gs.js` is the deep behavioural suite and stays
 * pointed at Team 18, which is the source of truth for the rules. This
 * file asks a different and narrower question about teams 19, 22 and 23:
 *
 *   the generator rewrote 1200 lines of JavaScript by string
 *   substitution - does the result still LOAD AND RUN, and did the
 *   rewrite put THIS team's identity in it rather than Team 18's?
 *
 * A substitution table cannot be trusted on a `--check` diff alone. A
 * table that renamed `TEAM18_CHECKPOINT_CONFIG_` in its declaration but
 * missed one call site produces a file that passes every text test, then
 * silently falls back to `{prefix: '', issuing: ''}` at run time and
 * accepts any Task ID a lead types. Only executing it finds that.
 *
 * Every row here is synthetic. No real person is named, no real product
 * id appears, and no Google spreadsheet is opened. NOTHING IS PUBLISHED
 * and no publishing action is called.
 */

'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');
const fake = require('./fake_sheet.js');

const DOCS = path.join(__dirname, '..', '..', '..', '09_Documentation');

/**
 * The teams this covers, and the identity each generated file must carry.
 *
 * `prefix` duplicates `config/team<N>_pilot.json -> task_id_prefix` on
 * purpose. The Python test (`test_team_apps_script.py`) asserts the .gs
 * matches the JSON; this one asserts the RUNNING code reports the same
 * thing, so a drift has to get past two different kinds of check.
 */
const TEAMS = [
  { key: 'team19', token: '19', label: 'Team 19', prefix: 'TMP-19-' },
  { key: 'team22', token: '22', label: 'Team 22', prefix: 'TMP-22-' },
  { key: 'team23', token: '23', label: 'Team 23', prefix: 'TMP-23-' }
];

let passed = 0;
const failures = [];

function check(name, condition, detail) {
  if (condition) { passed++; console.log('  ok   ' + name); }
  else {
    failures.push(name + (detail ? ' -- ' + detail : ''));
    console.log('  FAIL ' + name + (detail ? ' -- ' + detail : ''));
  }
}

function equal(name, got, want) {
  check(name, got === want,
    'got ' + JSON.stringify(got) + ', want ' + JSON.stringify(want));
}

/**
 * One team's project in one sandbox, which is what Apps Script gives it:
 * one global namespace per project, however many files.
 *
 * The config file is loaded FIRST only for readability - Apps Script
 * hoists every function declaration in a project before it runs any
 * file's top-level statement, which is the whole reason the config is a
 * function and not a set of `var`s.
 *
 * `queue_publish` is deliberately absent for these teams, so it is not
 * loaded here and `qvPublishClientPresent_` is expected to say so.
 */
function load(team, rows) {
  const sandbox = { console, Date, RegExp, Math, Object, Number, String,
                    isNaN, JSON, Array, Error };
  sandbox.globalThis = sandbox;
  const installed = fake.install(sandbox, rows);
  vm.createContext(sandbox);
  for (const stem of ['checkpoint_config', 'queue_validation',
                      'queue_request']) {
    const file = path.join(DOCS, team.key + '_' + stem + '.gs');
    vm.runInContext(fs.readFileSync(file, 'utf8'), sandbox,
      { filename: file });
  }
  return { gs: sandbox, sheet: installed.sheet, alerts: installed.alerts,
           dialogs: installed.dialogs, menus: installed.menus,
           logs: installed.logs };
}

/** A row that passes every check, with this team's Task ID namespace. */
function validRow(team, overrides) {
  const row = {
    'Task ID': team.prefix + '0101',
    'Assigned To': 'Member One',
    'Publisher': 'Publisher One',
    'Task Title': 'Review the three listings and update the descriptions',
    'Instructions': 'Three listings have had no orders for two weeks. Open '
      + 'each one, compare it with the two best-selling competitors, and '
      + 'write down what differs in the title, the images and the price.',
    'Deliverable': 'A short note per listing saying what you changed',
    'Acceptance Criteria': 'All three listings have an updated description '
      + 'and a note recorded',
    'Priority': '🔴 URGENT',
    'Assignment Date': '2026-11-18',
    'Deadline': '2026-11-19',
    'Current Status': 'ASSIGNED',
    'Objective': 'OBJ-2',
    'Objective How': 'Recovering orders on three listings that have stopped '
      + 'selling raises the value of the hour spent on them',
    'Value £/week': 'NOT_MEASURED'
  };
  return Object.assign(row, overrides || {});
}

function judge(team, rows, rowNumber) {
  const ctx = load(team, rows);
  const grid = ctx.gs.qvGrid_(ctx.sheet);
  return { ctx, grid, result: ctx.gs.qvValidateRow_(grid, rowNumber) };
}

/** Menu item target function names in order, separators dropped. */
function itemTargets(menu) {
  return menu.items.filter((i) => !i.separator).map((i) => i.fn);
}

for (const team of TEAMS) {
  console.log('\n===================================================');
  console.log('  ' + team.label + '  (' + team.key + ')');
  console.log('===================================================');

  // -----------------------------------------------------------------
  console.log('\n1. the generated project loads and runs');
  // -----------------------------------------------------------------
  {
    // If a substitution broke the syntax this throws, and the harness
    // stops with the file and line - which is the report we want.
    const ctx = load(team, { 5: validRow(team) });
    check('all three files load into one context',
      typeof ctx.gs.qvValidateRow_ === 'function');
    check('the config accessor is this team\'s',
      typeof ctx.gs['TEAM' + team.token + '_CHECKPOINT_CONFIG_']
        === 'function');
    check('Team 18\'s accessor is NOT defined',
      typeof ctx.gs.TEAM18_CHECKPOINT_CONFIG_ === 'undefined');
  }

  // -----------------------------------------------------------------
  console.log('\n2. the namespace resolves at RUN TIME, not just in text');
  // -----------------------------------------------------------------
  {
    const ctx = load(team, { 5: validRow(team) });
    const ns = ctx.gs.qvNamespace_();
    equal('prefix comes from this team\'s config', ns.prefix, team.prefix);
    equal('issuing is MANUAL_ONLY', ns.issuing, 'MANUAL_ONLY');
    // The failure this catches: a missed call site leaves the `typeof`
    // guard false and qvNamespace_ returns an EMPTY prefix, after which
    // every Task ID looks acceptable.
    check('prefix is not empty (a missed call site would blank it)',
      ns.prefix !== '');
    check('prefix is not Team 18\'s', ns.prefix !== 'TMP-18-');
  }

  // -----------------------------------------------------------------
  console.log('\n3. a valid row in this team\'s namespace publishes');
  // -----------------------------------------------------------------
  {
    const { result } = judge(team, { 5: validRow(team) }, 5);
    equal('verdict is READY_TO_PUBLISH', result.verdict, 'READY_TO_PUBLISH');
    equal('no blocking problems', result.problems.length, 0);
  }

  // -----------------------------------------------------------------
  console.log('\n4. ANOTHER TEAM\'S Task ID is not silently accepted');
  // -----------------------------------------------------------------
  {
    // The cross-team guard, and the reason the namespaces differ at all.
    // `QV_RULES.taskIdPattern` spells `TMP-` without a team on purpose,
    // so a foreign id is READ and then REPORTED rather than being an
    // unreadable cell.
    //
    // It is reported as the Task ID NOTE, not as a blocking problem,
    // and the verdict stays READY_TO_PUBLISH. That is the Team 18
    // design, inherited unchanged: the blocking decision is about the
    // twelve mandatory fields, and an id that names another team's task
    // is a thing for the lead to read and correct by hand - nothing
    // here ever rewrites an id. The Python issuer is what raises it to
    // FOREIGN_TEAM_REF and exits 3.
    const ctx = load(team, { 5: validRow(team) });
    const foreign = ctx.gs.qvTaskIdNote_('TMP-18-0101');
    check('a TMP-18- id is reported as belonging to another queue',
      foreign.indexOf('another queue') !== -1, 'note was ' + JSON.stringify(foreign));
    equal('this team\'s own id draws no note',
      ctx.gs.qvTaskIdNote_(team.prefix + '0101'), '');
    // And the note names THIS team's prefix as the right one, so the
    // lead is told what to type rather than just that it is wrong.
    check('the note names this team\'s prefix',
      ctx.gs.qvTaskIdNote_('TMP-99-0101').indexOf(team.prefix) !== -1);
  }

  // -----------------------------------------------------------------
  console.log('\n5. the REQUEST client is present, the publish API is not');
  // -----------------------------------------------------------------
  {
    // `qvPublishClientPresent_` is named for the publish BUTTON, but
    // what it actually tests for is the three `prq*` request functions
    // - which is right, because the request/worker split replaced the
    // HTTPS publish API. So for these teams it must say TRUE.
    const ctx = load(team, { 5: validRow(team) });
    equal('qvPublishClientPresent_ is true (the prq* client loaded)',
      ctx.gs.qvPublishClientPresent_(), true);
    // `<team>_queue_publish.gs` is deliberately NOT generated: the API
    // it calls is not deployed and should not be, because the only
    // database credential available is write-capable on the table that
    // stores publisher authorisation itself. So none of its functions
    // may exist in this project.
    for (const fn of ['pubPublishSelected', 'pubValidateSelected',
                      'pubTestConnection', 'pubConfig_', 'pubOnOpen']) {
      equal('the publish-API function ' + fn + ' is absent',
        typeof ctx.gs[fn], 'undefined');
    }
  }

  // -----------------------------------------------------------------
  console.log('\n6. the menu builds and every target resolves');
  // -----------------------------------------------------------------
  {
    const ctx = load(team, { 5: validRow(team) });
    const ui = ctx.gs.SpreadsheetApp.getUi();
    ctx.gs.qvAddMenu(ui);
    check('one menu was added', ctx.menus.length >= 1,
      'got ' + ctx.menus.length);
    const targets = itemTargets(ctx.menus[ctx.menus.length - 1]);
    check('the menu has items', targets.length > 0);
    for (const fn of targets) {
      check('target exists: ' + fn + '()',
        typeof ctx.gs[fn] === 'function');
    }
  }

  // -----------------------------------------------------------------
  console.log('\n7. the request path exists but publishes nothing');
  // -----------------------------------------------------------------
  {
    const ctx = load(team, { 5: validRow(team) });
    check('prqRequestSelected is defined',
      typeof ctx.gs.prqRequestSelected === 'function');
    equal('the request state is PUBLISH_REQUESTED',
      ctx.gs.PRQ_REQUESTED, 'PUBLISH_REQUESTED');
    // Nothing in this file may reach out of the spreadsheet. The real
    // guard is the Python credential test; this is the run-time echo of
    // it: no fetcher was ever stubbed into the sandbox, so a call would
    // have thrown on load.
    check('UrlFetchApp was never needed to load the project',
      typeof ctx.gs.UrlFetchApp === 'undefined');
  }

  // -----------------------------------------------------------------
  console.log('\n8. the validator writes no cell VALUE');
  // -----------------------------------------------------------------
  {
    // It decorates: backgrounds and [VALIDATION] notes, in the twelve
    // mandatory columns only. `Task ID`, `BP Ref`, `Sync Status`,
    // `Current Status` and the two formula columns stay out of reach,
    // and `qvAssertWritable_` is what enforces it.
    const ctx = load(team, { 5: validRow(team, { 'Priority': '' }) });
    const before = ctx.sheet.getRange(5, 1, 1, fake.QUEUE_HEADERS.length)
      .getValues()[0].slice();
    const grid = ctx.gs.qvGrid_(ctx.sheet);
    // qvDecorate_ takes (grid, result) - the result carries its own row.
    ctx.gs.qvDecorate_(grid, ctx.gs.qvValidateRow_(grid, 5));
    const after = ctx.sheet.getRange(5, 1, 1, fake.QUEUE_HEADERS.length)
      .getValues()[0];
    check('every cell value is unchanged after decorating',
      JSON.stringify(before) === JSON.stringify(after),
      'before ' + JSON.stringify(before) + ' after ' + JSON.stringify(after));
    check('qvAssertWritable_ is present',
      typeof ctx.gs.qvAssertWritable_ === 'function');
  }
}

// =====================================================================
console.log('\n===================================================');
if (failures.length) {
  console.log(passed + ' checks passed, ' + failures.length + ' FAILED');
  for (const f of failures) console.log('  FAIL ' + f);
  process.exit(1);
}
console.log(passed + ' checks passed, 0 failed');
