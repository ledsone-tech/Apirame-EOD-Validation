"""
The 15:00 Asia/Colombo EOD validation (requirements section 8).

Freezes an as-of snapshot at the cutoff and asks, for each member, what can
be *evidenced* about each of their tasks. It issues no score, no PASS
threshold and no quality judgement, because none of those has been approved
and none can be derived from this data.

The fourteen checks of the brief map onto the code as follows:

   1 read the queue              `tasks_by_staff`, at task grain, BP-keyed
   2 read status events          `current_status` + `last_update_at`
   3 reconcile by BP task id     `reconcile()` - never by row position
   4 done claims                 DONE_CLAIMED bucket
   5 partial work                PARTIAL bucket
   6 blocked work                BLOCKED bucket
   7 not done                    NOT_DONE bucket
   8 missing status updates      NO_UPDATE bucket
   9 proof links                 `classify_evidence()`
  10 independent verification    VERIFIED_COMPLETED only, and only when a
                                 verifier set it; never inferred
  11 exclude system-closed       SYSTEM_CLOSED bucket, never credited
  12 update timestamps           `late` flag against the cutoff
  13 unresolved priority tasks   `unresolved_priority`
  14 employee-wise results       `EodPersonResult`

The seven reporting categories the brief asks to keep apart are kept apart
all the way to the sheet: claimed done, evidence provided, evidence checked,
work verified completed, source unavailable, system closed, no status
submitted. Collapsing any two of them is how a claim becomes a credit.

Two invariants are enforced in code, not in prose:

* `DONE_CLAIMED` with no accepted proof can only ever produce
  REVIEW_REQUIRED. There is no path from a claim to VERIFIED_COMPLETED here.
* A person whose feed is SOURCE_UNAVAILABLE gets SOURCE_UNAVAILABLE, not
  NO_UPDATE. The difference is the difference between a broken sheet and an
  employee who did not report.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from . import feed_health as fh
from . import task_queue as tq

# Per-task outcome categories (kept distinct on purpose)
DONE_CLAIMED = "DONE_CLAIMED"
PARTIAL = "PARTIAL"
BLOCKED = "BLOCKED"
NOT_DONE = "NOT_DONE"
NO_UPDATE = "NO_UPDATE"
SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"
SYSTEM_CLOSED = "SYSTEM_CLOSED"
VERIFIED_COMPLETED = "VERIFIED_COMPLETED"
REVIEW_REQUIRED = "REVIEW_REQUIRED"
IN_PROGRESS = "IN_PROGRESS"

#: Evidence states, separate from the claim itself.
EVIDENCE_NONE = "NONE"
EVIDENCE_PROVIDED = "PROVIDED_NOT_CHECKED"
EVIDENCE_CHECKED = "CHECKED"

#: Per-person decisions. Deliberately not PASS/FAIL.
D_REVIEW = "REVIEW_NEEDED"
D_NO_UPDATE = "NO_UPDATE_FOUND"
D_NOTHING = "NOTHING_TO_REVIEW"
D_SOURCE = "SOURCE_UNAVAILABLE"

_EXPLAIN_REQUIRED = {PARTIAL, BLOCKED, NOT_DONE}


def _parse_dt(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def classify_evidence(task: dict, *, checked_refs: set[str] | None = None
                      ) -> str:
    """What is known about this task's proof.

    'Provided' and 'checked' are different facts. The snapshot pipeline can
    see that a link exists; it cannot open it. Only an explicit list of
    independently checked references may promote a link to CHECKED, and that
    list is produced by a human or an outcome check, never here.
    """
    url = (task.get("evidence_url") or "").strip()
    if not url:
        return EVIDENCE_NONE
    ref = task.get("external_bp_ref")
    if checked_refs and ref in checked_refs:
        return EVIDENCE_CHECKED
    return EVIDENCE_PROVIDED


@dataclass
class TaskOutcome:
    """One task's position at the cutoff."""

    bp_ref: str
    staff_id: int
    category: str
    evidence: str
    priority_code: str | None
    status: str
    detail: str
    late: bool = False
    explanation_missing: bool = False
    last_update_at: str | None = None
    event_age_days: int | None = None

    @property
    def credited(self) -> bool:
        return self.category == VERIFIED_COMPLETED

    @property
    def unresolved(self) -> bool:
        return self.category in (DONE_CLAIMED, PARTIAL, BLOCKED, NOT_DONE,
                                 NO_UPDATE, REVIEW_REQUIRED, IN_PROGRESS)

    def as_row(self, person: str) -> dict:
        return {
            "Task ID": self.bp_ref,
            "Employee": person,
            "Priority": self.priority_code or "",
            "Status": self.status,
            "Category": self.category,
            "Evidence": self.evidence,
            "Updated at": self.last_update_at or "",
            "Age (days)": "" if self.event_age_days is None
                          else self.event_age_days,
            "Late": "yes" if self.late else "",
            "Detail": self.detail,
        }


def classify_task(task: dict, *, cutoff: datetime,
                  feed: fh.FeedHealth,
                  checked_refs: set[str] | None = None) -> TaskOutcome:
    """One task, at the cutoff, in exactly one category."""
    ref = task.get("external_bp_ref") or ""
    staff_id = task.get("assignee_staff_id")
    status = task.get("current_status", tq.ASSIGNED)
    priority = task.get("priority_code")
    evidence = classify_evidence(task, checked_refs=checked_refs)
    updated = _parse_dt(task.get("last_update_at"))
    age = None
    if updated is not None:
        age = max(0, (cutoff.date() - updated.date()).days)
    late = bool(updated is not None and updated > cutoff)

    base = dict(bp_ref=ref, staff_id=staff_id, evidence=evidence,
                priority_code=priority, status=status,
                last_update_at=task.get("last_update_at"),
                event_age_days=age, late=late)

    # Check 11: a system closure is never the employee's achievement, and it
    # is decided before anything else so it cannot be read as a claim.
    if status in (tq.SYSTEM_CLOSED, tq.CANCELLED):
        return TaskOutcome(
            category=SYSTEM_CLOSED,
            detail="closed by the system, not credited to the employee",
            **base)

    # A broken feed hides the employee's update; it does not prove absence.
    if feed.blocks_green() and status in (tq.ASSIGNED,):
        return TaskOutcome(
            category=SOURCE_UNAVAILABLE,
            detail=f"no update could be read because the feed was "
                   f"unavailable: {feed.detail}",
            **base)

    if status == tq.VERIFIED_COMPLETED:
        return TaskOutcome(
            category=VERIFIED_COMPLETED,
            detail="an authorised verifier checked the acceptance criteria",
            **base)

    if status == tq.REVIEW_REQUIRED:
        return TaskOutcome(
            category=REVIEW_REQUIRED,
            detail="evidence was insufficient or conflicting; this is not a "
                   "fail",
            **base)

    # Check 4 and check 9 together: a claim is only ever a claim.
    if status == tq.DONE_CLAIMED:
        if evidence == EVIDENCE_NONE:
            return TaskOutcome(
                category=DONE_CLAIMED,
                detail="claimed done with no proof link; stays REVIEW "
                       "REQUIRED and is never credited automatically",
                **base)
        if evidence == EVIDENCE_PROVIDED:
            return TaskOutcome(
                category=DONE_CLAIMED,
                detail="claimed done with a proof link that has not been "
                       "independently checked",
                **base)
        return TaskOutcome(
            category=DONE_CLAIMED,
            detail="claimed done with a checked proof link; awaiting a "
                   "verifier's decision, which this job may not make",
            **base)

    if status in (tq.PARTIAL, tq.BLOCKED, tq.NOT_DONE):
        note = (task.get("last_note") or "").strip()
        category = {tq.PARTIAL: PARTIAL, tq.BLOCKED: BLOCKED,
                    tq.NOT_DONE: NOT_DONE}[status]
        missing = not note
        return TaskOutcome(
            category=category, explanation_missing=missing,
            detail=("reported without the required explanation" if missing
                    else note[:160]),
            **base)

    if status == tq.IN_PROGRESS:
        return TaskOutcome(
            category=IN_PROGRESS,
            detail="reported as still running at the cutoff", **base)

    if status == tq.ACKNOWLEDGED:
        return TaskOutcome(
            category=NO_UPDATE,
            detail="acknowledged but no progress reported by the cutoff",
            **base)

    # Check 8: nothing was submitted. Only reachable with a healthy feed,
    # because an unhealthy one returned SOURCE_UNAVAILABLE above.
    return TaskOutcome(
        category=NO_UPDATE,
        detail="no status update found at or before the cutoff. This is not "
               "evidence that no work was done.",
        **base)


@dataclass
class EodPersonResult:
    staff_id: int
    person: str
    decision: str
    reason: str
    outcomes: list[TaskOutcome] = field(default_factory=list)
    feed_state: str = fh.OK

    def bucket(self, category: str) -> int:
        return sum(1 for o in self.outcomes if o.category == category)

    @property
    def tasks_in_scope(self) -> int:
        return len(self.outcomes)

    @property
    def evidence_provided(self) -> int:
        return sum(1 for o in self.outcomes
                   if o.evidence == EVIDENCE_PROVIDED)

    @property
    def evidence_checked(self) -> int:
        return sum(1 for o in self.outcomes
                   if o.evidence == EVIDENCE_CHECKED)

    @property
    def unresolved_priority(self) -> list[str]:
        """Open P0/P1 tasks at the cutoff (check 13)."""
        return [o.bp_ref for o in self.outcomes
                if o.unresolved and o.priority_code in ("P0", "P1")]

    def as_row(self) -> dict:
        return {
            "Employee": self.person,
            "Decision": self.decision,
            "Reason": self.reason,
            "Tasks in scope": self.tasks_in_scope,
            "Claimed done": self.bucket(DONE_CLAIMED),
            "Evidence provided": self.evidence_provided,
            "Evidence checked": self.evidence_checked,
            "Verified completed": self.bucket(VERIFIED_COMPLETED),
            "Partial": self.bucket(PARTIAL),
            "Blocked": self.bucket(BLOCKED),
            "Not done": self.bucket(NOT_DONE),
            "No update": self.bucket(NO_UPDATE),
            "Source unavailable": self.bucket(SOURCE_UNAVAILABLE),
            "System closed": self.bucket(SYSTEM_CLOSED),
            "Unresolved P0/P1": ", ".join(self.unresolved_priority),
            "Feed": self.feed_state,
        }


def decide_person(staff_id: int, outcomes: list[TaskOutcome],
                  cfg: tq.PilotConfig, feed: fh.FeedHealth
                  ) -> EodPersonResult:
    """The person-level decision. Never a score, never a PASS."""
    name = cfg.name(staff_id)
    base = dict(staff_id=staff_id, person=name, outcomes=outcomes,
                feed_state=feed.state)

    if feed.blocks_green():
        return EodPersonResult(
            decision=D_SOURCE,
            reason=f"the task feed could not be read: {feed.detail}. No "
                   f"conclusion about this person's work can be drawn.",
            **base)

    if not outcomes:
        return EodPersonResult(
            decision=D_NO_UPDATE,
            reason="no task in scope at the cutoff. This is not the same as "
                   "no work.", **base)

    reasons = []
    claimed_unverified = [o for o in outcomes
                          if o.category == DONE_CLAIMED
                          and o.evidence != EVIDENCE_CHECKED]
    if claimed_unverified:
        reasons.append(f"{len(claimed_unverified)} claimed done without "
                       f"checked proof")
    for category, label in ((PARTIAL, "partial"), (BLOCKED, "blocked"),
                            (NOT_DONE, "not done")):
        n = sum(1 for o in outcomes if o.category == category)
        if n:
            reasons.append(f"{n} {label}")
    missing_expl = [o for o in outcomes if o.explanation_missing]
    if missing_expl:
        reasons.append(f"{len(missing_expl)} reported without the required "
                       f"explanation")
    no_update = sum(1 for o in outcomes if o.category == NO_UPDATE)
    if no_update:
        reasons.append(f"{no_update} of {len(outcomes)} tasks with no update "
                       f"by the cutoff")
    in_prog = sum(1 for o in outcomes if o.category == IN_PROGRESS)
    if in_prog:
        reasons.append(f"{in_prog} still in progress")
    late = sum(1 for o in outcomes if o.late)
    if late:
        reasons.append(f"{late} updated after the cutoff")

    system_closed = sum(1 for o in outcomes if o.category == SYSTEM_CLOSED)
    tail = (f" {system_closed} of {len(outcomes)} tasks closed by the "
            f"system, not credited." if system_closed else "")

    if reasons:
        decision = D_NO_UPDATE if (no_update and len(reasons) == 1) else D_REVIEW
        return EodPersonResult(
            decision=decision, reason="; ".join(reasons) + "." + tail, **base)

    return EodPersonResult(
        decision=D_NOTHING,
        reason="every task in scope has a readable update and nothing is "
               "unresolved. This is not an approval." + tail, **base)


@dataclass
class EodReport:
    work_date: str
    cutoff_at: str
    team_id: int
    results: list[EodPersonResult]
    incidents: list[dict] = field(default_factory=list)
    integrity: list[dict] = field(default_factory=list)
    snapshot_id: str | None = None

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in self.results:
            out[r.decision] = out.get(r.decision, 0) + 1
        return out

    def rows(self) -> list[dict]:
        return [r.as_row() for r in self.results]

    def task_rows(self) -> list[dict]:
        out = []
        for r in self.results:
            for o in r.outcomes:
                out.append(o.as_row(r.person))
        return out

    def totals(self) -> dict[str, int]:
        keys = (DONE_CLAIMED, PARTIAL, BLOCKED, NOT_DONE, NO_UPDATE,
                SOURCE_UNAVAILABLE, SYSTEM_CLOSED, VERIFIED_COMPLETED)
        return {k: sum(r.bucket(k) for r in self.results) for k in keys}


def reconcile(tasks_by_staff: dict[int, list[dict]], cfg: tq.PilotConfig, *,
              work_date: str, cutoff: datetime,
              health: dict[int, fh.FeedHealth],
              checked_refs: set[str] | None = None,
              integrity: list[dict] | None = None,
              snapshot_id: str | None = None) -> EodReport:
    """The whole 15:00 check for the team, reconciled by BP task id."""
    results = []
    for staff_id in sorted(cfg.roster):
        feed = health.get(staff_id) or fh.unknown(staff_id)
        outcomes = [
            classify_task(t, cutoff=cutoff, feed=feed,
                          checked_refs=checked_refs)
            for t in tasks_by_staff.get(staff_id, [])
            if t.get("assignee_staff_id") == staff_id
        ]
        outcomes.sort(key=lambda o: o.bp_ref)
        results.append(decide_person(staff_id, outcomes, cfg, feed))
    incidents = [
        {"code": "F-10", "staff_id": i.staff_id, "person": i.person,
         "detail": i.detail, "state": i.state}
        for i in fh.incidents(health, cfg.roster)]
    return EodReport(
        work_date=work_date, cutoff_at=cutoff.isoformat(),
        team_id=cfg.team_id, results=results, incidents=incidents,
        integrity=list(integrity or []), snapshot_id=snapshot_id)
