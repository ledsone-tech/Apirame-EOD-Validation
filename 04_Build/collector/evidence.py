"""What is claimed, what is shown, and what has actually been checked.

Three different things, and the whole value of this module is keeping
them apart.

An employee writing DONE is a **claim**. A URL in the proof column is a
**link being present**. Somebody opening that link and judging the work
is **inspection**, and nothing in this project does it: rendering a
proof page needs a per-employee access key that is not on this machine,
so every proof reaches a report as `PROOF_LINK_PRESENT` and no further.

Collapsing those three into one "completed" column is the mistake this
file exists to prevent. It is also the mistake that is easiest to make
by accident, because two of the three look like progress.

Why not a score
---------------
There is no PASS. `decide()` returns `REVIEW` or `NOT_VERIFIABLE` and a
reason, because no scoring policy has been approved and a number would
be read as one whether it was called a score or not. `VERIFIED_COMPLETED`
exists in the vocabulary and is only reachable from an authoritative task
EVENT - `CLOSED_WITH_PROOF`, `LEAD_VALIDATED` - never from a sheet cell
or a dashboard row.

The numbers behind two of these rules
-------------------------------------
On the PH Dashboard Daily Task Register, 2026-11-24:

* `status = 'Done'` on **4,570 of 4,576 rows** - 99.87%. A rule that
  treated Done as completion would pass essentially everything, so Done
  is recorded as a claim and weighed at nothing.
* `review = ''` on **all 4,576 rows**. The review workflow has never
  been used, so the dashboard's "Pending" is a label derived from an
  empty field. It is `NOT_VERIFIABLE`, never a reviewer's decision.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

# ---------------------------------------------------------------------------
# The vocabulary. These strings are printed in reports and read by leads.
# ---------------------------------------------------------------------------

CLAIMED_DONE = "CLAIMED_DONE"
PROOF_LINK_PRESENT = "PROOF_LINK_PRESENT"
PROOF_CONTENT_INSPECTED = "PROOF_CONTENT_INSPECTED"
VERIFIED_COMPLETED = "VERIFIED_COMPLETED"
IN_PROGRESS = "IN_PROGRESS"
BLOCKED = "BLOCKED"
NOT_DONE = "NOT_DONE"
NO_UPDATE = "NO_UPDATE"
SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"
SYSTEM_CLOSED = "SYSTEM_CLOSED"
LATE_SUBMISSION = "LATE_SUBMISSION"

#: Never a finding about a person. A source that did not answer says
#: nothing about whether the work was done.
NOT_A_PERSON_FINDING = frozenset({SOURCE_UNAVAILABLE})

#: Reachable only from an authoritative task event with verified staff
#: attribution. A sheet cell and a dashboard row cannot produce it.
EVENT_ONLY = frozenset({VERIFIED_COMPLETED, PROOF_CONTENT_INSPECTED})

#: The task events whose semantics and attribution have been verified in
#: `staging_ai.person_board_event`. Counts as of 2026-11-23.
AUTHORITATIVE_EVENTS = {
    "CLOSED_WITH_PROOF": VERIFIED_COMPLETED,     # 2,084 rows
    "LEAD_VALIDATED": VERIFIED_COMPLETED,        # 239 rows
    "DONE_NEEDS_PROOF": CLAIMED_DONE,            # 2,015 rows
    "BLOCKED_TO_BOT": BLOCKED,                   # 1,498 rows
    "PROGRESS": IN_PROGRESS,                     # 1,243 rows
    "NEEDS_VALIDATION": CLAIMED_DONE,            # 660 rows
    "LEAD_REJECTED": NOT_DONE,                   # 160 rows
}

#: Final decisions. No PASS: management has approved no scoring policy.
REVIEW = "REVIEW"
NOT_VERIFIABLE = "NOT_VERIFIABLE"
NO_TASK_IN_SCOPE = "NO_TASK_IN_SCOPE"

#: Proof shapes. `OTHER_TEXT` is its own answer because 22 of the 4,576
#: register rows hold text in `proof` that is not a URL, and a rule
#: written as `proof <> ''` would count every one of them as a link.
PROOF_NONE = "NO_PROOF"
PROOF_URL = "URL"
PROOF_OTHER_TEXT = "NOT_A_LINK"


def proof_shape(proof: str | None) -> str:
    """What is actually in a proof field.

    Empty string and NULL are the same answer here. The register's
    `proof` column is NOT NULL, so "empty" is `''` and a filter written
    `proof IS NULL` finds nothing - while the My Work sheet can give a
    genuine None. Both mean no proof.
    """
    text = (proof or "").strip()
    if not text:
        return PROOF_NONE
    low = text.lower()
    if low.startswith(("http://", "https://")):
        return PROOF_URL
    return PROOF_OTHER_TEXT


@dataclass(frozen=True)
class Assessment:
    """What can be said about one task, and on what evidence."""

    #: The strongest state the evidence supports.
    state: str
    #: Everything observed, in the order it was observed.
    observations: tuple[str, ...] = ()
    proof: str = PROOF_NONE
    #: True when the claim arrived after the cutoff. A late update is a
    #: statement about the clock; it is not evidence the work was not
    #: done, and `is_person_finding` stays independent of it.
    late: bool = False
    reason: str = ""

    @property
    def claimed(self) -> bool:
        return CLAIMED_DONE in self.observations or self.state in (
            CLAIMED_DONE, VERIFIED_COMPLETED)

    @property
    def is_person_finding(self) -> bool:
        """False when the state says something about a SOURCE."""
        return self.state not in NOT_A_PERSON_FINDING

    @property
    def inspected(self) -> bool:
        return PROOF_CONTENT_INSPECTED in self.observations


def from_event(action: str | None, *, proof: str | None = None,
               late: bool = False) -> Assessment:
    """Assess from an authoritative `person_board_event` action.

    This is the only path to `VERIFIED_COMPLETED`, and only for the
    actions in `AUTHORITATIVE_EVENTS` whose attribution has been
    verified. An action nobody has classified is `NOT_VERIFIABLE`, not
    a guess at the nearest known one.
    """
    shape = proof_shape(proof)
    if not action:
        return Assessment(NO_UPDATE, (), shape, late,
                          "no task event for this item")
    key = action.strip().upper()
    if key not in AUTHORITATIVE_EVENTS:
        return Assessment(
            NOT_VERIFIABLE, (), shape, late,
            f"task event {key!r} has no verified meaning in this "
            f"project; classifying it would be a guess")

    state = AUTHORITATIVE_EVENTS[key]
    obs: list[str] = [state]
    if state == VERIFIED_COMPLETED and shape == PROOF_URL:
        obs.append(PROOF_LINK_PRESENT)
    elif shape == PROOF_URL:
        obs.append(PROOF_LINK_PRESENT)
    if late:
        obs.append(LATE_SUBMISSION)
    return Assessment(state, tuple(obs), shape, late,
                      f"from task event {key}")


def from_sheet_update(raw: str | None, *, proof: str | None = None,
                      late: bool = False,
                      system_closed: bool = False) -> Assessment:
    """Assess from what the employee typed in column A of My Work.

    `system_closed` wins over any claim: the engine closing a task is
    not the employee completing it, and `closed_at` alone has never
    been allowed to mean completion in this project.
    """
    shape = proof_shape(proof)
    if system_closed:
        return Assessment(SYSTEM_CLOSED, (SYSTEM_CLOSED,), shape, late,
                          "closed by the system, which is not the "
                          "employee completing it")

    text = (raw or "").strip().upper()
    if not text:
        return Assessment(NO_UPDATE, (), shape, late,
                          "the employee's update cell is empty")

    obs: list[str] = []
    if "BLOCK" in text:
        state = BLOCKED
    elif "DONE" in text or text.startswith("100"):
        state = CLAIMED_DONE
        obs.append(CLAIMED_DONE)
    elif any(t in text for t in ("START", "PROGRESS", "%", "WIP")):
        state = IN_PROGRESS
    else:
        state = IN_PROGRESS

    if shape == PROOF_URL:
        obs.append(PROOF_LINK_PRESENT)
    if late:
        obs.append(LATE_SUBMISSION)

    reason = f"employee wrote {(raw or '').strip()[:40]!r}"
    if state == CLAIMED_DONE and shape != PROOF_URL:
        reason += "; DONE with no proof link"
    elif state == CLAIMED_DONE:
        reason += "; proof link present, content not inspected"
    return Assessment(state, tuple(obs), shape, late, reason)


def from_register_row(status: str | None, *, proof: str | None = None,
                      late: bool = False,
                      review: str | None = None) -> Assessment:
    """Assess one PH Daily Register row.

    A register row is **self-reported work**, not an assigned task, so
    nothing here can reach `VERIFIED_COMPLETED`. `status` is a claim and
    almost always `Done`; `review` is empty on every row ever stored and
    is therefore never read as a decision.
    """
    shape = proof_shape(proof)
    text = (status or "").strip().upper()

    obs: list[str] = []
    if text in ("DONE", "COMPLETE", "COMPLETED"):
        state = CLAIMED_DONE
        obs.append(CLAIMED_DONE)
    elif "PROGRESS" in text:
        state = IN_PROGRESS
    elif "BLOCK" in text:
        state = BLOCKED
    elif not text:
        state = NO_UPDATE
    else:
        state = IN_PROGRESS

    if shape == PROOF_URL:
        obs.append(PROOF_LINK_PRESENT)
    if late:
        obs.append(LATE_SUBMISSION)

    bits = [f"register status {status!r}"]
    if shape == PROOF_NONE:
        bits.append("no proof URL")
    elif shape == PROOF_OTHER_TEXT:
        bits.append("proof field holds text that is not a link")
    else:
        bits.append("proof URL present, content not inspected")
    if (review or "").strip():
        bits.append(f"review {review!r}")
    else:
        bits.append("review not recorded (empty on every stored row)")
    if late:
        bits.append("registered after the cutoff")
    return Assessment(state, tuple(obs), shape, late, "; ".join(bits))


def source_failed(source: str, detail: str = "") -> Assessment:
    """A source that did not answer. Never a finding about a person."""
    return Assessment(
        SOURCE_UNAVAILABLE, (SOURCE_UNAVAILABLE,), PROOF_NONE, False,
        f"{source} could not be read{': ' + detail if detail else ''}. "
        f"This says nothing about whether the work was done.")


# ---------------------------------------------------------------------------
# The decision
# ---------------------------------------------------------------------------

@dataclass
class Decision:
    verdict: str
    reason: str
    counts: dict = field(default_factory=dict)


def decide(assessments: list[Assessment], *,
           feed_ok: bool = True, feed_state: str = "OK") -> Decision:
    """`REVIEW` / `NOT_VERIFIABLE` / `NO_TASK_IN_SCOPE`, and why.

    There is deliberately no PASS and no FAIL. Nothing here scores a
    person, because no scoring policy has been approved - and a
    threshold invented to fill the gap would be read as approved the
    moment it appeared in a cell.
    """
    if not feed_ok:
        return Decision(
            NOT_VERIFIABLE,
            f"the employee's source reported {feed_state}; a source "
            f"fault is never a finding about a person")
    if not assessments:
        return Decision(NO_TASK_IN_SCOPE,
                        "nothing in scope for this employee at the cutoff")

    counts: dict[str, int] = {}
    for a in assessments:
        counts[a.state] = counts.get(a.state, 0) + 1
    claimed = sum(1 for a in assessments if a.claimed)
    with_link = sum(1 for a in assessments
                    if a.proof == PROOF_URL)
    inspected = sum(1 for a in assessments if a.inspected)
    late = sum(1 for a in assessments if a.late)
    verified = counts.get(VERIFIED_COMPLETED, 0)

    if all(a.state == SOURCE_UNAVAILABLE for a in assessments):
        return Decision(NOT_VERIFIABLE,
                        "every source for this employee failed", counts)

    bits = [f"{claimed} claimed done", f"{with_link} with a proof link",
            f"{inspected} with proof inspected"]
    if verified:
        bits.append(f"{verified} verified by an authoritative task event")
    if late:
        bits.append(f"{late} after the cutoff")
    bits.append("no PASS is issued: no scoring policy is approved")
    return Decision(REVIEW, "; ".join(bits), counts)


def is_late(at: datetime | None, cutoff: datetime) -> bool:
    """Was this after the cutoff?

    `None` is **not** late. A record with no readable timestamp is
    undated, and calling it late would be inventing a time for it.
    """
    return at is not None and at > cutoff
