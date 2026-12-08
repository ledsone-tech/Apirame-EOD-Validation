"""Reconciliation: two sources compared, and no verdict issued about anyone.

The Sheet is the authority for EOD submission; the board is a cross-check.
So the tests here assert what reconciliation must *not* do as much as what it
does - it must not change a submission fact, must not call a difference an
error, and must not blank the page when the board is unreachable.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "04_Build"))

from department_eod import ph_reconcile                            # noqa: E402
from department_eod.alignment import NOT_VERIFIED, Unknown         # noqa: E402


class SheetRow:
    """Just enough of ph_report.EmployeeEod for reconciliation."""

    def __init__(self, staff_id, name, assigned, claimed):
        self.staff_id = str(staff_id)
        self.name = name
        self.assigned_tasks = assigned
        self.claimed_done = claimed


def board(staff_id, *, backlog=0, with_proof=0, no_proof=0, not_updated=0):
    return {"staff_id": staff_id, "tasks_allocated": backlog,
            "completed_with_proof": with_proof, "done_no_proof": no_proof,
            "not_updated": not_updated}


ARUD = SheetRow(85, "Arudchelvi", 29, 4)
JATH = SheetRow(325, "Jathisha", 16, 0)


# --- the board did not answer -----------------------------------------------

@pytest.mark.parametrize("state", ["DB_UNAVAILABLE", "COLLECTION_FAILED",
                                   "NOT_CONSULTED"])
def test_an_unreachable_board_yields_no_reconciliation(state):
    rec = ph_reconcile.build([ARUD], [], board_state=state)

    assert not rec.is_available
    assert rec.lines == ()
    assert state in rec.unavailable_reason


def test_the_reason_says_the_sheet_figures_are_unaffected():
    """A reader must not think the board failing invalidates the Sheet."""
    rec = ph_reconcile.build([ARUD], [], board_state="DB_UNAVAILABLE",
                             board_error="permission denied")

    assert "Sheet figures above are unaffected" in rec.unavailable_reason
    assert "authority" in rec.unavailable_reason
    assert "permission denied" in rec.unavailable_reason


def test_an_unreachable_board_still_carries_its_provenance():
    rec = ph_reconcile.build([ARUD], [], board_state="DB_UNAVAILABLE",
                             board_source="staging_ai.x 2026-12-07")
    assert rec.board_source == "staging_ai.x 2026-12-07"


# --- comparison -------------------------------------------------------------

def test_matching_counts_agree():
    rec = ph_reconcile.build([SheetRow(85, "A", 3, 2)],
                             [board(85, backlog=3, with_proof=1, no_proof=1)])
    line = rec.lines[0]

    assert line.assigned_state == ph_reconcile.AGREES
    assert line.claimed_state == ph_reconcile.AGREES
    assert rec.differing == ()


def test_different_counts_differ_and_both_numbers_are_kept():
    rec = ph_reconcile.build([ARUD], [board(85, backlog=19)])
    line = rec.lines[0]

    assert line.assigned_state == ph_reconcile.DIFFERS
    assert line.sheet_assigned == 29
    assert line.board_backlog == 19
    assert len(rec.differing) == 1


def test_board_done_is_proof_plus_no_proof():
    rec = ph_reconcile.build([SheetRow(85, "A", 3, 5)],
                             [board(85, backlog=3, with_proof=2, no_proof=3)])
    assert rec.lines[0].board_claimed == 5
    assert rec.lines[0].claimed_state == ph_reconcile.AGREES


def test_not_updated_is_carried_through():
    rec = ph_reconcile.build([ARUD], [board(85, backlog=19, not_updated=19)])
    assert rec.lines[0].board_not_updated == 19


# --- unknowns never become zeros --------------------------------------------

def test_a_person_absent_from_the_board_is_not_verified_not_zero():
    rec = ph_reconcile.build([ARUD], [])
    line = rec.lines[0]

    assert line.assigned_state == NOT_VERIFIED
    assert line.claimed_state == NOT_VERIFIED
    assert isinstance(line.board_backlog, Unknown)
    assert isinstance(line.board_claimed, Unknown)
    assert line.board_backlog != 0


def test_absence_from_the_board_is_not_a_claim_about_the_work():
    rec = ph_reconcile.build([ARUD], [])
    assert "not a claim about the work" in rec.lines[0].note


def test_an_unknown_sheet_count_cannot_be_compared():
    row = SheetRow(85, "A", Unknown("blank"), Unknown("blank"))
    rec = ph_reconcile.build([row], [board(85, backlog=3)])
    line = rec.lines[0]

    assert line.assigned_state == NOT_VERIFIED
    assert line.claimed_state == NOT_VERIFIED
    assert "cannot be compared" in line.note


# --- the notes explain, they do not accuse ----------------------------------

def test_an_eod_filed_without_the_board_is_explained_not_flagged():
    """The commonest shape in this data. Neither source is wrong."""
    rec = ph_reconcile.build([ARUD], [board(85, backlog=19)])
    note = rec.lines[0].note

    assert "4 claimed done" in note
    assert "board records none" in note
    assert "Neither source is wrong" in note


def test_a_board_updated_without_an_eod_is_explained_too():
    rec = ph_reconcile.build([SheetRow(85, "A", 3, 0)],
                             [board(85, backlog=3, with_proof=2)])
    assert "without an EOD" in rec.lines[0].note


def test_agreement_says_so_plainly():
    rec = ph_reconcile.build([SheetRow(85, "A", 3, 2)],
                             [board(85, backlog=3, no_proof=2)])
    assert "agree" in rec.lines[0].note


def test_a_partial_difference_is_expected_not_an_error():
    rec = ph_reconcile.build([SheetRow(85, "A", 3, 5)],
                             [board(85, backlog=3, no_proof=2)])
    note = rec.lines[0].note

    assert "Expected to differ" in note
    assert "error" not in note.lower()


def test_no_note_anywhere_calls_an_employee_wrong():
    rows = [ARUD, JATH, SheetRow(136, "U", 44, 3)]
    rec = ph_reconcile.build(rows, [board(85, backlog=19),
                                    board(325, backlog=1)])

    joined = " ".join(l.note for l in rec.lines).lower()

    # Phrases, not bare words: "Neither source is wrong" is reassurance, and
    # a substring check on "wrong" would fail on the sentence that exists to
    # stop a reader blaming anyone.
    for accusation in ("employee is wrong", "employee failed", "at fault",
                       "did not do", "false", "dishonest", "discrepancy"):
        assert accusation not in joined, accusation


# --- shape ------------------------------------------------------------------

def test_every_sheet_row_gets_a_line_even_with_an_empty_board():
    rows = [ARUD, JATH, SheetRow(136, "U", 44, 3)]
    rec = ph_reconcile.build(rows, [])

    assert len(rec.lines) == 3
    assert [l.staff_id for l in rec.lines] == ["85", "325", "136"]


def test_a_board_row_for_nobody_on_the_sheet_is_ignored():
    rec = ph_reconcile.build([ARUD], [board(85, backlog=19), board(999)])
    assert len(rec.lines) == 1


def test_staff_ids_match_across_string_and_int():
    """The Sheet gives '85'; the board gives 85."""
    rec = ph_reconcile.build([ARUD], [board(85, backlog=29)])
    assert rec.lines[0].assigned_state == ph_reconcile.AGREES


def test_the_real_2026_12_07_shape_reconciles_as_expected():
    """Four of five on the board; three filed an EOD the board never saw."""
    rows = [SheetRow(122, "Abinayaa", 14, 4), SheetRow(85, "Arudchelvi", 29, 4),
            SheetRow(325, "Jathisha", 16, 0), SheetRow(136, "Utharsika", 44, 3),
            SheetRow(356, "Yathushan", 12, 0)]
    boards = [board(122, backlog=3, not_updated=3),
              board(85, backlog=19, not_updated=19),
              board(325, backlog=1, not_updated=1),
              board(136, backlog=24, not_updated=24)]

    rec = ph_reconcile.build(rows, boards)
    by_id = {l.staff_id: l for l in rec.lines}

    assert len(rec.differing) == 4
    assert by_id["325"].claimed_state == ph_reconcile.AGREES   # 0 and 0
    assert by_id["356"].assigned_state == NOT_VERIFIED         # not on board
    assert all(l.board_claimed in (0, by_id[l.staff_id].board_claimed)
               for l in rec.lines if not isinstance(l.board_claimed, Unknown))
