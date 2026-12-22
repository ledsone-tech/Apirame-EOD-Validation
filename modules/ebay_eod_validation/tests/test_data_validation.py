"""Every cell under a template dropdown must hold a value that dropdown allows.

A value outside the list is shown as an error by Excel and Google Sheets. The
template restricts Task Type and Final QA Decision; this reads the workbook's own
validation rules rather than a hard-coded list, so a changed template is caught too.
"""
from __future__ import annotations

import glob
import re
from pathlib import Path

import openpyxl
import pytest

from openpyxl.utils import range_boundaries

ROOT = Path(__file__).resolve().parent.parent
HEADER_ROW = 4


def _latest():
    files = sorted((ROOT / "reports").glob("eBay_EOD_Validation_*.xlsx"))
    if not files:
        pytest.skip("no generated workbook yet")
    return files[-1]


@pytest.fixture(scope="module")
def wb():
    return openpyxl.load_workbook(_latest())


def _allowed(formula: str) -> set[str]:
    return {v.strip() for v in str(formula).strip('"').split(",") if v.strip()}


def _rules(wb):
    for ws in wb.worksheets:
        for dv in ws.data_validations.dataValidation:
            if dv.type != "list" or not str(dv.formula1).startswith('"'):
                continue
            for sqref in str(dv.sqref).split():
                yield ws, sqref, _allowed(dv.formula1)


def test_the_template_dropdowns_survived(wb):
    found = {(ws.title, sqref) for ws, sqref, _ in _rules(wb)}
    assert ("Assigned Tasks", "D5:D60") in found
    assert ("Task Reconciliation", "O5:O60") in found


def test_no_cell_violates_its_dropdown(wb):
    bad = []
    for ws, sqref, allowed in _rules(wb):
        min_col, min_row, max_col, max_row = range_boundaries(sqref)
        for row in range(max(min_row, HEADER_ROW + 1), max_row + 1):
            for col in range(min_col, max_col + 1):
                value = ws.cell(row, col).value
                if value in (None, ""):
                    continue            # blank is always acceptable
                if str(value).strip() not in allowed:
                    bad.append("%s!%s%d = %r (allowed: %s)" % (
                        ws.title, openpyxl.utils.get_column_letter(col), row,
                        value, sorted(allowed)))
    assert not bad, "cells outside their dropdown:\n  " + "\n  ".join(bad[:15])


def test_task_type_uses_the_canonical_value_not_the_display_label(wb):
    for tab in ("Assigned Tasks", "Activity & EOD", "Task Reconciliation"):
        ws = wb[tab]
        values = {str(ws.cell(r, 4).value) for r in range(5, ws.max_row + 1)
                  if ws.cell(r, 4).value}
        assert values <= {"OPTIMIZATION", "NEW_LISTING", "MANUAL"}, (tab, values)


def test_unfinished_work_leaves_the_qa_cell_empty_rather_than_inventing_a_word(wb):
    """NOT_ASSESSED is not one of the template's four words, and must not be forced
    into SOURCE ERROR or FAIL. An unfinished task simply has no decision yet."""
    ws = wb["Task Reconciliation"]
    blank_with_reason = 0
    for row in range(5, ws.max_row + 1):
        if not ws.cell(row, 2).value:
            continue
        if ws.cell(row, 15).value in (None, ""):
            assert ws.cell(row, 16).value, "row %d has no decision and no reason" % row
            blank_with_reason += 1
    assert blank_with_reason > 0


def test_no_fail_is_written_even_though_the_dropdown_offers_it(wb):
    ws = wb["Task Reconciliation"]
    values = [str(ws.cell(r, 15).value) for r in range(5, ws.max_row + 1)]
    assert "FAIL" not in values
