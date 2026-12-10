"""The PH / Utharsika page: what the approved Sheet says, and nothing more.

Pure Python. No Django, no Google, no clock of its own - so every rule here
is testable against the real rows without either.

The Sheet is the authority for EOD submission
---------------------------------------------
`EOD Summary` and `EOD Dashboard KPIs` carry the submission record:
`EOD Submission Status`, `Submitted At (Asia/Colombo)`, `Timeliness`. Those
values are **read, not recomputed**. The PostgreSQL task-alignment snapshot
is reconciliation only, and is never allowed to overwrite a submission fact.

The cutoff, and the trap
------------------------
`Timeliness` in the Sheet is measured against the **reconciliation checkpoint
cutoff**, which the Sheet states per row in `15-00 EOD Validation`'s
`Cutoff At` column - `2026-12-07T17:15:00+05:30` on the day read. That is the
value this module reports, taken from the Sheet itself.

It is **not** 15:00, and it is **not** the 15:10 board snapshot. Three
different times, and confusing them produces a confident, wrong verdict:

* `eod_checkpoint` **15:00** - the EOD deadline. CONTRACT.md records it as
  inherited and says it did not move. No separate 15:00 job exists for any PH
  team.
* `reconciliation_checkpoint` **17:15** since 2026-12-04 (from 17:45,
  approved by the requesting user) - the cutoff `Timeliness` is measured
  against. The data shows the move plainly: 17:29 on 12-02 reads ON TIME
  while 17:28 on 12-07 reads LATE.
* **15:10** - when the Postgres board snapshot happens to run. Operationally
  irrelevant to submission, and never a deadline.

So this module reads the cutoff from the Sheet row rather than deciding one,
and re-derives no verdict. Where the Sheet gives no cutoff, the cutoff is
`NOT VERIFIED` - never a default.

Claimed is not verified
-----------------------
`15-00 EOD Validation` separates them already and the page keeps them apart:
`Claimed done`, then `Evidence provided`, then `Evidence checked`, then
`Verified completed`. "Evidence provided" means a link was pasted. Only
`Evidence checked` means someone opened it.
"""

from __future__ import annotations

from dataclasses import dataclass

from .alignment import NOT_INSPECTED, NOT_VERIFIED, Unknown

#: The approved employee scope, from the written instruction.
TEAM_LABEL = "Team 18 - Utharsika Team"
ROSTER = (
    (85, "Arudchelvi"),
    (122, "Abinayaa"),
    (136, "Utharsika"),
    (325, "Jathisha"),
    (356, "Yathushan"),
)
ROSTER_IDS = tuple(sid for sid, _ in ROSTER)

SUBMITTED = "SUBMITTED"
NOT_SUBMITTED = "NOT SUBMITTED"


def _index(header: list) -> dict:
    """Column name -> position, trimmed. Names come from the Sheet itself."""
    return {str(c).strip(): i for i, c in enumerate(header) if str(c).strip()}


def _header_row(rows: list, must_have: str) -> int | None:
    """Find the header row by a column it must contain.

    The tabs do not agree on where their header sits - `EOD Summary` has it
    on row 1, `15-00 EOD Validation` on row 4 - so it is located rather than
    assumed. Assuming row 1 would silently read a title banner as headers.
    """
    for i, row in enumerate(rows[:12]):
        if any(str(c).strip() == must_have for c in row):
            return i
    return None


def table(rows: list, must_have: str) -> tuple[list, dict]:
    """Return (data rows, column index) for a tab, or ([], {}) if unreadable."""
    at = _header_row(rows, must_have)
    if at is None:
        return [], {}
    return rows[at + 1:], _index(rows[at])


def _cell(row: list, idx: dict, name: str, default: str = "") -> str:
    pos = idx.get(name)
    if pos is None or pos >= len(row):
        return default
    return str(row[pos]).strip()


def _int_or_unknown(raw: str, reason: str):
    """A count from the Sheet, or an Unknown. A blank is never 0."""
    if raw == "":
        return Unknown(reason)
    try:
        return int(float(raw))
    except ValueError:
        return Unknown(f"{reason} (the Sheet holds {raw!r}, not a number)")


@dataclass(frozen=True)
class EmployeeEod:
    """One employee, one work date, as the Sheet records them."""

    staff_id: str
    name: str
    work_date: str
    #: SUBMITTED / NOT SUBMITTED, exactly as the Sheet says.
    submission_status: str
    #: When, Asia/Colombo, or an Unknown when not submitted.
    submitted_at: object
    #: ON TIME / LATE / NOT SUBMITTED, the Sheet's own verdict.
    timeliness: str
    #: The cutoff that verdict was measured against, from the Sheet.
    cutoff_at: object
    assigned_tasks: object
    work_cards: object
    tasks_in_scope: object
    claimed_done: object
    evidence_provided: object
    evidence_checked: object
    verified_completed: object
    blocked: object
    not_done: object
    no_update: object
    overdue: object
    #: The Sheet's validation decision and its exact reason.
    decision: object
    reason: str
    #: Per-task detail, from Today's Assignments / Employee Task Updates.
    tasks: tuple = ()

    @property
    def submitted(self) -> bool:
        return self.submission_status == SUBMITTED


@dataclass(frozen=True)
class TaskLine:
    """One task for one employee, as the Sheet records it."""

    task_id: str
    title: str
    priority: str
    deadline: str
    status_read_as: str
    work_notes: str
    proof_link: str
    evidence_state: str
    update_time: str

    @property
    def has_proof_link(self) -> bool:
        return bool(self.proof_link)


@dataclass(frozen=True)
class Kpis:
    """The Sheet's own KPI row for the day. Read, never recomputed."""

    work_date: str
    team: str
    total_members: object
    submitted: object
    not_submitted: object
    on_time: object
    late: object
    work_cards: object


@dataclass(frozen=True)
class PhReport:
    work_date: str
    cutoff_at: object
    kpis: object
    rows: tuple = ()
    #: Roster ids the Sheet holds no EOD Summary row for on this date.
    roster_absent: tuple = ()
    unavailable_reason: str = ""
    #: Statements about the reading itself.
    notes: tuple = ()
    #: Reconciliation against the Postgres board snapshot, or None.
    reconciliation: object = None
    #: Were the rows checked against an approved staff-id roster?
    #:
    #: False when the team's `expected_staff_ids` are not established, so
    #: the page can say the rows are the workbook's own rather than imply
    #: a roster check that never ran.
    roster_filtered: bool = True

    @property
    def is_available(self) -> bool:
        return not self.unavailable_reason


def available_dates(reading) -> tuple:
    """Work dates the Sheet's EOD Summary holds, newest first."""
    rows, idx = table(reading.rows("EOD Summary"), "Employee Key")
    if not idx:
        return ()
    seen = []
    for row in rows:
        day = _cell(row, idx, "Work Date")
        if day and day not in seen:
            seen.append(day)
    return tuple(sorted(seen, reverse=True))


def _kpis_for(reading, work_date):
    rows, idx = table(reading.rows("EOD Dashboard KPIs"), "KPI Key")
    if not idx:
        return None
    for row in rows:
        if _cell(row, idx, "Work Date") != work_date:
            continue
        miss = "the Sheet's KPI row leaves this blank"
        return Kpis(
            work_date=work_date,
            team=_cell(row, idx, "Team") or NOT_VERIFIED,
            total_members=_int_or_unknown(
                _cell(row, idx, "Total Verified Employees"), miss),
            submitted=_int_or_unknown(_cell(row, idx, "EOD Submitted"), miss),
            not_submitted=_int_or_unknown(
                _cell(row, idx, "EOD Not Submitted"), miss),
            on_time=_int_or_unknown(
                _cell(row, idx, "On-Time Submissions"), miss),
            late=_int_or_unknown(_cell(row, idx, "Late Submissions"), miss),
            work_cards=_int_or_unknown(
                _cell(row, idx, "Total Reported Work Cards"), miss),
        )
    return None


def _validation_for(reading, work_date):
    """staff_id -> the `15-00 EOD Validation` row, as a column dict."""
    rows, idx = table(reading.rows("15-00 EOD Validation"), "Work Date")
    out = {}
    if not idx:
        return out, None
    cutoff = None
    for row in rows:
        if _cell(row, idx, "Work Date") != work_date:
            continue
        out[_cell(row, idx, "Staff ID")] = (row, idx)
        cutoff = cutoff or _cell(row, idx, "Cutoff At") or None
    return out, cutoff


def _detail_rows(reading, work_date, live_tab, archive_family):
    """The detail rows for `work_date`, from the live tab or its archive.

    The live `Today's Assignments` / `Employee Task Updates` tabs hold
    **today only** - verified 2026-12-08, when both carried rows for that one
    date and nothing earlier. Every earlier day sits in its own
    `Archive <tab> <date>` tab. Reading only the live tab therefore shows an
    empty task list for every past date, which a reader takes as "no tasks"
    rather than "the rows are in another tab".
    """
    archive_tab = f"{archive_family} {work_date}"
    if reading.rows(archive_tab):
        return reading.rows(archive_tab), archive_tab
    return reading.rows(live_tab), live_tab


def _tasks_for(reading, work_date):
    """staff_id -> per-task lines, merging assignments with updates."""
    a_rows, a_from = _detail_rows(reading, work_date, "Today's Assignments",
                                  "Archive Today's Assignments")
    u_rows, u_from = _detail_rows(reading, work_date, "Employee Task Updates",
                                  "Archive Employee Task Updates")
    assigned, a_idx = table(a_rows, "BP Task ID")
    updates, u_idx = table(u_rows, "BP Task ID")

    meta = {}
    for row in assigned:
        if _cell(row, a_idx, "Work Date") != work_date:
            continue
        key = (_cell(row, a_idx, "Staff ID"), _cell(row, a_idx, "BP Task ID"))
        meta[key] = {
            "title": _cell(row, a_idx, "Task Title / Description"),
            "priority": _cell(row, a_idx, "Priority"),
            "deadline": _cell(row, a_idx, "Deadline"),
        }

    out = {}
    for row in updates:
        if _cell(row, u_idx, "Work Date") != work_date:
            continue
        staff = _cell(row, u_idx, "Staff ID")
        task_id = _cell(row, u_idx, "BP Task ID")
        extra = meta.pop((staff, task_id), {})
        out.setdefault(staff, []).append(TaskLine(
            task_id=task_id,
            title=_cell(row, u_idx, "Task Title / Description")
            or extra.get("title", ""),
            priority=extra.get("priority", ""),
            deadline=extra.get("deadline", ""),
            status_read_as=_cell(row, u_idx, "Status Read As"),
            work_notes=_cell(row, u_idx, "Work Notes (col J)"),
            proof_link=_cell(row, u_idx, "Proof Link (col K)"),
            evidence_state=_cell(row, u_idx, "Evidence State"),
            update_time=_cell(row, u_idx, "Update Time"),
        ))

    # An assignment with no update row is still a task, and leaving it out
    # would understate what was assigned.
    for (staff, task_id), extra in meta.items():
        out.setdefault(staff, []).append(TaskLine(
            task_id=task_id, title=extra.get("title", ""),
            priority=extra.get("priority", ""),
            deadline=extra.get("deadline", ""),
            status_read_as="NO UPDATE ROW", work_notes="", proof_link="",
            evidence_state="", update_time=""))
    return out, (a_from, u_from)


def roster_for(team) -> tuple:
    """`(staff id, name)` pairs for a PH team, or empty when unknown.

    Team 18's ids are approved and pinned in `ROSTER` above. The other
    four teams' `expected_staff_ids` are null in `config/teams.json`,
    and its own provenance note says they stay null until checked
    against `staging_ai`. Empty is the honest answer for those, and
    `build` reads it as "do not filter, and say so on the page".

    All or nothing, deliberately: a roster missing one person's id would
    filter that colleague's rows out and report nobody absent for them,
    which reads as a complete team that is simply short of people.
    """
    if getattr(team, "team_id", None) == 18:
        return ROSTER
    pairs = []
    for member in getattr(team, "members", ()) or ():
        try:
            pairs.append((int(str(member.staff_id).strip()), member.name))
        except (TypeError, ValueError):
            continue
    members = tuple(getattr(team, "members", ()) or ())
    return tuple(pairs) if members and len(pairs) == len(members) else ()


def _on_roster(staff_id: str, roster_ids) -> bool:
    """Is this row's staff id one this team is known to own?

    Two things used to go wrong here, and both only show up once a team
    other than 18 is configured:

    * `int(staff_id)` raised `ValueError` straight out of the view on
      the real values the other team sheets carry - Thuwaraga's holds
      `'NOT_VERIFIABLE'` and Jasmini's holds `'NO ID'`. A sentinel the
      sheet writes on purpose is not a crash.
    * the ids were compared against Team 18's roster whatever team was
      being read, so Renuha's and Jubista's rows were all dropped and
      their pages showed nothing at all.

    An **empty** `roster_ids` means the team's approved ids have not been
    established (see `ph_teams.Team.expected_staff_ids`). Every row in
    the workbook belongs to that team already, so nothing is filtered -
    and `PhReport.roster_filtered` records that it was not, so the page
    can say so rather than implying a check that did not happen.
    """
    if not staff_id or not roster_ids:
        return True
    try:
        return int(float(staff_id)) in tuple(roster_ids)
    except (TypeError, ValueError):
        return False


def build(reading, work_date=None, *, reconciliation=None,
          roster=ROSTER) -> PhReport:
    """Assemble the PH page from one cached Sheet reading.

    `roster` is this team's approved `(staff id, name)` pairs. It
    defaults to Team 18's so the single-team callers are unchanged; the
    PH Workspace passes the selected team's own, and an empty roster
    means the ids are not established - see `_on_roster`.

    It decides two things, and both used to be Team 18's whatever team
    was being read: which rows are kept, and which people are reported
    **absent** from the Sheet. The second is the worse one - an empty
    roster here had the Thuwaraga page naming Utharsika's five staff as
    missing, which is a colleague's name on another team's page.
    """
    roster = tuple(roster or ())
    roster_ids = tuple(sid for sid, _ in roster)
    if not reading.ok:
        return PhReport(
            work_date=work_date or NOT_VERIFIED,
            cutoff_at=Unknown("the Sheet could not be read"),
            kpis=None,
            unavailable_reason=(
                f"The approved Google Sheet could not be read: "
                f"{reading.error} No figures are shown, because an empty "
                f"table cannot be told apart from a team that filed nothing."))

    dates = available_dates(reading)
    if not dates:
        return PhReport(
            work_date=work_date or NOT_VERIFIED,
            cutoff_at=Unknown("no EOD Summary row was readable"),
            kpis=None,
            unavailable_reason=(
                "The Sheet was read, but its 'EOD Summary' tab holds no row "
                "this module can parse. That is a source-contract break, not "
                "a quiet day."))

    work_date = work_date if work_date in dates else dates[0]

    summary_rows, s_idx = table(reading.rows("EOD Summary"), "Employee Key")
    validation, sheet_cutoff = _validation_for(reading, work_date)
    tasks, detail_from = _tasks_for(reading, work_date)

    cutoff = sheet_cutoff or Unknown(
        "the Sheet's '15-00 EOD Validation' tab states no 'Cutoff At' for "
        "this date, and this module will not substitute one")

    built = []
    for row in summary_rows:
        if _cell(row, s_idx, "Work Date") != work_date:
            continue
        staff_id = _cell(row, s_idx, "Canonical Staff ID")
        if not _on_roster(staff_id, roster_ids):
            continue

        vrow, vidx = validation.get(staff_id, (None, {}))

        def v(name, reason):
            if vrow is None:
                return Unknown(
                    "no '15-00 EOD Validation' row exists for this person on "
                    "this date")
            return _int_or_unknown(_cell(vrow, vidx, name), reason)

        blank = "the Sheet leaves this cell blank"
        submitted_at = _cell(row, s_idx, "Submitted At (Asia/Colombo)")
        status = _cell(row, s_idx, "EOD Submission Status") or NOT_VERIFIED

        built.append(EmployeeEod(
            staff_id=staff_id,
            name=_cell(row, s_idx, "Employee Name") or NOT_VERIFIED,
            work_date=work_date,
            submission_status=status,
            submitted_at=(submitted_at or Unknown(
                "the Sheet records no submission time, consistent with its "
                "status of " + status)),
            timeliness=_cell(row, s_idx, "Timeliness") or NOT_VERIFIED,
            cutoff_at=(_cell(vrow, vidx, "Cutoff At") if vrow is not None
                       else cutoff) or cutoff,
            assigned_tasks=_int_or_unknown(
                _cell(row, s_idx, "Assigned Task Count"), blank),
            work_cards=_int_or_unknown(
                _cell(row, s_idx, "EOD Work Card Count"), blank),
            tasks_in_scope=v("Tasks in scope", blank),
            claimed_done=v("Claimed done", blank),
            evidence_provided=v("Evidence provided", blank),
            evidence_checked=v("Evidence checked", blank),
            verified_completed=v("Verified completed", blank),
            blocked=v("Blocked", blank),
            not_done=v("Not done", blank),
            no_update=v("No update", blank),
            overdue=v("Overdue", blank),
            decision=(_cell(vrow, vidx, "Decision") if vrow is not None
                      else Unknown("no validation row for this person")),
            reason=(_cell(vrow, vidx, "Reason") if vrow is not None else
                    "NOT VERIFIED - the Sheet holds no '15-00 EOD "
                    "Validation' row for this person on this date."),
            tasks=tuple(tasks.get(staff_id, ())),
        ))

    built.sort(key=lambda r: r.name)
    present = {r.staff_id for r in built}
    absent = tuple((sid, name) for sid, name in roster
                   if str(sid) not in present)

    notes = []
    if reading.error:
        # Covers both a stale cache and a partially absent set of tabs. An
        # empty string is not a note: appending one would print a blank
        # warning box that a reader cannot act on.
        notes.append(reading.error)
    if not roster_ids:
        notes.append(
            "This team's approved canonical staff ids are not established "
            "yet - config/teams.json records them for Team 18 only, and "
            "says the others are null until checked against staging_ai. "
            "So the rows below are every row this team's own workbook "
            "holds for the date, unfiltered, and nobody is reported "
            "absent. They have not been checked against an approved "
            "roster, and no roster has been invented to check them "
            "against.")
    if absent:
        notes.append(
            f"{len(absent)} of {len(roster)} people on the approved roster "
            f"have no 'EOD Summary' row for {work_date}: "
            + ", ".join(f"{n} ({i})" for i, n in absent)
            + ". They are absent from the Sheet's record, which is not the "
              "same as having filed nothing - the table below is not the "
              "whole team.")
    if isinstance(cutoff, Unknown):
        notes.append(
            "The cutoff is NOT VERIFIED: the Sheet states none for this "
            "date. Timeliness below is the Sheet's own verdict and has not "
            "been re-derived here.")
    else:
        notes.append(
            f"Timeliness is the Sheet's own verdict, measured against its "
            f"stated cutoff {cutoff}. This is the reconciliation checkpoint "
            f"cutoff, not the 15:00 EOD deadline and not the 15:10 board "
            f"snapshot - the three are different values.")
    notes.append(
        "'Evidence provided' means a proof link was pasted. Only 'Evidence "
        "checked' means someone opened it. Claimed completion and verified "
        "completion are different columns and must not be read as one.")

    if not any(r.tasks for r in built):
        notes.append(
            f"No employee-wise task detail is shown for {work_date}. The "
            f"Sheet keeps that detail in '{detail_from[0]}' and "
            f"'{detail_from[1]}', and neither holds a row for this date. "
            f"That is a gap in the reading, not a day without tasks - the "
            f"'Assigned tasks' counts above come from 'EOD Summary' and are "
            f"not zero.")
    else:
        notes.append(
            f"Employee-wise task detail read from '{detail_from[0]}' and "
            f"'{detail_from[1]}'.")

    return PhReport(
        work_date=work_date,
        cutoff_at=cutoff,
        kpis=_kpis_for(reading, work_date),
        rows=tuple(built),
        roster_absent=absent,
        notes=tuple(notes),
        reconciliation=reconciliation,
        roster_filtered=bool(roster_ids),
    )
