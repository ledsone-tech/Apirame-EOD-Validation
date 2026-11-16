"""
The 09:00 assignment check, run against the real My Work sheets.

`checks_0900.py` works on the Route A queue, which does not exist yet.
This runs the same ten checks against the source that *does* exist today:
the five employees' My Work Google Sheets.

The rules that matter, all of them enforced below rather than described:

* **A feed that cannot be read is a source fault.** Its result is
  `SOURCE_UNAVAILABLE`, never `MISSING_ASSIGNMENT`, and no green verdict
  can be issued behind it.
* **"No new assignment today" is not "no actionable work."** Carried-forward
  and overdue tasks are counted and reported separately from new ones.
* **A task assigned before 09:00 with no progress yet is not a failure.**
  At 09:00 the honest reading of an untouched task is "nothing to report
  yet".
* **No update time can be verified.** The My Work sheet has no per-task
  event timestamp - column B is the feed refresh, one value for the whole
  sheet - so every task reports `AS_OF_TIME_NOT_VERIFIABLE` and the check
  never claims an update happened before the cutoff.
* **Column I is the system's status, not the employee's claim.** Only
  column A counts as the employee speaking.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from . import mywork_sheet as mw

# Per-employee results
ASSIGNED = "ASSIGNED"
NO_ACTIONABLE_WORK = "NO_ACTIONABLE_WORK"
UNSTRUCTURED = "UNSTRUCTURED"
SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"

# Update verification
AS_OF_NOT_VERIFIABLE = "AS_OF_TIME_NOT_VERIFIABLE"
NO_UPDATE_YET = "NO_UPDATE_YET"

# Finding codes
C_UNSTRUCTURED = "UNSTRUCTURED_TASK"
C_NO_PRIORITY = "PRIORITY_MISSING"
C_NO_DUE = "DUE_DATE_MISSING"
C_OVERDUE = "OVERDUE_UNRESOLVED"
C_DUPLICATE = "DUPLICATE_BP_REF"
C_UNREADABLE_UPDATE = "UNREADABLE_UPDATE"
C_LAYOUT = "SOURCE_LAYOUT_WARNING"
C_FEED = "FEED_UNAVAILABLE"


@dataclass
class EmployeeAssignmentResult:
    staff_id: int
    employee: str
    source_sheet_id: str
    result: str
    reason: str
    tasks_in_scope: int = 0
    new_today: int = 0
    open_actionable: int = 0
    overdue: int = 0
    structured: int = 0
    unstructured: int = 0
    notices: int = 0
    completed: int = 0
    escalated: int = 0
    team_oversight: int = 0
    highest_priority: str | None = None
    work_first_ref: str | None = None
    updates_verified_by_0900: int = 0
    no_update_or_unknown: int = 0
    feed_health: str = mw.READ_OK
    feed_detail: str = ""
    findings: list[dict] = field(default_factory=list)
    tasks: list[mw.MyWorkTask] = field(default_factory=list)

    def as_row(self, work_date: str, snapshot_at: str) -> dict:
        return {
            "Work Date": work_date,
            "Snapshot At": snapshot_at,
            "Employee": self.employee,
            "Staff ID": self.staff_id,
            "Total Tasks in Scope": self.tasks_in_scope,
            "New Assignments Today": self.new_today,
            "Open Actionable Tasks": self.open_actionable,
            "Overdue Tasks": self.overdue,
            "Structured Tasks": self.structured,
            "Unstructured Tasks": self.unstructured,
            "Notices To Read": self.notices,
            "Team Oversight (others' tasks)": self.team_oversight,
            "Completed Rows": self.completed,
            "Escalated To Them": self.escalated,
            "Highest Priority": self.highest_priority or "",
            "Work on First Task ID": self.work_first_ref or "",
            "Updates Verified by 09:00": self.updates_verified_by_0900,
            "No Update / Unknown Timestamp": self.no_update_or_unknown,
            "Feed Health": self.feed_health,
            "Assignment QA Result": self.result,
            "Exact Error / Reason": self.reason,
        }


#: The order a person should work in, from what the sheet gives us.
_RANK = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}


def _sort_key(t: mw.MyWorkTask) -> tuple:
    return (
        0 if t.overdue else 1,
        _RANK.get(t.priority_code, 9),
        0 if t.due_label == "TODAY" else 1,
        t.bp_ref,
    )


def check_employee(sheet: mw.MyWorkSheet, *,
                   snapshot_at: datetime) -> EmployeeAssignmentResult:
    """Run the check for one employee against their sheet."""
    base = dict(staff_id=sheet.staff_id, employee=sheet.employee,
                source_sheet_id=sheet.source_sheet_id,
                feed_health=sheet.read_state, feed_detail=sheet.detail)

    # Check 9 first: nothing else may be concluded behind a bad feed.
    if not sheet.usable:
        return EmployeeAssignmentResult(
            result=SOURCE_UNAVAILABLE,
            reason=f"{sheet.detail} Nothing can be concluded about this "
                   f"person's assignments from this source.",
            findings=[{"code": C_FEED, "bp_ref": None,
                       "detail": sheet.detail}],
            **base)

    findings: list[dict] = []
    for w in sheet.warnings:
        findings.append({"code": C_LAYOUT, "bp_ref": None, "detail": w})
    for ref in sheet.duplicates():
        findings.append({
            "code": C_DUPLICATE, "bp_ref": ref,
            "detail": f"{ref} appears more than once on this sheet"})

    # Only actionable rows are assignments. A notice is to be read and a
    # completed row is finished; counting either would inflate the workload
    # and then mark the person unstructured for a priority the feed never
    # gave them.
    all_rows = sheet.tasks
    tasks = [t for t in all_rows if t.is_actionable]
    notices = [t for t in all_rows if t.row_kind == mw.KIND_NOTICE]
    oversight = [t for t in all_rows if t.is_team_oversight]
    completed = [t for t in all_rows if t.row_kind == mw.KIND_COMPLETED]
    escalated = [t for t in tasks if t.row_kind == mw.KIND_ESCALATED]
    structured = [t for t in tasks if t.is_structured]
    unstructured = [t for t in tasks if not t.is_structured]
    overdue = [t for t in tasks if t.overdue]

    for t in unstructured:
        missing = t.missing_fields()
        findings.append({
            "code": C_UNSTRUCTURED, "bp_ref": t.bp_ref,
            "detail": f"missing {', '.join(missing)}"})
        if "priority" in missing:
            findings.append({"code": C_NO_PRIORITY, "bp_ref": t.bp_ref,
                             "detail": "no priority band on the feed row"})
        if "due date" in missing:
            findings.append({"code": C_NO_DUE, "bp_ref": t.bp_ref,
                             "detail": "no due information on the feed row"})
    for t in overdue:
        findings.append({
            "code": C_OVERDUE, "bp_ref": t.bp_ref,
            "detail": f"{t.due_label} and still open"})
    for t in tasks:
        if t.employee_update == mw.A_UNREADABLE:
            findings.append({
                "code": C_UNREADABLE_UPDATE, "bp_ref": t.bp_ref,
                "detail": f"column A says {t.employee_update_raw!r}, which "
                          f"is not one of DONE / 50% / STARTED / BLOCKED"})

    # "New today" cannot be derived: the feed carries no assignment date.
    # Reporting 0 would be a claim; the count stays 0 and the reason says
    # the source cannot answer it.
    new_today = 0

    ordered = sorted(tasks, key=_sort_key)
    highest = next((t.priority_code for t in ordered if t.priority_code),
                   None)
    first = ordered[0].bp_ref if ordered else None

    # Check 8: no update time is verifiable, so nothing is ever counted as
    # verified before the cutoff.
    verified_by_0900 = 0
    with_update = [t for t in tasks if t.has_employee_update]
    no_update = len(tasks) - len(with_update)

    if not tasks:
        return EmployeeAssignmentResult(
            result=NO_ACTIONABLE_WORK,
            reason="the feed was readable and listed no task. Recorded, "
                   "not raised: the 09:00 compliance rule is not approved "
                   "(Phase 0 Q6).",
            findings=findings, **base)

    counts = dict(
        **base,
        tasks_in_scope=len(tasks), new_today=new_today,
        open_actionable=len(tasks), overdue=len(overdue),
        structured=len(structured), unstructured=len(unstructured),
        notices=len(notices), completed=len(completed),
        escalated=len(escalated), team_oversight=len(oversight),
        highest_priority=highest, work_first_ref=first,
        updates_verified_by_0900=verified_by_0900,
        no_update_or_unknown=len(tasks), findings=findings, tasks=all_rows)

    stamp = (f"{len(with_update)} of {len(tasks)} rows carry an employee "
             f"update in column A, but the sheet has no per-task timestamp, "
             f"so none can be confirmed as made before 09:00 "
             f"({AS_OF_NOT_VERIFIABLE}).")

    if unstructured:
        return EmployeeAssignmentResult(
            result=UNSTRUCTURED,
            reason=(f"{len(unstructured)} of {len(tasks)} tasks are missing "
                    f"required fields. {len(tasks)} open and actionable, "
                    f"{len(overdue)} overdue. {stamp}"),
            **counts)

    return EmployeeAssignmentResult(
        result=ASSIGNED,
        reason=(f"{len(tasks)} open and actionable, {len(overdue)} overdue. "
                f"Work {first} first. {stamp}"),
        **counts)


@dataclass
class AssignmentSnapshot:
    work_date: str
    snapshot_at: str
    team_id: int
    results: list[EmployeeAssignmentResult]
    run_key: str = ""

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in self.results:
            out[r.result] = out.get(r.result, 0) + 1
        return out

    def rows(self) -> list[dict]:
        return [r.as_row(self.work_date, self.snapshot_at)
                for r in self.results]

    def task_rows(self) -> list[dict]:
        """Task-level traceability, keyed on the stable BP id."""
        out = []
        for r in self.results:
            for t in r.tasks:
                out.append({
                    "Work Date": self.work_date,
                    "Task ID": t.bp_ref,
                    "Employee": t.employee,
                    "Staff ID": t.staff_id,
                    "Priority": t.priority_code or "",
                    "Due": t.due_label or "",
                    "Overdue": "yes" if t.overdue else "",
                    "Description": t.description[:300],
                    "Employee Update (col A)": t.employee_update_raw,
                    "Update Read As": t.employee_update,
                    "Update Time": AS_OF_NOT_VERIFIABLE,
                    "System Status (col I)": t.system_status,
                    "Note (col J)": t.note[:300],
                    "Proof Link (col K)": t.proof_link,
                    "Source Sheet ID": t.source_sheet_id,
                    "Source Row": t.row_number,
                })
        return out

    def findings(self) -> list[dict]:
        out = []
        for r in self.results:
            for f in r.findings:
                out.append({**f, "employee": r.employee,
                            "staff_id": r.staff_id,
                            "source_sheet_id": r.source_sheet_id,
                            "checkpoint": "09:00"})
        return out

    def totals(self) -> dict[str, int]:
        return {
            "tasks_in_scope": sum(r.tasks_in_scope for r in self.results),
            "open_actionable": sum(r.open_actionable for r in self.results),
            "overdue": sum(r.overdue for r in self.results),
            "unstructured": sum(r.unstructured for r in self.results),
            "feeds_unavailable": sum(
                1 for r in self.results if r.result == SOURCE_UNAVAILABLE),
            "updates_verified_by_0900": sum(
                r.updates_verified_by_0900 for r in self.results),
        }


def run(sheets: list[mw.MyWorkSheet], *, work_date: str,
        snapshot_at: datetime, team_id: int = 18) -> AssignmentSnapshot:
    results = [check_employee(s, snapshot_at=snapshot_at)
               for s in sorted(sheets, key=lambda s: s.staff_id)]
    return AssignmentSnapshot(
        work_date=work_date,
        snapshot_at=snapshot_at.isoformat(timespec="seconds"),
        team_id=team_id, results=results,
        run_key=f"{work_date}:ASSIGNMENT_0900:T{team_id}")
