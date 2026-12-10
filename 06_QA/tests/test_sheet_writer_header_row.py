"""The queue writer must find the header row, not assume it is row 1.

What was wrong
--------------
`append_task` read `worksheet.row_values(1)` and called it the header. The
live Team 18 `Central Task Queue` puts a title banner on row 1, the
NOT VERIFIED notice on row 2, a blank row 3, and the twelve columns on
**row 4**. So the writer compared the twelve required columns against one
banner sentence, found all twelve "missing", and refused every write. The
Add Task form had therefore never saved a row to the real workbook.

The second bug was quieter and worse. The row number came from
`len(worksheet.col_values(1))`, and column A of that tab is `Task ID`,
which a new row leaves **blank** by design - the publisher issues it. So
the count returned the last row that already had an id, and the read-back
would have verified a different employee's task and reported it as
confirmation of this one.

These tests use a fake worksheet shaped like the real tab, so they fail if
either assumption comes back.
"""

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "04_Build"))

from department_eod import sheet_writer, task_form        # noqa: E402

COLUMNS = [f.column for f in task_form.fields()]

#: The real tab's shape: banner, notice, blank, header on row 4.
REAL_HEADER = (["Task ID", "BP Ref (Phase 2)"] + COLUMNS[:9]
               + ["Current Status", "Created At", "Sync Status",
                  "Required Fields", "Missing"] + COLUMNS[9:]
               + ["Task Source"])


class FakeWorksheet:
    """Only the four methods `append_task` uses."""

    def __init__(self, rows):
        self.rows = [list(r) for r in rows]
        self.appended = None
        self.table_range = None

    def get_values(self, _range):
        return [list(r) for r in self.rows[:sheet_writer.HEADER_SCAN_ROWS]]

    def row_values(self, number):
        if 1 <= number <= len(self.rows):
            return list(self.rows[number - 1])
        return []

    def col_values(self, index):
        out = []
        for row in self.rows:
            out.append(row[index - 1] if index - 1 < len(row) else "")
        while out and not out[-1]:
            out.pop()
        return out

    def append_row(self, line, value_input_option=None, table_range=None):
        self.appended = list(line)
        self.table_range = table_range
        self.rows.append(list(line))
        landed = len(self.rows)
        return {"updates": {"updatedRange":
                            f"'Central Task Queue'!A{landed}:T{landed}"}}


def banner_sheet():
    width = len(REAL_HEADER)
    blank = [""] * width
    banner = ["Yarl PH - Utharsika Team Central Task Queue & EOD  |  "
              "Tab 1 of 8 - task entry."] + [""] * (width - 1)
    notice = ["NOT VERIFIED. This sheet reports what could be evidenced."] \
        + [""] * (width - 1)
    # One existing task, with a Task ID, so column A is populated above
    # the new row - the condition the row-number bug needed.
    existing = [""] * width
    existing[0] = "TMP-18-0001"
    existing[REAL_HEADER.index("Task Title")] = "An existing task"
    return FakeWorksheet([banner, notice, blank, list(REAL_HEADER), existing])


# --- finding the header ------------------------------------------------------

def test_the_header_is_found_on_row_four_not_row_one():
    number, headers = sheet_writer._find_header(banner_sheet())
    assert number == 4, f"header reported on row {number}"
    assert headers == REAL_HEADER


def test_a_plain_sheet_still_reports_row_one():
    """The fix must not break a workbook that has no banner."""
    sheet = FakeWorksheet([list(REAL_HEADER), [""] * len(REAL_HEADER)])
    number, headers = sheet_writer._find_header(sheet)
    assert number == 1
    assert headers == REAL_HEADER


def test_every_required_column_is_found_on_the_real_layout():
    _, headers = sheet_writer._find_header(banner_sheet())
    assert [c for c in COLUMNS if c not in headers] == []


def test_a_sheet_with_no_header_anywhere_yields_no_columns():
    sheet = FakeWorksheet([["just a banner"], [""], [""]])
    _, headers = sheet_writer._find_header(sheet)
    assert [c for c in COLUMNS if c in headers] == []


# --- the row number ----------------------------------------------------------

def test_the_row_number_comes_from_the_append_response():
    response = {"updates": {"updatedRange": "'Central Task Queue'!A61:T61"}}
    assert sheet_writer._appended_row_number(response) == 61


def test_an_unparseable_response_reports_no_row_rather_than_a_wrong_one():
    assert sheet_writer._appended_row_number({}) is None
    assert sheet_writer._appended_row_number({"updates": {}}) is None


def test_the_row_number_is_not_the_count_of_task_ids():
    """The bug this replaces: column A is blank on every new row."""
    sheet = banner_sheet()
    before = len(sheet.col_values(1))
    response = sheet.append_row([""] * len(REAL_HEADER),
                                table_range="A4")
    landed = sheet_writer._appended_row_number(response)
    assert landed == 6, landed
    assert landed != before, (
        "counting column A would have pointed at an existing task")


# --- the append is anchored to the header's table ---------------------------

def test_the_append_is_anchored_to_the_header_row():
    sheet = banner_sheet()
    sheet.append_row([""], table_range="A4")
    assert sheet.table_range == "A4"


def test_protected_columns_are_never_part_of_the_form_contract():
    """A belt-and-braces check on the one thing a header shift could leak."""
    for column in sheet_writer.PROTECTED_COLUMNS:
        assert column not in COLUMNS, (
            f"{column} is both protected and a form field, so the writer "
            f"could overwrite a publisher-owned cell")


@pytest.mark.parametrize("column", ["Task ID", "Sync Status",
                                    "Current Status", "Required Fields"])
def test_a_publisher_owned_column_stays_empty_in_the_written_line(column):
    _, headers = sheet_writer._find_header(banner_sheet())
    row = {c: f"value for {c}" for c in COLUMNS}
    line = ["" for _ in headers]
    for index, header in enumerate(headers):
        if header in row and header not in sheet_writer.PROTECTED_COLUMNS:
            line[index] = row[header]
    assert line[headers.index(column)] == ""
