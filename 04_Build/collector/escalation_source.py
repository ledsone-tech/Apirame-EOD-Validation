"""Escalations that say which source raised them, and never duplicate.

Why the source has to be on the row
-----------------------------------
The three sources fail in ways that need different people. A My Work
task with no update by 15:00 is a question for the employee. A queue
task that was drafted and never published, or published and never
delivered, is a question for the **publisher or the system** - and
raising it against the employee would blame them for somebody else's
failure. A missing daily registration is a third thing again.

So every row carries `Source`, and the full row is tinted by it:

    MY_WORK            light pink    #FCE4EC
    PH_DAILY_REGISTER  light purple  #EDE7F6
    CENTRAL_TASK_QUEUE light blue    #E3F2FD

The colour is a *label*, not logic. `collector.evidence` decides what is
true; this only decides what it looks like. Nothing reads a colour back.

The duplicate rule
------------------
Reruns are normal: a retry after a 429, a `--only` refresh, a recovery
run. So the row's identity is a **stable key** built from the facts, not
from the clock:

    <work date>:<source>:<staff id>:<escalation type>:<source reference>

Same problem on the same day for the same person is the same escalation,
however many times a checkpoint runs. `merge` updates such a row in
place and leaves `Detected At` as the FIRST time it was seen - because
when a problem started matters more than when it was last noticed.

History is never cleared. A new work date appends; it does not replace.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from . import source_reconcile as sr

# -- escalation types, per source ------------------------------------------

#: My Work
NO_UPDATE_BY_CUTOFF = "NO_UPDATE_BY_CUTOFF"
OVERDUE_NOT_COMPLETE = "OVERDUE_NOT_COMPLETE"
CLAIMED_DONE_NO_PROOF = "CLAIMED_DONE_NO_PROOF"

#: Central Task Queue — these are SYSTEM/PUBLISHER failures
QUEUE_DRAFT_NEVER_PUBLISHED = "QUEUE_DRAFT_NEVER_PUBLISHED"
QUEUE_PUBLISH_FAILED = "QUEUE_PUBLISH_FAILED"
QUEUE_DELIVERY_FAILED = "QUEUE_DELIVERY_FAILED"
QUEUE_UNAUTHORISED_PUBLISH = "QUEUE_UNAUTHORISED_PUBLISH"

#: PH Daily Register
REGISTRATION_MISSING = "REGISTRATION_MISSING"
REGISTRATION_LATE = "REGISTRATION_LATE"
REGISTRATION_NO_PROOF = "REGISTRATION_NO_PROOF"

#: Who a type is about. The distinction the brief insists on: an
#: employee must not be escalated for a publisher's or a system's
#: failure.
ABOUT_EMPLOYEE = "EMPLOYEE"
ABOUT_SYSTEM = "SYSTEM_OR_PUBLISHER"

TYPE_OWNER = {
    NO_UPDATE_BY_CUTOFF: ABOUT_EMPLOYEE,
    OVERDUE_NOT_COMPLETE: ABOUT_EMPLOYEE,
    CLAIMED_DONE_NO_PROOF: ABOUT_EMPLOYEE,
    QUEUE_DRAFT_NEVER_PUBLISHED: ABOUT_SYSTEM,
    QUEUE_PUBLISH_FAILED: ABOUT_SYSTEM,
    QUEUE_DELIVERY_FAILED: ABOUT_SYSTEM,
    QUEUE_UNAUTHORISED_PUBLISH: ABOUT_SYSTEM,
    REGISTRATION_MISSING: ABOUT_EMPLOYEE,
    REGISTRATION_LATE: ABOUT_EMPLOYEE,
    REGISTRATION_NO_PROOF: ABOUT_EMPLOYEE,
}

OPEN = "OPEN"
RESOLVED = "RESOLVED"

#: The columns, appended to what Escalation History already has so the
#: existing rows keep their meaning and position.
HEADERS = (
    "Escalation ID", "Work Date", "Source", "Source Task Reference",
    "Employee", "Staff ID", "Escalation Type", "About", "Reason",
    "Checkpoint", "Detected At", "Status", "Resolution", "Source Health",
)


@dataclass
class Escalation:
    work_date: str
    source: str
    staff_id: int | None
    escalation_type: str
    source_reference: str
    employee: str = ""
    reason: str = ""
    checkpoint: str = ""
    detected_at: str = ""
    status: str = OPEN
    resolution: str = ""
    source_health: str = "OK"

    @property
    def key(self) -> str:
        """Stable across reruns. Carries no timestamp, on purpose."""
        return (f"{self.work_date}:{self.source}:"
                f"{self.staff_id if self.staff_id is not None else 'NA'}:"
                f"{self.escalation_type}:{self.source_reference or 'NONE'}")

    @property
    def about(self) -> str:
        return TYPE_OWNER.get(self.escalation_type, ABOUT_EMPLOYEE)

    @property
    def colour(self) -> str:
        return sr.SOURCE_COLOURS[self.source]

    def as_row(self) -> list:
        return [self.key, self.work_date, self.source,
                self.source_reference, self.employee,
                self.staff_id if self.staff_id is not None
                else "NOT_VERIFIABLE",
                self.escalation_type, self.about, self.reason,
                self.checkpoint, self.detected_at, self.status,
                self.resolution, self.source_health]


@dataclass
class History:
    """The tab's rows, keyed so a rerun updates instead of appending."""

    rows: dict = field(default_factory=dict)
    appended: list = field(default_factory=list)
    updated: list = field(default_factory=list)

    @classmethod
    def from_rows(cls, existing: list[list] | None) -> "History":
        """Read what the tab already holds.

        **None means the tab could not be read**, and that is not an
        empty history. Merging into an empty history would re-append
        every open escalation and double the tab, so a failed read
        raises rather than quietly starting again.
        """
        if existing is None:
            raise ValueError(
                "the Escalation History tab could not be read. Refusing "
                "to merge into an empty history: every open escalation "
                "would be appended a second time.")
        out: dict[str, list] = {}
        for row in existing:
            if not row or not str(row[0]).strip():
                continue
            out[str(row[0]).strip()] = list(row)
        return cls(rows=out)

    def merge(self, escalations: list[Escalation]) -> None:
        """Upsert by stable key. `Detected At` keeps its first value."""
        for esc in escalations:
            existing = self.rows.get(esc.key)
            row = esc.as_row()
            if existing is None:
                self.rows[esc.key] = row
                self.appended.append(esc.key)
                continue
            # Keep the ORIGINAL Detected At: when a problem started is
            # worth more than when it was last noticed.
            first_seen = existing[10] if len(existing) > 10 else ""
            if str(first_seen).strip():
                row[10] = first_seen
            if row != existing:
                self.rows[esc.key] = row
                self.updated.append(esc.key)

    def all_rows(self) -> list[list]:
        """Newest work date first, which is how the lead reads it."""
        return sorted(self.rows.values(),
                      key=lambda r: (str(r[1]), str(r[2]), str(r[0])),
                      reverse=True)

    def colours(self) -> list[tuple[int, str]]:
        """`(row index within all_rows(), colour)` for the full-row tint."""
        out = []
        for i, row in enumerate(self.all_rows()):
            source = str(row[2]) if len(row) > 2 else ""
            if source in sr.SOURCE_COLOURS:
                out.append((i, sr.SOURCE_COLOURS[source]))
        return out


# ---------------------------------------------------------------------------
# The rules
# ---------------------------------------------------------------------------

def from_my_work(*, work_date: str, staff_id: int | None, employee: str,
                 task_key: str, assessment, overdue: bool,
                 detected_at: str, checkpoint: str,
                 feed_ok: bool = True) -> list[Escalation]:
    """My Work escalations. None at all when the feed failed."""
    from . import evidence as ev
    if not feed_ok:
        return []                 # a source fault is not an escalation
    out = []
    common = dict(work_date=work_date, source=sr.MY_WORK,
                  staff_id=staff_id, employee=employee,
                  source_reference=task_key, checkpoint=checkpoint,
                  detected_at=detected_at)
    if assessment.state == ev.NO_UPDATE:
        out.append(Escalation(
            escalation_type=NO_UPDATE_BY_CUTOFF,
            reason=f"no employee update on {task_key} by the {checkpoint} "
                   f"cutoff", **common))
    if overdue and assessment.state not in (
            ev.VERIFIED_COMPLETED, ev.SYSTEM_CLOSED):
        out.append(Escalation(
            escalation_type=OVERDUE_NOT_COMPLETE,
            reason=f"{task_key} is past its deadline and not verified "
                   f"complete (state {assessment.state})", **common))
    if assessment.claimed and assessment.proof == ev.PROOF_NONE:
        out.append(Escalation(
            escalation_type=CLAIMED_DONE_NO_PROOF,
            reason=f"{task_key} is claimed done with no proof link",
            **common))
    return out


def from_queue(*, work_date: str, staff_id: int | None, employee: str,
               task, detected_at: str, checkpoint: str) -> list[Escalation]:
    """Queue escalations, which are about the SYSTEM, not the employee.

    A draft nobody published and a BP the board never received are both
    failures of the publishing path. The employee has not been given
    the work, so there is nothing for them to have failed to do.
    """
    common = dict(work_date=work_date, source=sr.CENTRAL_TASK_QUEUE,
                  staff_id=staff_id, employee=employee,
                  checkpoint=checkpoint, detected_at=detected_at)
    if task.reconciliation == sr.QUEUE_DRAFT_ONLY:
        return [Escalation(
            escalation_type=QUEUE_DRAFT_NEVER_PUBLISHED,
            source_reference=task.queue_task_id or task.key,
            reason=(f"{task.queue_task_id or task.key} sits in the queue "
                    f"with no confirmed BP reference. The employee has "
                    f"NOT been given this task, so this is for the "
                    f"publisher, not for them."), **common)]
    if task.reconciliation == sr.QUEUE_BP_NOT_ON_BOARD:
        return [Escalation(
            escalation_type=QUEUE_DELIVERY_FAILED,
            source_reference=task.bp_ref or task.key,
            reason=(f"the queue holds {task.bp_ref} but the board reading "
                    f"does not: either the feed has not rendered it or "
                    f"the gate held it and the employee never saw it"),
            **common)]
    return []


def from_register(*, work_date: str, staff_id: int | None, employee: str,
                  register, cutoff_label: str, detected_at: str,
                  checkpoint: str,
                  registration_required: bool = False) -> list[Escalation]:
    """Register escalations.

    `registration_required` defaults **False**. Whether a daily
    registration is mandatory, and on which days, is a policy nobody
    has approved - so a missing one is recorded as a fact and is not
    escalated until it is. At 09:00 it is not even a fact worth noting:
    the register is an end-of-day workflow.
    """
    from . import ph_daily_register as phdr
    if register is None or register.health != phdr.HEALTH_OK:
        return []                 # a source fault is not an escalation

    out = []
    common = dict(work_date=work_date, source=sr.PH_DAILY_REGISTER,
                  staff_id=staff_id, employee=employee,
                  checkpoint=checkpoint, detected_at=detected_at,
                  source_health=register.health)

    if not register.tasks:
        if registration_required and checkpoint != "0900":
            out.append(Escalation(
                escalation_type=REGISTRATION_MISSING,
                source_reference="NONE",
                reason=(f"no daily registration by {cutoff_label}"),
                **common))
        return out

    if register.late_tasks:
        first = register.first_submitted
        out.append(Escalation(
            escalation_type=REGISTRATION_LATE,
            source_reference=f"PHDR-{register.tasks[0].register_row_id}",
            reason=(f"{register.late_tasks} of {register.task_count} "
                    f"register row(s) filed after {cutoff_label}; first "
                    f"submission {first}. Late filing is a statement "
                    f"about the clock and is not evidence the work was "
                    f"not done."), **common))

    no_proof = [t for t in register.tasks
                if t.assessment and t.assessment.claimed
                and t.assessment.proof == "NO_PROOF"]
    if no_proof:
        out.append(Escalation(
            escalation_type=REGISTRATION_NO_PROOF,
            source_reference=f"PHDR-{no_proof[0].register_row_id}",
            reason=(f"{len(no_proof)} register row(s) claim Done with no "
                    f"proof URL. Proof presence is not proof content: "
                    f"nothing here has been inspected."), **common))
    return out


def legend_rows() -> list[list]:
    """The legend the tab carries, explaining the three colours."""
    return [
        [sr.SOURCE_LEGEND],
        ["MY_WORK = a task assigned on the employee's My Work sheet; "
         "escalations are about the employee."],
        ["CENTRAL_TASK_QUEUE = a task a lead typed; escalations are "
         "about the publisher or the system, never the employee."],
        ["PH_DAILY_REGISTER = work the employee self-reported on the PH "
         "Dashboard; a registration is not an assignment."],
    ]
