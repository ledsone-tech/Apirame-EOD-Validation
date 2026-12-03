"""Assigned task vs the employee's own EOD submission.

One verdict per assigned task, for the single new
`Assigned Task vs EOD Validation` column on `Three-Source Task Detail`.
Reporting only: nothing here writes to a database, reopens a task, or
touches an employee's My Work entry.

THE FINDING THAT SHAPES THIS MODULE - AND ITS CORRECTION
--------------------------------------------------------
`ph_dashboard.public.daily_task` - the Daily Task Register, which *is*
the employee's EOD submission - **has no BP Ref column**. That part
stands: there is nowhere structured to put one.

What I first concluded from it does NOT stand. At about 08:50 on
2026-12-03 a search of every free-text field the register does have
(`description`, `outcome`, `proof`, `ids`, `outsideIds`, `blocker`)
found no occurrence of BP-479516, BP-710252, BP-710256 or BP-710257, and
I reported that employees do not type refs and that `MATCH` was
therefore unreachable.

**At 09:05:55 the same morning one employee edited her cards and typed
them.** `daily_task` rows 5535 and 5537 (work date 2026-12-02) carry
`Task ID: TMP-22-0003 Ref: BP-710252` and
`Task ID: TMP-22-0005 Ref: BP-710257` in `description`, with
`updated_at = 2026-12-03 04:35:55+01` - 09:05:55 Asia/Colombo, matching
the "last edited 09:05" the PH Dashboard shows. Row 5323 carries
BP-627621 for 2026-12-01.

So the search was right at the time and the conclusion drawn from it was
not: **employees DO type refs when they are in the task text they were
given**, and `MATCH` is reachable and has been reached. Both of those
rows now read `MATCH - BP Ref and work description aligned` on the live
team 22 sheet.

The lesson kept here is narrower than the one I first drew: a register
that carries no ref does not prove that no ref will ever be typed, so
the BP-ref route must stay the primary one and must not be replaced by a
looser key just because a single sample came back empty.

Rather than quietly substitute a looser key and call the result MATCH,
this module:

  * keeps `MATCH` reachable ONLY by a genuine BP Ref found in the EOD, and
  * offers a deterministic substitute - **item-ID overlap** - which is
    used for evidence and reported as `REVIEW`, never as `MATCH`, unless
    somebody with the authority to do so sets
    `substitute_key_approved=True`.

The substitute key is deterministic, not semantic: an assignment often
lists the exact eBay/Amazon ids it covers, and a register card lists the
ids the employee worked on. Comparing two sets of ids involves no
judgement. Where an assignment lists no ids there is nothing to compare,
and the verdict stays `REVIEW`.

No AI judgement is used anywhere in this file, and no quality score,
threshold or pass mark is invented. `MATCH` means the assignment and the
EOD line up; it is **not** independent proof of completion.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# the five approved statuses
# ---------------------------------------------------------------------------

MATCH = "MATCH"
MISMATCH = "MISMATCH"
NOT_SUBMITTED = "NOT SUBMITTED"
REVIEW = "REVIEW"
SOURCE_ERROR = "SOURCE ERROR"

#: Declaration order is the order of severity we report in, and the tests
#: pin it so a sixth status cannot be added without somebody noticing.
STATUSES: tuple = (MATCH, MISMATCH, NOT_SUBMITTED, REVIEW, SOURCE_ERROR)

#: A marketplace id: a long digit run (eBay item) or an ASIN (B0 + 8).
_ID_RE = re.compile(r"\b(?:[0-9]{9,}|B0[A-Z0-9]{8})\b")

#: `BP-123456` anywhere in free text.
_BP_RE = re.compile(r"\bBP-([0-9]{3,})\b", re.IGNORECASE)


def ids_in(text: str | None) -> frozenset[str]:
    """Every marketplace id mentioned in a blob of text."""
    if not text:
        return frozenset()
    return frozenset(_ID_RE.findall(str(text)))


def bp_refs_in(text: str | None) -> frozenset[str]:
    """Every `BP-<digits>` mentioned, normalised to upper case."""
    if not text:
        return frozenset()
    return frozenset(f"BP-{m}" for m in _BP_RE.findall(str(text)))


# ---------------------------------------------------------------------------
# the two sides being compared
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AssignedTask:
    """What was assigned, from `staging_ai.person_board_post`."""

    bp_ref: str
    staff_id: int | None
    work_date: str                      #: the assignment's own work date
    #: `due_on`; a register card on a LATER date is still evidence, which
    #: is why the window is a parameter rather than a constant here.
    due_on: str | None = None
    queue_task_id: str | None = None
    title: str = ""
    detail: str = ""
    status: str = ""
    close_note: str = ""

    @property
    def assigned_ids(self) -> frozenset[str]:
        """The marketplace ids the assignment itself names."""
        return ids_in(f"{self.title} {self.detail}")


@dataclass(frozen=True)
class EodCard:
    """One Daily Task Register record - the employee's own submission."""

    row_id: int | str
    staff_id: int | None
    work_date: str
    description: str = ""
    outcome: str = ""
    status: str = ""
    account: str = ""
    category: str = ""
    item_ids: tuple = field(default_factory=tuple)
    has_proof: bool = False

    @property
    def mentioned_ids(self) -> frozenset[str]:
        """Ids in the structured `ids` field AND in the free text."""
        return frozenset(str(i) for i in self.item_ids) | ids_in(
            f"{self.description} {self.outcome}")

    @property
    def mentioned_bp_refs(self) -> frozenset[str]:
        return bp_refs_in(f"{self.description} {self.outcome} {self.account}")


@dataclass(frozen=True)
class Verdict:
    status: str
    reason: str
    #: the ids the assignment named that a register card also names
    matched_ids: frozenset = field(default_factory=frozenset)
    #: ids the assignment named that nothing accounts for
    unmatched_ids: frozenset = field(default_factory=frozenset)
    #: register rows the verdict rests on, for the log, never the sheet
    cards: tuple = field(default_factory=tuple)

    @property
    def cell(self) -> str:
        """What goes in the one new column: status, then why, one line."""
        return f"{self.status} - {self.reason}" if self.reason else self.status


# ---------------------------------------------------------------------------
# the decision
# ---------------------------------------------------------------------------

def classify(task: AssignedTask, cards, *,
             register_health: str = "OK",
             window_open: bool = False,
             substitute_key_approved: bool = False,
             proof_required: bool = False) -> Verdict:
    """Compare one assigned task with the employee's EOD cards.

    `cards` is every register record in the window being considered, for
    **any** employee - the wrong-employee case is a finding, not something
    to filter away silently.

    `register_health` anything but `"OK"` yields `SOURCE_ERROR`. A source
    that did not answer is never reported as an employee not submitting;
    that is the rule the 2026-11-18 incident was about.

    `window_open` the reconciliation window has not closed, so silence is
    not yet evidence of absence. Employees here file the next morning, so
    a same-day verdict of NOT SUBMITTED would often be wrong.
    """
    if register_health != "OK":
        return Verdict(SOURCE_ERROR,
                       f"PH Dashboard unavailable ({register_health})")

    cards = tuple(cards or ())

    #: An assignment whose owner could not be resolved belongs to NOBODY,
    #: and must not be compared against anybody's EOD. Without this the
    #: `c.staff_id == task.staff_id` filter below would match it to the
    #: cards of an employee whose own staff id is also None - two real
    #: teams carry such a person, listed in `unresolved_members` because
    #: no bridge row exists for them - and the report would state a
    #: verdict about someone the task was never assigned to.
    if task.staff_id is None:
        return Verdict(
            REVIEW,
            "Assignee not resolved, so this task cannot be compared with "
            "any employee's EOD - see the queue assignee log")

    #: A card that names THIS bp ref but belongs to another employee is
    #: the one case we must never resolve in the assignee's favour.
    foreign = tuple(c for c in cards
                    if c.staff_id != task.staff_id
                    and task.bp_ref in c.mentioned_bp_refs)
    if foreign:
        return Verdict(
            MISMATCH,
            f"BP Ref appears under another employee "
            f"(staff {foreign[0].staff_id}), not {task.staff_id}",
            cards=foreign)

    mine = tuple(c for c in cards if c.staff_id == task.staff_id)
    if not mine:
        if window_open:
            return Verdict(REVIEW,
                           "No EOD yet; submission window still open")
        return Verdict(NOT_SUBMITTED, "No matching EOD found")

    # ---- the only route to MATCH: a real BP Ref in the employee's EOD
    by_ref = tuple(c for c in mine if task.bp_ref in c.mentioned_bp_refs)
    if by_ref:
        if proof_required and not any(c.has_proof for c in by_ref):
            return Verdict(REVIEW,
                           "BP Ref cited but no proof attached",
                           cards=by_ref)
        return Verdict(MATCH, "BP Ref and work description aligned",
                       cards=by_ref)

    # ---- deterministic substitute: do the named ids line up?
    assigned = task.assigned_ids
    if assigned:
        covered = {i for i in assigned
                   if any(i in c.mentioned_ids for c in mine)}
        hits = tuple(c for c in mine if c.mentioned_ids & assigned)
        missing = assigned - covered
        if covered and not missing:
            if substitute_key_approved:
                return Verdict(
                    MATCH,
                    f"All {len(assigned)} assigned item IDs evidenced "
                    f"(item-ID key)",
                    matched_ids=frozenset(covered), cards=hits)
            return Verdict(
                REVIEW,
                f"All {len(assigned)} assigned item IDs evidenced, but no "
                f"BP Ref in the register - item-ID key not yet approved",
                matched_ids=frozenset(covered), cards=hits)
        if covered:
            return Verdict(
                REVIEW,
                f"{len(covered)} of {len(assigned)} assigned item IDs "
                f"evidenced; {len(missing)} unaccounted",
                matched_ids=frozenset(covered),
                unmatched_ids=frozenset(missing), cards=hits)
        #: No overlap. Whether that is a CONFLICT or merely UNKNOWN turns
        #: on one thing: did the employee list any ids at all?
        #:
        #: If they listed ids and none is an assigned one, the two
        #: accounts genuinely disagree about what was worked on - a
        #: confirmed scope conflict, which is what MISMATCH is for.
        #:
        #: If they listed NO ids, absence proves nothing. The register's
        #: `ids` field is often left empty, so "none of the assigned ids
        #: appear" would mostly be measuring how diligently somebody
        #: fills a form. Calling that MISMATCH would put a false
        #: accusation in a lead's sheet, so it is REVIEW.
        listed = frozenset().union(*(c.mentioned_ids for c in mine))
        if listed:
            return Verdict(
                MISMATCH,
                f"EOD work differs from assigned task - employee listed "
                f"{len(listed)} item ID(s), none of the {len(assigned)} "
                f"assigned",
                unmatched_ids=frozenset(assigned), cards=mine)
        return Verdict(
            REVIEW,
            f"EOD submitted but lists no item IDs, so none of the "
            f"{len(assigned)} assigned IDs can be confirmed either way",
            unmatched_ids=frozenset(assigned), cards=mine)

    # ---- nothing deterministic to compare
    return Verdict(
        REVIEW,
        "EOD submitted but assignment names no item IDs and the register "
        "carries no BP Ref - manual comparison required",
        cards=mine)


def cell_value(verdict: Verdict) -> str:
    """The single cell. Kept short; the evidence belongs in the log."""
    return verdict.cell


def log_record(task: AssignedTask, verdict: Verdict) -> dict:
    """The detail that must NOT become extra sheet columns."""
    return {
        "bp_ref": task.bp_ref,
        "queue_task_id": task.queue_task_id,
        "staff_id": task.staff_id,
        "work_date": task.work_date,
        "status": verdict.status,
        "reason": verdict.reason,
        "assigned_ids": sorted(task.assigned_ids),
        "matched_ids": sorted(verdict.matched_ids),
        "unmatched_ids": sorted(verdict.unmatched_ids),
        "register_rows": [c.row_id for c in verdict.cards],
    }
