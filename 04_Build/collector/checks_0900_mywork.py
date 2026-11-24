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

from . import assignment_facts as af
from . import mywork_sheet as mw

#: What `Snapshot Basis` says when the reading was NOT taken at the
#: cutoff. A 10:46 rebuild of the 09:00 report is a reconstruction, and
#: the brief forbids presenting one as a checkpoint observation - so the
#: distinction is a column value, not a footnote somebody may not read.
AT_CUTOFF = "AT_CUTOFF"
NOT_A_SNAPSHOT = "RETROSPECTIVE_NOT_A_CHECKPOINT_SNAPSHOT"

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
    new_before_0900: int = 0
    new_after_0900: int = 0
    held_by_gate_today: int = 0
    assignment_verification: str = af.NOT_VERIFIABLE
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
    #: Queue tasks confirmed published AND delivered by the cutoff, from
    #: `assignment_facts`. Drafts have no post, so they cannot appear.
    queue_published_by_0900: int = 0
    #: Published by the queue but refused by the gate. Kept so a zero
    #: above can be explained as a delivery fault, not "nothing sent".
    queue_held_today: int = 0
    feed_health: str = mw.READ_OK
    feed_detail: str = ""
    findings: list[dict] = field(default_factory=list)
    tasks: list[mw.MyWorkTask] = field(default_factory=list)

    @property
    def simple_answer(self) -> str:
        """One glanceable verdict: was this person given work by 09:00?"""
        if self.result == SOURCE_UNAVAILABLE:
            if (self.assignment_verification == af.VERIFIED
                    and self.new_today > 0):
                return f"TASK GIVEN BUT UNSEEN ({self.new_today})"
            return "CANNOT CHECK - feed down"
        if self.assignment_verification != af.VERIFIED:
            return "NOT CHECKED - no assignment record"
        if self.new_before_0900 > 0:
            return f"NEW TASK BY 09:00 ({self.new_before_0900})"
        if self.open_actionable > 0:
            return "NO NEW TASK - has older work"
        return "NO TASK AT ALL"

    @property
    def plain_english(self) -> str:
        """One sentence a manager can act on without training."""
        if self.result == SOURCE_UNAVAILABLE:
            # The database may still know they were given work. Saying so
            # is the whole point: a person with a new task they cannot see
            # is the worst case, and the feed alone would never show it.
            if (self.assignment_verification == af.VERIFIED
                    and self.new_today > 0):
                return (f"{self.employee} was given {self.new_today} new "
                        f"task{'s' if self.new_today != 1 else ''} today "
                        f"but CANNOT SEE "
                        f"{'them' if self.new_today != 1 else 'it'}: the "
                        f"feed is down. Fix the feed first.")
            return (f"{self.employee}'s task feed could not be read, so the "
                    f"sheet cannot show what they were given. Fix the feed, "
                    f"not the person.")
        if self.assignment_verification != af.VERIFIED:
            return (f"The sheet does not record when a task was assigned, "
                    f"so this was not checked. Supply the database counts "
                    f"to answer it.")
        bits = []
        if self.new_before_0900:
            bits.append(f"{self.new_before_0900} new task"
                        f"{'s' if self.new_before_0900 != 1 else ''} "
                        f"given before 09:00")
        if self.new_after_0900:
            bits.append(f"{self.new_after_0900} more arrived after 09:00")
        if not self.new_today:
            bits.append("no new task today")
        bits.append(f"{self.open_actionable} open "
                    f"({self.overdue} overdue)")
        if self.held_by_gate_today:
            bits.append(f"{self.held_by_gate_today} new task"
                        f"{'s' if self.held_by_gate_today != 1 else ''} "
                        f"blocked before reaching them")
        return "; ".join(bits) + "."

    @property
    def given_by_9am(self) -> str:
        """YES / NO / CAN'T CHECK. The only question the tab answers."""
        if self.assignment_verification != af.VERIFIED:
            return "NOT CHECKED"
        if self.new_before_0900 > 0:
            return "YES"
        if self.result == SOURCE_UNAVAILABLE and self.new_today > 0:
            return "YES"
        return "NO"

    @property
    def short_note(self) -> str:
        """One short line, only when it changes what someone should do."""
        if self.assignment_verification != af.VERIFIED:
            return ("no assignment record was supplied, so this was not "
                    "checked")
        if self.result == SOURCE_UNAVAILABLE:
            if self.new_today > 0:
                return (f"but cannot see it - feed is down. Fix the feed "
                        f"first.")
            return "feed is down, so nothing could be read. Fix the feed."
        if self.new_before_0900 > 0:
            return ""
        bits = []
        if self.open_actionable:
            bits.append(f"{self.open_actionable} older task"
                        f"{'s' if self.open_actionable != 1 else ''} still "
                        f"open")
        if self.held_by_gate_today:
            bits.append(f"{self.held_by_gate_today} new task"
                        f"{'s' if self.held_by_gate_today != 1 else ''} "
                        f"blocked before reaching them")
        return "; ".join(bits)

    @property
    def my_work_assigned_by_0900(self) -> str:
        """YES / NO / NOT_VERIFIABLE, on verified assignment evidence.

        NOT_VERIFIABLE is not a hedge. The sheet alone does not record
        WHEN a task was assigned, so without the database counts the
        question cannot be answered, and answering NO would read as "this
        person was given nothing" - a statement about them rather than
        about the evidence.
        """
        if self.assignment_verification != af.VERIFIED:
            return af.NOT_VERIFIABLE
        return "YES" if self.my_work_count_value > 0 else "NO"

    @property
    def my_work_count_value(self) -> int:
        """My Work tasks assigned BY THE 09:00 CUTOFF.

        Stated explicitly because this column's meaning was previously
        ambiguous and is NOT the same as its neighbours:

            Total Tasks in Scope   everything open on the sheet, any age
            New Assignments Today  new on this work date, before OR after
            My Work Count          new AND before the cutoff  <- this one

        It reads `new_before_0900`, so it answers exactly the question
        the column beside it asks. A task that arrived at 09:27 is in
        `New Assignments Today` and NOT here, which is the distinction
        the 09:00 checkpoint exists to make.
        """
        return self.new_before_0900

    @property
    def central_queue_published_by_0900(self) -> str:
        """YES / NO / NOT_VERIFIABLE, on actual publication records."""
        if self.assignment_verification != af.VERIFIED:
            return af.NOT_VERIFIABLE
        return "YES" if self.queue_published_by_0900 > 0 else "NO"

    def as_row(self, work_date: str, snapshot_at: str,
               read_at: str | None = None,
               snapshot_basis: str = "") -> dict:
        """The 09:00 tab: the seventeen approved columns, in order.

        `Snapshot At` is the moment the feeds were actually READ, not the
        09:00 cutoff. A report rebuilt at 10:46 says 10:46, so nobody can
        mistake a reconstruction for a 09:00 observation. The cutoff is in
        the tab banner, and on the detail tab as `Cutoff At`.

        Three columns were removed from this tab: `Completed Rows`,
        `Escalated To Them` and `Updates Verified by 09:00`. All three
        describe what the employee DID, and this checkpoint verifies what
        they were GIVEN - completion belongs to the 15:00 report. The
        values still exist on the detail tab via `as_detail_row`, which is
        deliberately unchanged, so nothing is lost.

        Four were added, naming the two REAL assignment sources. The PH
        Dashboard Daily Task Register is not among them: it holds
        end-of-day summaries, and a missing summary is never a 09:00
        assignment failure.
        """
        return {
            "Work Date": work_date,
            "Snapshot At": read_at or snapshot_at,
            "Employee": self.employee,
            "Staff ID": self.staff_id,
            "Total Tasks in Scope": self.tasks_in_scope,
            "New Assignments Today": (
                self.new_today
                if self.assignment_verification == af.VERIFIED
                else af.NOT_VERIFIABLE),
            "Open Actionable Tasks": self.open_actionable,
            "Overdue Tasks": self.overdue,
            "Highest Priority": self.highest_priority or "",
            "Work on First Task ID": self.work_first_ref or "",
            "My Work - Assigned by 09:00": self.my_work_assigned_by_0900,
            "My Work Count": (
                self.my_work_count_value
                if self.assignment_verification == af.VERIFIED
                else af.NOT_VERIFIABLE),
            "Central Queue - Published by 09:00":
                self.central_queue_published_by_0900,
            "Central Queue Count": (
                self.queue_published_by_0900
                if self.assignment_verification == af.VERIFIED
                else af.NOT_VERIFIABLE),
            "Feed Health": self.feed_health,
            "Assignment QA Result": self.result,
            "Snapshot Basis": snapshot_basis or NOT_A_SNAPSHOT,
        }

    def as_detail_row(self, work_date: str, snapshot_at: str) -> dict:
        """Everything else, on its own tab for whoever needs it."""
        return {
            "Work Date": work_date,
            "Employee": self.employee,
            "9am Check": self.simple_answer,
            "What It Means": self.plain_english,
            "New By 09:00": self.new_before_0900,
            "New After 09:00": self.new_after_0900,
            "Open Tasks": self.open_actionable,
            "Overdue": self.overdue,
            "Needs Fixing": self.unstructured,
            "Feed": self.feed_health,
            # The value here is the 09:00 CUTOFF, not the moment the feeds
            # were read. Calling it "Snapshot At" invited a reader to treat a
            # report built later in the day as a 09:00 observation. The read
            # time is in the tab banner.
            "Cutoff At": snapshot_at,
            "Staff ID": self.staff_id,
            "Total Tasks in Scope": self.tasks_in_scope,
            "New Assignments Today": (
                self.new_today
                if self.assignment_verification == af.VERIFIED
                else af.NOT_VERIFIABLE),
            "Blocked Before Delivery": self.held_by_gate_today,
            "Assignment Evidence": self.assignment_verification,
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


def check_employee(sheet: mw.MyWorkSheet, *, snapshot_at: datetime,
                   assignment_facts: dict | None = None
                   ) -> EmployeeAssignmentResult:
    """Run the check for one employee against their sheet."""
    base = dict(staff_id=sheet.staff_id, employee=sheet.employee,
                source_sheet_id=sheet.source_sheet_id,
                feed_health=sheet.read_state, feed_detail=sheet.detail)

    # The assignment counts come from the database and are independent of
    # the feed, so they are read before the feed is judged. A person whose
    # feed is down may still have been given work today, and that is the
    # one case nobody must miss.
    facts = af.facts_for(assignment_facts or {}, sheet.staff_id)
    fact_fields = dict(
        new_today=facts.new_today,
        new_before_0900=facts.new_before_0900,
        new_after_0900=facts.new_after_0900,
        held_by_gate_today=facts.held_by_gate_today,
        # Queue counts ride with the other database facts on purpose:
        # they are independent of the My Work FEED, so a person whose
        # sheet cannot be read may still be shown to have been given
        # queue work today. That is the case nobody must miss.
        queue_published_by_0900=facts.queue_published_before_cutoff,
        queue_held_today=facts.queue_held_today,
        assignment_verification=facts.verification)

    # Check 9: nothing about the person's own reporting may be concluded
    # behind a bad feed - but what they were GIVEN is still reportable.
    if not sheet.usable:
        unseen = (facts.verification == af.VERIFIED and facts.new_today > 0)
        return EmployeeAssignmentResult(
            result=SOURCE_UNAVAILABLE,
            reason=(f"{sheet.detail} The database shows "
                    f"{facts.new_today} new task(s) today, which this "
                    f"person cannot currently see."
                    if unseen else
                    f"{sheet.detail} Nothing can be concluded about this "
                    f"person's assignments from this source."),
            findings=([{"code": C_FEED, "bp_ref": None,
                        "detail": sheet.detail}]
                      + ([{"code": "ASSIGNED_BUT_UNSEEN", "bp_ref": None,
                           "detail": f"{facts.new_today} task(s) assigned "
                                     f"today are invisible to this person "
                                     f"while the feed is down"}]
                         if unseen else [])),
            **fact_fields, **base)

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
            reason=(f"the feed was readable and listed no task of this "
                    f"person's own"
                    + (f" ({len(oversight)} row(s) belong to their team "
                       f"members, {len(notices)} are notices)"
                       if (oversight or notices) else "")
                    + ". Recorded, not raised: the 09:00 compliance rule "
                      "is not approved (Phase 0 Q6)."),
            notices=len(notices), completed=len(completed),
            team_oversight=len(oversight),
            findings=findings, **fact_fields, **base)

    counts = dict(
        **base,
        **fact_fields,
        tasks_in_scope=len(tasks),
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
    snapshot_at: str          #: the 09:00 cutoff this report is pinned to
    team_id: int
    results: list[EmployeeAssignmentResult]
    run_key: str = ""
    #: When the feeds were actually read. Equal to the cutoff for a run that
    #: happens at 09:00; later for anything rebuilt afterwards. The `Snapshot
    #: At` column shows this, never the cutoff.
    read_at: str = ""

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in self.results:
            out[r.result] = out.get(r.result, 0) + 1
        return out

    @property
    def snapshot_basis(self) -> str:
        """Was this read AT the cutoff, or rebuilt afterwards?

        Derived, never passed in, so a caller cannot label a 10:46
        reconstruction `AT_CUTOFF` by supplying the wrong string. The
        comparison is on the stored values themselves: `read_at` equal to
        the cutoff (or absent, which means the run happened at it) is a
        checkpoint; anything later is a reconstruction.
        """
        if not self.read_at or self.read_at == self.snapshot_at:
            return AT_CUTOFF
        return AT_CUTOFF if self.read_at <= self.snapshot_at \
            else NOT_A_SNAPSHOT

    def rows(self) -> list[dict]:
        """The 09:00 tab: one line per person, one question answered."""
        return [r.as_row(self.work_date, self.snapshot_at,
                         self.read_at or self.snapshot_at,
                         snapshot_basis=self.snapshot_basis)
                for r in self.results]

    def detail_rows(self) -> list[dict]:
        """Everything the short tab leaves out."""
        return [r.as_detail_row(self.work_date, self.snapshot_at)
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
        snapshot_at: datetime, team_id: int = 18,
        assignment_facts: dict | None = None,
        read_at: datetime | None = None) -> AssignmentSnapshot:
    """`snapshot_at` is the 09:00 cutoff. `read_at` is when the feeds were
    actually read; it defaults to the cutoff, which is correct only for a run
    that happens at 09:00."""
    results = [check_employee(s, snapshot_at=snapshot_at,
                              assignment_facts=assignment_facts)
               for s in sorted(sheets, key=lambda s: s.staff_id)]
    return AssignmentSnapshot(
        work_date=work_date,
        snapshot_at=snapshot_at.isoformat(timespec="seconds"),
        team_id=team_id, results=results,
        run_key=f"{work_date}:ASSIGNMENT_0900:T{team_id}",
        read_at=(read_at or snapshot_at).isoformat(timespec="seconds"))
