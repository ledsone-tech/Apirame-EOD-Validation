"""`Value £/week` must be able to carry every answer MD-067 Q2 accepts.

The defect
----------
The field rendered as `<input type="number" step="0.01" min="0">`. MD-067
Q2 accepts three different answers - an amount above zero, the time saved
("30 minutes", "2 hrs"), or an honest `NOT_MEASURED` - and a number input
can submit exactly one of them. So the server accepted `NOT_MEASURED` and
the browser would not send it, which is the worst shape a validation gap
can take: the rule and the form disagree, and only the form is visible.

`min="0"` made it worse by offering zero, which the same rule rejects.

The rule is NOT changed by any of this. These tests assert that the form
can express what `queue_rules.is_value_stated` already accepts, and that
nobody quietly turns the control back into a number input.
"""

import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "04_Build"))

from collector import queue_rules                            # noqa: E402
from department_eod import task_form                          # noqa: E402

TEMPLATE = (REPO / "04_Build" / "department_eod" / "templates"
            / "department_eod" / "ph_add_task.html")

VALUE_COLUMN = "Value £/week"

#: Every answer the gate accepts, by the gate's own function.
ACCEPTED = ("12.50", "1", "0.5", "£12.50", "1,200",
            "NOT_MEASURED", "not measured",
            "30 minutes", "30 mins", "2 hrs", "1 hour",
            "saves you an afternoon", "time saving for the lead")

#: Answers the gate refuses. Zero is the one the old control offered.
REFUSED = ("", "   ", "0", "0.00", "£0", "-5", "n/a", "tbd")


def value_field():
    for f in task_form.fields():
        if f.column.startswith("Value"):
            return f
    raise AssertionError("no Value column in the form contract")


# --- the control can carry what the rule accepts -----------------------------

def test_the_value_field_is_not_a_number_input():
    assert value_field().kind == task_form.VALUE
    assert value_field().kind != task_form.NUMBER


def test_the_template_renders_the_value_field_as_text():
    """Markup only. The branch explains itself in a `{% comment %}` that
    names `type="number"`, so the comments come out before the check -
    otherwise the test fails on the sentence describing the fix."""
    body = TEMPLATE.read_text(encoding="utf-8")
    body = re.sub(r"\{%\s*comment\s*%\}.*?\{%\s*endcomment\s*%\}", "",
                  body, flags=re.S)
    block = body.split("f.kind == 'value'", 1)
    assert len(block) == 2, "the template has no branch for the value kind"
    rendered = block[1].split("{% elif", 1)[0]
    assert 'type="text"' in rendered
    assert 'type="number"' not in rendered
    assert 'inputmode="decimal"' in rendered, (
        "a phone should still get a numeric keypad")


def test_the_number_branch_no_longer_claims_the_value_column():
    """Nothing may route Value back through type=number."""
    assert not any(f.kind == task_form.NUMBER for f in task_form.fields()), (
        "a field is using the number kind again; if that is deliberate, "
        "check it is not the Value column")


@pytest.mark.parametrize("answer", ACCEPTED)
def test_every_answer_the_gate_accepts_can_be_typed(answer):
    """The control must not be narrower than the rule behind it."""
    assert queue_rules.is_value_stated(answer), (
        f"this test's own fixture is wrong: the gate refuses {answer!r}")
    row = task_form.blank_row()
    row[VALUE_COLUMN] = answer
    bound = [b for b in task_form.bind(row, None)
             if b.column.startswith("Value")][0]
    assert bound.value == answer, "the form dropped a value the gate accepts"


@pytest.mark.parametrize("answer", REFUSED)
def test_the_gate_still_refuses_what_it_always_refused(answer):
    """The fix must not widen the rule - only the control."""
    assert not queue_rules.is_value_stated(answer)


# --- the escapes are offered, not merely permitted ---------------------------

def test_the_accepted_escapes_are_offered_as_suggestions():
    choices = value_field().choices
    assert "NOT_MEASURED" in choices
    assert any(re.search(r"\d+\s*(min|hour|hr)", c, re.I) for c in choices), (
        "no time-saved example is offered, so nobody learns it is allowed")
    for choice in choices:
        assert queue_rules.is_value_stated(choice), (
            f"the form suggests {choice!r}, which the gate would refuse")


def test_the_suggestions_reach_the_page_as_a_datalist():
    body = TEMPLATE.read_text(encoding="utf-8")
    assert "<datalist" in body
    assert 'list="{{ f.slug }}-options"' in body


def test_the_help_text_names_all_three_accepted_answers():
    help_text = value_field().help_text.lower()
    assert "not_measured" in help_text
    assert "zero is not a value" in help_text
    assert any(w in help_text for w in ("minute", "hour", "hrs"))


# --- end to end through the real validator -----------------------------------

def _complete_row(value):
    row = task_form.blank_row()
    row.update({
        "Assigned To": "Utharsika", "Publisher": "Utharsika",
        "Task Title": "Confirm the queue row, then update it",
        "Instructions": ("Check the row saved with all twelve fields and "
                         "confirm the result back to the lead."),
        "Deliverable": "A one-line confirmation that the row is present.",
        "Acceptance Criteria": ("The row carries all twelve mandatory "
                                "fields and the lead has confirmed it."),
        "Priority": "\U0001f7e2 LATER", "Objective": "OBJ-1",
        "Objective How": ("Confirms the queue write path works end to end "
                          "for the team."),
        VALUE_COLUMN: value,
        "Assignment Date": "2026-12-10", "Deadline": "2026-12-10",
    })
    return row


@pytest.mark.parametrize("answer", ("NOT_MEASURED", "30 minutes", "12.50"))
def test_a_row_validates_with_each_accepted_answer(answer):
    check = task_form.validate(_complete_row(answer),
                               assignees=["Utharsika"])
    assert check.ok, [p.detail for p in check.problems]


def test_zero_is_still_refused_with_the_gate_s_own_reason():
    check = task_form.validate(_complete_row("0"), assignees=["Utharsika"])
    assert not check.ok
    assert any(p.rule == "NO_VALUE" for p in check.problems)
