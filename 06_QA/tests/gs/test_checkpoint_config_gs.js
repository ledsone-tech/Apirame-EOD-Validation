/**
 * Runs the two Apps Script checkpoints' CUTOFF CALCULATION and asserts it
 * uses the configured time and the configured zone.
 *
 *   node 06_QA/tests/gs/test_checkpoint_config_gs.js
 *
 * `test_gs_checkpoint_config.py` proves the generated configuration holds
 * the right values. That is not the same as proving the script USES them,
 * and the thing that would go wrong silently is the use: a report pinned to
 * the wrong instant still looks like a report.
 *
 * So the real `.gs` files are loaded into a Node sandbox over a stub
 * `Utilities.formatDate`, and the cutoff functions are called:
 *
 *   - `cutoffFor_`     (09:00 script)
 *   - `eodCutoffFor_`  (15:00 script)
 *
 * The stub records every call, so the test can see the wall-clock time the
 * script built and the zone it asked to format in - and it formats for
 * real, through `Intl`, so the resulting instant is checked too. Then the
 * whole thing is loaded a second time over a DIFFERENT configuration, and
 * the cutoff has to move. Agreeing with the shipped values once could be a
 * coincidence; moving when they move cannot be.
 *
 * No spreadsheet is opened, nothing is written, and no real person or sheet
 * id appears.
 */

'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const DOCS = path.join(__dirname, '..', '..', '..', '09_Documentation');
const CONFIG_GS = path.join(DOCS, 'team18_checkpoint_config.gs');
const GS_0900 = path.join(DOCS, 'team18_0900_checkpoint.gs');
const GS_1500 = path.join(DOCS, 'team18_1500_eod.gs');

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

/** Two digits, the way the scripts' own pad2_ does. */
function pad(n) { return (n < 10 ? '0' : '') + n; }

/**
 * Enough of `Utilities.formatDate` to run the cutoff calculation.
 *
 * Supports the three patterns the scripts use. Implemented over
 * `Intl.DateTimeFormat` so the zone argument genuinely shifts the output
 * rather than being ignored, which is the whole point of the assertions
 * below.
 */
function makeUtilities(calls) {
  return {
    formatDate: function (date, tz, pattern) {
      calls.push({ date: date, tz: tz, pattern: pattern });
      const parts = {};
      new Intl.DateTimeFormat('en-GB', {
        timeZone: tz, year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false
      }).formatToParts(date).forEach(function (p) { parts[p.type] = p.value; });
      const hh = parts.hour === '24' ? '00' : parts.hour;
      if (pattern === 'yyyy/MM/dd HH:mm:ss') {
        return parts.year + '/' + parts.month + '/' + parts.day + ' '
          + hh + ':' + parts.minute + ':' + parts.second;
      }
      if (pattern === 'yyyy-MM-dd') {
        return parts.year + '-' + parts.month + '-' + parts.day;
      }
      return parts.year + '-' + parts.month + '-' + parts.day + ' '
        + hh + ':' + parts.minute + ':' + parts.second;
    }
  };
}

/**
 * The real checkpoint scripts, in one sandbox, as Apps Script runs them.
 *
 * `configJs` replaces the generated configuration file when given, which
 * is how the alternative-configuration cases are run without touching any
 * file on disk.
 */
function load(configJs) {
  const calls = [];
  const sandbox = {
    console, Date, RegExp, Math, Object, Number, String, isNaN, JSON,
    Array, Error, Intl, parseInt, parseFloat
  };
  sandbox.globalThis = sandbox;
  sandbox.Utilities = makeUtilities(calls);
  // Named so a stray call to a real Apps Script service fails loudly
  // instead of returning undefined and passing quietly.
  ['SpreadsheetApp', 'PropertiesService', 'LockService', 'ScriptApp',
    'UrlFetchApp', 'Logger'].forEach(function (name) {
      sandbox[name] = new Proxy({}, {
        get: function () {
          throw new Error(name + ' must not be touched while loading');
        }
      });
    });
  vm.createContext(sandbox);
  vm.runInContext(configJs || fs.readFileSync(CONFIG_GS, 'utf8'), sandbox,
    { filename: CONFIG_GS });
  vm.runInContext(fs.readFileSync(GS_0900, 'utf8'), sandbox,
    { filename: GS_0900 });
  vm.runInContext(fs.readFileSync(GS_1500, 'utf8'), sandbox,
    { filename: GS_1500 });
  return { gs: sandbox, calls: calls };
}

/** A hand-written configuration file, for the alternative cases. */
function configFor(o) {
  return 'function TEAM18_CHECKPOINT_CONFIG_() { return '
    + JSON.stringify({
      teamId: o.teamId || 18,
      tz: o.tz,
      cutoffHour: o.cutoffHour,
      cutoffMin: o.cutoffMin,
      eodHour: o.eodHour,
      eodMin: o.eodMin,
      taskHistoryLookbackDays: o.taskHistoryLookbackDays || 30
    }) + '; }';
}

console.log('\n== the shipped configuration reaches the globals ==');
{
  const ctx = load();
  equal('[BRIEF] TZ is the configured zone', ctx.gs.TZ, 'Asia/Colombo');
  equal('TEAM_ID is the configured team', ctx.gs.TEAM_ID, 18);
  equal('CUTOFF_HOUR is the configured hour', ctx.gs.CUTOFF_HOUR, 9);
  equal('CUTOFF_MIN is the configured minute', ctx.gs.CUTOFF_MIN, 0);
  equal('EOD_HOUR is the configured hour', ctx.gs.EOD_HOUR, 15);
  equal('EOD_MIN is the configured minute', ctx.gs.EOD_MIN, 0);
  equal('cutoffLabel_ reads the configured time',
    ctx.gs.cutoffLabel_(), '09:00');
  equal('eodLabel_ reads the configured time', ctx.gs.eodLabel_(), '15:00');
}

console.log('\n== the 09:00 cutoff calculation uses both of them ==');
{
  const ctx = load();
  ctx.calls.length = 0;
  const cutoff = ctx.gs.cutoffFor_('2026-11-20');

  check('[BRIEF] cutoffFor_ returned a Date',
    cutoff instanceof Date && !isNaN(cutoff.getTime()),
    String(cutoff));
  equal('it formatted exactly once', ctx.calls.length, 1);
  equal('[BRIEF] it formatted in the CONFIGURED zone',
    ctx.calls[0].tz, 'Asia/Colombo');
  equal('it built the CONFIGURED hour', ctx.calls[0].date.getHours(), 9);
  equal('it built the CONFIGURED minute', ctx.calls[0].date.getMinutes(), 0);
  equal('it built the requested work date, not today',
    ctx.calls[0].date.getFullYear() + '-'
    + pad(ctx.calls[0].date.getMonth() + 1) + '-'
    + pad(ctx.calls[0].date.getDate()), '2026-11-20');
  equal('seconds are zero: a cutoff is a wall-clock minute',
    ctx.calls[0].date.getSeconds(), 0);
}

console.log('\n== the 15:00 cutoff calculation uses both of them ==');
{
  const ctx = load();
  ctx.calls.length = 0;
  const cutoff = ctx.gs.eodCutoffFor_('2026-11-20');

  check('[BRIEF] eodCutoffFor_ returned a Date',
    cutoff instanceof Date && !isNaN(cutoff.getTime()), String(cutoff));
  equal('it formatted in the CONFIGURED zone',
    ctx.calls[0].tz, 'Asia/Colombo');
  equal('it built the CONFIGURED hour', ctx.calls[0].date.getHours(), 15);
  equal('it built the CONFIGURED minute', ctx.calls[0].date.getMinutes(), 0);
}

console.log('\n== an ALTERNATIVE configuration moves both cutoffs ==');
{
  const ctx = load(configFor({
    tz: 'Asia/Colombo', cutoffHour: 9, cutoffMin: 30,
    eodHour: 16, eodMin: 45
  }));
  equal('cutoffLabel_ follows the config', ctx.gs.cutoffLabel_(), '09:30');
  equal('eodLabel_ follows the config', ctx.gs.eodLabel_(), '16:45');

  ctx.calls.length = 0;
  ctx.gs.cutoffFor_('2026-11-20');
  equal('[BRIEF] the 09:00 calculation moved to 09:30',
    ctx.calls[0].date.getHours() + ':' + pad(ctx.calls[0].date.getMinutes()),
    '9:30');

  ctx.calls.length = 0;
  ctx.gs.eodCutoffFor_('2026-11-20');
  equal('the EOD calculation moved to 16:45',
    ctx.calls[0].date.getHours() + ':' + pad(ctx.calls[0].date.getMinutes()),
    '16:45');
}

console.log('\n== an ALTERNATIVE zone moves the instant, not the clock ==');
{
  const colombo = load();
  const london = load(configFor({
    tz: 'Europe/London', cutoffHour: 9, cutoffMin: 0, eodHour: 15, eodMin: 0
  }));
  equal('TZ followed the config', london.gs.TZ, 'Europe/London');

  colombo.calls.length = 0;
  london.calls.length = 0;
  const a = colombo.gs.cutoffFor_('2026-11-20');
  const b = london.gs.cutoffFor_('2026-11-20');

  equal('[BRIEF] the zone argument followed the config',
    london.calls[0].tz, 'Europe/London');
  check('the two zones produced different instants',
    a.getTime() !== b.getTime(),
    'Colombo ' + a.toISOString() + ' vs London ' + b.toISOString());
  equal('both still built 09:00 on the clock',
    colombo.calls[0].date.getHours() + '/' + london.calls[0].date.getHours(),
    '9/9');
}

console.log('\n== the work date is read in the configured zone ==');
{
  const ctx = load();
  ctx.calls.length = 0;
  // 2026-11-20 20:30 UTC is already 2026-11-21 in Colombo. A work date
  // computed in UTC would file the run under the wrong day.
  const atNight = new Date(Date.UTC(2026, 10, 20, 20, 30, 0));
  equal('[BRIEF] logicalWorkDate_ uses the configured zone',
    ctx.gs.logicalWorkDate_(atNight), '2026-11-21');
  equal('it asked for that zone', ctx.calls[0].tz, 'Asia/Colombo');
}

console.log('\n== nothing hard-codes the roster count ==');
{
  const ctx = load();
  check('the roster is a non-empty list of staff ids',
    Array.isArray(ctx.gs.ROSTER) && ctx.gs.ROSTER.length > 0
    && ctx.gs.ROSTER.every(function (r) { return typeof r.staffId === 'number'; }),
    JSON.stringify(ctx.gs.ROSTER && ctx.gs.ROSTER.length));
}

console.log('\n' + passed + ' checks passed, ' + failures.length + ' failed');
if (failures.length) {
  failures.forEach(function (f) { console.log('  - ' + f); });
  process.exit(1);
}
