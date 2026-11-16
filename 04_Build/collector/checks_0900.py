"""
The 09:00 Asia/Colombo assignment check (requirements section 8).

Answers one question per team member: *is this person set up to work today?*
It never judges their work - that is the 15:00 check - and it never treats a
quiet feed as a quiet employee.

Nine checks, as specified:

  1 assigned            does the person have any task in scope at all
  2 structured          do their tasks carry title, deliverable, acceptance
                        criteria, priority and deadline
  3 priority defined    is a priority set, and is it one of the approved codes
  4 deadline valid      is there a deadline, is it readable, is it not already
                        in the past at assignment time
  5 correct owner       does every task in their list actually belong to them
  6 actionable          is the task open, not withdrawn, not already closed by
                        the system
  7 overdue unresolved  is an earlier task past its deadline and still open
  8 duplicates          is the same BP reference assigned twice
  9 no-task declaration is there an authorised declaration that this person
                        has no task today

Two rules decide the shape of everything here:

* **"No new task today" is not "no work to do."** A person carrying three
  open tasks from last week is working. The result separates *new today*
  from *open actionable* and never reports the second as a gap.
* **A source failure is not an employee failure.** If the person's feed is
  SOURCE_UNAVAILABLE the result is SOURCE_UNAVAILABLE, which is an incident
  for the technical owner, not a finding against the person.

The compliance rule itself - whether 09:00 means every assignment must
already exist, or only that the check runs then - is Phase 0 question Q6 and
is unanswered. `AssignmentPolicy` carries it explicitly so the code states
its assumption instead of burying it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from . import feed_health as fh
from . import task_queue as tq
from .task_identity import TaskRecord, check_duplicates

# Per-person results
ASSIGNED_OK = "ASSIGNED"
MISSING_ASSIGNMENT = "MISSING_ASSIGNMENT"
UNSTRUCTURED = "UNSTRUCTURED"
SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"
NO_TASK_DECLARED = "NO_TASK_DECLARED"

# Per-check codes, used by the escalation engine and the error tab
C_NO_ASSIGNMENT = "NO_ASSIGNMENT"
C_UNSTRUCTURED = "UNSTRUCTURED_TASK"
C_NO_PRIORITY = "PRIORITY_MISSING"
C_BAD_DEADLINE = "DEADLINE_INVALID"
C_WRONG_OWNER = "WRONG_OWNER"
C_NOT_ACTIONABLE = "NOT_ACTIONABLE"
C_OVERDUE = "OVERDUE_UNRESOLVED"
C_DUPLICATE = "DUPLICATE_ASSIGNMENT"


@dataclass(frozen=True)
class AssignmentPolicy:
    """The compliance rule, stated rather than assumed.

    `require_assignment_by_check_time=True` means a member with no actionable
    task at 09:00 is a MISSING_ASSIGNMENT. False means the check only reports
    the position and raises nothing. Phase 0 Q6 is unanswered, so the default
    is the reporting-only reading: it cannot generate a false accusation
    against a person while the rule is undecided.
    """

    require_assignment_by_check_time: bool = False
    approved_by: str | None = None

    @property
    def approved(self) -> bool:
        return bool(self.approved_by)


@dataclass
class PersonAssignmentResult:
    staff_id: int
    person: str
    result: str
    reason: str
    new_today: int = 0
    #: Open tasks whose assignment time cannot be read. They are NOT counted
    #: in new_today; reported so a zero is never mistaken for "none assigned".
    assigned_at_unknown: int = 0
    open_actionable: int = 0
    open_overdue: int = 0
    structured: int = 0
    unstructured: int = 0
    highest_priority: str | None = None
    next_task_ref: str | None = None
    findings: list[dict] = field(default_factory=list)
    feed_state: str = fh.OK

    def as_row(self) -> dict:
        return {
            "Employee": self.person,
            "Result": self.result,
            "Reason": self.reason,
            "New today": self.new_today,
            "Assignment time unknown": self.assigned_at_unknown,
            "Open actionable": self.open_actionable,
            "Open overdue": self.open_overdue,
            "Structured": self.structured,
            "Unstructured": self.unstructured,
            "Highest priority": self.highest_priority or "",
            "Work on first": self.next_task_ref or "",
            "Feed": self.feed_state,
            "Errors": "; ".join(f["code"] for f in self.findings),
        }


def _finding(code: str, ref: str | None, detail: str) -> dict:
    return {"code": code, "bp_ref": ref, "detail": detail}


def _parse_dt(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _actionable(task: dict) -> bool:
    status = task.get("current_status")
    return status not in (tq.CANCELLED, tq.SYSTEM_CLOSED,
                          tq.VERIFIED_COMPLETED)


def check_person(staff_id: int, tasks: list[dict], cfg: tq.PilotConfig, *,
                 at: datetime, health: fh.FeedHealth,
                 policy: AssignmentPolicy,
                 declarations: dict[int, dict] | None = None,
                 ) -> PersonAssignmentResult:
    """Run the nine checks for one member."""
    name = cfg.name(staff_id)
    findings: list[dict] = []
    declarations = declarations or {}

    # Check 5 first: a task that is not theirs must not count towards any
    # other check for this person.
    own, foreign = [], []
    for t in tasks:
        if t.get("assignee_staff_id") == staff_id:
            own.append(t)
        else:
            foreign.append(t)
    for t in foreign:
        findings.append(_finding(
            C_WRONG_OWNER, t.get("external_bp_ref"),
            f"listed under {name} but assigned to staff "
            f"{t.get('assignee_staff_id')}"))

    # Check 8: duplicates, by identity and never by row position.
    refs = [t.get("external_bp_ref") for t in own if t.get("external_bp_ref")]
    for ref in sorted({r for r in refs if refs.count(r) > 1}):
        findings.append(_finding(
            C_DUPLICATE, ref,
            f"{ref} appears {refs.count(ref)} times in this person's queue"))

    # A feed we could not read means we do not know what they were assigned.
    # Reported as a source incident, never as a missing assignment.
    if health.blocks_green():
        return PersonAssignmentResult(
            staff_id=staff_id, person=name, result=SOURCE_UNAVAILABLE,
            reason=f"the task feed could not be read: {health.detail}. "
                   f"This is a source fault, not a finding about this person.",
            findings=findings, feed_state=health.state)

    actionable = [t for t in own if _actionable(t)]
    # A task is "new today" only if it carries an assignment timestamp that
    # says so. `or at` used to stand in the run time for a missing one, and
    # since that always matches today's date, every task without a timestamp
    # was counted as assigned today. Missing data is never a measurement.
    new_today = [t for t in actionable
                 if (dt := _parse_dt(t.get("assigned_at"))) is not None
                 and dt.date() == at.date()]
    assigned_at_unknown = [t for t in actionable
                           if _parse_dt(t.get("assigned_at")) is None]
    overdue = []
    structured, unstructured = [], []

    for t in actionable:
        ref = t.get("external_bp_ref")

        # Checks 2 and 3: structure and priority.
        missing = tq.structure_errors(t, cfg)
        if missing:
            unstructured.append(t)
            findings.append(_finding(
                C_UNSTRUCTURED, ref,
                f"missing {', '.join(missing)}"))
            if "priority" in missing:
                findings.append(_finding(
                    C_NO_PRIORITY, ref, "no priority is set"))
        else:
            structured.append(t)

        if t.get("priority_code") and cfg.priority(t["priority_code"]) is None:
            findings.append(_finding(
                C_NO_PRIORITY, ref,
                f"priority {t['priority_code']!r} is not an approved code"))

        # Check 4: deadline readable and sane.
        due_raw = t.get("due_at")
        due = _parse_dt(due_raw)
        if due_raw is not None and due is None:
            findings.append(_finding(
                C_BAD_DEADLINE, ref,
                f"deadline {due_raw!r} is not a readable timestamp"))
        assigned = _parse_dt(t.get("assigned_at"))
        if due is not None and assigned is not None and due < assigned:
            findings.append(_finding(
                C_BAD_DEADLINE, ref,
                "deadline is before the time the task was assigned"))

        # Check 7: overdue and still open.
        if due is not None and due < at and _actionable(t):
            overdue.append(t)
            findings.append(_finding(
                C_OVERDUE, ref,
                f"due {due.isoformat()} and still "
                f"{t.get('current_status', 'open')}"))

    # Check 6: a person whose only tasks are closed or withdrawn has nothing
    # to act on, which is a different thing from having none.
    not_actionable = [t for t in own if not _actionable(t)]
    for t in not_actionable:
        findings.append(_finding(
            C_NOT_ACTIONABLE, t.get("external_bp_ref"),
            f"status {t.get('current_status')} - not something the person "
            f"can act on today"))

    ordered = tq.order_queue(actionable, cfg)
    highest = ordered[0].get("priority_code") if ordered else None
    next_ref = ordered[0].get("external_bp_ref") if ordered else None

    base = dict(staff_id=staff_id, person=name, new_today=len(new_today),
                assigned_at_unknown=len(assigned_at_unknown),
                open_actionable=len(actionable), open_overdue=len(overdue),
                structured=len(structured), unstructured=len(unstructured),
                highest_priority=highest, next_task_ref=next_ref,
                findings=findings, feed_state=health.state)

    # Check 9: an authorised no-task declaration.
    decl = declarations.get(staff_id)
    if not actionable and decl:
        auth = tq.resolve_publisher(cfg, decl.get("declared_by_staff_id"))
        if auth.allowed:
            return PersonAssignmentResult(
                result=NO_TASK_DECLARED,
                reason=f"no task today, declared by {auth.publisher.label}: "
                       f"{decl.get('reason', 'no reason given')}", **base)
        findings.append(_finding(
            C_NO_ASSIGNMENT, None,
            f"a no-task declaration exists but is not authorised: "
            f"{auth.reason}"))

    # Check 1, read against the policy.
    if not actionable:
        if policy.require_assignment_by_check_time:
            findings.append(_finding(
                C_NO_ASSIGNMENT, None,
                "no actionable task at the 09:00 check and no authorised "
                "no-task declaration"))
            return PersonAssignmentResult(
                result=MISSING_ASSIGNMENT,
                reason="no actionable task and no authorised no-task "
                       "declaration.", **base)
        return PersonAssignmentResult(
            result=MISSING_ASSIGNMENT,
            reason="no actionable task found at the time of the check. "
                   "Recorded, not raised: the 09:00 compliance rule is not "
                   "approved (Phase 0 Q6).", **base)

    if unstructured:
        return PersonAssignmentResult(
            result=UNSTRUCTURED,
            reason=f"{len(unstructured)} of {len(actionable)} open tasks are "
                   f"missing required fields. "
                   f"{len(new_today)} assigned today; "
                   f"{len(actionable)} open and actionable.", **base)

    # Say so when a count of 0 rests on unreadable timestamps rather than on
    # evidence that nothing was assigned.
    unknown_note = (f" {len(assigned_at_unknown)} open task(s) carry no "
                    f"readable assignment time and are not counted as new."
                    if assigned_at_unknown else "")

    if next_ref:
        reason = (f"{len(new_today)} assigned today; {len(actionable)} open "
                  f"and actionable; {len(overdue)} overdue. "
                  f"Work on {next_ref} first.{unknown_note}")
    else:
        reason = f"{len(actionable)} open and actionable.{unknown_note}"

    return PersonAssignmentResult(result=ASSIGNED_OK, reason=reason, **base)


@dataclass
class AssignmentCheckReport:
    work_date: str
    checked_at: str
    team_id: int
    results: list[PersonAssignmentResult]
    policy: AssignmentPolicy
    incidents: list[dict] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in self.results:
            out[r.result] = out.get(r.result, 0) + 1
        return out

    def totals(self) -> dict[str, int]:
        return {
            "new_today": sum(r.new_today for r in self.results),
            "open_actionable": sum(r.open_actionable for r in self.results),
            "open_overdue": sum(r.open_overdue for r in self.results),
            "missing_assignments": sum(
                1 for r in self.results if r.result == MISSING_ASSIGNMENT),
            "structure_errors": sum(r.unstructured for r in self.results),
        }

    def rows(self) -> list[dict]:
        return [r.as_row() for r in self.results]

    def findings(self) -> list[dict]:
        out = []
        for r in self.results:
            for f in r.findings:
                out.append({**f, "staff_id": r.staff_id, "person": r.person,
                            "checkpoint": "09:00"})
        return out


def run_assignment_check(tasks_by_staff: dict[int, list[dict]],
                         cfg: tq.PilotConfig, *, work_date: str,
                         at: datetime,
                         health: dict[int, fh.FeedHealth],
                         policy: AssignmentPolicy | None = None,
                         declarations: dict[int, dict] | None = None,
                         ) -> AssignmentCheckReport:
    """The whole 09:00 check for the team."""
    policy = policy or AssignmentPolicy()
    results = []
    for staff_id in sorted(cfg.roster):
        results.append(check_person(
            staff_id, tasks_by_staff.get(staff_id, []), cfg, at=at,
            health=health.get(staff_id) or fh.unknown(staff_id),
            policy=policy, declarations=declarations))
    incidents = [
        {"code": "F-10", "staff_id": i.staff_id, "person": i.person,
         "detail": i.detail, "state": i.state}
        for i in fh.incidents(health, cfg.roster)]
    return AssignmentCheckReport(
        work_date=work_date, checked_at=at.isoformat(), team_id=cfg.team_id,
        results=results, policy=policy, incidents=incidents)


def duplicate_findings(tasks: list[TaskRecord]) -> list[dict]:
    """Identity-level duplicates across the whole team."""
    return [d.as_dict() for d in check_duplicates(tasks)]
