"""Value-level validation of a Central Task Queue row.

`test_queue_validation.py` covers presence - is each of the twelve
required fields filled in. These cover the question after it: is what was
typed something the rest of the system can act on.

That question had no owner, and the cost of its absence is on the record.
BP-294275 had every required field the formula checked, passed the sheet,
reached `fn_task_submit`, and was accepted into `person_board_post` and
closed the same instant with `QUALITY_HOLD`. The employee never saw the
task. Nothing failed loudly; the work simply never arrived.

So these tests pin two things:

* each rule's *verdict*, on the five cases the brief names and on the ones
  a lead is most likely to produce by accident;
* each rule's *provenance*. A threshold invented in `queue_rules` would be
  this file's authority rather than the engine's, so every constant is
  asserted against the module it was taken from. If the gate's config
  changes and `task_delivery` follows, these fail until `queue_rules`
  does too.

Nothing here touches Google or a database.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import queue_rules as qr           # noqa: E402
from collector import queue_validation as qv      # noqa: E402
from collector import task_delivery as td         # noqa: E402

#: The dropdowns the live tab carries, with invented names: a test must
#: not name a real person, and the Apps Script reads the real list from
#: the sheet rather than keeping one.
ASSIGNEES = ["Member One", "Member Two", "Member Three"]
PUBLISHERS = ["Publisher One", "Publisher Two"]

URGENT = "\U0001f534 URGENT"


def valid(**overrides) -> dict:
    """A row that passes every check, as a starting point to break."""
    row = {
        "Assigned To": "Member One",
        "Publisher": "Publisher One",
        "Task Title": "Review the three listings and update the descriptions",
        "Instructions": (
            "Three listings have had no orders for two weeks. Open each "
            "one, compare it with the two best-selling competitors, and "
            "write down what differs in the title, the images and the "
            "price."),
        "Deliverable": "A short note per listing saying what you changed",
        "Acceptance Criteria": (
            "All three listings have an updated description and a note "
            "recorded"),
        "Priority": URGENT,
        "Objective": "OBJ-2",
        "Objective How": (
            "Recovering orders on three listings that have stopped selling "
            "raises the value of the hour spent on them"),
        "Value £/week": "NOT_MEASURED",
        "Assignment Date": "2026-11-18",
        "Deadline": "2026-11-19",
    }
    row.update(overrides)
    return row


def verdict(row: dict) -> str:
    return qr.verdict(row, assignees=ASSIGNEES, publishers=PUBLISHERS)


def rules(row: dict) -> list[str]:
    return [f"{p.field}/{p.rule}" for p in qr.value_problems(
        row, assignees=ASSIGNEES, publishers=PUBLISHERS)]


# ---------------------------------------------------------------------------
# Provenance: every rule is somebody else's, restated in one place
# ---------------------------------------------------------------------------

def test_the_objective_rule_is_the_gates_own():
    assert qr.VALID_OBJECTIVES == tuple(td.VALID_OBJECTIVES)
    assert qr.MIN_OBJECTIVE_HOW == td.MIN_OBJECTIVE_HOW
    assert qr.VALUE_TEXT_RE is td.VALUE_TEXT_RE


def test_the_detail_threshold_is_the_engine_config_value():
    assert qr.MIN_DETAIL_CHARS == td.GATE_DEFAULTS["quality_min_why_chars"]


def test_the_priority_list_is_exactly_what_the_publisher_can_map():
    """A label outside the map is published as an ordinary TASK.

    So the validator's list and the publisher's map must be the same set.
    If a band is added to the dropdown and only one of them learns it, an
    urgent task goes out as a normal one - silently, which is the failure
    `set_queue_dropdowns.py` was written to avoid.
    """
    from sync_queue_to_board import GoogleQueueReader
    assert set(qr.PRIORITY_VALUES) == set(GoogleQueueReader.PRIORITY_MAP)


def test_the_required_fields_are_queue_validations_and_in_its_order():
    assert [p.field for p in qr.missing_problems({})] == \
        list(qv.REQUIRED_HEADERS)
    assert [p.label for p in qr.missing_problems({})] == \
        [label for _, label in qv.REQUIRED]


def test_the_composed_detail_is_the_publishers_composition():
    """The gate preview must judge the string that will be submitted."""
    row = valid()
    detail = qr.composed_detail(row)
    assert detail.startswith(row["Instructions"])
    assert f"Expected deliverable: {row['Deliverable']}" in detail
    assert f"Done when: {row['Acceptance Criteria']}" in detail


# ---------------------------------------------------------------------------
# The five cases the brief names
# ---------------------------------------------------------------------------

def test_a_valid_task_is_ready_to_publish():
    row = valid()
    assert verdict(row) == qr.READY
    assert qr.blocking(qr.check(row, assignees=ASSIGNEES,
                                publishers=PUBLISHERS)) == []


def test_an_incomplete_task_names_every_empty_field():
    """The shape of the live row that was lost: urgent, six fields empty."""
    row = valid(**{"Task Title": "", "Deliverable": "",
                   "Acceptance Criteria": "", "Objective": "",
                   "Objective How": "", "Value £/week": ""})
    assert verdict(row) == qr.INCOMPLETE
    missing = [p for p in qr.check(row) if p.rule == qr.MISSING]
    assert len(missing) == 6
    assert "Task Title" in [p.field for p in missing]


def test_an_invalid_objective_is_refused_and_says_what_is_accepted():
    row = valid(Objective="OBJ-9")
    assert verdict(row) == qr.INVALID
    assert rules(row) == ["Objective/NOT_ALLOWED"]
    problem = qr.value_problems(row)[0]
    assert "OBJ-1, OBJ-2, BOTH" in problem.detail


def test_a_lower_case_objective_is_a_spelling_not_an_error():
    """The publisher upper-cases it, so the validator must accept it."""
    assert verdict(valid(Objective="obj-2")) == qr.READY


def test_an_objective_how_under_twenty_characters_is_refused():
    row = valid(**{"Objective How": "saves time"})
    assert verdict(row) == qr.INVALID
    assert rules(row) == ["Objective How/TOO_SHORT"]


def test_a_deadline_before_the_assignment_is_refused():
    row = valid(**{"Assignment Date": "2026-11-18",
                   "Deadline": "2026-11-17"})
    assert verdict(row) == qr.INVALID
    assert rules(row) == ["Deadline/DEADLINE_BEFORE_ASSIGNMENT"]


def test_the_same_day_is_not_a_deadline_before_the_assignment():
    assert verdict(valid(**{"Assignment Date": "2026-11-18",
                            "Deadline": "2026-11-18"})) == qr.READY


def test_an_unreadable_date_is_refused_rather_than_guessed():
    row = valid(Deadline="next Friday")
    assert verdict(row) == qr.INVALID
    assert rules(row) == ["Deadline/NOT_A_DATE"]


def test_a_day_first_date_is_refused_because_it_is_ambiguous():
    """03/04/2026 cannot be told from 04/03/2026.

    Choosing one reading would silently move somebody's deadline, so
    neither is chosen.
    """
    assert qr.parse_date("03/04/2026") is None
    assert verdict(valid(Deadline="03/04/2026")) == qr.INVALID


def test_a_previously_published_task_is_not_this_modules_business():
    """`queue_rules` judges content; whether it was already sent is state.

    The duplicate guard is the idempotency key, checked by
    `task_delivery.existing_submission`, and the Apps Script reports
    ALREADY_PUBLISHED from the BP Ref and Sync Status. This module is
    asked only whether the fields are usable, and says so.
    """
    row = valid(**{"BP Ref (Phase 2)": "BP-900001", "Sync Status": "SYNCED"})
    assert verdict(row) == qr.READY


# ---------------------------------------------------------------------------
# Allowed values
# ---------------------------------------------------------------------------

def test_an_assignee_outside_the_list_is_refused_when_a_list_is_given():
    row = valid(**{"Assigned To": "Somebody Else"})
    assert verdict(row) == qr.INVALID
    assert rules(row) == ["Assigned To/NOT_ALLOWED"]


def test_a_publisher_who_is_only_an_assignee_is_refused():
    row = valid(Publisher="Member One")
    assert rules(row) == ["Publisher/NOT_ALLOWED"]


def test_without_a_roster_the_name_is_not_judged_here():
    """An unknown answer is not reported as a failure.

    Who may be given work is `cfg.is_member`, and who may send it is
    `task_queue.resolve_publisher`; both refuse an unconfirmed identity.
    This module does not keep a second copy of a roster, so with no list
    passed it checks no name - and says nothing about one either way.
    """
    row = valid(**{"Assigned To": "Somebody Else", "Publisher": "Nobody"})
    assert qr.value_problems(row) == []
    assert qr.verdict(row) == qr.READY


def test_an_unknown_priority_label_is_refused_with_the_reason():
    row = valid(Priority="VERY URGENT")
    assert verdict(row) == qr.INVALID
    assert rules(row) == ["Priority/NOT_ALLOWED"]
    assert "ordinary" in qr.value_problems(row)[0].detail


def test_the_legacy_priority_ladder_is_still_accepted():
    for code in ("P0", "P1", "P2", "P3"):
        assert verdict(valid(Priority=code)) == qr.READY


@pytest.mark.parametrize("value,ok", [
    ("NOT_MEASURED", True),
    ("not measured", True),
    ("40 minutes saved a week", True),
    ("saves you two hours", True),
    ("120", True),
    ("£1,250", True),
    ("0", False),
    ("£0", False),
    ("-30", False),
    ("unknown", False),
    ("TBC", False),
])
def test_value_per_week_follows_md067_q2(value, ok):
    """Zero is not a value: missing data is NOT VERIFIED, never zero."""
    assert qr.is_value_stated(value) is ok
    assert (verdict(valid(**{"Value £/week": value})) == qr.READY) is ok


# ---------------------------------------------------------------------------
# An empty cell is one defect, not two
# ---------------------------------------------------------------------------

def test_an_empty_field_is_reported_once_and_not_also_as_invalid():
    """The value of an empty cell cannot be judged, so it is not.

    Reporting `Objective is empty` and `Objective is not one of OBJ-1,
    OBJ-2, BOTH` would send a lead after two defects where there is one.
    """
    row = valid(Objective="")
    assert verdict(row) == qr.INCOMPLETE
    assert rules(row) == []


def test_whitespace_is_empty():
    assert verdict(valid(**{"Task Title": "   "})) == qr.INCOMPLETE


def test_a_row_with_nothing_in_it_gets_no_verdict():
    assert qr.verdict({}) == qr.BLANK


# ---------------------------------------------------------------------------
# The gate preview: a prediction, never a block
# ---------------------------------------------------------------------------

def test_a_short_detail_warns_and_does_not_withhold_ready():
    row = valid(Instructions="Check it.", Deliverable="Done",
                **{"Acceptance Criteria": "Fine"})
    assert verdict(row) == qr.READY
    warnings = qr.gate_preview(row)
    assert [w.rule for w in warnings] == [qr.GATE_Q1]
    assert all(w.blocking is False for w in warnings)


def test_a_title_with_no_action_verb_warns():
    row = valid(**{"Task Title": "Three listings"})
    assert qr.GATE_ACTION in [w.rule for w in qr.gate_preview(row)]
    assert verdict(row) == qr.READY


def test_internal_wording_warns_because_the_gate_holds_it():
    row = valid(Instructions=valid()["Instructions"] + " staff_id 325")
    assert qr.GATE_SYSTEM_LANGUAGE in [w.rule for w in qr.gate_preview(row)]


def test_check_can_be_asked_for_the_blocking_rules_alone():
    row = valid(Instructions="Check it.", Deliverable="d",
                **{"Acceptance Criteria": "a"})
    assert qr.check(row, include_preview=False) == \
        qr.blocking(qr.check(row, include_preview=False))


# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw,want", [
    ("2026-11-18", date(2026, 11, 18)),
    ("2026-11-18 09:30", date(2026, 11, 18)),
    ("2026-11-18T09:30:00", date(2026, 11, 18)),
    ("2026/11/18", date(2026, 11, 18)),
    (date(2026, 11, 18), date(2026, 11, 18)),
    ("", None),
    (None, None),
    ("18-11-2026", None),
    ("tomorrow", None),
])
def test_parse_date(raw, want):
    assert qr.parse_date(raw) == want


# ---------------------------------------------------------------------------
# The order a lead works through them
# ---------------------------------------------------------------------------

def test_missing_fields_come_before_bad_values():
    row = valid(**{"Task Title": "", "Objective": "OBJ-9"})
    found = qr.check(row, assignees=ASSIGNEES, publishers=PUBLISHERS)
    assert found[0].rule == qr.MISSING
    assert qr.MISSING not in [p.rule for p in found[1:]]


def test_invalid_labels_excludes_the_missing_ones():
    row = valid(**{"Task Title": "", "Objective": "OBJ-9"})
    assert qr.invalid_labels(row) == ["objective (OBJ-1/OBJ-2/BOTH)"]
