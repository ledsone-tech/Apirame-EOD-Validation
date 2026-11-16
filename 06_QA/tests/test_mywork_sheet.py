"""
Reading the employees' real My Work sheets.

The synthetic cases run everywhere. The cases marked `live` need CSV
exports of the five real sheets in `06_QA/fixtures/mywork/`, which are
git-ignored because they contain staff names and notes. They skip when the
fixtures are absent.
"""

from __future__ import annotations

import sys
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import checks_0900_mywork as chk   # noqa: E402
from collector import mywork_sheet as mw          # noqa: E402

SL = ZoneInfo("Asia/Colombo")
CUTOFF = datetime.combine(datetime(2026, 11, 16).date(), time(9, 0),
                          tzinfo=SL)
FIXTURES = ROOT / "06_QA" / "fixtures" / "mywork"
live = pytest.mark.skipif(not FIXTURES.is_dir()
                          or not any(FIXTURES.glob("*.csv")),
                          reason="real My Work exports not present")

HEADER = ("✏️ MY UPDATE,Updated,Ref,Colour,No,What to do,🔗 Details & data,"
          "When,Status,✏️ MY NOTE,🔗 PROOF LINK,TEAM LEADER,"
          "SUB-TEAM LEADER,MANAGEMENT,✅ WAS THIS TASK RIGHT?,⛔ BLOCKED BY")


def sheet_csv(*rows: str, preamble: int = 3) -> str:
    out = ["pre,,,,,,,,,,,,,,,"] * preamble + [HEADER] + list(rows)
    return "\n".join(out)


def parse(text: str, staff_id: int = 136, employee: str = "Utharsika"):
    return mw.parse_csv(text, staff_id=staff_id, employee=employee,
                        source_sheet_id="SHEET_X")


def row(ref="BP-1001", a="", colour="YELLOW 🟡 NEEDS TO BE DONE",
        what="Do the thing", when="❗ TODAY", status="👉 YOUR TURN",
        note="", proof="", updated="09:22 · 16 Nov"):
    return (f'{a},{updated},{ref},{colour},,{what},link,{when},{status},'
            f'{note},{proof},,,,,')


# ===========================================================================
# Layout
# ===========================================================================

def test_the_header_is_found_wherever_it_sits():
    s = parse(sheet_csv(row(), preamble=7))
    assert s.header_row == 7
    assert s.usable


def test_the_documented_columns_are_where_the_note_says():
    s = parse(sheet_csv(row(a="DONE", note="my note", proof="http://x")))
    t = s.tasks[0]
    assert t.employee_update == mw.A_DONE      # column A
    assert t.bp_ref == "BP-1001"               # column C
    assert t.note == "my note"                 # column J
    assert t.proof_link == "http://x"          # column K


def test_a_missing_required_column_stops_the_read():
    broken = HEADER.replace("🔗 PROOF LINK", "SOMETHING ELSE")
    s = parse("\n".join(["pre"] * 3 + [broken, row()]))
    assert s.read_state == mw.READ_LAYOUT_CHANGED
    assert not s.usable
    assert "PROOF" in s.detail or "k_proof" in s.detail


def test_a_moved_column_is_read_correctly_but_warned_about():
    moved = ("Ref,✏️ MY UPDATE,Updated,Colour,No,What to do,🔗 Details,"
             "When,Status,✏️ MY NOTE,🔗 PROOF LINK,,,,,")
    data = "BP-1001,DONE,09:22,YELLOW 🟡 NEEDS TO BE DONE,,Do it,l,❗ TODAY,s,n,p,,,,,"
    s = parse("\n".join(["pre"] * 3 + [moved, data]))
    assert s.usable
    assert s.tasks[0].bp_ref == "BP-1001"
    assert any("has moved" in w for w in s.warnings)


# ===========================================================================
# Feed health
# ===========================================================================

def test_a_loading_feed_is_a_source_fault():
    s = parse("a,b,c\n,Column A = your update,\n,x,\n✏️ MY UPDATE,Loading...,")
    assert s.read_state == mw.READ_LOADING
    assert s.blocks_green()
    assert "not a finding about the employee" in s.detail


def test_an_empty_export_is_not_an_empty_workload():
    s = parse("")
    assert s.read_state == mw.READ_EMPTY
    assert s.blocks_green()
    assert s.tasks == []


def test_a_table_with_no_bp_rows_is_unusable():
    s = parse(sheet_csv())
    assert s.read_state == mw.READ_EMPTY
    assert s.blocks_green()


def test_the_message_row_is_not_a_task():
    s = parse(sheet_csv(row(ref="BP-MSG"), row(ref="BP-1001")))
    assert [t.bp_ref for t in s.tasks] == ["BP-1001"]


# ===========================================================================
# Column D is a row kind, not a priority
# ===========================================================================

@pytest.mark.parametrize("colour,kind,code", [
    ("LIGHT RED 🔴 URGENT – AFTER RED", mw.KIND_TASK, "P0"),
    ("AMBER 🟠 URGENT – DUE SOON", mw.KIND_TASK, "P1"),
    ("YELLOW 🟡 NEEDS TO BE DONE", mw.KIND_TASK, "P2"),
    ("📢 NOTICE", mw.KIND_NOTICE, None),
    ("⬆️ ESCALATED TO YOU", mw.KIND_ESCALATED, None),
    ("BLUE 🔵 COMPLETED", mw.KIND_COMPLETED, None),
])
def test_every_live_colour_value_is_classified(colour, kind, code):
    """All six values seen across the 137 live rows on 2026-11-16."""
    k, c, _ = mw.classify_kind(colour)
    assert (k, c) == (kind, code)


def test_a_notice_is_not_an_unstructured_task():
    """The bug this guards: 39 real notices were marked unstructured."""
    s = parse(sheet_csv(row(colour="📢 NOTICE", when="")))
    t = s.tasks[0]
    assert t.row_kind == mw.KIND_NOTICE
    assert not t.is_actionable
    assert t.is_structured
    assert t.missing_fields() == []


def test_a_completed_row_is_not_actionable():
    s = parse(sheet_csv(row(colour="BLUE 🔵 COMPLETED")))
    assert not s.tasks[0].is_actionable


def test_an_escalated_row_is_actionable_without_a_priority_band():
    s = parse(sheet_csv(row(colour="⬆️ ESCALATED TO YOU")))
    t = s.tasks[0]
    assert t.is_actionable
    assert t.priority_code is None
    assert t.is_structured


def test_an_ordinary_task_without_a_band_is_unstructured():
    s = parse(sheet_csv(row(colour="")))
    t = s.tasks[0]
    assert t.row_kind == mw.KIND_UNKNOWN
    assert not t.is_actionable


# ===========================================================================
# Column A is the employee; column I is the system
# ===========================================================================

@pytest.mark.parametrize("raw,expected", [
    ("DONE", mw.A_DONE), ("done.", mw.A_DONE), ("Completed", mw.A_DONE),
    ("50%", mw.A_PARTIAL), ("50 %", mw.A_PARTIAL),
    ("BLOCKED", mw.A_BLOCKED), ("waiting on supplier", mw.A_BLOCKED),
    ("STARTED", mw.A_STARTED), ("in progress", mw.A_STARTED),
    ("OK", mw.A_VALIDATED), ("VALIDATED", mw.A_VALIDATED),
    ("CHALLENGE", mw.A_CHALLENGE), ("not mine", mw.A_CHALLENGE),
    ("", mw.A_NONE),
    ("qwerty", mw.A_UNREADABLE),
])
def test_column_a_is_read_as_the_employees_own_claim(raw, expected):
    assert mw.classify_update(raw) == expected


def test_the_system_status_is_never_read_as_an_employee_update():
    """Column I says 'in progress'; the employee typed nothing."""
    s = parse(sheet_csv(row(a="", status="⏳ in progress")))
    t = s.tasks[0]
    assert t.system_status == "⏳ in progress"
    assert t.employee_update == mw.A_NONE
    assert not t.has_employee_update


# ===========================================================================
# No update timestamp exists
# ===========================================================================

def test_no_task_carries_an_update_time():
    s = parse(sheet_csv(row(a="DONE")))
    t = s.tasks[0]
    assert t.update_at is None
    assert t.update_time_verifiable is False


def test_the_feed_refresh_time_is_labelled_as_such():
    s = parse(sheet_csv(row(), row(ref="BP-1002")))
    assert s.feed_refreshed_raw == "09:22 · 16 Nov"
    note = mw.feed_refresh_note(s)
    assert "not when anyone updated" in note


# ===========================================================================
# Due dates and identity
# ===========================================================================

@pytest.mark.parametrize("when,label,overdue", [
    ("⚠️ OVERDUE (02 Nov)", "OVERDUE (02 Nov)", True),
    ("❗ TODAY", "TODAY", False),
    ("THIS MONTH", "THIS MONTH", False),
    ("", None, False),
])
def test_due_information_is_read(when, label, overdue):
    got_label, got_overdue = mw.classify_due(when)
    assert (got_label, got_overdue) == (label, overdue)


def test_tasks_are_keyed_by_bp_reference_not_row():
    s = parse(sheet_csv(row(ref="BP-2"), row(ref="BP-1")))
    assert set(s.by_ref()) == {"BP-1", "BP-2"}


def test_a_duplicate_reference_is_reported():
    s = parse(sheet_csv(row(ref="BP-1"), row(ref="BP-1")))
    assert s.duplicates() == ["BP-1"]


def test_a_non_bp_reference_is_skipped_and_warned():
    s = parse(sheet_csv(row(ref="row 14"), row(ref="BP-1")))
    assert [t.bp_ref for t in s.tasks] == ["BP-1"]


# ===========================================================================
# The 09:00 check
# ===========================================================================

def run_one(sheet):
    return chk.check_employee(sheet, snapshot_at=CUTOFF)


def test_a_broken_feed_is_never_a_missing_assignment():
    s = parse("✏️ MY UPDATE,Loading...,")
    r = run_one(s)
    assert r.result == chk.SOURCE_UNAVAILABLE
    assert r.result != chk.NO_ACTIONABLE_WORK
    assert "Nothing can be concluded" in r.reason


def test_nothing_is_ever_counted_as_verified_before_the_cutoff():
    s = parse(sheet_csv(row(a="DONE"), row(ref="BP-2", a="50%")))
    r = run_one(s)
    assert r.updates_verified_by_0900 == 0
    assert chk.AS_OF_NOT_VERIFIABLE in r.reason


def test_an_untouched_task_at_0900_is_not_a_failure():
    s = parse(sheet_csv(row(a="")))
    r = run_one(s)
    assert r.result == chk.ASSIGNED
    assert r.tasks_in_scope == 1


def test_notices_are_counted_apart_from_tasks():
    s = parse(sheet_csv(row(ref="BP-1"),
                        row(ref="BP-2", colour="📢 NOTICE", when="")))
    r = run_one(s)
    assert r.tasks_in_scope == 1
    assert r.notices == 1
    assert r.unstructured == 0


def test_overdue_work_is_reported_without_new_assignments():
    """'No new assignment today' is not 'no actionable work'."""
    s = parse(sheet_csv(row(when="⚠️ OVERDUE (02 Nov)")))
    r = run_one(s)
    assert r.new_today == 0
    assert r.open_actionable == 1
    assert r.overdue == 1
    assert r.result == chk.ASSIGNED


def test_the_work_first_task_is_the_most_urgent_overdue_one():
    s = parse(sheet_csv(
        row(ref="BP-1", colour="YELLOW 🟡 NEEDS TO BE DONE", when="❗ TODAY"),
        row(ref="BP-2", colour="LIGHT RED 🔴 URGENT – AFTER RED",
            when="⚠️ OVERDUE (02 Nov)")))
    r = run_one(s)
    assert r.work_first_ref == "BP-2"
    assert r.highest_priority == "P0"


def test_an_unreadable_column_a_is_a_finding():
    s = parse(sheet_csv(row(a="qwerty")))
    r = run_one(s)
    assert chk.C_UNREADABLE_UPDATE in [f["code"] for f in r.findings]


def test_task_rows_carry_the_source_sheet_and_the_stable_id():
    s = parse(sheet_csv(row()))
    snap = chk.run([s], work_date="2026-11-16", snapshot_at=CUTOFF)
    tr = snap.task_rows()[0]
    assert tr["Task ID"] == "BP-1001"
    assert tr["Source Sheet ID"] == "SHEET_X"
    assert tr["Update Time"] == chk.AS_OF_NOT_VERIFIABLE


def test_the_snapshot_run_key_is_stable_for_a_work_date():
    s = parse(sheet_csv(row()))
    a = chk.run([s], work_date="2026-11-16", snapshot_at=CUTOFF)
    b = chk.run([s], work_date="2026-11-16", snapshot_at=CUTOFF)
    assert a.run_key == b.run_key == "2026-11-16:ASSIGNMENT_0900:T18"


def test_the_snapshot_is_pinned_to_the_cutoff_not_the_clock():
    s = parse(sheet_csv(row()))
    snap = chk.run([s], work_date="2026-11-16", snapshot_at=CUTOFF)
    assert snap.snapshot_at.startswith("2026-11-16T09:00:00")


def test_one_summary_row_per_employee():
    sheets = [parse(sheet_csv(row()), staff_id=i, employee=f"E{i}")
              for i in (85, 122, 136)]
    snap = chk.run(sheets, work_date="2026-11-16", snapshot_at=CUTOFF)
    assert len(snap.rows()) == 3
    assert [r["Staff ID"] for r in snap.detail_rows()] == [85, 122, 136]


def test_the_summary_row_has_every_column_the_brief_lists():
    s = parse(sheet_csv(row()))
    snap = chk.run([s], work_date="2026-11-16", snapshot_at=CUTOFF)
    r = snap.detail_rows()[0]
    for col in ("Work Date", "Snapshot At", "Employee", "Staff ID",
                "Total Tasks in Scope", "New Assignments Today",
                "Open Actionable Tasks", "Overdue Tasks",
                "Structured Tasks", "Unstructured Tasks",
                "Highest Priority", "Work on First Task ID",
                "Updates Verified by 09:00",
                "No Update / Unknown Timestamp", "Feed Health",
                "Assignment QA Result", "Exact Error / Reason"):
        assert col in r, col


def test_no_result_is_a_pass_or_a_score():
    s = parse(sheet_csv(row()))
    snap = chk.run([s], work_date="2026-11-16", snapshot_at=CUTOFF)
    text = " ".join(str(v) for r in snap.rows() for v in r.values()).upper()
    assert "PASS" not in text
    assert "SCORE" not in text
    assert "FAIL" not in text


# ===========================================================================
# Against the real sheets
# ===========================================================================

@live
def test_all_five_real_sheets_are_mapped_and_read():
    import run_0900_mywork as runner
    sheets = runner.read_all(FIXTURES, runner.load_sources())
    assert len(sheets) == 5
    assert sorted(s.staff_id for s in sheets) == [85, 122, 136, 325, 356]
    for s in sheets:
        assert s.source_sheet_id


@live
def test_the_real_layout_matches_the_documented_one():
    import run_0900_mywork as runner
    for s in runner.read_all(FIXTURES, runner.load_sources()):
        if not s.usable:
            continue
        assert s.header_row == 3, s.employee
        assert s.warnings == [], s.warnings


@live
def test_the_real_sheets_produce_no_false_unstructured_finding():
    """The regression that matters: notices are not missing priorities."""
    import run_0900_mywork as runner
    sheets = runner.read_all(FIXTURES, runner.load_sources())
    snap = chk.run(sheets, work_date="2026-11-16", snapshot_at=CUTOFF)
    assert snap.totals()["unstructured"] == 0


@live
def test_the_loading_feed_is_detected_on_the_real_sheet():
    import run_0900_mywork as runner
    sheets = runner.read_all(FIXTURES, runner.load_sources())
    bad = [s for s in sheets if not s.usable]
    assert bad, "expected at least one unavailable feed in the fixtures"
    for s in bad:
        r = run_one(s)
        assert r.result == chk.SOURCE_UNAVAILABLE


@live
def test_no_real_task_claims_a_verifiable_update_time():
    import run_0900_mywork as runner
    sheets = runner.read_all(FIXTURES, runner.load_sources())
    for s in sheets:
        for t in s.tasks:
            assert t.update_at is None
            assert not t.update_time_verifiable


@live
def test_every_real_task_row_has_a_bp_reference():
    import run_0900_mywork as runner
    for s in runner.read_all(FIXTURES, runner.load_sources()):
        for t in s.tasks:
            assert t.bp_ref.startswith("BP-")


# ===========================================================================
# A lead's oversight rows are not their own work
# ===========================================================================

def test_a_team_oversight_row_is_not_the_leads_own_task():
    """Column E says "your team's tasks to check"; the task belongs to the
    member. The database confirms one owner per BP id."""
    s = parse(sheet_csv(
        ",09:22 · 16 Nov,BP-1,YELLOW 🟡 NEEDS TO BE DONE,your team's tasks "
        "to check,APPROVE for Jathisha,l,❗ TODAY,s,,,,,,,"))
    t = s.tasks[0]
    assert t.source_label == "your team's tasks to check"
    assert t.is_team_oversight
    assert not t.is_actionable


def test_an_own_task_is_not_oversight():
    s = parse(sheet_csv(row() .replace(",,Do the thing", ",from the PH bot,"
                                       "Do the thing")))
    assert not s.tasks[0].is_team_oversight
    assert s.tasks[0].is_actionable


def test_oversight_rows_are_counted_separately():
    s = parse(sheet_csv(
        row(ref="BP-1"),
        ",09:22,BP-2,YELLOW 🟡 NEEDS TO BE DONE,your team's tasks to check,"
        "APPROVE for X,l,❗ TODAY,s,,,,,,,"))
    r = run_one(s)
    assert r.tasks_in_scope == 1
    assert r.team_oversight == 1


@live
def test_the_sub_team_lead_is_not_charged_with_her_members_tasks():
    import run_0900_mywork as runner
    sheets = {s.staff_id: s for s in
              runner.read_all(FIXTURES, runner.load_sources())}
    uth = run_one(sheets[136])
    assert uth.team_oversight > 0, "expected oversight rows on the lead"
    own = [t for t in sheets[136].tasks if t.is_actionable]
    assert all(not t.is_team_oversight for t in own)
    assert uth.tasks_in_scope == len(own)
