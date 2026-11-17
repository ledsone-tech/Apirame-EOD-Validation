"""
The five-tier escalation chain for the Team 18 pilot (requirements section 9).

    1 Utharsika  subleader
    2 Bietrick   main leader
    3 HR / Arun  management
    4 Suman      supervisor
    5 Rajiv      admin

What this does: decides *what* would be escalated, to *which* tier, *why*,
and with what deduplication - and records it.

What this deliberately does not do: send anything. `send_enabled` is false in
`config/team18_pilot.json` and three of the five tiers resolve to no staff
record at all. Every decision is therefore written with state
`RECORDED_NOT_SENT`, or `SUPPRESSED_UNAPPROVED` when the tier has no approved
recipient. Requirements section 9 is explicit: "No automatic mass messages
until approved."

Two properties matter more than the routing itself:

* **Deduplication (T10).** A re-run of a checkpoint must not escalate the
  same thing twice. Every escalation carries a `dedupe_key` built from the
  work date, trigger, subject and tier - never from a timestamp or a run
  counter - so a repeated run produces the identical key and is suppressed.
* **Tier advance is not automatic.** Phase 0 Q9 (SLAs) is unanswered, so
  `sla_minutes` is null for every tier and `advance()` refuses to move up a
  tier rather than inventing a grace period.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from . import checks_0900 as c09
from . import checks_0900_mywork as c09m
from . import checks_1500 as c15
from . import task_queue as tq

# Trigger codes (requirements section 9 table)
T_MISSING_ASSIGNMENT = "MISSING_ASSIGNMENT_0900"
T_UNSTRUCTURED = "UNSTRUCTURED_TASK_0900"
T_NO_UPDATE = "NO_UPDATE_1500"
T_PARTIAL_BLOCKED = "PARTIAL_OR_BLOCKED_1500"
T_NOT_DONE = "NOT_DONE_1500"
T_DONE_NO_PROOF = "DONE_WITHOUT_PROOF"
T_P0_OVERDUE = "CRITICAL_OVERDUE_P0"
T_SOURCE_FAILURE = "SOURCE_FAILURE"

# States
RECORDED_NOT_SENT = "RECORDED_NOT_SENT"
SUPPRESSED_UNAPPROVED = "SUPPRESSED_UNAPPROVED"
SUPPRESSED_DUPLICATE = "SUPPRESSED_DUPLICATE"
SENT = "SENT"
FAILED = "FAILED"
ACKNOWLEDGED = "ACKNOWLEDGED"
RESOLVED = "RESOLVED"

#: Which tier each trigger starts at. A source failure goes straight to the
#: technical supervisor rather than the subleader, because it is not the
#: team's problem to fix - requirements section 9, "do not blame employee".
_START_TIER = {
    T_MISSING_ASSIGNMENT: 1,
    T_UNSTRUCTURED: 1,
    T_NO_UPDATE: 1,
    T_PARTIAL_BLOCKED: 1,
    T_NOT_DONE: 1,
    T_DONE_NO_PROOF: 1,
    T_P0_OVERDUE: 1,
    T_SOURCE_FAILURE: 4,
}


@dataclass(frozen=True)
class Tier:
    tier: int
    label: str
    role: str
    staff_id: int | None
    candidate_staff_id: int | None
    sla_minutes: int | None
    resolution: str

    @property
    def resolved(self) -> bool:
        return self.staff_id is not None


def load_tiers(cfg: tq.PilotConfig) -> dict[int, Tier]:
    return {
        int(t["tier"]): Tier(
            tier=int(t["tier"]), label=t["label"], role=t.get("role", ""),
            staff_id=t.get("staff_id"),
            candidate_staff_id=t.get("candidate_staff_id"),
            sla_minutes=t.get("sla_minutes"),
            resolution=t.get("resolution", ""))
        for t in cfg.escalation["tiers"]
    }


def resolve_tier(cfg: tq.PilotConfig, tier: int) -> Tier | None:
    return load_tiers(cfg).get(tier)


def dedupe_key(*, work_date: str, trigger: str, subject: str | None,
               tier: int) -> str:
    """A key that is identical across repeated runs of the same checkpoint.

    Built only from facts about the *cause*. Nothing about the run - no
    timestamp, no attempt number, no run id - may enter it, or a second run
    would produce a second key and a second message.
    """
    raw = f"{work_date}|{trigger}|{subject or '-'}|T{tier}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"{work_date}:{trigger}:T{tier}:{digest}"


@dataclass
class Escalation:
    dedupe_key: str
    work_date: str
    trigger_code: str
    tier: int
    recipient_label: str
    recipient_staff_id: int | None
    reason: str
    subject_staff_id: int | None = None
    subject_person: str | None = None
    task_ref: str | None = None
    state: str = RECORDED_NOT_SENT
    attempts: int = 0
    created_at: str | None = None
    sent_at: str | None = None
    acknowledged_at: str | None = None
    acknowledged_by: int | None = None
    resolved_at: str | None = None
    resolution: str | None = None
    blocker: str | None = None

    def as_row(self) -> dict:
        return {
            "Work date": self.work_date,
            "Trigger": self.trigger_code,
            "Task ID": self.task_ref or "",
            "Employee": self.subject_person or "",
            "Tier": self.tier,
            "Recipient": self.recipient_label,
            "Reason": self.reason,
            "State": self.state,
            "Attempts": self.attempts,
            "Created at": self.created_at or "",
            "Sent at": self.sent_at or "",
            "Acknowledged at": self.acknowledged_at or "",
            "Resolved at": self.resolved_at or "",
            "Blocker": self.blocker or "",
        }


class EscalationEngine:
    """Builds escalation decisions, deduplicates them, and sends nothing.

    `existing_keys` seeds the engine with keys already recorded for this work
    date, so a re-run after a crash resumes rather than repeating.
    """

    def __init__(self, cfg: tq.PilotConfig, *, work_date: str,
                 now: datetime, existing_keys: set[str] | None = None):
        self.cfg = cfg
        self.work_date = work_date
        self.now = now
        self.tiers = load_tiers(cfg)
        self.send_enabled = bool(cfg.escalation.get("send_enabled"))
        self.approved = bool(cfg.escalation.get("approved_by"))
        self._seen: set[str] = set(existing_keys or ())
        self.records: list[Escalation] = []
        self.suppressed_duplicates: list[str] = []

    # -- raising ----------------------------------------------------------
    def raise_for(self, *, trigger: str, reason: str,
                  subject_staff_id: int | None = None,
                  task_ref: str | None = None,
                  tier: int | None = None) -> Escalation | None:
        """Record one escalation, or suppress it as a duplicate."""
        tier = tier or _START_TIER.get(trigger, 1)
        subject = task_ref or (str(subject_staff_id)
                               if subject_staff_id is not None else None)
        key = dedupe_key(work_date=self.work_date, trigger=trigger,
                         subject=subject, tier=tier)
        if key in self._seen:
            self.suppressed_duplicates.append(key)
            return None
        self._seen.add(key)

        t = self.tiers.get(tier)
        label = t.label if t else f"tier {tier}"
        recipient = t.staff_id if t else None

        if not self.approved or not self.send_enabled or recipient is None:
            state = SUPPRESSED_UNAPPROVED
            blocker = self._blocker(t)
        else:
            state = RECORDED_NOT_SENT
            blocker = None

        rec = Escalation(
            dedupe_key=key, work_date=self.work_date, trigger_code=trigger,
            tier=tier, recipient_label=label, recipient_staff_id=recipient,
            reason=reason, subject_staff_id=subject_staff_id,
            subject_person=(self.cfg.name(subject_staff_id)
                            if subject_staff_id is not None else None),
            task_ref=task_ref, state=state,
            created_at=self.now.isoformat(), blocker=blocker)
        self.records.append(rec)
        return rec

    def _blocker(self, t: Tier | None) -> str:
        if t is None:
            return "tier is not defined in the pilot configuration"
        if t.staff_id is None:
            cand = (f" Candidate: staff {t.candidate_staff_id}, not confirmed."
                    if t.candidate_staff_id else "")
            return (f"tier {t.tier} ({t.label}) has no confirmed recipient: "
                    f"{t.resolution}.{cand}")
        if not self.approved:
            return ("the escalation chain has no recorded approval "
                    "(Phase 0 Q9: recipients, channels and SLAs)")
        return "sending is disabled in the pilot configuration"

    # -- advancing --------------------------------------------------------
    def advance(self, rec: Escalation) -> Escalation | None:
        """Move an unresolved escalation to the next tier, if permitted.

        Refuses while no SLA is approved: advancing on an invented grace
        period would start messaging management on a schedule nobody agreed.
        """
        t = self.tiers.get(rec.tier)
        if t is None or t.sla_minutes is None:
            return None
        if rec.acknowledged_at or rec.resolved_at:
            return None
        created = datetime.fromisoformat(rec.created_at)
        if self.now - created < timedelta(minutes=t.sla_minutes):
            return None
        if rec.tier >= max(self.tiers):
            return None
        return self.raise_for(
            trigger=rec.trigger_code,
            reason=f"unresolved at tier {rec.tier} after {t.sla_minutes} "
                   f"minutes: {rec.reason}",
            subject_staff_id=rec.subject_staff_id, task_ref=rec.task_ref,
            tier=rec.tier + 1)

    # -- reporting --------------------------------------------------------
    def rows(self) -> list[dict]:
        return [r.as_row() for r in self.records]

    def summary(self) -> dict:
        by_state: dict[str, int] = {}
        for r in self.records:
            by_state[r.state] = by_state.get(r.state, 0) + 1
        return {
            "raised": len(self.records),
            "suppressed_duplicates": len(self.suppressed_duplicates),
            "by_state": by_state,
            "send_enabled": self.send_enabled,
            "chain_approved": self.approved,
        }


# ---------------------------------------------------------------------------
# Routing the two checkpoints
# ---------------------------------------------------------------------------

def route_assignment_report(report: c09.AssignmentCheckReport,
                            engine: EscalationEngine) -> list[Escalation]:
    """Escalations arising from the 09:00 check."""
    out = []
    for r in report.results:
        if r.result == c09.SOURCE_UNAVAILABLE:
            e = engine.raise_for(
                trigger=T_SOURCE_FAILURE, subject_staff_id=r.staff_id,
                reason=f"{r.person}'s task feed could not be read: "
                       f"{r.reason}")
            if e:
                out.append(e)
            continue

        # Only raise a missing assignment when the compliance rule is
        # approved. Otherwise it is recorded in the report and nothing is
        # sent to anyone about a rule that does not exist yet.
        if (r.result == c09.MISSING_ASSIGNMENT
                and report.policy.require_assignment_by_check_time
                and report.policy.approved):
            e = engine.raise_for(
                trigger=T_MISSING_ASSIGNMENT, subject_staff_id=r.staff_id,
                reason=f"{r.person} has no actionable task and no authorised "
                       f"no-task declaration at 09:00")
            if e:
                out.append(e)

        for f in r.findings:
            if f["code"] == c09.C_UNSTRUCTURED:
                e = engine.raise_for(
                    trigger=T_UNSTRUCTURED, subject_staff_id=r.staff_id,
                    task_ref=f.get("bp_ref"),
                    reason=f"{f.get('bp_ref')} for {r.person} is "
                           f"unstructured: {f['detail']}")
                if e:
                    out.append(e)
            elif f["code"] == c09.C_OVERDUE:
                e = engine.raise_for(
                    trigger=T_P0_OVERDUE, subject_staff_id=r.staff_id,
                    task_ref=f.get("bp_ref"),
                    reason=f"{f.get('bp_ref')} for {r.person} is overdue: "
                           f"{f['detail']}")
                if e:
                    out.append(e)
    return out


def route_mywork_snapshot(snapshot, engine: EscalationEngine
                          ) -> list[Escalation]:
    """Escalations arising from the 09:00 check run on the My Work feeds.

    `route_assignment_report` reads a `checks_0900.AssignmentCheckReport`,
    which is the Route A queue's shape. The live 09:00 check produces a
    `checks_0900_mywork.AssignmentSnapshot` instead, so it needs its own
    routing - the same triggers, from the findings that source actually has.

    MISSING_ASSIGNMENT is deliberately absent: the compliance rule that
    would make "no task by 09:00" an escalation is not approved, exactly as
    in `route_assignment_report`.
    """
    out = []
    for r in snapshot.results:
        if r.result == c09m.SOURCE_UNAVAILABLE:
            e = engine.raise_for(
                trigger=T_SOURCE_FAILURE, subject_staff_id=r.staff_id,
                reason=f"{r.employee}'s task feed could not be read: "
                       f"{r.feed_detail or r.reason}")
            if e:
                out.append(e)
            continue
        for f in r.findings:
            code = f.get("code")
            if code == c09m.C_UNSTRUCTURED:
                trigger = T_UNSTRUCTURED
                reason = (f"{f.get('bp_ref')} for {r.employee} is "
                          f"unstructured: {f['detail']}")
            elif code == c09m.C_OVERDUE:
                trigger = T_P0_OVERDUE
                reason = (f"{f.get('bp_ref')} for {r.employee} is overdue: "
                          f"{f['detail']}")
            else:
                continue
            e = engine.raise_for(trigger=trigger, reason=reason,
                                 subject_staff_id=r.staff_id,
                                 task_ref=f.get("bp_ref"))
            if e:
                out.append(e)
    return out


def route_eod_report(report: c15.EodReport,
                     engine: EscalationEngine) -> list[Escalation]:
    """Escalations arising from the 15:00 check."""
    out = []
    for r in report.results:
        if r.decision == c15.D_SOURCE:
            e = engine.raise_for(
                trigger=T_SOURCE_FAILURE, subject_staff_id=r.staff_id,
                reason=f"{r.person}'s task feed was unavailable at the "
                       f"cutoff: {r.reason}")
            if e:
                out.append(e)
            continue

        for o in r.outcomes:
            trigger = reason = None
            if o.category == c15.NO_UPDATE:
                trigger = T_NO_UPDATE
                reason = (f"{o.bp_ref} for {r.person}: no status update by "
                          f"15:00. This is not a finding that no work was "
                          f"done.")
            elif o.category in (c15.PARTIAL, c15.BLOCKED):
                trigger = T_PARTIAL_BLOCKED
                reason = (f"{o.bp_ref} for {r.person}: {o.category} - "
                          f"{o.detail}")
            elif o.category == c15.NOT_DONE:
                trigger = T_NOT_DONE
                reason = f"{o.bp_ref} for {r.person}: not done - {o.detail}"
            elif (o.category == c15.DONE_CLAIMED
                  and o.evidence != c15.EVIDENCE_CHECKED):
                trigger = T_DONE_NO_PROOF
                reason = (f"{o.bp_ref} for {r.person}: done claimed, "
                          f"evidence {o.evidence}. Marked REVIEW REQUIRED; "
                          f"this is a request for proof, not a FAIL.")
            if trigger is None:
                continue
            tier = 1
            if o.priority_code == "P0" and o.category != c15.DONE_CLAIMED:
                trigger = T_P0_OVERDUE
            e = engine.raise_for(trigger=trigger, reason=reason,
                                 subject_staff_id=r.staff_id,
                                 task_ref=o.bp_ref, tier=tier)
            if e:
                out.append(e)
    return out


def acknowledge(rec: Escalation, *, by_staff_id: int,
                at: datetime) -> Escalation:
    rec.acknowledged_at = at.isoformat()
    rec.acknowledged_by = by_staff_id
    rec.state = ACKNOWLEDGED
    return rec


def resolve(rec: Escalation, *, at: datetime, resolution: str) -> Escalation:
    rec.resolved_at = at.isoformat()
    rec.resolution = resolution
    rec.state = RESOLVED
    return rec
