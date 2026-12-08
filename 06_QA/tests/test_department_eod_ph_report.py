"""The PH page's semantics, against rows shaped like the real Sheet.

The fixtures below copy the real tabs' headers and a real day's values, read
on 2026-12-08. The point of each test is one of three rules:

* a blank cell is an Unknown with a reason, never 0;
* the cutoff is the Sheet's own, never defaulted and never the 15:10 snapshot;
* claimed, provided, checked and verified stay four separate things.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "04_Build"))

from department_eod import ph_report, ph_sheet                     # noqa: E402
from department_eod.alignment import NOT_VERIFIED, Unknown         # noqa: E402

DAY = "2026-12-07"
PRIOR = "2026-12-04"
CUTOFF = "2026-12-07T17:15:00+05:30"

KPI_HEADER = ["KPI Key", "Work Date", "Team", "Total Verified Employees",
              "EOD Submitted", "EOD Not Submitted", "On-Time Submissions",
              "Late Submissions", "Total Reported Work Cards"]
SUMMARY_HEADER = ["Employee Key", "Work Date", "Employee Name",
                  "Canonical Staff ID", "EOD Submission Status",
                  "Submitted At (Asia/Colombo)", "Timeliness",
                  "Assigned Task Count", "EOD Work Card Count"]
VALIDATION_HEADER = [
    "Work Date", "Cutoff At", "Collected At", "Employee", "Staff ID",
    "Tasks in scope", "On Employee Sheet", "Not On Sheet", "Overdue",
    "Claimed done", "Evidence provided", "Evidence checked",
    "Verified completed", "Partial", "Blocked", "Not done", "No update",
    "Source unavailable", "System closed",
    "Unresolved high-priority (feed band)", "Feed", "Decision", "Reason"]
ASSIGN_HEADER = ["Work Date", "Assigned At", "Actual Collected At", "Employee",
                 "Staff ID", "BP Task ID", "Task Title / Description",
                 "Priority", "Deadline", "Assignment Source", "Assigned By",
                 "Attribution", "Publisher / Created By", "PostgreSQL Status",
                 "Employee Sheet Visibility", "Verification Result"]
UPDATE_HEADER = ["Work Date", "Collected At", "Employee", "Staff ID",
                 "BP Task ID", "Task Title / Description", "Status (col A)",
                 "Status Read As", "Work Notes (col J)", "Proof Link (col K)",
                 "Evidence State", "Update Time", "Source Row", "Feed Health"]

# The three tabs that carry a banner above their header, as the real ones do.
BANNER = [["Yarl PH - Utharsika Team"], [], []]


def summary_row(staff_id, name, status, at, timely, assigned, cards,
                day=DAY):
    return [f"{day}:{staff_id}", day, name, str(staff_id), status, at, timely,
            str(assigned), str(cards)]


def validation_row(staff_id, name, scope, claimed, provided, checked,
                   verified, decision, reason, day=DAY, cutoff=CUTOFF):
    return [day, cutoff, f"{day}T09:07:15+05:30", name, str(staff_id),
            str(scope), str(scope), "0", "0", str(claimed), str(provided),
            str(checked), str(verified), "0", "0", "0", "0", "0", "0", "0",
            "LIVE", decision, reason]


def reading(*, kpis=None, summary=None, validation=None, assignments=None,
            updates=None, state=ph_sheet.FRESH, error=""):
    tabs = {
        "EOD Dashboard KPIs": [KPI_HEADER] + (kpis if kpis is not None else [
            [f"{DAY}:Utharsika Team (PH team 18)", DAY,
             "Utharsika Team (PH team 18)", "5", "3", "2", "0", "3", "11"]]),
        "EOD Summary": [SUMMARY_HEADER] + (summary if summary is not None
                                           else DEFAULT_SUMMARY),
        "15-00 EOD Validation": BANNER + [VALIDATION_HEADER] + (
            validation if validation is not None else DEFAULT_VALIDATION),
        "Today's Assignments": BANNER + [ASSIGN_HEADER] + (assignments or []),
        "Employee Task Updates": BANNER + [UPDATE_HEADER] + (updates or []),
    }
    return ph_sheet.Reading(state, tabs=tabs, read_at=1000.0,
                            title="Fake Workbook", error=error)


DEFAULT_SUMMARY = [
    summary_row(122, "Abinayaa", "SUBMITTED", "2026-12-08 08:42:11", "LATE",
                14, 4),
    summary_row(85, "Arudchelvi", "SUBMITTED", "2026-12-07 17:28:00", "LATE",
                29, 4),
    summary_row(325, "Jathisha", "NOT SUBMITTED", "", "NOT SUBMITTED", 16, 0),
    summary_row(136, "Utharsika", "SUBMITTED", "2026-12-07 22:19:19", "LATE",
                44, 3),
    summary_row(356, "SATHIYASIVAM YATHUSHAN", "NOT SUBMITTED", "",
                "NOT SUBMITTED", 12, 0),
]
DEFAULT_VALIDATION = [
    validation_row(122, "Abinayaa", 14, 4, 0, 0, 0, "DONE_WITHOUT_PROOF",
                   "EOD 17:15 register basis; 4 claimed done, 0 verified"),
    validation_row(85, "Arudchelvi", 29, 4, 0, 0, 0, "DONE_WITHOUT_PROOF",
                   "EOD 17:15 register basis; 4 claimed done, 0 verified"),
    validation_row(325, "Jathisha", 16, 0, 0, 0, 0, "NO_UPDATE_FOUND",
                   "nothing filed"),
    validation_row(136, "Utharsika", 44, 3, 0, 0, 0, "DONE_WITHOUT_PROOF",
                   "3 claimed done, 0 verified"),
    validation_row(356, "SATHIYASIVAM YATHUSHAN", 12, 0, 0, 0, 0,
                   "NO_UPDATE_FOUND", "nothing filed"),
]


# --- the roster -------------------------------------------------------------

def test_the_roster_is_the_five_the_instruction_named():
    assert ph_report.ROSTER_IDS == (85, 122, 136, 325, 356)
    assert dict(ph_report.ROSTER)[136] == "Utharsika"


def test_the_team_label_names_team_18():
    assert "18" in ph_report.TEAM_LABEL


# --- finding the header -----------------------------------------------------

def test_a_header_below_a_banner_is_found():
    """15-00 EOD Validation puts its header on row 4, not row 1."""
    rows, idx = ph_report.table(BANNER + [VALIDATION_HEADER], "Work Date")
    assert idx["Cutoff At"] == 1
    assert rows == []


def test_a_tab_whose_header_is_absent_yields_nothing_rather_than_guessing():
    rows, idx = ph_report.table([["a", "b"], ["1", "2"]], "Work Date")
    assert (rows, idx) == ([], {})


# --- dates ------------------------------------------------------------------

def test_available_dates_are_newest_first():
    summary = DEFAULT_SUMMARY + [
        summary_row(85, "Arudchelvi", "SUBMITTED", "2026-12-04 17:06:57",
                    "ON TIME", 29, 3, day=PRIOR)]
    assert ph_report.available_dates(reading(summary=summary)) == (DAY, PRIOR)


def test_an_unreadable_reading_has_no_dates():
    assert ph_report.available_dates(
        ph_sheet.Reading(ph_sheet.UNAVAILABLE)) == ()


def test_an_unknown_date_falls_back_to_the_newest():
    report = ph_report.build(reading(), "1999-01-01")
    assert report.work_date == DAY


# --- the headline rules -----------------------------------------------------

def test_the_cutoff_comes_from_the_sheet():
    assert ph_report.build(reading()).cutoff_at == CUTOFF


def test_the_cutoff_is_never_the_board_snapshot_time():
    """The hour and minute must be the Sheet's 17:15, not 15:00 or 15:10.

    Compared on the time field rather than by substring: '17:15:00' contains
    '15:00', so a substring check passes for the wrong reason.
    """
    clock = str(ph_report.build(reading()).cutoff_at).split("T")[1][:5]

    assert clock == "17:15"
    assert clock not in ("15:00", "15:10")


def test_a_missing_cutoff_is_not_verified_rather_than_defaulted():
    validation = [validation_row(85, "Arudchelvi", 29, 4, 0, 0, 0, "D", "r",
                                 cutoff="")]
    report = ph_report.build(reading(validation=validation))

    assert isinstance(report.cutoff_at, Unknown)
    assert "will not substitute" in report.cutoff_at.reason
    assert any("NOT VERIFIED" in n for n in report.notes)


def test_timeliness_is_the_sheets_own_verdict_not_recomputed():
    report = ph_report.build(reading())
    by_id = {r.staff_id: r for r in report.rows}

    # 17:28 reads LATE here only because the Sheet says so.
    assert by_id["85"].timeliness == "LATE"
    assert by_id["325"].timeliness == "NOT SUBMITTED"


def test_claimed_provided_checked_and_verified_stay_four_things():
    row = {r.staff_id: r for r in ph_report.build(reading()).rows}["85"]

    assert row.claimed_done == 4
    assert row.evidence_provided == 0
    assert row.evidence_checked == 0
    assert row.verified_completed == 0


def test_the_note_warns_that_a_link_is_not_an_inspection():
    notes = " ".join(ph_report.build(reading()).notes)
    assert "Evidence provided" in notes and "Evidence checked" in notes


# --- a blank is never a zero ------------------------------------------------

def test_a_blank_count_is_unknown_not_zero():
    summary = [[f"{DAY}:85", DAY, "Arudchelvi", "85", "SUBMITTED",
                "2026-12-07 17:28:00", "LATE", "", ""]]
    row = ph_report.build(reading(summary=summary)).rows[0]

    assert isinstance(row.assigned_tasks, Unknown)
    assert isinstance(row.work_cards, Unknown)
    assert row.assigned_tasks != 0
    assert "blank" in row.assigned_tasks.reason


def test_a_non_numeric_count_says_what_the_sheet_held():
    summary = [[f"{DAY}:85", DAY, "Arudchelvi", "85", "SUBMITTED", "x",
                "LATE", "n/a", "3"]]
    row = ph_report.build(reading(summary=summary)).rows[0]

    assert isinstance(row.assigned_tasks, Unknown)
    assert "'n/a'" in row.assigned_tasks.reason


def test_a_missing_submission_time_is_unknown_and_says_why():
    row = {r.staff_id: r for r in ph_report.build(reading()).rows}["325"]

    assert isinstance(row.submitted_at, Unknown)
    assert "NOT SUBMITTED" in row.submitted_at.reason
    assert str(row.submitted_at) == NOT_VERIFIED


def test_a_person_with_no_validation_row_is_unknown_not_zero():
    report = ph_report.build(reading(validation=[
        validation_row(85, "Arudchelvi", 29, 4, 0, 0, 0, "D", "r")]))
    row = {r.staff_id: r for r in report.rows}["136"]

    assert isinstance(row.claimed_done, Unknown)
    assert isinstance(row.decision, Unknown)
    assert "NOT VERIFIED" in row.reason


# --- the KPI tab ------------------------------------------------------------

def test_the_kpis_are_read_not_recomputed():
    k = ph_report.build(reading()).kpis
    assert (k.total_members, k.submitted, k.not_submitted) == (5, 3, 2)
    assert (k.on_time, k.late, k.work_cards) == (0, 3, 11)


def test_the_kpis_reconcile_with_the_employee_rows():
    report = ph_report.build(reading())
    submitted = sum(1 for r in report.rows if r.submitted)
    cards = sum(r.work_cards for r in report.rows)

    assert report.kpis.submitted == submitted
    assert report.kpis.work_cards == cards


def test_a_missing_kpi_row_does_not_remove_the_employee_table():
    report = ph_report.build(reading(kpis=[]))
    assert report.kpis is None
    assert len(report.rows) == 5


# --- the roster gap ---------------------------------------------------------

def test_an_absent_roster_member_is_named_not_zeroed():
    four = [r for r in DEFAULT_SUMMARY if r[3] != "356"]
    report = ph_report.build(reading(summary=four))

    assert len(report.rows) == 4
    assert report.roster_absent == ((356, "Yathushan"),)
    note = " ".join(report.notes)
    assert "356" in note and "not the whole team" in note


def test_nobody_outside_the_roster_appears():
    extra = DEFAULT_SUMMARY + [
        summary_row(999, "Someone Else", "SUBMITTED", "2026-12-07 10:00:00",
                    "ON TIME", 5, 5)]
    report = ph_report.build(reading(summary=extra))

    assert "999" not in {r.staff_id for r in report.rows}
    assert len(report.rows) == 5


def test_rows_are_ordered_by_name():
    names = [r.name for r in ph_report.build(reading()).rows]
    assert names == sorted(names)


# --- a reading that failed --------------------------------------------------

def test_an_unreadable_sheet_shows_no_figures_at_all():
    report = ph_report.build(
        ph_sheet.Reading(ph_sheet.UNAVAILABLE, error="429 quota exceeded"))

    assert not report.is_available
    assert report.rows == ()
    assert "429" in report.unavailable_reason
    assert "cannot be told apart" in report.unavailable_reason


def test_a_readable_sheet_with_no_summary_row_is_a_contract_break():
    r = ph_sheet.Reading(ph_sheet.FRESH, read_at=1.0,
                         tabs={"EOD Summary": [["nothing", "useful"]]})
    report = ph_report.build(r)

    assert not report.is_available
    assert "source-contract break" in report.unavailable_reason


def test_a_stale_reading_says_so_on_the_page():
    report = ph_report.build(reading(state=ph_sheet.STALE,
                                     error="the last refresh failed (429)"))
    assert any("429" in n for n in report.notes)


def test_an_empty_error_never_becomes_a_blank_note():
    report = ph_report.build(reading(error=""))
    assert all(n.strip() for n in report.notes)


# --- task detail ------------------------------------------------------------

def assignment(staff_id, task_id, title, priority="TASK", day=DAY):
    return [day, f"{day}T06:13:01+05:30", f"{day}T09:00:02+05:30", "X",
            str(staff_id), task_id, title, priority, day, "QUEUE", "lead",
            "a", "p", "OPEN", "YES", "PENDING"]


def update(staff_id, task_id, title, status="NO_UPDATE", proof="",
           evidence="NO_PROOF_LINK", day=DAY):
    return [day, f"{day}T09:00:02+05:30", "X", str(staff_id), task_id, title,
            "", status, "notes", proof, evidence, "10:00", "7", "LIVE"]


def test_task_detail_merges_assignments_with_updates():
    report = ph_report.build(reading(
        assignments=[assignment(85, "BP-1", "First")],
        updates=[update(85, "BP-1", "First", proof="http://e.example/1",
                        evidence="PROOF_LINK")]))
    task = {r.staff_id: r for r in report.rows}["85"].tasks[0]

    assert task.task_id == "BP-1"
    assert task.priority == "TASK"
    assert task.has_proof_link


def test_an_assignment_with_no_update_row_is_still_shown():
    """Leaving it out would understate what was assigned."""
    report = ph_report.build(reading(
        assignments=[assignment(85, "BP-2", "Orphan")], updates=[]))
    tasks = {r.staff_id: r for r in report.rows}["85"].tasks

    assert [t.task_id for t in tasks] == ["BP-2"]
    assert tasks[0].status_read_as == "NO UPDATE ROW"


def test_a_task_with_no_proof_link_does_not_claim_one():
    report = ph_report.build(reading(updates=[update(85, "BP-3", "No proof")]))
    assert not {r.staff_id: r for r in report.rows}["85"].tasks[0].has_proof_link


def test_past_day_detail_comes_from_the_archive_tabs():
    r = reading()
    r.tabs[f"Archive Today's Assignments {DAY}"] = (
        BANNER + [ASSIGN_HEADER] + [assignment(85, "BP-OLD", "Archived")])
    r.tabs[f"Archive Employee Task Updates {DAY}"] = (
        BANNER + [UPDATE_HEADER] + [update(85, "BP-OLD", "Archived")])
    # The live tabs hold a different day, as they really do.
    r.tabs["Today's Assignments"] = (
        BANNER + [ASSIGN_HEADER] + [assignment(85, "BP-TODAY", "Live",
                                               day="2026-12-08")])

    report = ph_report.build(r)
    tasks = {x.staff_id: x for x in report.rows}["85"].tasks

    assert [t.task_id for t in tasks] == ["BP-OLD"]
    assert any("Archive Today's Assignments" in n for n in report.notes)


def test_a_day_with_no_detail_anywhere_says_it_is_a_gap_not_a_quiet_day():
    report = ph_report.build(reading(assignments=[], updates=[]))
    note = " ".join(report.notes)

    assert "not a day without tasks" in note
    assert "are not zero" in note


# --- small guarantees -------------------------------------------------------

def test_the_report_is_available_when_it_has_rows():
    assert ph_report.build(reading()).is_available


def test_submitted_is_a_boolean_not_a_truthy_string():
    rows = {r.staff_id: r for r in ph_report.build(reading()).rows}
    assert rows["85"].submitted is True
    assert rows["325"].submitted is False


def test_a_blank_status_reads_not_verified():
    summary = [[f"{DAY}:85", DAY, "Arudchelvi", "85", "", "", "", "3", "1"]]
    row = ph_report.build(reading(summary=summary)).rows[0]

    assert row.submission_status == NOT_VERIFIED
    assert row.timeliness == NOT_VERIFIED
    assert row.submitted is False
