/**
 * Runs `09_Documentation/team18_queue_validation.gs` against the in-memory
 * sheet in `fake_sheet.js` and asserts what it decides.
 *
 *   node 06_QA/tests/gs/test_queue_validation_gs.js
 *
 * Every row here is synthetic. No real person is named, no real product id
 * appears, and no Google spreadsheet is opened - requirement 7 of the
 * safety instructions, and the project rule that a test never reads a
 * live sheet.
 *
 * The five cases the brief asks for are marked [BRIEF] below. The rest
 * exist because they are the ways this validator could be wrong in a way
 * that matters: by colouring a column it must not touch, by overwriting a
 * value, by calling a published task publishable, or by giving a verdict
 * on a tab whose columns it cannot see.
 */

'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');
const fake = require('./fake_sheet.js');

const GS = path.join(__dirname, '..', '..', '..', '09_Documentation',
  'team18_queue_validation.gs');
const PUBLISH_GS = path.join(__dirname, '..', '..', '..', '09_Documentation',
  'team18_queue_publish.gs');
const REQUEST_GS = path.join(__dirname, '..', '..', '..', '09_Documentation',
  'team18_queue_request.gs');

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
  check(name, got === want, 'got ' + JSON.stringify(got)
    + ', want ' + JSON.stringify(want));
}

/** A fresh sandbox with the .gs loaded over the given rows. */
function load(rows) {
  const sandbox = { console, Date, RegExp, Math, Object, Number, String,
                    isNaN, JSON, Array, Error };
  sandbox.globalThis = sandbox;
  const installed = fake.install(sandbox, rows);
  vm.createContext(sandbox);
  vm.runInContext(fs.readFileSync(GS, 'utf8'), sandbox, { filename: GS });
  return { gs: sandbox, sheet: installed.sheet, alerts: installed.alerts,
           dialogs: installed.dialogs, menus: installed.menus,
           logs: installed.logs };
}

/**
 * The same sandbox with the PUBLISHING client loaded alongside the validator,
 * which is how the live project is set up.
 *
 * Both files are run into one context because that is what Apps Script does:
 * one global namespace per project, however many files. That is exactly what
 * makes `qvPublishClientPresent_` work, and the only way to test it honestly.
 *
 * The publish file declares nothing at the top level but strings, so loading
 * it needs no UrlFetchApp or PropertiesService stub. Nothing here calls a
 * publishing action, so no request is made and nothing is published.
 */
function loadWithPublish(rows) {
  const ctx = load(rows);
  vm.runInContext(fs.readFileSync(PUBLISH_GS, 'utf8'), ctx.gs,
    { filename: PUBLISH_GS });
  vm.runInContext(fs.readFileSync(REQUEST_GS, 'utf8'), ctx.gs,
    { filename: REQUEST_GS });
  return ctx;
}

/** Menu item names in order, separators dropped. */
function itemNames(menu) {
  return menu.items.filter((i) => !i.separator).map((i) => i.name);
}

/** Menu item target function names in order, separators dropped. */
function itemTargets(menu) {
  return menu.items.filter((i) => !i.separator).map((i) => i.fn);
}

/** A row that passes every check, as a starting point to break. */
function validRow(overrides) {
  const row = {
    'Task ID': 'TMP-18-0101',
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

function judge(rows, rowNumber) {
  const ctx = load(rows);
  const grid = ctx.gs.qvGrid_(ctx.sheet);
  const result = ctx.gs.qvValidateRow_(grid, rowNumber);
  return { ctx, grid, result };
}

function rulesOf(result) {
  return result.problems.map((p) => p.field + '/' + p.rule);
}

// ===========================================================================
console.log('\n[BRIEF] 1. a valid task');
// ===========================================================================
{
  const { result } = judge({ 5: validRow() }, 5);
  equal('verdict is READY_TO_PUBLISH', result.verdict, 'READY_TO_PUBLISH');
  equal('no blocking problems', result.problems.length, 0);
  equal('no gate warnings', result.warnings.length, 0);
}

// ===========================================================================
console.log('\n[BRIEF] 2. an incomplete task');
// ===========================================================================
{
  // The shape of the live row that was lost: identified and urgent, with
  // six of the twelve required fields empty.
  const row = validRow({
    'Task Title': '', 'Deliverable': '', 'Acceptance Criteria': '',
    'Objective': '', 'Objective How': '', 'Value £/week': ''
  });
  const { result, ctx, grid } = judge({ 5: row }, 5);
  equal('verdict is INCOMPLETE', result.verdict, 'INCOMPLETE');
  equal('six required fields reported', result.problems.filter(
    (p) => p.rule === 'MISSING').length, 6);
  check('names the empty fields', rulesOf(result).join(',').indexOf(
    'Task Title/MISSING') !== -1, rulesOf(result).join(','));
  check('the row number is reported', result.row === 5, String(result.row));

  // It must not be called publishable, and it must leave a mark.
  const marked = ctx.gs.qvDecorate_(grid, result);
  check('the empty cells are marked', marked >= 6, 'marked ' + marked);
  const columns = ctx.sheet.noteWrites.map((w) => w.header);
  check('the note says why', ctx.sheet.noteWrites[0].note.indexOf(
    '[VALIDATION]') === 0, ctx.sheet.noteWrites[0].note.slice(0, 20));
  check('only mandatory columns were noted',
    columns.every((h) => [
      'Assigned To', 'Publisher', 'Task Title', 'Instructions',
      'Deliverable', 'Acceptance Criteria', 'Priority', 'Objective',
      'Objective How', 'Value £/week', 'Assignment Date', 'Deadline'
    ].indexOf(h) !== -1), columns.join(','));
}

// ===========================================================================
console.log('\n[BRIEF] 3. an invalid objective');
// ===========================================================================
{
  const { result } = judge({ 5: validRow({ 'Objective': 'OBJ-9' }) }, 5);
  equal('verdict is INVALID', result.verdict, 'INVALID');
  equal('one blocking problem', result.problems.length, 1);
  equal('it is the objective', rulesOf(result)[0], 'Objective/NOT_ALLOWED');
  check('the message names the accepted values',
    result.problems[0].detail.indexOf('OBJ-1, OBJ-2, BOTH') !== -1,
    result.problems[0].detail);
}
{
  // Lower case is a spelling, not an error: the publisher upper-cases it.
  const { result } = judge({ 5: validRow({ 'Objective': 'obj-2' }) }, 5);
  equal('lower case obj-2 is accepted', result.verdict, 'READY_TO_PUBLISH');
}
{
  const { result } = judge({ 5: validRow({ 'Objective How': 'too short' }) }, 5);
  equal('a short Objective How is INVALID', result.verdict, 'INVALID');
  equal('reported as TOO_SHORT', rulesOf(result)[0],
    'Objective How/TOO_SHORT');
}

// ===========================================================================
console.log('\n[BRIEF] 4. an invalid deadline');
// ===========================================================================
{
  const { result } = judge({ 5: validRow({
    'Assignment Date': '2026-11-18', 'Deadline': '2026-11-17' }) }, 5);
  equal('a deadline before the assignment is INVALID', result.verdict,
    'INVALID');
  equal('reported against the Deadline cell', rulesOf(result)[0],
    'Deadline/DEADLINE_BEFORE_ASSIGNMENT');
}
{
  const { result } = judge({ 5: validRow({ 'Deadline': 'next Friday' }) }, 5);
  equal('an unreadable deadline is INVALID', result.verdict, 'INVALID');
  equal('reported as NOT_A_DATE', rulesOf(result)[0], 'Deadline/NOT_A_DATE');
}
{
  const { result } = judge({ 5: validRow({ 'Deadline': '03/04/2026' }) }, 5);
  equal('a day-first date is refused, not guessed', result.verdict,
    'INVALID');
}
{
  // Real Date objects, which is what a dated column actually hands over.
  const { result } = judge({ 5: validRow({
    'Assignment Date': new Date(2026, 10, 18),
    'Deadline': new Date(2026, 10, 19) }) }, 5);
  equal('real Date cells are accepted', result.verdict, 'READY_TO_PUBLISH');
}
{
  const { result } = judge({ 5: validRow({
    'Assignment Date': new Date(2026, 10, 18),
    'Deadline': new Date(2026, 10, 17) }) }, 5);
  equal('real Date cells are compared too', result.verdict, 'INVALID');
}
{
  const { result } = judge({ 5: validRow({
    'Assignment Date': '2026-11-18', 'Deadline': '2026-11-18' }) }, 5);
  equal('same-day deadline is allowed', result.verdict, 'READY_TO_PUBLISH');
}

// ===========================================================================
console.log('\n[BRIEF] 5. a previously published task');
// ===========================================================================
{
  const { result } = judge({ 5: validRow({
    'BP Ref (Phase 2)': 'BP-900001', 'Sync Status': 'SYNCED' }) }, 5);
  equal('verdict is ALREADY_PUBLISHED', result.verdict, 'ALREADY_PUBLISHED');
  check('it names the reference', result.note.indexOf('BP-900001') !== -1,
    result.note);
  check('it warns against a second publish',
    result.note.indexOf('duplicate') !== -1, result.note);
}
{
  // A BP Ref with no Sync Status is still a published task.
  const { result } = judge({ 5: validRow({
    'BP Ref (Phase 2)': 'BP-900002' }) }, 5);
  equal('a BP Ref alone is enough', result.verdict, 'ALREADY_PUBLISHED');
}
{
  // ... and an incomplete published row is not offered for publishing
  // either, however much is missing from it.
  const { result } = judge({ 5: validRow({
    'BP Ref (Phase 2)': 'BP-900003', 'Sync Status': 'SYNCED',
    'Task Title': '' }) }, 5);
  check('a published row is never READY',
    result.verdict !== 'READY_TO_PUBLISH', result.verdict);
}

// ===========================================================================
console.log('\n6. allowed assignee, publisher and priority');
// ===========================================================================
{
  const { result } = judge({ 5: validRow({
    'Assigned To': 'Somebody Else' }) }, 5);
  equal('an assignee outside the dropdown is INVALID', result.verdict,
    'INVALID');
  equal('reported against Assigned To', rulesOf(result)[0],
    'Assigned To/NOT_ALLOWED');
}
{
  const { result } = judge({ 5: validRow({ 'Publisher': 'Member One' }) }, 5);
  equal('a non-publisher is INVALID', result.verdict, 'INVALID');
  equal('reported against Publisher', rulesOf(result)[0],
    'Publisher/NOT_ALLOWED');
}
{
  const { result } = judge({ 5: validRow({ 'Priority': 'VERY URGENT' }) }, 5);
  equal('an unknown priority label is INVALID', result.verdict, 'INVALID');
  check('it says the task would go out as an ordinary TASK',
    result.problems[0].detail.indexOf('ordinary TASK') !== -1,
    result.problems[0].detail);
}
{
  const { result } = judge({ 5: validRow({ 'Priority': 'P0' }) }, 5);
  equal('the legacy P0 ladder is still accepted', result.verdict,
    'READY_TO_PUBLISH');
}

// ===========================================================================
console.log('\n7. Value £/week - MD-067 Q2');
// ===========================================================================
{
  const cases = [
    ['NOT_MEASURED', 'READY_TO_PUBLISH'],
    ['not measured', 'READY_TO_PUBLISH'],
    ['40 minutes saved a week', 'READY_TO_PUBLISH'],
    ['120', 'READY_TO_PUBLISH'],
    ['£1,250', 'READY_TO_PUBLISH'],
    ['0', 'INVALID'],
    ['unknown', 'INVALID'],
    ['-30', 'INVALID']
  ];
  cases.forEach(([value, want]) => {
    const { result } = judge({ 5: validRow({ 'Value £/week': value }) }, 5);
    equal('value ' + JSON.stringify(value), result.verdict, want);
  });
}

// ===========================================================================
console.log('\n8. closed and blank rows');
// ===========================================================================
{
  const { result } = judge({ 5: validRow({
    'Current Status': 'CANCELLED' }) }, 5);
  equal('a cancelled row is CLOSED', result.verdict, 'CLOSED');
}
{
  const { result } = judge({ 5: {} }, 5);
  equal('an empty row is BLANK', result.verdict, 'BLANK');
  equal('and carries no problems', result.problems.length, 0);
}

// ===========================================================================
console.log('\n9. the gate preview warns but never blocks');
// ===========================================================================
{
  const { result } = judge({ 5: validRow({
    'Instructions': 'Check it.', 'Deliverable': 'Done',
    'Acceptance Criteria': 'Fine' }) }, 5);
  equal('a short detail still publishes', result.verdict,
    'READY_TO_PUBLISH');
  check('but the gate is predicted', result.warnings.some(
    (w) => w.rule === 'GATE_Q1'), JSON.stringify(result.warnings));
  check('the warning does not block', result.warnings.every(
    (w) => w.blocking === false), 'a warning was marked blocking');
}
{
  const { result } = judge({ 5: validRow({
    'Task Title': 'Three listings' }) }, 5);
  check('a title with no action verb warns', result.warnings.some(
    (w) => w.rule === 'GATE_ACTION'), JSON.stringify(result.warnings));
  equal('and still publishes', result.verdict, 'READY_TO_PUBLISH');
}
{
  const { result } = judge({ 5: validRow({
    'Instructions': 'Check staff_id 325 and update the three listings so '
      + 'the descriptions match the two best-selling competitors we found '
      + 'in last week\'s review of the category.' }) }, 5);
  check('internal wording warns', result.warnings.some(
    (w) => w.rule === 'GATE_SYSTEM_LANGUAGE'),
    JSON.stringify(result.warnings));
}

// ===========================================================================
console.log('\n10. it marks cells and changes no value');
// ===========================================================================
{
  const rows = { 5: validRow({ 'Objective': 'OBJ-9' }) };
  const { ctx, grid, result } = judge(rows, 5);
  const before = ctx.sheet.snapshot();
  ctx.gs.qvDecorate_(grid, result);
  const after = ctx.sheet.snapshot();
  equal('every cell value is unchanged', JSON.stringify(after),
    JSON.stringify(before));
  equal('exactly one cell was coloured',
    ctx.sheet.backgroundWrites.filter((w) => w.colour).length, 1);
  equal('and it is the Objective cell',
    ctx.sheet.backgroundWrites.filter((w) => w.colour)[0].header,
    'Objective');

  // Clearing takes the mark away again and still writes no value.
  ctx.gs.qvClearRow_(grid, 5);
  equal('the note is gone',
    ctx.sheet.getRange(5, grid.columnOf['Objective']).getNote(), '');
  equal('the colour is gone',
    ctx.sheet.getRange(5, grid.columnOf['Objective']).getBackground(),
    '#ffffff');
  equal('still no value changed', JSON.stringify(ctx.sheet.snapshot()),
    JSON.stringify(before));
}
{
  // A note somebody else wrote is left alone.
  const { ctx, grid } = judge({ 5: validRow() }, 5);
  const cell = ctx.sheet.getRange(5, grid.columnOf['Instructions']);
  cell.setNote('Ask the lead about the third product');
  ctx.gs.qvClearRow_(grid, 5);
  equal('a human note survives Clear Highlights', cell.getNote(),
    'Ask the lead about the third product');
}
{
  // The guard, directly: no column outside the twelve may be decorated.
  const { ctx, grid } = judge({ 5: validRow() }, 5);
  let threw = false;
  try { ctx.gs.qvAssertWritable_(grid, grid.columnOf['Sync Status']); }
  catch (e) { threw = true; }
  check('decorating Sync Status is refused', threw);
  threw = false;
  try { ctx.gs.qvAssertWritable_(grid, grid.columnOf['Required Fields']); }
  catch (e) { threw = true; }
  check('decorating the formula column is refused', threw);
  threw = false;
  try { ctx.gs.qvAssertWritable_(grid, grid.columnOf['Task ID']); }
  catch (e) { threw = true; }
  check('decorating Task ID is refused', threw);
}

// ===========================================================================
console.log('\n11. it finds the columns by header, not by position');
// ===========================================================================
{
  const { grid } = judge({ 5: validRow() }, 5);
  equal('the header row is found', grid.headerRow, fake.HEADER_ROW);
  equal('Objective is at Q on this tab', grid.columnOf['Objective'], 17);
  equal('Value is at S on this tab',
    grid.columnOf['Value £/week'], 19);
  equal('the dropdown was read from the sheet',
    grid.allowed['Publisher'].length, 2);
}
{
  // A tab missing a required column gets no verdict at all.
  const headers = fake.QUEUE_HEADERS.slice();
  const saved = headers.indexOf('Objective');
  const ctx = load({ 5: validRow() });
  fake.QUEUE_HEADERS[saved] = 'Something Else';
  let threw = '';
  try { ctx.gs.qvGrid_(ctx.sheet); } catch (e) { threw = e.message; }
  fake.QUEUE_HEADERS[saved] = 'Objective';
  check('a tab without Objective is refused',
    threw.indexOf('Objective') !== -1, threw);
}

// ===========================================================================
console.log('\n12. onEdit is quiet and safe');
// ===========================================================================
{
  const { ctx } = judge({ 5: validRow({ 'Objective': 'OBJ-9' }) }, 5);
  const before = ctx.sheet.snapshot();
  ctx.gs.qvOnEdit({ range: ctx.sheet.getRange(5, 17) });
  equal('it marked the Objective cell',
    ctx.sheet.backgroundWrites.filter((w) => w.colour).length, 1);
  equal('and wrote no value', JSON.stringify(ctx.sheet.snapshot()),
    JSON.stringify(before));

  // An edit to a column it does not judge is ignored entirely.
  const fresh = judge({ 5: validRow({ 'Objective': 'OBJ-9' }) }, 5);
  fresh.ctx.gs.qvOnEdit({
    range: fresh.ctx.sheet.getRange(
      5, fresh.grid.columnOf['Current Status']) });
  equal('an edit to Current Status is ignored',
    fresh.ctx.sheet.backgroundWrites.length, 0);

  // A malformed event must not throw: a simple trigger that throws shows
  // the editor a red bar on an unrelated keystroke.
  let threw = false;
  try { ctx.gs.qvOnEdit(undefined); ctx.gs.qvOnEdit({}); }
  catch (e) { threw = true; }
  check('a malformed event is swallowed', !threw);
}

// ===========================================================================
console.log('\n13. the dialog and the sidebar say what happened');
// ===========================================================================
{
  const { ctx, result } = judge({ 5: validRow({ 'Objective': 'OBJ-9' }) }, 5);
  const html = ctx.gs.qvDialogHtml_(result);
  check('the dialog shows the verdict', html.indexOf('INVALID') !== -1);
  check('the dialog shows the row number', html.indexOf('Row 5') !== -1);
  check('the dialog shows the offending field',
    html.indexOf('Objective') !== -1);
  check('the dialog says no value was changed',
    html.indexOf('No cell value was changed') !== -1);
}
{
  const ctx = load({
    5: validRow(),
    6: validRow({ 'Task ID': 'TMP-18-0102', 'Task Title': '' }),
    7: validRow({ 'Task ID': 'TMP-18-0103',
                  'BP Ref (Phase 2)': 'BP-900004', 'Sync Status': 'SYNCED' })
  });
  const html = ctx.gs.qvValidateAllHtml();
  check('the sidebar counts three rows', html.indexOf('3 task rows') !== -1,
    html.slice(0, 200));
  check('it reports the ready one',
    html.indexOf('READY_TO_PUBLISH') !== -1);
  check('it reports the incomplete one',
    html.indexOf('INCOMPLETE') !== -1);
  check('it reports the published one',
    html.indexOf('ALREADY_PUBLISHED') !== -1);
  check('it offers a re-validate button',
    html.indexOf('qvValidateAllHtml()') !== -1);
}
{
  // HTML from a cell is escaped, not rendered.
  const { ctx, result } = judge({ 5: validRow({
    'Task Title': '<img src=x onerror=alert(1)>' }) }, 5);
  const html = ctx.gs.qvDialogHtml_(result);
  check('a cell cannot inject markup',
    html.indexOf('<img src=x') === -1 && html.indexOf('&lt;img') !== -1);
}

// ===========================================================================
console.log('\n14. the menu is added without replacing anything');
// ===========================================================================
{
  const ctx = load({ 5: validRow() });
  check('qvAddMenu exists', typeof ctx.gs.qvAddMenu === 'function');
  check('the validator file defines no onOpen',
    typeof ctx.gs.onOpen === 'undefined');
  check('the validator file defines no onEdit',
    typeof ctx.gs.onEdit === 'undefined');
  let threw = false;
  try { ctx.gs.qvAddMenu(); } catch (e) { threw = true; }
  check('qvAddMenu runs', !threw);
}

// ===========================================================================
console.log('\n15. the Task Queue menu offers the publishing actions');
// ===========================================================================
// The menu a lead sees must be ONE menu in a fixed order, and every item must
// call a function that exists. The bug this pins: the live menu offered
// `Publish Selected Task` wired to `publishSelectedTask`, which is defined in
// no file of this project, so every click raised "Script function ... could
// not be found". An addItem target is only a string, so nothing catches that
// until somebody clicks.
{
  const ctx = loadWithPublish({ 5: validRow() });
  ctx.gs.qvAddMenu();

  equal('exactly one menu is created', ctx.menus.length, 1);
  const menu = ctx.menus[0];
  equal('it is the Task Queue menu', menu.title, 'Task Queue');

  const EXPECTED_NAMES = [
    'Validate Selected Task',
    'Validate All Pending Tasks',
    'Test API Connection',
    'Check Selected Task (no publish)',
    'Publish Selected Task',
    'Clear Validation Highlights',
    'About this validation'
  ];
  const EXPECTED_TARGETS = [
    'qvValidateSelected',
    'qvValidateAllPending',
    'prqWorkerCheck',
    'prqCheckSelected',
    'prqRequestSelected',
    'qvClearHighlights',
    'qvAbout'
  ];

  equal('seven items, in the specified order',
    itemNames(menu).join(' | '), EXPECTED_NAMES.join(' | '));
  equal('each item calls the intended function',
    itemTargets(menu).join(','), EXPECTED_TARGETS.join(','));

  // The real assertion: every target resolves. A name that matches nothing is
  // the whole defect being fixed.
  itemTargets(menu).forEach((fn) => {
    check('target exists: ' + fn + '()', typeof ctx.gs[fn] === 'function');
  });

  // Test comes before Check comes before Publish: the safe actions are
  // reachable without passing the cursor over the irreversible one.
  const names = itemNames(menu);
  check('Test API Connection precedes Publish Selected Task',
    names.indexOf('Test API Connection') < names.indexOf('Publish Selected Task'));
  check('Check Selected Task precedes Publish Selected Task',
    names.indexOf('Check Selected Task (no publish)')
      < names.indexOf('Publish Selected Task'));

  // The retired second menu must not come back.
  check('pubOnOpen creates no second menu', (() => {
    const before = ctx.menus.length;
    ctx.gs.pubOnOpen();
    return ctx.menus.length === before;
  })());
}

// ===========================================================================
console.log('\n16. without the publish file the menu degrades, never dangles');
// ===========================================================================
// If team18_queue_publish.gs is not added to the project, the three publishing
// items would call nothing. Hiding them is better than showing three items
// that fail: the four validation items all still work.
{
  const ctx = load({ 5: validRow() });   // validator only, no publish client
  ctx.gs.qvAddMenu();

  const menu = ctx.menus[0];
  equal('four validation items only', itemNames(menu).join(' | '),
    ['Validate Selected Task', 'Validate All Pending Tasks',
     'Clear Validation Highlights', 'About this validation'].join(' | '));

  check('the publish client is correctly reported absent',
    ctx.gs.qvPublishClientPresent_() === false);

  // Still no dangling target in the degraded menu.
  itemTargets(menu).forEach((fn) => {
    check('target exists: ' + fn + '()', typeof ctx.gs[fn] === 'function');
  });
}

// ===========================================================================
console.log('\n17. the wiring self-check reports the truth');
// ===========================================================================
{
  const withPub = loadWithPublish({ 5: validRow() });
  const good = withPub.gs.qvCheckMenuWiring();
  check('reports all seven resolve when both files are present',
    /All 7 menu targets resolve\./.test(good));
  // Anchored to the start of a line: the healthy report still contains the word
  // MISSING in its closing explanation, so a bare /MISSING/ would fail on
  // correct output. Only a per-target status line counts.
  check('it marks no target as missing', !/^MISSING /m.test(good));
  check('it says nothing was published', /published nothing/.test(good));

  const withoutPub = load({ 5: validRow() });
  const bad = withoutPub.gs.qvCheckMenuWiring();
  check('reports the three publishing targets as missing',
    /3 of 7 menu targets do NOT exist/.test(bad));
  check('it names prqRequestSelected as missing',
    /MISSING Publish Selected Task  ->  prqRequestSelected/.test(bad));
}

// ===========================================================================
console.log('\n' + passed + ' checks passed, ' + failures.length + ' failed');
if (failures.length) {
  console.log('\nFAILURES');
  failures.forEach((f) => console.log('  ' + f));
  process.exit(1);
}
