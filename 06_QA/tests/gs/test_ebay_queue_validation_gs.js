/**
 * Runs the GENERATED eBay Apps Script against an in-memory spreadsheet and
 * asserts what each required function actually does.
 *
 *   node 06_QA/tests/gs/test_ebay_queue_validation_gs.js
 *
 * WHY THIS FILE EXISTS SEPARATELY
 * -------------------------------
 * `test_queue_validation_gs.js` is the deep behavioural suite and stays
 * pointed at Team 18, the source of truth for the rules.
 * `test_team_queue_validation_gs.js` asks the numbered teams the narrow
 * question "did the substitution survive". This file asks the eBay
 * question, which is different in three ways:
 *
 *   1. eBay's namespace token is a WORD (`TMP-EBAY-`), not a number, and
 *      the namespace is PROPOSED rather than approved - so the config
 *      must REFUSE to hand the prefix out, and that refusal has to be
 *      executed to be believed.
 *   2. eBay's queue is 24 columns, not 20. The validator addresses columns
 *      by header NAME, and this proves it rather than assuming it.
 *   3. The brief asks for a function-by-function verdict on eight named
 *      functions. Each section below is one of them.
 *
 * Every row here is synthetic. No real person is named, no real listing or
 * order id appears, no Google spreadsheet is opened, NOTHING IS PUBLISHED
 * and no database is touched. The fake sheet throws on any attempt to
 * write a cell VALUE, so "writes no cell" is enforced, not asserted.
 */

'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');
const fake = require('./fake_sheet.js');

const DOCS = path.join(__dirname, '..', '..', '..', '09_Documentation');

const PREFIX = 'TMP-EBAY-';
const HEADER_ROW = 4;
const FIRST_DATA_ROW = 5;

/** The eBay queue's 24 headers: PH's 20, then eBay's four. */
const EBAY_HEADERS = [
  'Task ID', 'BP Ref (Phase 2)', 'Assigned To', 'Publisher', 'Task Title',
  'Instructions', 'Deliverable', 'Acceptance Criteria', 'Priority',
  'Assignment Date', 'Deadline', 'Current Status', 'Created At',
  'Sync Status', 'Required Fields', 'Missing', 'Objective', 'Objective How',
  'Value £/week', 'Task Source',
  'Account', 'Marketplace', 'Listing ID', 'SKU'
];

/** The `Publish Requests` contract: headers on ROW 1, twelve columns. */
const PRQ_HEADERS = ['Request ID', 'Task ID', 'Requested By', 'Requested At',
  'State', 'Attempts', 'BP Ref', 'Processed At', 'Worker Run', 'Detail'];

let passed = 0;
const failures = [];
const verdicts = {};

function section(name) {
  console.log('\n--- ' + name + ' ' + '-'.repeat(Math.max(0, 62 - name.length)));
  verdicts[name] = { pass: 0, fail: 0 };
  return name;
}
let current = null;
function check(name, condition, detail) {
  if (condition) {
    passed++;
    if (current) { verdicts[current].pass++; }
    console.log('  ok   ' + name);
  } else {
    failures.push(name + (detail ? ' -- ' + detail : ''));
    if (current) { verdicts[current].fail++; }
    console.log('  FAIL ' + name + (detail ? ' -- ' + detail : ''));
  }
}
function equal(name, got, want) {
  check(name, got === want,
    'got ' + JSON.stringify(got) + ', want ' + JSON.stringify(want));
}
function throws(name, fn, needle) {
  let message = null;
  try { fn(); } catch (e) { message = String(e && e.message || e); }
  if (message === null) { check(name, false, 'did not throw'); return ''; }
  check(name, needle === undefined || message.indexOf(needle) !== -1,
    'threw ' + JSON.stringify(message.slice(0, 120)));
  return message;
}

// ---------------------------------------------------------------------------
// A 24-column queue sheet, and a WRITABLE Publish Requests ledger
// ---------------------------------------------------------------------------

/**
 * The queue tab. Reuses the real fake sheet's write-refusal, but over the
 * eBay header list, so a validator that addressed column 9 by POSITION
 * rather than by the name `Priority` would read eBay's `Account` instead.
 */
class EbayQueueSheet extends fake.FakeSheet {
  constructor(rows) {
    super('Central Task Queue', rows);
  }
  getLastColumn() { return EBAY_HEADERS.length; }
  _header(column) { return EBAY_HEADERS[column - 1] || ''; }

  /**
   * `getValue()`, which the shared fake omits.
   *
   * Not a shortcoming of the fake: the validator only ever reads whole
   * blocks with `getValues()`, so nothing needed the singular form until
   * the REQUEST script, which reads one Task ID cell
   * (`sheet.getRange(row, col).getValue()`). Added here rather than in
   * `fake_sheet.js` so the Team 18 suite keeps the fake it was written
   * against. Still read-only: `setValue` on the queue continues to throw.
   */
  getRange(row, column, numRows, numColumns) {
    const range = super.getRange(row, column, numRows, numColumns);
    if (typeof range.getValue !== 'function') {
      range.getValue = () => range.getValues()[0][0];
    }
    return range;
  }
}

/**
 * The request ledger. Appendable, because a request IS a write - which is
 * the one write this whole chain is allowed to make, and it goes to its own
 * tab and never to the queue.
 */
class FakeLedger {
  constructor(rows) {
    this.name = 'Publish Requests';
    this.grid = [PRQ_HEADERS.slice()];
    (rows || []).forEach((r) => this.grid.push(r.slice()));
    this.appends = [];
    this.cellWrites = [];
  }
  getName() { return this.name; }
  getLastRow() { return this.grid.length; }
  getLastColumn() { return 12; }
  appendRow(row) {
    this.appends.push(row.slice());
    this.grid.push(row.slice());
  }
  getRange(row, column, numRows, numColumns) {
    const self = this;
    const nr = numRows === undefined ? 1 : numRows;
    const nc = numColumns === undefined ? 1 : numColumns;
    return {
      getValues() {
        const out = [];
        for (let r = row; r < row + nr; r++) {
          const line = [];
          for (let c = column; c < column + nc; c++) {
            const g = self.grid[r - 1];
            line.push(g && g[c - 1] !== undefined ? g[c - 1] : '');
          }
          out.push(line);
        }
        return out;
      },
      getValue() { return this.getValues()[0][0]; },
      setValue(v) {
        self.cellWrites.push({ row, column, value: v });
        while (self.grid.length < row) { self.grid.push([]); }
        self.grid[row - 1][column - 1] = v;
        return this;
      },
      setValues(v) {
        self.cellWrites.push({ row, column, value: v });
        return this;
      },
      setNote() { return this; },
      setBackground() { return this; },
      getNote() { return ''; }
    };
  }
}

function load(rows, opts) {
  const options = opts || {};
  const sandbox = { console, Date, RegExp, Math, Object, Number, String,
                    isNaN, JSON, Array, Error, parseInt, parseFloat };
  sandbox.globalThis = sandbox;
  const installed = fake.install(sandbox, rows);
  const queue = new EbayQueueSheet(rows);
  const ledger = options.noLedger ? null : new FakeLedger(options.prqRows);

  // Re-point the spreadsheet at the eBay queue and, unless a test is
  // proving the "tab missing" refusal, at a real request ledger too.
  // The request path ASKS BEFORE IT ACTS: it shows a YES/NO confirmation
  // naming the Task ID and saying "It is NOT published yet", then reads
  // `ui.Button.YES`. The shared fake only models an OK dialog, so those
  // enums are added here and `alert` returns the answer a test chooses -
  // which is also what lets the "lead said no" path be tested at all.
  const base = sandbox.SpreadsheetApp.getUi();
  const answer = options.answer === undefined ? 'YES' : options.answer;
  const ui = Object.assign({}, base, {
    ButtonSet: { OK: 'OK', YES_NO: 'YES_NO', OK_CANCEL: 'OK_CANCEL' },
    Button: { YES: 'YES', NO: 'NO', OK: 'OK', CANCEL: 'CANCEL' },
    alert: (...args) => { base.alert(...args); return answer; },
    prompt: (...args) => {
      base.alert(...args);
      return { getSelectedButton: () => answer, getResponseText: () => '' };
    }
  });
  sandbox.SpreadsheetApp.getActive = () => ({
    getSheetByName: (n) => {
      if (n === 'Central Task Queue') { return queue; }
      if (n === 'Publish Requests') { return ledger; }
      return null;
    }
  });
  sandbox.SpreadsheetApp.getActiveSheet = () => queue;
  sandbox.SpreadsheetApp.getUi = () => ui;

  sandbox.Session = {
    getActiveUser: () => ({ getEmail: () => options.user || 'lead@example.test' })
  };
  sandbox.Utilities = {
    formatDate: (d, tz, fmt) => {
      const iso = new Date(Date.UTC(2026, 11, 4, 9, 30, 0)).toISOString();
      return fmt === 'yyyy-MM-dd' ? iso.slice(0, 10)
        : iso.slice(0, 19).replace('T', ' ');
    }
  };
  sandbox.LockService = {
    getDocumentLock: () => ({
      tryLock: () => true, waitLock: () => true, releaseLock: () => {}
    })
  };

  vm.createContext(sandbox);
  for (const stem of ['checkpoint_config', 'queue_validation',
                      'queue_request']) {
    const file = path.join(DOCS, 'ebay_' + stem + '.gs');
    vm.runInContext(fs.readFileSync(file, 'utf8'), sandbox, { filename: file });
  }
  return { gs: sandbox, sheet: queue, ledger,
           alerts: installed.alerts, dialogs: installed.dialogs,
           menus: installed.menus, logs: installed.logs };
}

/** A row that passes every check, in eBay's namespace. */
function validRow(overrides) {
  const row = {
    'Task ID': PREFIX + '0101',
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
    'Assignment Date': '2026-12-03',
    'Deadline': '2026-12-04',
    'Current Status': 'ASSIGNED',
    'Sync Status': 'PENDING_SYNC',
    'Objective': 'OBJ-2',
    'Objective How': 'Recovering orders on three listings that have stopped '
      + 'selling raises the value of the hour spent on them',
    'Value £/week': 'NOT_MEASURED',
    'Account': 'account-one',
    'Marketplace': 'EBAY_GB',
    'Listing ID': '123456789012',
    'SKU': 'SKU-ONE'
  };
  return Object.assign(row, overrides || {});
}

function judge(rows, rowNumber) {
  const ctx = load(rows);
  const grid = ctx.gs.qvGrid_(ctx.sheet);
  return { ctx, grid, result: ctx.gs.qvValidateRow_(grid, rowNumber) };
}

console.log('===========================================================');
console.log('  eBay Apps Script - function-by-function verification');
console.log('===========================================================');

// ===========================================================================
current = section('0. the project loads');
// ===========================================================================
{
  const ctx = load({ 5: validRow() });
  check('all three generated files load into one context',
    typeof ctx.gs.qvValidateRow_ === 'function');
  equal('the config accessor is eBay\'s',
    typeof ctx.gs.EBAY_CHECKPOINT_CONFIG_, 'function');
  equal('Team 18\'s accessor is NOT defined',
    typeof ctx.gs.TEAM18_CHECKPOINT_CONFIG_, 'undefined');
  const cfg = ctx.gs.EBAY_CHECKPOINT_CONFIG_();
  equal('teamKey is ebay', cfg.teamKey, 'ebay');
  equal('teamId is null (no ph_allocation_team row)', cfg.teamId, null);
  equal('sourceRefPrefix is eBay\'s own', cfg.sourceRefPrefix, 'EBAY-QUEUE-');
  equal('ownerBot is eBay\'s own', cfg.ownerBot, 'EBAY_QUEUE');
  equal('the assignment baseline is 11:30', cfg.cutoffHour + ':' + cfg.cutoffMin,
    '11:30');
}

// ===========================================================================
current = section('1. the APPROVED namespace, and the refusal it still carries');
// ===========================================================================
{
  const ctx = load({ 5: validRow() });
  const cfg = ctx.gs.EBAY_CHECKPOINT_CONFIG_();
  // APPROVED by the account owner on 2026-12-04. This section asserted the
  // PROPOSED refusal until then; it now asserts the approval AND that the
  // refusal mechanism is still armed, because an approval that deletes its
  // own gate cannot be withdrawn.
  equal('taskIdApproved is true', cfg.taskIdApproved, true);
  equal('taskIdState says APPROVED', cfg.taskIdState, 'APPROVED');
  equal('issuing is still MANUAL_ONLY', cfg.taskIdIssuing, 'MANUAL_ONLY');
  equal('the prefix is handed out', ctx.gs.EBAY_TASK_ID_PREFIX_(), PREFIX);

  // The gate, EXECUTED against a withdrawn approval. A prefix handed out
  // while its namespace is unapproved is how an id gets issued under a
  // namespace nobody approved - so withdrawal must still bite.
  const withdrawn = load({ 5: validRow() });
  const real = withdrawn.gs.EBAY_CHECKPOINT_CONFIG_;
  withdrawn.gs.EBAY_CHECKPOINT_CONFIG_ = function () {
    const c = real();
    c.taskIdApproved = false;
    c.taskIdState = 'PROPOSED';
    return c;
  };
  const msg = throws('withdrawing the approval refuses the prefix again',
    () => withdrawn.gs.EBAY_TASK_ID_PREFIX_(), 'not approved');
  check('the refusal names what is owed',
    msg.indexOf('approved_by') !== -1, msg.slice(0, 80));
  check('the refusal names the prefix it is withholding',
    msg.indexOf(PREFIX) !== -1);
}

// ===========================================================================
current = section('2. Validate Required Fields');
// ===========================================================================
{
  const { result } = judge({ 5: validRow() }, 5);
  equal('a complete row is READY_TO_PUBLISH', result.verdict,
    'READY_TO_PUBLISH');
  equal('no blocking problems', result.problems.length, 0);
}
{
  // Each of the twelve, one at a time, must block.
  const required = ['Assigned To', 'Publisher', 'Task Title', 'Instructions',
    'Deliverable', 'Acceptance Criteria', 'Priority', 'Objective',
    'Objective How', 'Value £/week', 'Assignment Date', 'Deadline'];
  let blocked = 0;
  const missed = [];
  for (const field of required) {
    const o = {}; o[field] = '';
    const { result } = judge({ 5: validRow(o) }, 5);
    if (result.verdict === 'INCOMPLETE' && result.problems.length > 0) {
      blocked++;
    } else {
      missed.push(field + '=' + result.verdict);
    }
  }
  equal('all twelve required fields block when empty', blocked,
    required.length);
  check('none slipped through', missed.length === 0, missed.join(', '));
}
{
  // The eBay columns are NOT required: PH's twelve are the approved list,
  // and inventing a thirteenth would reject a lead's genuine entry on this
  // file's authority.
  const { result } = judge({ 5: validRow({
    'Account': '', 'Marketplace': '', 'Listing ID': '', 'SKU': '' }) }, 5);
  equal('the four eBay columns are not required', result.verdict,
    'READY_TO_PUBLISH');
}

// ===========================================================================
current = section('3. Priority and Status validation');
// ===========================================================================
{
  const ctx = load({ 5: validRow() });
  const ladder = ctx.gs.QV_RULES.priorityValues;
  equal('the ladder has the approved eight labels', ladder.length, 8);
  for (const p of ['P0', 'P1', 'P2', 'P3']) {
    check('the ladder accepts ' + p, ladder.indexOf(p) !== -1);
  }
  // The conflict this resolves. PH's SHEET dropdown offers these four;
  // GoogleQueueReader.PRIORITY_MAP cannot map any of them, and
  // `.get(label, "TASK")` means a task marked URGENT from that list is
  // published as an ordinary TASK. The validator must not accept them.
  for (const bad of ['NOTICE', 'INFO', 'TASK', 'URGENT']) {
    check('the ladder rejects the unmappable label ' + JSON.stringify(bad),
      ladder.indexOf(bad) === -1);
  }
}
{
  const { result } = judge({ 5: validRow({ 'Priority': 'NOTICE' }) }, 5);
  equal('a NOTICE priority is INVALID, not published as TASK',
    result.verdict, 'INVALID');
  const named = result.problems.some((p) => p.field === 'Priority');
  check('the problem names the Priority cell', named,
    JSON.stringify(result.problems.map((p) => p.field)));
}
{
  const { result } = judge({ 5: validRow({ 'Objective': 'OBJ-9' }) }, 5);
  equal('an objective outside MD-094 Q19 is INVALID', result.verdict,
    'INVALID');
}
{
  const { result } = judge({ 5: validRow({
    'Assignment Date': '2026-12-04', 'Deadline': '2026-12-03' }) }, 5);
  equal('a deadline before the assignment date is INVALID', result.verdict,
    'INVALID');
}
{
  const { result } = judge({ 5: validRow({
    'Current Status': 'VERIFIED_COMPLETED' }) }, 5);
  equal('a closed row is CLOSED, not re-publishable', result.verdict,
    'CLOSED');
}
{
  const { result } = judge({ 5: validRow({ 'Sync Status': 'SYNCED' }) }, 5);
  equal('an already-sent row is ALREADY_PUBLISHED', result.verdict,
    'ALREADY_PUBLISHED');
}

// ===========================================================================
current = section('4. Add Task / Edit Task write NO cell value');
// ===========================================================================
{
  // `FakeRange.setValue` THROWS, so this is enforced by the harness rather
  // than asserted by a test: if the validator wrote a Task ID, a BP Ref, a
  // Sync Status or any task field, every section above would have failed.
  const ctx = load({ 5: validRow() });
  const grid = ctx.gs.qvGrid_(ctx.sheet);
  const before = JSON.stringify(ctx.sheet.snapshot());
  ctx.gs.qvValidateRow_(grid, 5);
  ctx.gs.qvOnEdit({ range: ctx.sheet.getRange(5, 9), value: 'NOTICE' });
  equal('no cell value changed anywhere', JSON.stringify(ctx.sheet.snapshot()),
    before);
  // And only the twelve mandatory columns may even be DECORATED.
  const allowed = ctx.gs.QV_WRITABLE_HEADERS;
  const touched = ctx.sheet.backgroundWrites.map((w) => w.header)
    .concat(ctx.sheet.noteWrites.map((w) => w.header));
  const illegal = touched.filter((h) => h && allowed.indexOf(h) === -1);
  check('only mandatory columns were decorated', illegal.length === 0,
    'also touched ' + JSON.stringify(illegal));
  for (const guarded of ['Task ID', 'BP Ref (Phase 2)', 'Sync Status',
                         'Current Status', 'Required Fields', 'Missing']) {
    check(guarded + ' was never decorated',
      touched.indexOf(guarded) === -1);
  }
}
{
  const ctx = load({ 5: validRow() });
  const grid = ctx.gs.qvGrid_(ctx.sheet);
  throws('qvAssertWritable_ refuses a non-mandatory column',
    () => ctx.gs.qvAssertWritable_(grid, grid.columnOf['Task ID']));
}

// ===========================================================================
current = section('5. Sync Status and BP Reference are never claimed');
// ===========================================================================
{
  const ctx = load({ 5: validRow() });
  const grid = ctx.gs.qvGrid_(ctx.sheet);
  const result = ctx.gs.qvValidateRow_(grid, 5);
  // READY_TO_PUBLISH is a verdict on the row's CONTENTS, not an approval
  // to send and not a claim that anything was sent.
  equal('the verdict is about the row, not about delivery', result.verdict,
    'READY_TO_PUBLISH');
  const html = ctx.gs.qvDialogHtml_(result);
  check('the dialog never says SYNCED', html.indexOf('SYNCED') === -1);
  check('the dialog shows no BP reference',
    html.indexOf('BP-') === -1);
}

// ===========================================================================
current = section('6. Publish Request appends exactly one ledger row');
// ===========================================================================
{
  const ctx = load({ 5: validRow() });
  ctx.sheet.activeRow = 5;
  equal('prqRequestSelected is defined', typeof ctx.gs.prqRequestSelected,
    'function');
  ctx.gs.prqRequestSelected();
  check('exactly one request row was appended',
    ctx.ledger.appends.length === 1,
    'got ' + ctx.ledger.appends.length + '; the script said '
      + JSON.stringify(ctx.alerts));
  const row = ctx.ledger.appends[0] || [];
  const idx = {};
  PRQ_HEADERS.forEach((h, i) => { idx[h] = i; });
  equal('the request names the Task ID', row[idx['Task ID']], PREFIX + '0101');
  equal('the request starts at PUBLISH_REQUESTED', row[idx['State']],
    'PUBLISH_REQUESTED');
  equal('BP Ref is EMPTY - nothing has been published',
    String(row[idx['BP Ref']] || ''), '');
  check('Requested By records who clicked',
    String(row[idx['Requested By']]).indexOf('@') !== -1);
  check('the Request ID carries the duplicate guard shape',
    /:REQ:/.test(String(row[idx['Request ID']])),
    String(row[idx['Request ID']]));
  equal('the QUEUE tab was not written at all',
    JSON.stringify(ctx.sheet.backgroundWrites.length
      + ctx.sheet.noteWrites.length), '0');
}
{
  // The duplicate guard, level 2: an open request blocks a second click.
  const ctx = load({ 5: validRow() }, { prqRows: [
    ['2026-12-04:REQ:' + PREFIX + '0101:1', PREFIX + '0101',
     'lead@example.test', '2026-12-04 09:00:00', 'PUBLISH_REQUESTED',
     '0', '', '', '', '']
  ] });
  ctx.sheet.activeRow = 5;
  ctx.gs.prqRequestSelected();
  equal('a second click on an open request appends nothing',
    ctx.ledger.appends.length, 0);
  check('the lead is told why',
    JSON.stringify(ctx.alerts).toLowerCase().indexOf('already') !== -1,
    JSON.stringify(ctx.alerts).slice(0, 160));
}
{
  // An INVALID row must not be requestable: the pre-flight is the point.
  const ctx = load({ 5: validRow({ 'Priority': 'NOTICE' }) });
  ctx.sheet.activeRow = 5;
  ctx.gs.prqRequestSelected();
  equal('an INVALID row appends no request', ctx.ledger.appends.length, 0);
}
{
  // The confirmation is a real gate, not a notice. A lead who reads the
  // dialog and says no must leave the ledger untouched.
  const ctx = load({ 5: validRow() }, { answer: 'NO' });
  ctx.sheet.activeRow = 5;
  ctx.gs.prqRequestSelected();
  equal('declining the confirmation appends nothing',
    ctx.ledger.appends.length, 0);
}
{
  // What the lead is actually told before they agree. The dialog must not
  // claim the task is published, because at this point nothing has been.
  const ctx = load({ 5: validRow() });
  ctx.sheet.activeRow = 5;
  ctx.gs.prqRequestSelected();
  const said = JSON.stringify(ctx.alerts);
  check('the confirmation says it is NOT published yet',
    said.indexOf('NOT published yet') !== -1, said.slice(0, 160));
  check('the confirmation names the Task ID being requested',
    said.indexOf(PREFIX + '0101') !== -1);
}

// ===========================================================================
current = section('7. Error reporting');
// ===========================================================================
{
  // The missing-tab refusal, which is what a workbook without the ledger
  // must produce - a sentence a lead can act on, not a stack trace.
  const ctx = load({ 5: validRow() }, { noLedger: true });
  ctx.sheet.activeRow = 5;
  ctx.gs.prqRequestSelected();
  const said = JSON.stringify(ctx.alerts);
  check('a missing Publish Requests tab is reported in words',
    said.indexOf('Publish Requests') !== -1, said.slice(0, 200));
  check('and it states that nothing was requested',
    said.toLowerCase().indexOf('nothing was requested') !== -1,
    said.slice(0, 200));
}
{
  const ctx = load({ 5: validRow({ 'Priority': 'NOTICE', 'Objective': '' }) });
  const grid = ctx.gs.qvGrid_(ctx.sheet);
  const result = ctx.gs.qvValidateRow_(grid, 5);
  check('every problem names a field and a reason',
    result.problems.length > 0 && result.problems.every(
      (p) => p.field && (p.detail || p.rule)),
    JSON.stringify(result.problems));
  const html = ctx.gs.qvDialogHtml_(result);
  check('the dialog names the offending cell', html.indexOf('Priority') !== -1);
}

// ===========================================================================
current = section('8. the publish API client is absent');
// ===========================================================================
{
  const ctx = load({ 5: validRow() });
  equal('qvPublishClientPresent_ is true (the prq* client loaded)',
    ctx.gs.qvPublishClientPresent_(), true);
  // `ebay_queue_publish.gs` is deliberately NOT generated: the HTTPS API
  // it calls is not deployed, and it is the only candidate that reads a
  // credential from Script Properties.
  for (const fn of ['pubPublishSelected', 'pubValidateSelected',
                    'pubTestConnection', 'pubConfig_', 'pubOnOpen']) {
    equal('the publish-API function ' + fn + ' is absent',
      typeof ctx.gs[fn], 'undefined');
  }
}

// ===========================================================================
current = section('9. the menu builds and every target resolves');
// ===========================================================================
{
  const ctx = load({ 5: validRow() });
  ctx.gs.qvAddMenu(ctx.gs.SpreadsheetApp.getUi());
  check('a menu was added', ctx.menus.length >= 1, 'got ' + ctx.menus.length);
  const menu = ctx.menus[ctx.menus.length - 1];
  const targets = menu.items.filter((i) => !i.separator).map((i) => i.fn);
  check('the menu has items', targets.length > 0);
  const broken = targets.filter((fn) => typeof ctx.gs[fn] !== 'function');
  check('every menu target resolves to a function', broken.length === 0,
    'missing ' + JSON.stringify(broken));
  console.log('       menu items: ' + targets.join(', '));
}

// ===========================================================================
current = section('10. the 24-column layout is addressed by NAME');
// ===========================================================================
{
  const ctx = load({ 5: validRow() });
  const grid = ctx.gs.qvGrid_(ctx.sheet);
  equal('the header row was found at row 4', grid.headerRow, HEADER_ROW);
  equal('Priority resolves to column 9', grid.columnOf['Priority'], 9);
  equal('Task Source resolves to column 20', grid.columnOf['Task Source'], 20);
  // The four eBay columns sit to the RIGHT and are visible to the grid,
  // which is what proves positions 1-20 were not shifted.
  equal('Account is column 21', grid.columnOf['Account'], 21);
  equal('SKU is column 24', grid.columnOf['SKU'], 24);
}

// ===========================================================================
console.log('\n===========================================================');
console.log('  per-function verdicts');
console.log('===========================================================');
for (const name of Object.keys(verdicts)) {
  const v = verdicts[name];
  console.log('  ' + (v.fail === 0 ? 'PASS' : 'FAIL') + '  '
    + name + '   (' + v.pass + ' ok, ' + v.fail + ' failed)');
}
console.log('\n' + passed + ' checks passed, ' + failures.length + ' failed');
if (failures.length) {
  console.log('\nfailures:');
  failures.forEach((f) => console.log('  - ' + f));
  process.exit(1);
}
console.log('\nNOTHING WAS PUBLISHED. No Google spreadsheet was opened and no '
  + 'database was touched.');
