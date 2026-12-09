"""What counts as an employee completion, and when it is VERIFIED.

Why this module exists
----------------------
`person_board_post.closed_at` is set on almost every task, and it does not
mean the employee did the work. Measured on the real database on 2026-12-09,
for Team 18 over seven days:

    509 posts created, 466 closed, and 434 of those closed WITHIN 60 SECONDS
    of being created, carrying `QUALITY_HOLD (MD-094)`.

Those 434 tasks were refused by the engine's own quality gate at submission.
The employee never saw them. Counting `closed_at` as completion would have
reported 466 completions for a week in which `completion_review` holds no
rows at all - no proof offered, none inspected, no verdict recorded.

So closure is classified, never counted. The vocabulary below is taken from
the `close_note` values the engine actually writes: every marker was read out
of `person_board_post` over 60 days (all teams) before being listed here, and
`06_QA/tests/test_department_eod_completion.py` carries the counts observed.

The rule that matters most
--------------------------
**An unrecognised closure is not a completion.** It is `UNCLASSIFIED`, it is
excluded from completions, and it is reported for a human to look at. The
alternative - treating anything not on the deny-list as employee work - makes
every new engine closure reason silently inflate somebody's completions, and
new reasons appear regularly (eight of the sixteen seen carry a date or a run
number in the marker itself).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# --- closure kinds -----------------------------------------------------------

#: The engine refused the task at submission: a quality gate tripped.
QUALITY_HOLD = "QUALITY_HOLD"
#: Held by the Prime gate before reaching the employee.
PRIME_GATE_HELD = "PRIME_GATE_HELD"
#: Another task or holding took this one's place.
SUPERSEDED = "SUPERSEDED"
#: Expired or removed without being started.
REMOVED = "REMOVED"
#: Withdrawn by Prime or by an automatic protection gate.
WITHDRAWN = "WITHDRAWN"
#: Replaced wholesale by a regenerated list.
REGENERATED = "REGENERATED"
#: A pilot reset, not a piece of work.
FRESH_START = "FRESH_START"
#: Closed by a person, with something that looks like evidence.
EMPLOYEE_CLOSED = "EMPLOYEE_CLOSED"
#: A draft closed administratively. Not an achievement.
ADMIN_RESOLVED = "ADMIN_RESOLVED"
#: Not closed at all. Still owed, and not a closure to classify.
PENDING = "PENDING"
#: Not recognised. Never a completion; always reported.
UNCLASSIFIED = "UNCLASSIFIED"

#: Every kind the engine produces that is NOT employee work.
SYSTEM_KINDS = (QUALITY_HOLD, PRIME_GATE_HELD, SUPERSEDED, REMOVED,
                WITHDRAWN, REGENERATED, FRESH_START, ADMIN_RESOLVED)

#: Markers, matched case-insensitively against the START of `close_note`
#: after whitespace. Order matters only in that the first match wins; the
#: markers are disjoint in the observed corpus. Each is a literal the engine
#: writes, not a guess - see the module docstring.
_MARKERS = (
    (QUALITY_HOLD, re.compile(r"\s*QUALITY_HOLD\b", re.I)),
    (PRIME_GATE_HELD, re.compile(r"\s*HELD_BY_PRIME_GATE\b", re.I)),
    (WITHDRAWN, re.compile(r"\s*WITHDRAWN_BY_PRIME\b", re.I)),
    (WITHDRAWN, re.compile(r"\s*Withdrawn\s+automatically\b", re.I)),
    (SUPERSEDED, re.compile(r"\s*SUPERSEDED\b", re.I)),
    (REMOVED, re.compile(r"\s*REMOVED\b", re.I)),
    (REGENERATED, re.compile(r"\s*Replaced\s+by\s+today'?s\s+gap\s+list", re.I)),
    (FRESH_START, re.compile(r"\s*FRESH_START\b", re.I)),
    (ADMIN_RESOLVED, re.compile(r"\s*RESOLVED\b", re.I)),
    (EMPLOYEE_CLOSED, re.compile(r"\s*https?://", re.I)),
)

#: A closure this fast was not done by a person. The engine's submission gate
#: closes in the same transaction that creates the post; the fastest genuine
#: employee closure observed is orders of magnitude slower. Used only to
#: FLAG a closure that claims to be employee work, never to reclassify a
#: system closure, which is already known from its marker.
INSTANT_CLOSURE_SECONDS = 60


@dataclass(frozen=True)
class Closure:
    """How one task's closure was classified."""

    kind: str
    counts_as_completion: bool
    reason: str
    #: True when the marker is absent or unknown: a human should look.
    needs_review: bool = False

    @property
    def is_system(self) -> bool:
        return self.kind in SYSTEM_KINDS


def classify(close_note, *, closed_at=None, created_at=None,
             is_closed=None) -> Closure:
    """Classify one task's closure. Never raises, never guesses a completion.

    `is_closed` is normally left alone: a task with no `closed_at` is open.
    Pass it explicitly only where closure is known by some other means.

    An open task is PENDING, not an unclassified closure. The distinction
    was found by running this against 13 real task references, where 4 came
    back `needs_review` purely because they were still open - work that was
    owed, reported as a data problem. A lead sent to investigate those finds
    nothing wrong, and learns to ignore the flag.
    """
    if is_closed is None:
        is_closed = closed_at is not None
    if not is_closed:
        return Closure(PENDING, False,
                       "still open: not closed, so there is no closure to "
                       "classify and nothing is claimed")

    if close_note is None or not str(close_note).strip():
        return Closure(UNCLASSIFIED, False,
                       "closed with no reason recorded, so what happened "
                       "cannot be read from the task", needs_review=True)

    note = str(close_note)
    for kind, pattern in _MARKERS:
        if pattern.match(note):
            if kind == EMPLOYEE_CLOSED:
                return _employee_closure(note, closed_at, created_at)
            return Closure(kind, False, _SYSTEM_REASONS[kind])

    return Closure(UNCLASSIFIED, False,
                   f"closure reason not recognised: "
                   f"{note.strip()[:60]!r}. Not counted as a completion.",
                   needs_review=True)


_SYSTEM_REASONS = {
    QUALITY_HOLD: ("refused by the engine's quality gate at submission, so "
                   "the employee never received it"),
    PRIME_GATE_HELD: ("held by the Prime gate before reaching the employee"),
    SUPERSEDED: "superseded by another task or holding",
    REMOVED: "removed or expired without being started",
    WITHDRAWN: "withdrawn by Prime or by an automatic protection gate",
    REGENERATED: "replaced wholesale when the list was regenerated",
    FRESH_START: "closed by a pilot reset, not by work being done",
    ADMIN_RESOLVED: ("closed administratively as a draft, which is not an "
                     "achievement"),
}


def _employee_closure(note, closed_at, created_at) -> Closure:
    """A closure carrying a link. Plausible work - still not VERIFIED."""
    if closed_at is not None and created_at is not None:
        try:
            elapsed = (closed_at - created_at).total_seconds()
        except Exception:                          # noqa: BLE001
            elapsed = None
        if elapsed is not None and elapsed < INSTANT_CLOSURE_SECONDS:
            return Closure(
                UNCLASSIFIED, False,
                f"closed {elapsed:.0f}s after being created while carrying a "
                f"link: too fast to be work, so it is not counted",
                needs_review=True)
    return Closure(EMPLOYEE_CLOSED, True,
                   "closed by a person with a link. Counts as a CLAIM, and "
                   "is VERIFIED only once the proof itself is checked")


# --- proof, and what VERIFIED requires ---------------------------------------

VERIFIED = "VERIFIED"
NOT_VERIFIED = "NOT VERIFIED"

#: Every condition that must hold before a claim becomes VERIFIED, in the
#: order a reviewer would meet them. Each maps to a column of
#: `staging_ai.completion_review`; none is inferred from another.
PROOF_CONDITIONS = (
    ("proof_present", "no proof was attached"),
    ("proof_is_link", "the proof is not a link"),
    ("proof_reachable", "the proof link could not be opened"),
    ("proof_matches_task", "the proof does not match the task it is filed against"),
    ("note_explains", "the note does not explain what was done"),
)


@dataclass(frozen=True)
class Verdict:
    """Whether one claim is verified, and precisely what is missing."""

    state: str
    missing: tuple = ()
    reason: str = ""

    @property
    def is_verified(self) -> bool:
        return self.state == VERIFIED


def verify(review) -> Verdict:
    """Judge one `completion_review` row.

    A claim is VERIFIED only when every proof condition holds AND the proof
    was actually looked at (`proof_checked_at`). `DONE` in a sheet, a set
    `closed_at`, or a `score` already in the row are none of them evidence:
    the columns `score`, `verdict` and `human_verdict` are deliberately not
    read here, because no scoring policy is approved.
    """
    if review is None:
        return Verdict(NOT_VERIFIED, ("no review record",),
                       "no completion review exists for this claim, so "
                       "nothing has been checked")

    missing = [why for column, why in PROOF_CONDITIONS
               if not review.get(column)]

    if not review.get("proof_checked_at"):
        missing.append("the proof was never inspected")

    if missing:
        return Verdict(NOT_VERIFIED, tuple(missing),
                       "; ".join(missing))
    return Verdict(VERIFIED, (), "proof attached, reachable, matched to the "
                                 "task and inspected")


def summarise(classifications, verdicts) -> dict:
    """Counts for one employee. Every figure is a count of evidence.

    `system_closed` is reported separately and never folded into any
    completion figure, so a reader cannot mistake one for the other.
    """
    return {
        "tasks": len(classifications),
        "pending": sum(1 for c in classifications if c.kind == PENDING),
        "system_closed": sum(1 for c in classifications if c.is_system),
        "claimed": sum(1 for c in classifications if c.counts_as_completion),
        "verified": sum(1 for v in verdicts if v.is_verified),
        "needs_review": sum(1 for c in classifications if c.needs_review),
    }
