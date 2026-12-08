"""What each column means, and - more importantly - what it does not mean.

Pure Python: no Django, no database, no clock. Every rule below is therefore
testable on its own, which is the point, because the rules are the risky part
of this module and the plumbing is not.

The column semantics were read off the source view's own definition
(`staging_ai.v_eod_task_alignment`) on 2026-12-08, not inferred from the
column names. They do not say what the names suggest:

``tasks_allocated``
    The **open backlog carried into that day** - every task still open and
    countable, plus any closed that day with a proof event. It is *not* work
    newly assigned that day. A person with 17 here has 17 open items, most of
    them from previous days.
``not_updated``
    An open task with **no board event logged that day**. It is *not* "never
    touched" and it is *not* "nothing was done": it means no event reached
    the board by the time the snapshot was taken, which is ~15:10 Asia/
    Colombo. So it reads as *daily update discipline against an open backlog*.
``completed_with_proof`` / ``done_no_proof`` / ``blocked``
    Counted from that day's **latest** event per task, ranked
    CLOSED_WITH_PROOF > DONE_NEEDS_PROOF > BLOCKED_TO_BOT > anything else.
    Note these three are **not** restricted to the countable set that
    ``tasks_allocated`` counts, so **the columns do not add up to it**. This
    module therefore never computes a percentage or a remainder across them,
    and no caller should either.

Two things the source already gets right, and this module must not undo:
the view works in Asia/Colombo throughout, and it excludes the EOD-reminder
bot rows (``source_ref NOT LIKE 'EOD-MISS:%'``, ``priority IN
('TASK','URGENT')``) - so a bot-generated reminder is never counted as
assigned work, and a system closure is never counted as an employee
completion.

What this module refuses to produce
-----------------------------------
No score, no rank, no PASS. Verified on 2026-12-08: all 113 BLOS keys under
``department = 'eod engine'`` carry ``status = 'proposed'`` with no
management approval, so there is no approved threshold to judge anyone
against. ``validation_result`` is therefore ``NOT VERIFIED`` with a reason
naming that, and it stays that way until a key is approved - which is a
management act, not a code change.
"""

from __future__ import annotations

from dataclasses import dataclass

NOT_VERIFIED = "NOT VERIFIED"
NOT_INSPECTED = "NOT INSPECTED"

#: Source-state values this module treats as "the source did not answer".
#: Mirrors the meaning of `collector.source_gate.UNUSABLE` without importing
#: it, so the module stays standalone inside the Django app.
UNUSABLE_STATES = ("DB_UNAVAILABLE", "COLLECTION_FAILED", "NOT_CONSULTED")


@dataclass(frozen=True)
class Unknown:
    """A value that is not known, carrying why.

    Rendered as its label, so a template that prints it cannot accidentally
    print `None` or an empty cell that reads like a zero.
    """

    reason: str
    label: str = NOT_VERIFIED

    def __str__(self) -> str:        # what a template renders
        return self.label


@dataclass(frozen=True)
class EmployeeDay:
    """One person, one day, with the seven states kept apart.

    They are separate attributes on purpose. Collapsing "claimed done" and
    "proved done" into one number is the specific failure this whole module
    exists to prevent.
    """

    staff_id: str
    name: str
    day: object
    #: Work newly assigned that day. The source does not record it.
    assigned_tasks: object
    #: Open items carried into the day, countable. A real number.
    open_backlog: int
    #: Items the employee said were finished, with or without proof.
    claimed_complete: int
    #: Of those, the ones that carried a proof event.
    proof_recorded: int
    #: Claimed finished with no proof event.
    claimed_without_proof: int
    #: Has a human opened the proof and checked it? Never, here.
    evidence_verified: object
    in_progress: int
    blocked: int
    #: Open items with no board event that day.
    not_updated: int
    #: Of those, the ones already past their due date.
    overdue_not_updated: int
    #: Open items that did see an event that day. Safe to derive: both
    #: operands are restricted to the same countable set.
    backlog_items_updated: int
    #: Did this person file an EOD? This source cannot say.
    eod_submission_status: object
    #: PASS / FAIL / REVIEW / NOT VERIFIED.
    validation_result: object
    #: Always present, and never empty.
    validation_reason: str


@dataclass(frozen=True)
class DepartmentReport:
    """What a department tab renders.

    `unavailable_reason` and `rows` are mutually exclusive by construction:
    when the source did not answer there are no rows at all, because no rows
    is not zero rows and a table of zeros is a finding manufactured out of a
    failed connection.
    """

    slug: str
    label: str
    source_name: str
    mapping_status: str
    mapping_note: str
    mapping_owed: str
    #: Where a roster tab's staff_id list came from, and when. Empty for a
    #: whole-department tab. Shown on the page: a roster captured months ago
    #: is a different claim from one read live.
    roster_provenance: str
    day: object
    snapshot_at: object
    source_max_day: object
    rows: tuple[EmployeeDay, ...] = ()
    unavailable_reason: str = ""
    #: Set when every row in the department recorded no proof at all. Worth
    #: saying out loud, because it is a statement about board usage and will
    #: otherwise be read as a statement about the work.
    no_proof_anywhere: bool = False
    #: For a roster tab: the roster staff_ids the source returned no row for
    #: on this day. Reported, because a page that lists four of five people
    #: without saying so invites the reader to think four IS the team.
    roster_absent: tuple[int, ...] = ()

    @property
    def is_available(self) -> bool:
        return not self.unavailable_reason


def _int(value) -> int:
    """A count from the source, or 0 only when the source really said 0.

    A missing key is a source contract break, not a zero, so it raises.
    """
    if value is None:
        raise KeyError("the source returned NULL for a count column")
    return int(value)


def employee_day(row: dict) -> EmployeeDay:
    """Turn one source row into one `EmployeeDay`, applying the semantics."""
    allocated = _int(row["tasks_allocated"])
    with_proof = _int(row["completed_with_proof"])
    no_proof = _int(row["done_no_proof"])
    not_updated = _int(row["not_updated"])

    return EmployeeDay(
        staff_id=str(row["staff_id"]),
        name=row.get("name") or NOT_VERIFIED,
        day=row["day_sl"],
        assigned_tasks=Unknown(
            "the alignment source records the open backlog, not what was "
            "newly assigned that day; no approved source for assignment "
            "dates has been wired to this module"),
        open_backlog=allocated,
        claimed_complete=with_proof + no_proof,
        proof_recorded=with_proof,
        claimed_without_proof=no_proof,
        evidence_verified=Unknown(
            "no one has opened these proof links and checked their contents; "
            "a link is not evidence until it is inspected",
            label=NOT_INSPECTED),
        in_progress=_int(row["progressed"]),
        blocked=_int(row["blocked"]),
        not_updated=not_updated,
        overdue_not_updated=_int(row["due_today_not_updated"]),
        backlog_items_updated=allocated - not_updated,
        eod_submission_status=Unknown(
            "this source records task-board events, not EOD filings; it "
            "cannot tell a missing filing from a filing it never sees"),
        validation_result=Unknown(
            "no approved validation rule exists: every BLOS key under "
            "department 'eod engine' is still status 'proposed' with no "
            "management approval"),
        validation_reason=(
            "NOT VERIFIED - no approved BLOS threshold to judge against. "
            "Counts shown are the source's own, unjudged."),
    )


def build_report(dept, *, day, rows, source_state="COLLECTED",
                 source_error="", source_max_day=None, snapshot_at=None):
    """Assemble a department tab.

    `dept` is a `contracts.Department`. `rows` is whatever the source
    returned - and is ignored entirely when the source did not answer, so a
    caller that passes `[]` after a failed connection still gets an
    unavailable report rather than an empty one.
    """
    base = dict(
        slug=dept.slug,
        label=dept.label,
        source_name="",
        mapping_status=dept.mapping_status,
        mapping_note=dept.mapping_note,
        mapping_owed=dept.mapping_owed,
        roster_provenance=dept.roster_provenance,
        day=day,
        snapshot_at=snapshot_at,
        source_max_day=source_max_day,
    )

    if not dept.is_readable():
        return DepartmentReport(
            **base,
            unavailable_reason=(
                f"No source maps to this tab yet. {dept.mapping_note} "
                f"Needed: {dept.mapping_owed}."),
        )

    from . import contracts
    base["source_name"] = contracts.SOURCE_NAME

    if source_state in UNUSABLE_STATES:
        detail = f" ({source_error})" if source_error else ""
        return DepartmentReport(
            **base,
            unavailable_reason=(
                f"The source did not answer: {source_state}{detail}. "
                f"No figures are shown, because no rows is not zero rows."),
        )

    built = tuple(employee_day(r) for r in rows)

    if not built:
        return DepartmentReport(
            **base,
            unavailable_reason=(
                f"The source answered but holds no row for {dept.label} on "
                f"{day}. That is not the same as nobody having worked: it "
                f"means this department has no snapshot for that date."),
        )

    present = {str(r.staff_id) for r in built}
    absent = tuple(i for i in (dept.source_staff_ids or ())
                   if str(i) not in present)

    return DepartmentReport(
        **base,
        rows=built,
        no_proof_anywhere=all(r.proof_recorded == 0 for r in built),
        roster_absent=absent,
    )


def staleness_days(day, source_max_day) -> object:
    """How many days behind `day` the source's newest row is."""
    if day is None or source_max_day is None:
        return Unknown("the source did not report its newest day")
    return (day - source_max_day).days


@dataclass(frozen=True)
class DepartmentTotals:
    """Column sums for one department, for the Overview row.

    Each column is summed on its own. Nothing is summed *across* columns and
    no percentage is produced, because `completed_with_proof`, `done_no_proof`
    and `blocked` are not restricted to the set `tasks_allocated` counts - a
    "% complete" built from them would be arithmetic on two different
    denominators. See this module's header.
    """

    people: int
    open_backlog: int
    claimed_complete: int
    proof_recorded: int
    claimed_without_proof: int
    in_progress: int
    blocked: int
    not_updated: int
    overdue_not_updated: int
    backlog_items_updated: int
    #: Kept as an Unknown so an Overview row cannot imply a judgement.
    validation_result: object
    evidence_verified: object


def department_totals(report) -> object:
    """Sums for `report`, or None when it has no rows to sum."""
    if not report.rows:
        return None
    rows = report.rows
    return DepartmentTotals(
        people=len(rows),
        open_backlog=sum(r.open_backlog for r in rows),
        claimed_complete=sum(r.claimed_complete for r in rows),
        proof_recorded=sum(r.proof_recorded for r in rows),
        claimed_without_proof=sum(r.claimed_without_proof for r in rows),
        in_progress=sum(r.in_progress for r in rows),
        blocked=sum(r.blocked for r in rows),
        not_updated=sum(r.not_updated for r in rows),
        overdue_not_updated=sum(r.overdue_not_updated for r in rows),
        backlog_items_updated=sum(r.backlog_items_updated for r in rows),
        validation_result=Unknown(
            "no approved BLOS threshold for EOD validation exists, so no "
            "department can be judged either"),
        evidence_verified=Unknown(
            "no proof link in this department has been opened and checked",
            label=NOT_INSPECTED),
    )


#: Attached after the fact so `department_totals` can stay a plain, testable
#: function while a template can still write `report.totals`. Django
#: templates call a no-argument attribute for you, so a property is the only
#: shape that works there without a custom template tag.
DepartmentReport.totals = property(department_totals)
