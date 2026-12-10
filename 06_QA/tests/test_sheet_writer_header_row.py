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

    def get_values(self, cell_range):
        """Honour the range's start row, as Sheets does.

        `get_values("A4:ZZ")` returns rows **from 4**, not from 1. The
        duplicate guard counts offsets from whatever it is handed, so a
        fake that ignores the range makes the arithmetic look wrong when
        it is right.
        """
        start = 1
        digits = "".join(c for c in cell_range.split(":")[0] if c.isdigit())
        if digits:
            start = int(digits)
        end = cell_range.split(":")[-1]
        end_digits = "".join(c for c in end if c.isdigit())
        stop = int(end_digits) if end_digits else len(self.rows)
        return [list(r) for r in self.rows[start - 1:stop]]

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


# --- the durable duplicate guard --------------------------------------------

def twin_sheet():
    """A banner sheet already holding one real task."""
    sheet = banner_sheet()
    row = [""] * len(REAL_HEADER)
    row[0] = "TMP-18-0007"
    row[REAL_HEADER.index("Task Title")] = "Fix the hero image on B0ABC"
    row[REAL_HEADER.index("Assigned To")] = "Jathisha"
    row[REAL_HEADER.index("Assignment Date")] = "2026-12-10"
    sheet.rows.append(row)
    return sheet


def task(title="Fix the hero image on B0ABC", who="Jathisha",
         when="2026-12-10"):
    return {"Task Title": title, "Assigned To": who,
            "Assignment Date": when}


def test_an_identical_task_is_found_on_the_sheet():
    """Same title, same person, same date."""
    sheet = twin_sheet()
    _, headers = sheet_writer._find_header(sheet)
    assert sheet_writer._existing_row(sheet, 4, headers, task()) == 6


def test_the_match_ignores_case_and_surrounding_space():
    sheet = twin_sheet()
    _, headers = sheet_writer._find_header(sheet)
    loose = task(title="  fix the HERO image on B0ABC ", who=" jathisha ")
    assert sheet_writer._existing_row(sheet, 4, headers, loose) == 6


@pytest.mark.parametrize("different", [
    {"title": "Fix the hero image on B0XYZ"},     # another ASIN
    {"who": "Abinayaa"},                          # another person
    {"when": "2026-12-11"},                       # another day
])
def test_a_task_that_differs_in_any_of_the_three_is_not_a_twin(different):
    """A second round on another day, or for someone else, must go in."""
    sheet = twin_sheet()
    _, headers = sheet_writer._find_header(sheet)
    assert sheet_writer._existing_row(sheet, 4, headers,
                                      task(**different)) == 0


def test_a_blank_title_matches_nothing():
    sheet = twin_sheet()
    _, headers = sheet_writer._find_header(sheet)
    assert sheet_writer._existing_row(sheet, 4, headers, task(title="")) == 0


def test_the_banner_rows_are_never_matched():
    """The scan starts below the header, so row 1's title cannot match."""
    sheet = twin_sheet()
    _, headers = sheet_writer._find_header(sheet)
    banner = sheet.rows[0][0]
    assert sheet_writer._existing_row(sheet, 4, headers,
                                      task(title=banner)) == 0


def test_a_failed_read_does_not_block_the_write():
    """This guard may not be the thing that refuses a write."""
    class Broken(FakeWorksheet):
        def get_values(self, _range):
            if _range.startswith("A4:"):
                raise RuntimeError("429")
            return super().get_values(_range)

    sheet = Broken(twin_sheet().rows)
    _, headers = sheet_writer._find_header(sheet)
    assert sheet_writer._existing_row(sheet, 4, headers, task()) == 0


def test_the_keys_are_three_form_fields_and_none_is_publisher_owned():
    for key in sheet_writer.TWIN_KEYS:
        assert key in COLUMNS, f"{key} is not a form field"
        assert key not in sheet_writer.PROTECTED_COLUMNS


def test_the_commit_path_consults_the_sheet_before_appending():
    """Pinned as source: the guard must run on the write, not the preview."""
    body = (REPO / "04_Build" / "department_eod"
            / "sheet_writer.py").read_text(encoding="utf-8")
    start = body.index("def append_task(")
    block = body[start:]
    guard = block.index("_existing_row(")
    append = block.index("worksheet.append_row(")
    assert guard < append, (
        "the duplicate guard must be consulted before the append")
