/**
 * Just enough of the Apps Script spreadsheet API to run
 * `09_Documentation/team18_queue_validation.gs` outside Google.
 *
 * Why this exists: the validator is the thing a lead will rely on before
 * she sends work to somebody, and "it looked right when I read it" is not
 * a test result. Running it needs a sheet, and the project rule is that a
 * test never touches a real one - so this is an in-memory sheet built to
 * the live tab's layout, with the live tab's dropdowns and no real task
 * data in it.
 *
 * It is a fake, not a mock: it stores values, backgrounds and notes, and
 * hands back what was put in. That is what lets a test assert the thing
 * that matters most here - that the validator changed a colour and a note
 * and did NOT change a value. `setValue` throws, so the test fails loudly
 * if the script ever tries.
 */

'use strict';

/** The live `Central Task Queue` layout, read from the sheet 2026-11-18. */
const QUEUE_HEADERS = [
  'Task ID', 'BP Ref (Phase 2)', 'Assigned To', 'Publisher', 'Task Title',
  'Instructions', 'Deliverable', 'Acceptance Criteria', 'Priority',
  'Assignment Date', 'Deadline', 'Current Status', 'Created At',
  'Sync Status', 'Required Fields', 'Missing',
  'Objective', 'Objective How', 'Value £/week'
];

/** The live dropdowns. Fictional names: no real person is named in a test. */
const DROPDOWNS = {
  'Assigned To': ['Member One', 'Member Two', 'Member Three'],
  'Publisher': ['Publisher One', 'Publisher Two'],
  'Priority': ['🔴 URGENT', '🟠 DUE SOON',
               '🟡 NEEDS TO BE DONE', '🟢 LATER'],
  'Current Status': ['ASSIGNED', 'ACKNOWLEDGED', 'IN_PROGRESS', 'PARTIAL',
                     'BLOCKED', 'DONE_CLAIMED', 'NOT_DONE',
                     'VERIFIED_COMPLETED', 'REVIEW_REQUIRED', 'CANCELLED',
                     'SYSTEM_CLOSED'],
  'Sync Status': ['PENDING_SYNC', 'SYNCED', 'SYNC_FAILED', 'SUPERSEDED']
};

const HEADER_ROW = 4;
const FIRST_DATA_ROW = 5;

function pad(n) { return (n < 10 ? '0' : '') + n; }

function displayOf(value) {
  if (value === null || value === undefined) { return ''; }
  if (value instanceof Date) {
    return value.getFullYear() + '-' + pad(value.getMonth() + 1) + '-'
      + pad(value.getDate());
  }
  return String(value);
}

class FakeRange {
  constructor(sheet, row, column, numRows, numColumns) {
    this.sheet = sheet;
    this.row = row;
    this.column = column;
    this.numRows = numRows;
    this.numColumns = numColumns;
  }
  getRow() { return this.row; }
  getColumn() { return this.column; }
  getNumRows() { return this.numRows; }
  getNumColumns() { return this.numColumns; }
  getSheet() { return this.sheet; }

  getValues() {
    const out = [];
    for (let r = 0; r < this.numRows; r++) {
      const line = [];
      for (let c = 0; c < this.numColumns; c++) {
        line.push(this.sheet._value(this.row + r, this.column + c));
      }
      out.push(line);
    }
    return out;
  }

  getDisplayValues() {
    return this.getValues().map((line) => line.map(displayOf));
  }

  getDataValidation() {
    const header = this.sheet._header(this.column);
    const list = DROPDOWNS[header];
    if (!list) { return null; }
    return {
      getCriteriaType: () => 'VALUE_IN_LIST',
      getCriteriaValues: () => [list.slice()]
    };
  }

  getBackground() {
    return this.sheet._backgrounds[this.row + ':' + this.column] || '#ffffff';
  }
  setBackground(colour) {
    const key = this.row + ':' + this.column;
    if (colour === null) { delete this.sheet._backgrounds[key]; }
    else { this.sheet._backgrounds[key] = colour; }
    this.sheet.backgroundWrites.push({ row: this.row, column: this.column,
      header: this.sheet._header(this.column), colour: colour });
    return this;
  }

  getNote() {
    return this.sheet._notes[this.row + ':' + this.column] || '';
  }
  setNote(text) {
    this.sheet._notes[this.row + ':' + this.column] = text;
    this.sheet.noteWrites.push({ row: this.row, column: this.column,
      header: this.sheet._header(this.column), note: text });
    return this;
  }
  clearNote() {
    delete this.sheet._notes[this.row + ':' + this.column];
    return this;
  }

  // The point of the fake: a value write is a test failure, not a no-op.
  setValue() {
    throw new Error('FAKE SHEET: the validator tried to write a cell value '
      + 'at row ' + this.row + ', column ' + this.column + '. It must only '
      + 'set backgrounds and notes.');
  }
  setValues() { return this.setValue(); }
  setFormula() { return this.setValue(); }
  clearContent() { return this.setValue(); }
}

class FakeSheet {
  /** `rows` maps a 1-based sheet row to {header: value}. */
  constructor(name, rows) {
    this.name = name;
    this._rows = rows || {};
    this._backgrounds = {};
    this._notes = {};
    this.backgroundWrites = [];
    this.noteWrites = [];
  }
  getName() { return this.name; }
  getLastColumn() { return QUEUE_HEADERS.length; }
  getLastRow() {
    let last = HEADER_ROW;
    Object.keys(this._rows).forEach((r) => {
      last = Math.max(last, Number(r));
    });
    return last;
  }
  getRange(row, column, numRows, numColumns) {
    return new FakeRange(this, row, column,
      numRows === undefined ? 1 : numRows,
      numColumns === undefined ? 1 : numColumns);
  }
  getActiveRange() { return this.getRange(this.activeRow || FIRST_DATA_ROW, 1); }

  _header(column) { return QUEUE_HEADERS[column - 1] || ''; }

  _value(row, column) {
    const header = this._header(column);
    if (row === HEADER_ROW) { return header; }
    if (row < HEADER_ROW) { return row === 1 ? 'banner' : ''; }
    const data = this._rows[row];
    if (!data || !header) { return ''; }
    const v = data[header];
    return v === undefined ? '' : v;
  }

  /** Every value in the sheet, for the "nothing was overwritten" check. */
  snapshot() {
    const out = {};
    for (let r = HEADER_ROW; r <= this.getLastRow(); r++) {
      for (let c = 1; c <= this.getLastColumn(); c++) {
        out[r + ':' + c] = displayOf(this._value(r, c));
      }
    }
    return out;
  }
}

/** Install the globals the .gs file expects. Returns the sheet. */
function install(globalObject, rows) {
  const sheet = new FakeSheet('Central Task Queue', rows);
  const alerts = [];
  const dialogs = [];
  // Menus are recorded, names and handler names included, so a test can
  // assert the order a lead actually sees and which function each item
  // calls. The old stub threw the names away, which let the menu drift.
  const menus = [];

  globalObject.SpreadsheetApp = {
    DataValidationCriteria: { VALUE_IN_LIST: 'VALUE_IN_LIST' },
    getActive: () => ({
      getSheetByName: (n) => (n === sheet.getName() ? sheet : null)
    }),
    getActiveSheet: () => sheet,
    getUi: () => ({
      ButtonSet: { OK: 'OK' },
      alert: (...args) => { alerts.push(args); },
      createMenu: (title) => {
        const record = { title, items: [] };
        const menu = {
          addItem: (name, fn) => { record.items.push({ name, fn }); return menu; },
          addSeparator: () => { record.items.push({ separator: true }); return menu; },
          addToUi: () => { menus.push(record); return menu; }
        };
        return menu;
      },
      showModalDialog: (html, title) => { dialogs.push({ html, title }); },
      showSidebar: (html) => { dialogs.push({ html, title: 'sidebar' }); }
    })
  };

  globalObject.HtmlService = {
    createHtmlOutput: (html) => ({
      html,
      setWidth() { return this; },
      setHeight() { return this; },
      setTitle() { return this; }
    })
  };

  // Apps Script always provides `Logger`. The stub was missing, so any script
  // line that logged threw ReferenceError inside the sandbox and the test read
  // as a fault in the script rather than a gap in the harness. Captured rather
  // than discarded, so a test can assert what was logged.
  const logs = [];
  globalObject.Logger = {
    log: (...args) => { logs.push(args.map(String).join(' ')); }
  };

  return { sheet, alerts, dialogs, menus, logs };
}

module.exports = { install, FakeSheet, QUEUE_HEADERS, DROPDOWNS,
                   HEADER_ROW, FIRST_DATA_ROW };
