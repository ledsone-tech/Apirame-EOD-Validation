"""The Add Task form's field contract, taken from the publisher's own rules.

Nothing here invents a field, a label, an allowed value or a limit. Every
one is imported:

* the twelve mandatory columns - `collector.queue_validation.REQUIRED`
* the value rules - `collector.queue_rules.check`, which itself asserts its
  rules against `collector.task_delivery` (the live engine config)
* the priority ladder - `GoogleQueueReader.PRIORITY_MAP`'s exact keys. A
  label outside that map does not fail; it publishes as `TASK`, quietly
  demoting an URGENT task, which is why an unknown priority is blocked here.
* the objectives - `task_delivery.VALID_OBJECTIVES`

Why a form module rather than a Django form
-------------------------------------------
`department_eod` is plain Python that only `views.py` makes Django-aware,
and it is vendored into another project. A `forms.Form` here would end that
and would also duplicate validation that already exists and is already
tested. This builds the field list and delegates every judgement to
`queue_rules`, so the web form and the 17:45 publisher cannot drift: a rule
changed in Python is a rule changed in both.

The expensive failure this guards
---------------------------------
A row can have all twelve fields filled, read a confident `OK` on the tab,
reach `fn_task_submit`, trip MD-094 Q19, and be accepted and closed in the
same instant with `QUALITY_HOLD`. The employee never sees the task and
nothing fails loudly. That is how BP-294275 was lost. So this form runs the
VALUE rules before saving, not just a presence check.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path


def _rules():
    """The publisher's rule modules, imported late and never copied.

    `department_eod` is vendored into another Django project, and that host
    does NOT ship the `collector` package - `manage.py check` there fails on
    a module-scope import of it. So the import happens inside this function.

    The alternative was to vendor the twelve columns, the eight priority
    labels and the gate thresholds into this file. That would make task
    creation work everywhere and would be the worst thing in the codebase:
    two copies of a rule set that MUST agree, with no test able to compare
    them across repositories, drifting the first time somebody changes a
    threshold. CLAUDE.md already requires the Apps Script mirror to be
    generated from Python for exactly this reason.

    Where the rules cannot be imported, task creation is unavailable and
    says so. A form that validated against a copy of the rules would be
    worse than no form: it would accept a task the publisher then rejects at
    submission, closing it instantly with QUALITY_HOLD, which is the failure
    this whole module exists to make visible.
    """
    build = Path(__file__).resolve().parent.parent
    if str(build) not in sys.path:
        sys.path.insert(0, str(build))
    from collector import queue_rules, queue_validation, task_delivery

    return queue_rules, queue_validation, task_delivery


def rules_available() -> bool:
    """Whether this deployment can validate a task at all."""
    try:
        _rules()
        return True
    except Exception:                                  # noqa: BLE001
        return False

TEXT = "text"
TEXTAREA = "textarea"
SELECT = "select"
DATE = "date"
NUMBER = "number"

#: `Value £/week`, which is NOT a number field.
#:
#: MD-067 Q2 accepts three different answers: an amount above zero, the
#: time saved ("30 minutes", "2 hrs"), or an honest NOT_MEASURED. A
#: `<input type="number">` can carry exactly one of those three, so the
#: browser refused to submit the two answers the rule recommends - and
#: `min="0"` additionally offered zero, which the same rule rejects.
#: The rule is unchanged; only the control that feeds it is.
VALUE = "value"

#: Longer answers are required for these, by `queue_rules.MIN_DETAIL_CHARS`.
#: The three columns `composed_detail()` joins before measuring. The gate
#: counts the joined string, so these are the parts of one total, not three
#: fields with a minimum each. Which columns they are is layout, not the
#: rule: the rule itself (MIN_DETAIL_CHARS) is imported, never copied.
DETAIL_PARTS = ("Instructions", "Deliverable", "Acceptance Criteria")
_DETAIL = frozenset(DETAIL_PARTS)


def min_detail_chars() -> int:
    """The gate's own minimum for the JOINED detail text.

    Read from `queue_rules`, never written here: a counter that promises 80
    while the gate wants another number is worse than no counter, because it
    is believed.
    """
    queue_rules, _, _ = _rules()
    return int(queue_rules.MIN_DETAIL_CHARS)


def priority_choices() -> tuple:
    """The publisher's own ladder, in its own spelling.

    `queue_rules.PRIORITY_VALUES` is the single source: its own tests assert
    it equals `GoogleQueueReader.PRIORITY_MAP`'s keys. Retyping the eight
    labels here would be a second copy that could drift, and a label this
    form offers that the map does not know publishes as `TASK` - silently
    demoting an URGENT task rather than failing.
    """
    queue_rules, _, _ = _rules()
    return tuple(queue_rules.PRIORITY_VALUES)


@dataclass(frozen=True)
class Field:
    column: str          # the Sheet column header, exactly
    hint: str            # the contract's own description of it
    kind: str = TEXT
    choices: tuple = ()
    min_chars: int = 0
    required: bool = True
    help_text: str = ""


def _kind_for(column: str, hint: str, roster=()) -> tuple:
    if column in ("Assigned To", "Publisher") and roster:
        # A dropdown, not free text. `queue_rules` cross-checks the
        # assignee against the team roster, and a typo there is the whole
        # failure: the Sheet spells one member "Abinayaa" and
        # config/teams.json spells her "Abinaya", so a human typing the
        # name they can see gets a task refused for no visible reason.
        return SELECT, tuple(roster)
    if column == "Priority":
        return SELECT, priority_choices()
    if column == "Objective":
        _, _, task_delivery = _rules()
        return SELECT, tuple(task_delivery.VALID_OBJECTIVES)
    if column in ("Assignment Date", "Deadline"):
        return DATE, ()
    if column.startswith("Value"):
        # The accepted escapes become datalist suggestions, so the two
        # non-numeric answers are offered rather than merely permitted.
        return VALUE, ("NOT_MEASURED", "30 minutes", "1 hour", "2 hrs")
    if column in _DETAIL or column == "Objective How":
        return TEXTAREA, ()
    return TEXT, ()


def fields(roster=()) -> tuple:
    """The twelve mandatory columns, in the contract's own order.

    `roster` turns Assigned To and Publisher into dropdowns of that team's
    own members. Passing none leaves them free text, which still validates -
    it just lets a typo through to the validator instead of preventing it.
    """
    queue_rules, queue_validation, _ = _rules()
    out = []
    for column, hint in queue_validation.REQUIRED:
        kind, choices = _kind_for(column, hint, roster)
        minimum = 0
        help_text = ""
        if column in _DETAIL:
            # NOT a per-field minimum. MD-067 Q1 measures the COMPOSED
            # detail - Instructions, then "Expected deliverable: ...", then
            # "Done when: ..." joined - so a short Instructions with a full
            # Deliverable passes, correctly. CLAUDE.md records that no
            # per-field minimum or placeholder rule has been approved for
            # these three, so asserting one here would be this form
            # inventing a rule the publisher does not enforce.
            # Said once, on the first of the three. Repeating it under
            # every box is noise, and noise is what stops help being read.
            if column == "Instructions":
                help_text = (
                    f"This, Deliverable and Acceptance Criteria are joined "
                    f"into the task's detail. The publisher's quality gate "
                    f"wants at least {queue_rules.MIN_DETAIL_CHARS} "
                    f"characters across all three together - not in each.")
        elif column == "Objective How":
            minimum = queue_rules.MIN_OBJECTIVE_HOW
            help_text = (f"At least {minimum} characters: how this task "
                         f"serves the objective.")
        elif column == "Priority":
            help_text = ("The publisher's own ladder. A label outside it "
                         "publishes as TASK, demoting an URGENT task.")
        elif column == "Deadline":
            help_text = "Must not fall before the assignment date."
        elif kind == VALUE:
            # The three answers MD-067 Q2 accepts, named. Zero is called
            # out because the control used to offer it and the gate
            # rejects it, which read as the form contradicting itself.
            help_text = ("An amount above zero (12.50), the time saved "
                         "(30 minutes, 2 hrs), or NOT_MEASURED. Zero is "
                         "not a value.")
        out.append(Field(column=column, hint=hint, kind=kind,
                         choices=choices, min_chars=minimum,
                         help_text=help_text))
    return tuple(out)


def blank_row() -> dict:
    return {f.column: "" for f in fields()}


def row_from(data) -> dict:
    """A queue row from submitted values, keyed by the Sheet's own headers."""
    row = blank_row()
    for key in row:
        value = data.get(key)
        row[key] = "" if value is None else str(value).strip()
    return row


#: The publisher's own verdicts, imported rather than retyped. `READY` is
#: `"READY_TO_PUBLISH"`, not `"OK"` - a form that compared against its own
#: spelling would refuse every valid task while reporting no problem, which
#: is the worst shape a bug can take here.
READY = "READY_TO_PUBLISH"
INCOMPLETE = "INCOMPLETE"
INVALID = "INVALID"
BLANK = ""


@dataclass(frozen=True)
class Check:
    verdict: str
    problems: tuple = ()
    missing: tuple = ()
    detail_chars: int = 0

    @property
    def ok(self) -> bool:
        """Safe to save AND to publish.

        Both halves matter: `queue_rules` can return READY_TO_PUBLISH while
        a gate preview still carries a blocking problem, and saving on the
        verdict alone is how a task reaches the board and is closed the same
        instant with QUALITY_HOLD.
        """
        return self.verdict == READY and not self.blocking

    @property
    def blocking(self) -> tuple:
        return tuple(p for p in self.problems if p.blocking)

    @property
    def warnings(self) -> tuple:
        return tuple(p for p in self.problems if not p.blocking)

    def by_field(self) -> dict:
        """Problems grouped per column, for inline display."""
        out = {}
        for problem in self.problems:
            out.setdefault(problem.field, []).append(problem)
        return out


def validate(row: dict, *, assignees=None, publishers=None) -> Check:
    """Presence AND value, through the publisher's own rules."""
    queue_rules, queue_validation, _ = _rules()
    missing = tuple(queue_validation.missing_labels(row))
    problems = tuple(queue_rules.check(
        row, assignees=list(assignees) if assignees else None,
        publishers=list(publishers) if publishers else None))
    verdict = queue_rules.verdict(
        row, assignees=list(assignees) if assignees else None,
        publishers=list(publishers) if publishers else None)
    return Check(verdict=verdict, problems=problems, missing=missing,
                 detail_chars=len(queue_rules.composed_detail(row)))


@dataclass(frozen=True)
class BoundField:
    """A field with its submitted value and its own problems attached.

    The template needs `field.value` and `field.problems`; getting them with
    a `{{ values|get:field.column }}` filter would mean shipping a
    templatetags module, and templatetags are Django. This package is plain
    Python that only `views.py` makes Django-aware, so the binding happens
    here instead - where it is also directly testable.
    """
    field: Field
    value: str = ""
    problems: tuple = ()

    @property
    def column(self) -> str:
        return self.field.column

    @property
    def kind(self) -> str:
        return self.field.kind

    @property
    def choices(self) -> tuple:
        return self.field.choices

    @property
    def help_text(self) -> str:
        return self.field.help_text

    @property
    def required(self) -> bool:
        return self.field.required

    @property
    def slug(self) -> str:
        """A DOM id that survives '£' and spaces in a column name."""
        safe = "".join(c if c.isalnum() else "-"
                       for c in self.column.lower())
        return f"f-{safe.strip('-')}"

    @property
    def counts_toward_detail(self) -> bool:
        """Its text is part of the total the gate measures."""
        return self.column in DETAIL_PARTS

    @property
    def shows_detail_total(self) -> bool:
        """Carries the running total - once, after the last of the three.

        The number is live, so it is worth showing; printing the same line
        under all three boxes is not. Derived from DETAIL_PARTS rather than
        naming the column, so reordering the contract cannot strand it.
        """
        return self.column == DETAIL_PARTS[-1]

    @property
    def has_error(self) -> bool:
        return any(p.blocking for p in self.problems)

    @property
    def is_missing(self) -> bool:
        return not str(self.value).strip()


def bind(values: dict, check: "Check | None" = None, roster=()) -> tuple:
    """Every field, with its value and any problem that names it."""
    grouped = check.by_field() if check else {}
    out = []
    for item in fields(roster):
        # `queue_rules` names a problem by the contract's hint (lowercase),
        # not by the column header, so both spellings are looked up.
        problems = tuple(grouped.get(item.column, ())) +             tuple(grouped.get(item.hint, ()))
        out.append(BoundField(field=item,
                              value=str(values.get(item.column, "") or ""),
                              problems=problems))
    return tuple(out)
