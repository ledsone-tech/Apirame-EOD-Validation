"""Dropdowns land on the column their HEADER names, and nowhere else.

The bug these exist for
-----------------------
`setDataValidation` writes a rule to a RANGE. It does not remove a rule
anywhere else. So a sync that only ever adds leaves yesterday's rules
exactly where they were - and when the queue columns were reordered to
match Team 18, the dropdowns were re-applied at their new positions
while the old ones stayed at the old ones.

The live sheet therefore offered **employee names under `Task ID`** and
**publisher names under `BP Ref (Phase 2)`**. The stale rules were a
readable fossil of the previous layout: `Assigned To` had been column A
and `Publisher` column B, and the old rules sat on rows 4-203 against
the new ones on 5-204, because the banner grew from three rows to four
in the same change.

None of the tests at the time could have caught it, because every one of
them checked the REQUESTS the code builds and none checked that the
sheet ends up with only those. So the first test here is about the
clear, not about the rules.
"""

from __future__ import annotations

import pytest

import automation.sync_dm_workbook as sync
from collector import dm_queue as dq
from collector import dm_workbook as dw

ROSTER = [f"Person {i}" for i in range(16)]
PUBLISHERS = ["Muguntha", "Sathees"]
SHEET_ID = 7


@pytest.fixture
def reqs():
    return sync.validation_requests(SHEET_ID, roster_names=ROSTER,
                                    publishers=PUBLISHERS)


def _rules(reqs):
    """`{column index: [choices]}` for every rule-bearing request."""
    out = {}
    for r in reqs:
        dv = r["setDataValidation"]
        if "rule" not in dv:
            continue
        out[dv["range"]["startColumnIndex"]] = [
            v["userEnteredValue"]
            for v in dv["rule"]["condition"]["values"]]
    return out


def _clears(reqs):
    return [r["setDataValidation"]["range"] for r in reqs
            if "rule" not in r["setDataValidation"]]


# ---------------------------------------------------------------------------
# The clear. This is the fix.
# ---------------------------------------------------------------------------

def test_the_first_request_clears_the_whole_grid(reqs):
    """Without this, a reordered column leaves its dropdown behind."""
    assert "rule" not in reqs[0]["setDataValidation"], (
        "the first request must be a CLEAR, before any rule")
    rng = reqs[0]["setDataValidation"]["range"]
    assert rng["startRowIndex"] == 0
    assert rng["startColumnIndex"] == 0
    assert rng["endColumnIndex"] == len(dq.COLUMNS)
    assert rng["endRowIndex"] >= 1000


def test_the_clear_covers_the_banner_rows_too():
    """A stale rule had migrated to row 4 - the header row under the old
    three-row banner. A clear that started at the data row would have
    left it there."""
    rng = _clears(sync.validation_requests(
        SHEET_ID, roster_names=ROSTER, publishers=PUBLISHERS))[0]
    assert rng["startRowIndex"] == 0, (
        "the clear must include rows 1-4, where the previous layout's "
        "rules ended up")


def test_exactly_one_clear(reqs):
    assert len(_clears(reqs)) == 1


def test_applying_twice_is_idempotent():
    a = sync.validation_requests(SHEET_ID, roster_names=ROSTER,
                                 publishers=PUBLISHERS)
    b = sync.validation_requests(SHEET_ID, roster_names=ROSTER,
                                 publishers=PUBLISHERS)
    assert a == b


# ---------------------------------------------------------------------------
# Where the rules go
# ---------------------------------------------------------------------------

def test_assigned_to_carries_the_sixteen(reqs):
    assert _rules(reqs)[dq.index_of("Assigned To")] == ROSTER
    assert len(ROSTER) == 16


def test_publisher_carries_only_people_with_accounts(reqs):
    assert _rules(reqs)[dq.index_of("Publisher")] == PUBLISHERS
    assert "MD" not in PUBLISHERS, (
        "MD has no staff record; MD's authority goes in Authority Ref")


def test_priority_and_objective_are_on_their_own_columns(reqs):
    rules = _rules(reqs)
    assert rules[dq.index_of("Priority")] == list(
        dq.column("Priority").choices)
    assert rules[dq.index_of("Objective")] == list(
        dq.column("Objective").choices)


@pytest.mark.parametrize("heading", sync.NEVER_VALIDATED)
def test_a_system_column_never_gets_a_dropdown(reqs, heading):
    """`Task ID` is typed by a human and `BP Ref (Phase 2)` is written by
    the publish worker from what the database returned. An
    employee-name dropdown on Task ID invites somebody to pick
    "Muguntha" as a task identifier; one on BP Ref invites a hand-typed
    reference to a post that does not exist."""
    assert dq.index_of(heading) not in _rules(reqs)


def test_only_these_four_columns_carry_a_rule(reqs):
    """Named explicitly, so a fifth has to be justified here."""
    assert set(_rules(reqs)) == {
        dq.index_of("Assigned To"), dq.index_of("Publisher"),
        dq.index_of("Priority"), dq.index_of("Objective")}


def test_rules_start_at_the_first_data_row_not_the_header(reqs):
    for r in reqs:
        dv = r["setDataValidation"]
        if "rule" in dv:
            assert dv["range"]["startRowIndex"] == dw.R_DATA - 1


# ---------------------------------------------------------------------------
# The regression itself, stated as a test
# ---------------------------------------------------------------------------

def test_every_rule_matches_the_heading_it_sits_on():
    """The invariant the live fault broke, stated directly.

    Not "column 9 must have no rule" - column 9 is `Priority` now and a
    priority dropdown there is right. The property is that a rule's
    VALUES must be the ones its own column asks for. An employee list
    under `Task ID` fails this; a priority list under `Priority` does
    not, wherever `Priority` has moved to.

    This is what would have caught the live sheet, where `Task ID`
    carried the sixteen employee names and `BP Ref (Phase 2)` carried
    the publishers.
    """
    expected = {dq.index_of("Assigned To"): ROSTER,
                dq.index_of("Publisher"): PUBLISHERS}
    for col in dq.COLUMNS:
        if col.choices and col.heading not in sync.NEVER_VALIDATED:
            expected[dq.index_of(col.heading)] = list(col.choices)

    actual = _rules(sync.validation_requests(
        SHEET_ID, roster_names=ROSTER, publishers=PUBLISHERS))

    for index, values in actual.items():
        heading = dq.HEADINGS[index]
        assert index in expected, (
            f"column {index + 1} ({heading!r}) has a dropdown it should "
            f"not have: {values[:3]}")
        assert values == expected[index], (
            f"column {index + 1} ({heading!r}) carries the wrong list: "
            f"{values[:3]}")
    assert set(actual) == set(expected)


def test_task_id_column_is_first_and_bp_ref_second():
    """Team 18's order, and the one the fix assumes."""
    assert dq.HEADINGS[0] == "Task ID"
    assert dq.HEADINGS[1] == "BP Ref (Phase 2)"
    assert dq.HEADINGS[2] == "Assigned To"
    assert dq.HEADINGS[3] == "Publisher"


# ---------------------------------------------------------------------------
# The plan the dry run prints
# ---------------------------------------------------------------------------

def test_the_plan_names_the_live_columns():
    plan = sync.validation_plan(ROSTER, PUBLISHERS)
    assert ("C", "Assigned To", 16) in plan
    assert ("D", "Publisher", 2) in plan
    assert {letter for letter, _, _ in plan} == {"C", "D", "I", "Q"}


def test_the_plan_never_names_a_system_column():
    letters = {letter for letter, _, _ in
               sync.validation_plan(ROSTER, PUBLISHERS)}
    assert "A" not in letters and "B" not in letters
