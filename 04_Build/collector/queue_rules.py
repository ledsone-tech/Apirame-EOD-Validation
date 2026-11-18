"""What makes a Central Task Queue row *valid*, not merely filled in.

`collector.queue_validation` answers one question - is each of the twelve
required fields present. This module answers the next one: is what was
typed into them a value the rest of the system can act on.

The distinction matters because the two failures look identical on the tab
and are repaired by different people. An empty `Objective` is a lead's
missing input. `Objective = OBJ-9` is a lead's typo, and it passes the
presence formula with a confident `OK`, reaches `fn_task_submit`, trips
MD-094 Q19, and is accepted into `person_board_post` and closed the same
instant with `QUALITY_HOLD`. The task never appears on the employee's My
Work sheet. Nothing fails loudly; the work simply never arrives. That is
exactly how BP-294275 was lost.

So every rule here is one the system already enforces somewhere else,
restated in one place so three callers can agree:

* `09_Documentation/team18_queue_validation.gs` - the Apps Script menu
  Utharsika uses before she publishes, which must give the same verdict
  the backend will;
* `collector.queue_intake` - which both scheduled passes run first, so an
  invalid row is reported and never promoted to PENDING_SYNC;
* `collector.task_delivery.preflight` - the real gate check, which runs
  again inside `sync_one` immediately before submission.

WHERE EACH RULE COMES FROM
--------------------------
Nothing here is invented. Every constant is either imported from
`task_delivery` (which reads the live engine config) or asserted against
its source by `06_QA/tests/test_queue_rules.py`:

* allowed objectives, and the 20-character minimum on `Objective How`
  - `task_delivery.VALID_OBJECTIVES`, `task_delivery.MIN_OBJECTIVE_HOW`
    (MD-094 Q19);
* what counts as a value - `task_delivery.VALUE_TEXT_RE` (MD-067 Q2),
  which is why an honest `NOT_MEASURED` is accepted and a blank is not;
* allowed priorities - the four coloured bands plus the legacy P0-P3
  ladder, the exact keys of `GoogleQueueReader.PRIORITY_MAP`, because a
  label that map does not know is published as an ordinary TASK however
  urgent the lead marked it;
* the deadline/assignment order - the same comparison the sheet's own
  `Missing` formula makes (`queue_validation.DEADLINE_BEFORE_ASSIGNMENT`).

WHAT IS DELIBERATELY NOT HERE
-----------------------------
No minimum length for `Instructions`, `Deliverable` or `Acceptance
Criteria`, and no placeholder blacklist. No such threshold has been
approved, and a rule invented here would reject a lead's genuine entry on
this file's authority. The one confirmed content rule is the gate's own:
the *composed* detail must reach `quality_min_why_chars`. That is reported
by `gate_preview`, separately and non-blocking, because it judges the
three fields together rather than any one of them.

Allowed assignees and publishers are not listed here either. Who may be
given work is `config/team18_pilot.json` (`cfg.is_member`), and who may
send it is `task_queue.resolve_publisher`; both already refuse an
unconfirmed identity. Restating a roster here would mean a second list of
real people's names, in the repository, able to drift from the first.
`check()` takes them as arguments when a caller has them, and checks
nothing when it does not.

Nothing in this module reads a sheet, a database, a credential or a clock.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

from . import queue_validation as qv
from . import task_delivery as td

# ---------------------------------------------------------------------------
# The rules, each traceable to its source
# ---------------------------------------------------------------------------

#: MD-094 Q19. Imported, not restated.
VALID_OBJECTIVES: tuple[str, ...] = tuple(td.VALID_OBJECTIVES)
MIN_OBJECTIVE_HOW: int = int(td.MIN_OBJECTIVE_HOW)

#: MD-067 Q2: what the gate accepts in place of a number.
VALUE_TEXT_RE = td.VALUE_TEXT_RE

#: MD-067 Q1, on the composed detail. `gate_preview` only.
MIN_DETAIL_CHARS: int = int(td.GATE_DEFAULTS["quality_min_why_chars"])

#: Every priority label the publisher can map. Asserted equal to
#: `GoogleQueueReader.PRIORITY_MAP`'s keys by the tests: a label outside
#: this set is silently published as a plain TASK.
PRIORITY_VALUES: tuple[str, ...] = (
    "\U0001f534 URGENT",
    "\U0001f7e0 DUE SOON",
    "\U0001f7e1 NEEDS TO BE DONE",
    "\U0001f7e2 LATER",
    "P0", "P1", "P2", "P3",
)

#: Accepted date spellings for `Assignment Date` and `Deadline`. The tab's
#: number format is yyyy-mm-dd, and `due_on` is handed to PostgreSQL as it
#: was read, so an unparseable date is refused rather than guessed. A
#: day-first spelling is *not* accepted: 03/04/2026 cannot be told from
#: 04/03/2026, and picking one would silently move a deadline.
DATE_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%Y/%m/%d",
    "%Y/%m/%d %H:%M",
)

# --- rule codes ------------------------------------------------------------
MISSING = "MISSING"
NOT_ALLOWED = "NOT_ALLOWED"
NOT_A_DATE = "NOT_A_DATE"
DEADLINE_BEFORE_ASSIGNMENT = "DEADLINE_BEFORE_ASSIGNMENT"
TOO_SHORT = "TOO_SHORT"
NO_VALUE = "NO_VALUE"
GATE_Q1 = "GATE_Q1"
GATE_ACTION = "GATE_ACTION"
GATE_SYSTEM_LANGUAGE = "GATE_SYSTEM_LANGUAGE"

# --- verdicts --------------------------------------------------------------
READY = "READY_TO_PUBLISH"
INCOMPLETE = qv.INCOMPLETE            #: a required field is empty
INVALID = "INVALID"                   #: all present, something is not usable
BLANK = ""                            #: not a task row at all

#: Sheet headers whose *value* this module judges. The other required
#: fields are judged for presence only, which is `queue_validation`'s job.
VALUE_CHECKED = ("Priority", "Objective", "Objective How", "Value £/week",
                 "Assignment Date", "Deadline")


@dataclass
class Problem:
    """One thing wrong with one row, in the words a lead can act on."""

    field: str          #: the sheet header, so a caller can find the cell
    label: str          #: the short word the `Missing` cell would use
    rule: str           #: one of the rule codes above
    detail: str         #: a sentence for a human
    blocking: bool = True

    def as_dict(self) -> dict:
        return {"field": self.field, "label": self.label, "rule": self.rule,
                "detail": self.detail, "blocking": self.blocking}


# ---------------------------------------------------------------------------
# Small readers. A cell is read exactly as it was given.
# ---------------------------------------------------------------------------

def _text(cells: dict, header: str) -> str:
    return str(cells.get(header, "") or "").strip()


def parse_date(raw) -> date | None:
    """The date this cell holds, or None if it does not hold one.

    A `date`/`datetime` is returned as given, because Apps Script and
    gspread can both hand over a real date object. A string is accepted
    only in an unambiguous, year-first spelling.
    """
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    s = str(raw).strip()
    if not s:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def is_value_stated(raw) -> bool:
    """True if `Value £/week` says something MD-067 Q2 accepts.

    A number above zero, or one of the escapes the gate itself allows -
    minutes or hours saved, or an honest NOT_MEASURED. Zero is not a
    value: the project rule is that missing data is NOT VERIFIED, never
    zero.
    """
    s = str(raw or "").strip()
    if not s:
        return False
    cleaned = s.replace("£", "").replace(",", "").strip()
    try:
        return float(cleaned) > 0
    except ValueError:
        pass
    return bool(VALUE_TEXT_RE.search(s))


def composed_detail(cells: dict) -> str:
    """The `detail` the publisher will build from this row.

    Exactly `GoogleQueueReader.pending_rows`' composition - Instructions,
    then the deliverable, then the acceptance criteria - so the gate
    preview below judges the string that will actually be submitted
    rather than an approximation of it.
    """
    instructions = _text(cells, "Instructions")
    deliverable = _text(cells, "Deliverable")
    acceptance = _text(cells, "Acceptance Criteria")
    parts = [p for p in (
        instructions,
        f"Expected deliverable: {deliverable}" if deliverable else "",
        f"Done when: {acceptance}" if acceptance else "",
    ) if p]
    return " ".join(parts)


# ---------------------------------------------------------------------------
# The checks
# ---------------------------------------------------------------------------

def missing_problems(cells: dict) -> list[Problem]:
    """A `Problem` for each of the twelve required fields left empty."""
    absent = set(qv.missing_fields(cells))
    return [Problem(header, label, MISSING,
                    f"{header} is empty. It is one of the "
                    f"{len(qv.REQUIRED)} required fields, and the task "
                    f"cannot be published without it.")
            for header, label in qv.REQUIRED if header in absent]


def value_problems(cells: dict, *, assignees: list[str] | None = None,
                   publishers: list[str] | None = None) -> list[Problem]:
    """What is wrong with the values that *are* there.

    An empty cell is never judged here: it is already a `MISSING` problem,
    and reporting it twice in different words would make a lead chase two
    defects where there is one.

    `assignees` / `publishers` are the lists the caller can vouch for -
    the tab's own dropdown, in Apps Script. Passing None means the
    question is not asked here; in Python it is asked by `cfg.is_member`
    and `task_queue.resolve_publisher`, which also refuse an unconfirmed
    identity, and this module does not keep a second copy of a roster.
    """
    out: list[Problem] = []

    def allowed(header: str, label: str, permitted: list[str] | None,
                what: str) -> None:
        raw = _text(cells, header)
        if not raw or permitted is None:
            return
        if raw not in permitted:
            out.append(Problem(
                header, label, NOT_ALLOWED,
                f"{header} reads {raw!r}, which is not one of the "
                f"{len(permitted)} {what}. Pick one from the dropdown."))

    allowed("Assigned To", "assignee", assignees, "Team 18 members")
    allowed("Publisher", "publisher", publishers, "approved publishers")

    priority = _text(cells, "Priority")
    if priority and priority not in PRIORITY_VALUES:
        out.append(Problem(
            "Priority", "priority", NOT_ALLOWED,
            f"Priority reads {priority!r}, which the publisher's priority "
            f"map does not know, so the task would be sent as an ordinary "
            f"TASK however urgent it is. Pick a band from the dropdown."))

    objective = _text(cells, "Objective").upper()
    if objective and objective not in VALID_OBJECTIVES:
        out.append(Problem(
            "Objective", "objective (OBJ-1/OBJ-2/BOTH)", NOT_ALLOWED,
            f"Objective reads {objective!r}. MD-094 Q19 accepts only "
            f"{', '.join(VALID_OBJECTIVES)}; anything else is held at the "
            f"gate and never reaches the employee."))

    how = _text(cells, "Objective How")
    if how and len(how) < MIN_OBJECTIVE_HOW:
        out.append(Problem(
            "Objective How", "objective how", TOO_SHORT,
            f"Objective How is {len(how)} characters. MD-094 Q19 needs at "
            f"least {MIN_OBJECTIVE_HOW} saying how this task serves the "
            f"objective."))

    raw_value = cells.get("Value £/week")
    if _text(cells, "Value £/week") and not is_value_stated(raw_value):
        out.append(Problem(
            "Value £/week", "value £/week", NO_VALUE,
            f"Value £/week reads {_text(cells, 'Value £/week')!r}, which "
            f"MD-067 Q2 does not read as a value. Give an amount above "
            f"zero, state the minutes or hours saved, or write an honest "
            f"NOT_MEASURED."))

    assigned_raw = cells.get("Assignment Date")
    deadline_raw = cells.get("Deadline")
    assigned = parse_date(assigned_raw)
    deadline = parse_date(deadline_raw)

    if _text(cells, "Assignment Date") and assigned is None:
        out.append(Problem(
            "Assignment Date", "assigned date", NOT_A_DATE,
            f"Assignment Date reads {_text(cells, 'Assignment Date')!r}, "
            f"which is not a date this system can read. Use yyyy-mm-dd."))
    if _text(cells, "Deadline") and deadline is None:
        out.append(Problem(
            "Deadline", "deadline", NOT_A_DATE,
            f"Deadline reads {_text(cells, 'Deadline')!r}, which is not a "
            f"date this system can read. Use yyyy-mm-dd."))

    if assigned and deadline and deadline < assigned:
        out.append(Problem(
            "Deadline", qv.DEADLINE_BEFORE_ASSIGNMENT,
            DEADLINE_BEFORE_ASSIGNMENT,
            f"the deadline ({deadline.isoformat()}) is before the "
            f"assignment date ({assigned.isoformat()}), so the task is "
            f"overdue the moment it is published."))

    return out


def gate_preview(cells: dict) -> list[Problem]:
    """Non-blocking warnings: what the Prime gate will say about this row.

    These judge the composed detail and the title together rather than any
    one required field, so they are reported separately and never withhold
    READY_TO_PUBLISH. They are the gate's own rules, run on the exact
    string `sync_one` will submit, so a warning here is a real prediction
    that the task would be accepted into `person_board_post` and closed
    the same instant with QUALITY_HOLD.
    """
    out: list[Problem] = []
    detail = composed_detail(cells)
    title = _text(cells, "Task Title")
    priority = _text(cells, "Priority").upper()

    # The gate only applies Q1 to a TASK or URGENT, which is every band
    # the queue can send - but say so rather than assume it.
    gated = priority in PRIORITY_VALUES or not priority

    if gated and detail and len(detail) < MIN_DETAIL_CHARS:
        out.append(Problem(
            "Instructions", "detail too short", GATE_Q1,
            f"Instructions, Deliverable and Acceptance Criteria together "
            f"come to {len(detail)} characters. MD-067 Q1 wants at least "
            f"{MIN_DETAIL_CHARS}, explaining what was found, what it costs "
            f"or unlocks, and why this person. Below that the task is held "
            f"at the gate and the employee never sees it.",
            blocking=False))

    if title and not td.ACTION_RE.search(title):
        out.append(Problem(
            "Task Title", "no action asked for", GATE_ACTION,
            "the title does not ask for an action the gate recognises "
            "(check, update, review, fix, confirm and so on), so it may be "
            "held as a notice rather than sent as a task.",
            blocking=False))

    for header in ("Task Title", "Instructions", "Deliverable",
                   "Acceptance Criteria"):
        raw = _text(cells, header)
        hit = td.SYSTEM_LANGUAGE_RE.search(raw) if raw else None
        if hit:
            out.append(Problem(
                header, "internal wording", GATE_SYSTEM_LANGUAGE,
                f"{header} contains {hit.group(0)!r}, which is internal "
                f"wording staff should not be shown. The gate holds a task "
                f"whose own line carries it.",
                blocking=False))

    return out


def check(cells: dict, *, assignees: list[str] | None = None,
          publishers: list[str] | None = None,
          include_preview: bool = True) -> list[Problem]:
    """Every problem with this row: empty fields first, then bad values.

    Order is the order a lead should work through them, and it is why
    missing comes first: the value of an empty cell cannot be judged.
    """
    out = missing_problems(cells)
    out += value_problems(cells, assignees=assignees, publishers=publishers)
    if include_preview:
        out += gate_preview(cells)
    return out


# ---------------------------------------------------------------------------
# What the callers ask
# ---------------------------------------------------------------------------

def blocking(problems: list[Problem]) -> list[Problem]:
    return [p for p in problems if p.blocking]


def warnings(problems: list[Problem]) -> list[Problem]:
    return [p for p in problems if not p.blocking]


def invalid_labels(cells: dict, *, assignees: list[str] | None = None,
                   publishers: list[str] | None = None) -> list[str]:
    """The short words for the *value* problems, for a one-line report.

    Missing fields are excluded: `queue_validation.missing_labels` already
    names those, and `queue_intake` reports the two lists separately so a
    lead can tell "fill this in" from "fix what you typed".
    """
    return [p.label for p in value_problems(
        cells, assignees=assignees, publishers=publishers)]


def verdict(cells: dict, *, assignees: list[str] | None = None,
            publishers: list[str] | None = None) -> str:
    """"" / INCOMPLETE / INVALID / READY_TO_PUBLISH for this row.

    READY_TO_PUBLISH is the only verdict that lets a row go forward, and
    it is withheld by any blocking problem. It is not an approval: whether
    this publisher may send work, and whether the task is submitted, stay
    with `task_queue.resolve_publisher` and the 17:45 pass.
    """
    if not qv.has_content(cells):
        return BLANK
    if qv.missing_fields(cells):
        return INCOMPLETE
    if value_problems(cells, assignees=assignees, publishers=publishers):
        return INVALID
    return READY
