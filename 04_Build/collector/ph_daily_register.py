"""Source C: the PH Dashboard Daily Task Register, read-only.

`ph_dashboard.public.daily_task` — what an employee says they DID,
typed into the dashboard at https://ph-dashboard.ledsone.co.uk/daily-tasks.

It is **not** a list of assigned tasks, and this module never presents it
as one. The evidence, from the investigation written up in
`09_Documentation/PH_DAILY_TASK_REGISTER_INVESTIGATION.md`:

* There is **no task-reference column** among the table's 25, and a
  `BP-<n>` string appears 1 time in `description` and 2 times in `proof`
  across 4,576 rows. No mapping to a board task exists.
* Same person, same day: the register said 4 tasks and 8.45 hours while
  `staging_ai.person_eod_daily` said 29 items were on that person's My
  Work sheet with 0 updated. 29 against 4, nothing shared.

So every row this module emits carries `source = PH_DAILY_REGISTER` and
`source_type = SELF_REPORTED`, and its canonical key is the register's
own row id. **No BP reference is fabricated, ever.**

Four traps in this table
------------------------
1. **`employeeId` is not a staff id.** It is
   `ph_allocation_employee.id`, and for Team 18 the value 153 is also a
   real `staff_id` belonging to somebody else entirely. Resolution goes
   through `collector.identity_bridge` and nowhere else.
2. **The session timezone is `Europe/Berlin`.** A query without
   `AT TIME ZONE 'Asia/Colombo'` reports a submission four and a half
   hours out and looks perfectly plausible. Every timestamp here is
   converted explicitly in SQL.
3. **Every text column is `NOT NULL`.** "Empty" is `''`, so a filter
   written `proof IS NULL` finds nothing. `proof_shape` handles both.
4. **`review` is empty on all 4,576 rows.** The dashboard's "Pending"
   is a label it derives from that emptiness, not a stored decision.

Nothing here writes. The only statements are SELECTs, every value is
bound, and `assert_read_only` screens each one.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from . import evidence as ev
from . import identity_bridge as ib

SOURCE = "PH_DAILY_REGISTER"
SOURCE_TYPE_SELF_REPORTED = "SELF_REPORTED"

#: Source-health states, isolated from the other two sources so a
#: register outage cannot blank a My Work report.
HEALTH_OK = "OK"
HEALTH_UNAVAILABLE = "UNAVAILABLE"
HEALTH_NOT_CONFIGURED = "NOT_CONFIGURED"

#: Registration presence at a cutoff. `NOT_REGISTERED` at 09:00 is the
#: NORMAL state, not a finding: the register is an END-of-day workflow,
#: so nobody is expected to have filed by the morning checkpoint.
REGISTERED = "REGISTERED"
NOT_REGISTERED = "NOT_REGISTERED"
REGISTRATION_NOT_VERIFIABLE = "NOT_VERIFIABLE"


# ---------------------------------------------------------------------------
# SQL. Parameterised; the zone is bound, not pasted.
# ---------------------------------------------------------------------------

#: Every register row for a work date, for a set of allocation ids.
#: Bind %(employee_ids)s, %(work_date)s, %(tz)s.
ROWS_SQL = """
SELECT dt.id                                   AS register_row_id,
       dt."employeeId"                         AS alloc_employee_id,
       dt."employeeName"                       AS alloc_name,
       dt."teamName"                           AS team_name,
       dt."leadName"                           AS lead_name,
       dt."workDate"                           AS work_date,
       dt."taskNo"                             AS task_no,
       dt.category,
       dt.account,
       dt.ids                                  AS product_ids,
       jsonb_array_length(dt.ids)              AS product_id_count,
       dt."outsideIds"                         AS outside_ids,
       jsonb_array_length(dt."outsideIds")     AS outside_id_count,
       dt.description,
       dt.outcome,
       dt.status,
       dt.priority,
       dt.hours,
       dt.proof,
       dt.blocker,
       dt.review,
       dt."reviewComment"                      AS review_comment,
       dt."reviewedBy"                         AS reviewed_by,
       (dt."submittedAt" AT TIME ZONE %(tz)s)  AS submitted_at_local,
       (dt."updatedAt"   AT TIME ZONE %(tz)s)  AS updated_at_local,
       (dt."reviewedAt"  AT TIME ZONE %(tz)s)  AS reviewed_at_local,
       dt."createdById"                        AS created_by_user_id
  FROM public.daily_task dt
 WHERE dt."employeeId" = ANY(%(employee_ids)s)
   AND dt."workDate"   = %(work_date)s
 ORDER BY dt."employeeId", dt."taskNo"
"""

#: Did a creator stamp exist, and was it the employee themselves? Only
#: 59 of 4,576 rows carry one, so this is corroboration and not a gate.
#: Bind %(employee_ids)s, %(work_date)s.
#:
#: OPTIONAL, and the only query here that needs `accounts_user`. The
#: read-only role on the ph_dashboard server (`dbhub_readonly`, verified
#: 2026-11-24) has SELECT on `daily_task`, `ph_allocation_employee` and
#: `ph_allocation_team` but NOT on `accounts_user`, so this one raises
#: `insufficient_privilege` there.
#:
#: Nothing breaks. `ROWS_SQL` already returns `created_by_user_id`
#: straight off `daily_task`, so the reader knows THAT a row was entered
#: by somebody; this query only translates that id into a staffUserId to
#: answer WHETHER it was the employee themselves. A caller that cannot
#: run it must report `CREATOR_NOT_VERIFIABLE` and carry on - never
#: assume self-entry, because "the employee filed their own summary" is
#: exactly the kind of claim that must be evidenced.
CREATOR_NOT_VERIFIABLE = "CREATOR_NOT_VERIFIABLE"

CREATOR_SQL = """
SELECT dt.id AS register_row_id,
       u."omUserId" AS creator_staff_user_id,
       e."staffUserId" AS employee_staff_user_id
  FROM public.daily_task dt
  JOIN accounts_user u             ON u.id = dt."createdById"
  JOIN ph_allocation_employee e    ON e.id = dt."employeeId"
 WHERE dt."employeeId" = ANY(%(employee_ids)s)
   AND dt."workDate"   = %(work_date)s
"""


@dataclass(frozen=True)
class RegisterTask:
    """One self-reported task. Its key is the register's own row id."""

    register_row_id: int
    alloc_employee_id: int
    staff_id: int | None
    task_no: int
    work_date: str
    category: str = ""
    account: str = ""
    description: str = ""
    outcome: str = ""
    status: str = ""
    priority: str = ""
    hours: float = 0.0
    product_id_count: int = 0
    product_ids: tuple = ()
    proof: str = ""
    blocker: str = ""
    review: str = ""
    submitted_at: datetime | None = None
    updated_at: datetime | None = None
    #: True when `submitted_at` is after the checkpoint cutoff.
    late: bool = False
    #: Set when a creator stamp exists AND matches the employee.
    self_entered: bool | None = None
    assessment: ev.Assessment | None = None

    @property
    def canonical_key(self) -> str:
        """`PHDR-<row id>`. Never a BP reference.

        Prefixed so it cannot be mistaken for one in a report, and
        stable because the register's `id` is its primary key.
        """
        return f"PHDR-{self.register_row_id}"

    @property
    def platform(self) -> str:
        """The leading segment of `account`, e.g. `Amazon`.

        There is no platform column; `account` holds
        `Amazon · LEDSone · UK`. Split rather than invented, and
        `NOT_VERIFIABLE` when the shape is not what we have seen.
        """
        parts = [p.strip() for p in (self.account or "").split("·")]
        return parts[0] if parts and parts[0] else "NOT_VERIFIABLE"

    @property
    def marketplace(self) -> str:
        """The trailing segment, e.g. `UK`. Same caveat as `platform`."""
        parts = [p.strip() for p in (self.account or "").split("·")]
        return parts[-1] if len(parts) >= 2 and parts[-1] \
            else "NOT_VERIFIABLE"

    @property
    def seller_account(self) -> str:
        parts = [p.strip() for p in (self.account or "").split("·")]
        return parts[1] if len(parts) >= 3 and parts[1] \
            else "NOT_VERIFIABLE"


@dataclass
class EmployeeRegister:
    """One employee's register for one work date."""

    alloc_employee_id: int
    staff_id: int | None
    identity_state: str
    tasks: list = field(default_factory=list)
    health: str = HEALTH_OK
    detail: str = ""

    @property
    def registered(self) -> str:
        if self.health != HEALTH_OK:
            return REGISTRATION_NOT_VERIFIABLE
        return REGISTERED if self.tasks else NOT_REGISTERED

    @property
    def task_count(self) -> int:
        return len(self.tasks)

    @property
    def hours(self) -> float:
        return round(sum(float(t.hours or 0) for t in self.tasks), 2)

    @property
    def product_ids(self) -> int:
        return sum(int(t.product_id_count or 0) for t in self.tasks)

    @property
    def with_proof_url(self) -> int:
        return sum(1 for t in self.tasks
                   if ev.proof_shape(t.proof) == ev.PROOF_URL)

    @property
    def proof_not_a_link(self) -> int:
        return sum(1 for t in self.tasks
                   if ev.proof_shape(t.proof) == ev.PROOF_OTHER_TEXT)

    @property
    def claimed_done(self) -> int:
        return sum(1 for t in self.tasks
                   if t.assessment and t.assessment.claimed)

    @property
    def late_tasks(self) -> int:
        return sum(1 for t in self.tasks if t.late)

    @property
    def first_submitted(self) -> datetime | None:
        stamps = [t.submitted_at for t in self.tasks if t.submitted_at]
        return min(stamps) if stamps else None

    @property
    def edited_after_cutoff(self) -> int:
        """Rows touched after they were first filed.

        `updatedAt` is the only trace an edit leaves: the unique key
        `(employeeId, workDate, taskNo)` means an edit OVERWRITES and
        there is no version history to compare against.
        """
        return sum(1 for t in self.tasks if t.updated_at is not None)

    def registration_note(self, checkpoint: str) -> str:
        """Why the registration state is what it is, in words.

        The 09:00 case is the one that matters: the register is an
        end-of-day workflow, so an empty register in the morning is
        expected and must not read as a failure.
        """
        if self.health != HEALTH_OK:
            return (f"the register could not be read ({self.health}); "
                    f"registration is unknown, not absent")
        if self.tasks:
            first = self.first_submitted
            when = first.strftime("%H:%M:%S") if first else "unknown time"
            late = (f", {self.late_tasks} after the cutoff"
                    if self.late_tasks else "")
            return (f"{self.task_count} task(s) registered, first at "
                    f"{when}{late}")
        if checkpoint == "0900":
            return ("no registration at 09:00, which is EXPECTED: the "
                    "Daily Task Register is an end-of-day workflow and "
                    "nothing is due by the morning checkpoint")
        return ("no registration found for this work date at the cutoff")


def query_params(*, employee_ids: list[int], work_date: str,
                 tz: str = "Asia/Colombo") -> dict:
    """The bound parameters. One place builds them so `tz` is never
    forgotten - the session default is Europe/Berlin."""
    return {"employee_ids": [int(i) for i in employee_ids],
            "work_date": work_date, "tz": tz}


def collect(rows: list[dict] | None, *,
            identities: dict[int, ib.Identity],
            cutoff_at: datetime | None,
            creator_rows: list[dict] | None = None,
            health: str = HEALTH_OK,
            detail: str = "") -> dict[int, EmployeeRegister]:
    """Build one `EmployeeRegister` per allocation id on the roster.

    `rows=None` means the source did not answer. Every employee then
    gets `HEALTH_UNAVAILABLE` and `NOT_VERIFIABLE` registration - never
    an empty task list, which would read as "this person filed nothing".
    """
    failed = rows is None
    if failed and health == HEALTH_OK:
        health = HEALTH_UNAVAILABLE
        detail = detail or "public.daily_task could not be read"

    self_entered: dict[int, bool] = {}
    for row in (creator_rows or []):
        try:
            self_entered[int(row["register_row_id"])] = (
                int(row["creator_staff_user_id"])
                == int(row["employee_staff_user_id"]))
        except (KeyError, TypeError, ValueError):
            continue

    out: dict[int, EmployeeRegister] = {}
    for alloc_id, ident in identities.items():
        out[alloc_id] = EmployeeRegister(
            alloc_employee_id=alloc_id,
            staff_id=ident.staff_id,
            identity_state=ident.state,
            health=health if failed else HEALTH_OK,
            detail=detail if failed else "")

    for row in (rows or []):
        try:
            alloc_id = int(row["alloc_employee_id"])
        except (KeyError, TypeError, ValueError):
            continue
        bucket = out.get(alloc_id)
        if bucket is None:
            # A register row for somebody not on this roster. Skipped
            # here on purpose: reporting it under a Team 18 employee is
            # exactly the cross-team contamination to avoid.
            continue

        submitted = row.get("submitted_at_local")
        late = bool(cutoff_at and ev.is_late(submitted, cutoff_at))
        ids = row.get("product_ids")
        task = RegisterTask(
            register_row_id=int(row["register_row_id"]),
            alloc_employee_id=alloc_id,
            staff_id=bucket.staff_id,
            task_no=int(row.get("task_no") or 0),
            work_date=str(row.get("work_date") or ""),
            category=str(row.get("category") or ""),
            account=str(row.get("account") or ""),
            description=str(row.get("description") or ""),
            outcome=str(row.get("outcome") or ""),
            status=str(row.get("status") or ""),
            priority=str(row.get("priority") or ""),
            hours=float(row.get("hours") or 0),
            product_id_count=int(row.get("product_id_count") or 0),
            product_ids=tuple(ids) if isinstance(ids, (list, tuple)) else (),
            proof=str(row.get("proof") or ""),
            blocker=str(row.get("blocker") or ""),
            review=str(row.get("review") or ""),
            submitted_at=submitted,
            updated_at=row.get("updated_at_local"),
            late=late,
            self_entered=self_entered.get(int(row["register_row_id"])),
        )
        task = _with_assessment(task)
        bucket.tasks.append(task)

    for bucket in out.values():
        bucket.tasks.sort(key=lambda t: t.task_no)
    return out


def _with_assessment(task: RegisterTask) -> RegisterTask:
    from dataclasses import replace
    return replace(task, assessment=ev.from_register_row(
        task.status, proof=task.proof, late=task.late,
        review=task.review))
