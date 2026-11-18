"""The required-field check on the Central Task Queue. P2.

The defect these tests exist for, exactly as it happened: the three
Prime-gate columns were appended to the right-hand end of the live header
row and the two formula columns were never widened, so

    =IF(COUNTA(C5,D5,...,K5)=0,"",IF(P5="","OK","INCOMPLETE"))

checked nine fields and reported on twelve. Row 6 read `INCOMPLETE: title,
deliverable, acceptance criteria` while six fields were empty, and row 5
read `OK` with `Value GBP/week` blank - a task the gate holds.

So: every required field must appear in the formula, the formula must use
the column letters of the tab it is written to, and the Python check must
agree with the formula about the same row.

Nothing here touches Google.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import queue_validation as qv      # noqa: E402

#: The live tab's layout: 16 original columns, the three gate columns
#: appended at Q, R and S by `automation/add_gate_columns.py`.
LIVE_HEADERS = [
    "Task ID", "BP Ref (Phase 2)", "Assigned To", "Publisher", "Task Title",
    "Instructions", "Deliverable", "Acceptance Criteria", "Priority",
    "Assignment Date", "Deadline", "Current Status", "Created At",
    "Sync Status", "Required Fields", "Missing",
    "Objective", "Objective How", "Value £/week",
]

#: The builder's layout, where the same three sit at J, K and L.
BUILT_HEADERS = [
    "Task ID", "BP Ref (Phase 2)", "Assigned To", "Publisher", "Task Title",
    "Instructions", "Deliverable", "Acceptance Criteria", "Priority",
    "Objective", "Objective How", "Value £/week",
    "Assignment Date", "Deadline", "Current Status", "Created At",
    "Sync Status", "Required Fields", "Missing",
]


def _complete_row():
    return {
        "Assigned To": "Jathisha", "Publisher": "Utharsika",
        "Task Title": "Optimise three product pages",
        "Instructions": "The three ids need a review and competitor work.",
        "Deliverable": "All seven fields updated on each id.",
        "Acceptance Criteria": "Each id shows the seven fields updated.",
        "Priority": "URGENT", "Objective": "OBJ-2",
        "Objective How": "Better copy converts the traffic already paid for",
        "Value £/week": "40", "Assignment Date": "2026-11-18",
        "Deadline": "2026-11-18",
    }


# ===========================================================================
# The list itself
# ===========================================================================

def test_the_three_gate_columns_are_required():
    """The exact fields the old formula did not check."""
    for header in ("Objective", "Objective How", "Value £/week"):
        assert header in qv.REQUIRED_HEADERS
        assert header in qv.GATE_FIELDS


def test_every_required_field_appears_in_both_formulas():
    missing = qv.missing_formula(LIVE_HEADERS, 6)
    result = qv.result_formula(LIVE_HEADERS, 6)
    col = qv.letters(LIVE_HEADERS)
    for header, label in qv.REQUIRED:
        cell = f"{col[header]}6"
        assert f'IF({cell}="","{label}"' in missing, header
        assert cell in result, header


def test_the_formula_counts_twelve_fields_not_nine():
    """A COUNTA over nine of twelve is how row 5 read OK while incomplete."""
    result = qv.result_formula(LIVE_HEADERS, 5)
    counta = result.split("COUNTA(", 1)[1].split(")", 1)[0]
    assert len(counta.split(",")) == len(qv.REQUIRED) == 12


# ===========================================================================
# The letters come from the tab, not from a remembered layout
# ===========================================================================

def test_the_live_layout_points_the_formula_at_q_r_and_s():
    missing = qv.missing_formula(LIVE_HEADERS, 6)
    assert 'IF(Q6="","objective (OBJ-1/OBJ-2/BOTH)"' in missing
    assert 'IF(R6="","objective how"' in missing
    assert 'IF(S6="","value £/week"' in missing


def test_the_built_layout_points_the_same_fields_at_j_k_and_l():
    """Same fields, different tab: the formula must follow the headers."""
    missing = qv.missing_formula(BUILT_HEADERS, 6)
    assert 'IF(J6="","objective (OBJ-1/OBJ-2/BOTH)"' in missing
    assert 'IF(K6="","objective how"' in missing
    assert 'IF(L6="","value £/week"' in missing
    assert "Q6" not in missing


def test_a_missing_column_refuses_rather_than_mis_points():
    headers = [h for h in LIVE_HEADERS if h != "Value £/week"]
    with pytest.raises(qv.HeaderMissing):
        qv.missing_formula(headers, 6)
    with pytest.raises(qv.HeaderMissing):
        qv.result_formula(headers, 6)


def test_column_letters_past_z():
    assert qv.column_letter(1) == "A"
    assert qv.column_letter(19) == "S"
    assert qv.column_letter(26) == "Z"
    assert qv.column_letter(27) == "AA"
    assert qv.column_letter(28) == "AB"


def test_the_deadline_sanity_check_survived_the_rewrite():
    missing = qv.missing_formula(LIVE_HEADERS, 6)
    assert qv.DEADLINE_BEFORE_ASSIGNMENT in missing
    assert "AND(K6<>\"\",J6<>\"\",K6<J6)" in missing


# ===========================================================================
# The Python check, which the schedules use instead of trusting a cell
# ===========================================================================

def test_row_six_as_it_really_was_reports_six_missing_fields():
    """The live row: instructions, assignee, publisher, priority, dates."""
    row = {
        "Task ID": "", "Assigned To": "Jathisha", "Publisher": "Utharsika",
        "Task Title": "", "Instructions": "6960952311974,5440230949030,"
                                          "6056944369830 ...",
        "Deliverable": "", "Acceptance Criteria": "",
        "Priority": "🔴 URGENT", "Assignment Date": "2026-11-18",
        "Deadline": "2026-11-18", "Objective": "", "Objective How": "",
        "Value £/week": "",
    }
    assert qv.missing_fields(row) == [
        "Task Title", "Deliverable", "Acceptance Criteria",
        "Objective", "Objective How", "Value £/week"]
    assert len(qv.missing_labels(row)) == 6
    assert qv.verdict(row) == qv.INCOMPLETE


def test_row_five_was_not_ok_either():
    """It read OK on the live tab. It was missing Value GBP/week."""
    row = _complete_row() | {"Value £/week": ""}
    assert qv.missing_fields(row) == ["Value £/week"]
    assert qv.verdict(row) == qv.INCOMPLETE


def test_a_complete_row_is_ok():
    assert qv.missing_fields(_complete_row()) == []
    assert qv.is_complete(_complete_row())
    assert qv.verdict(_complete_row()) == qv.OK


def test_an_empty_row_is_neither_ok_nor_incomplete():
    assert qv.verdict({}) == ""
    assert not qv.has_content({})
    assert qv.verdict({h: "" for h in qv.REQUIRED_HEADERS}) == ""


def test_whitespace_is_not_a_value():
    row = _complete_row() | {"Objective": "   "}
    assert "Objective" in qv.missing_fields(row)


def test_a_column_absent_from_the_tab_counts_as_empty():
    """A field that cannot be filled in has not been filled in."""
    row = _complete_row()
    del row["Value £/week"]
    assert "Value £/week" in qv.missing_fields(row)


def test_missing_labels_follow_the_declared_order():
    row = {h: "" for h in qv.REQUIRED_HEADERS}
    assert qv.missing_labels(row) == [label for _, label in qv.REQUIRED]
