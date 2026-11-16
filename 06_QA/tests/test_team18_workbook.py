"""
The Team 18 .xlsx that becomes the Google Spreadsheet.

These are structural: they check the workbook that gets uploaded. The
formulas themselves can only be proven by Google computing them, which was
done by uploading and reading the values back - recorded in
09_Documentation/TEAM18_SHEET_PHASE1.md.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import build_team18_workbook as bw               # noqa: E402
from collector import task_identity as ti        # noqa: E402
from collector import task_queue as tq           # noqa: E402


@pytest.fixture(scope="module")
def wb(tmp_path_factory):
    out = tmp_path_factory.mktemp("wbk") / "t18.xlsx"
    bw.build(out)
    return load_workbook(out)


# --- structure ------------------------------------------------------------

def test_the_workbook_has_exactly_the_eight_required_tabs(wb):
    assert wb.sheetnames == list(bw.TABS)


def test_the_tab_names_match_the_brief():
    assert bw.TABS == (
        "Central Task Queue", "Employee Task Updates", "09-00 Assignment QA",
        "15-00 EOD Validation", "Priority Task Summary",
        "Escalation History", "Validation Errors", "Daily Archive Index")


def test_every_tab_freezes_its_header(wb):
    for name in bw.TABS:
        assert wb[name].freeze_panes == f"A{bw.R_DATA}", name


def test_every_tab_has_a_filter_on_the_header_row(wb):
    for name in bw.TABS:
        assert wb[name].auto_filter.ref is not None, name


def test_every_tab_carries_the_disclaimer(wb):
    for name in bw.TABS:
        assert "NOT VERIFIED" in str(wb[name].cell(bw.R_NOTE, 1).value), name


def test_the_disclaimer_refuses_to_score_anyone():
    d = bw.DISCLAIMER
    assert "A DONE claim is not verified work" in d
    assert "No score, PASS or FAIL is issued" in d
    assert "never a finding about an employee" in d


# --- the entry area -------------------------------------------------------

def test_the_queue_has_every_field_the_brief_lists(wb):
    headers = [c.value for c in wb[bw.TAB_QUEUE][bw.R_HEAD]]
    for required in ("Task ID", "Assigned To", "Publisher", "Task Title",
                     "Instructions", "Deliverable", "Acceptance Criteria",
                     "Priority", "Assignment Date", "Deadline",
                     "Current Status", "Created At", "Sync Status"):
        assert required in headers, required


def test_the_updates_tab_has_every_field_the_brief_lists(wb):
    headers = [c.value for c in wb[bw.TAB_UPDATES][bw.R_HEAD]]
    for required in ("Task ID", "Employee", "Status", "Work Notes",
                     "Proof Link", "Updated At", "Validation Result"):
        assert required in headers, required


def test_the_five_employee_statuses_are_offered():
    assert set(bw.EMPLOYEE_STATUSES) == {
        "DONE_CLAIMED", "PARTIAL", "NOT_DONE", "BLOCKED", "IN_PROGRESS"}


def test_the_queue_offers_the_full_status_vocabulary():
    assert set(bw.QUEUE_STATUSES) == set(tq.ALL_STATUSES)


# --- dropdowns ------------------------------------------------------------

def _dv_for(ws, col_letter):
    out = []
    for dv in ws.data_validations.dataValidation:
        if any(str(r).startswith(f"{col_letter}{bw.R_DATA}")
               for r in dv.sqref.ranges):
            out.append(dv)
    return out


def test_the_queue_has_dropdowns_on_every_controlled_column(wb):
    ws = wb[bw.TAB_QUEUE]
    for header in ("Assigned To", "Publisher", "Priority", "Current Status",
                   "Sync Status"):
        assert _dv_for(ws, bw.Q[header]), header


def test_the_updates_tab_has_dropdowns_for_task_employee_and_status(wb):
    ws = wb[bw.TAB_UPDATES]
    for header in ("Task ID", "Employee", "Status"):
        assert _dv_for(ws, bw.U[header]), header


def test_the_task_id_dropdown_points_at_the_queue(wb):
    dv = _dv_for(wb[bw.TAB_UPDATES], bw.U["Task ID"])[0]
    assert bw.TAB_QUEUE in dv.formula1


def test_the_priority_dropdown_offers_exactly_p0_to_p3(wb):
    dv = _dv_for(wb[bw.TAB_QUEUE], bw.Q["Priority"])[0]
    assert dv.formula1 == '"P0,P1,P2,P3"'


def test_the_publisher_dropdown_lists_only_the_three_named_publishers(wb):
    dv = _dv_for(wb[bw.TAB_QUEUE], bw.Q["Publisher"])[0]
    assert set(dv.formula1.strip('"').split(",")) == {
        "Sathees", "Utharsika", "MD"}


def test_the_sync_dropdown_matches_the_code(wb):
    dv = _dv_for(wb[bw.TAB_QUEUE], bw.Q["Sync Status"])[0]
    assert set(dv.formula1.strip('"').split(",")) == set(ti.SYNC_STATES)


# --- required-field checking ---------------------------------------------

def test_the_required_field_check_is_a_formula_not_a_typed_value(wb):
    ws = wb[bw.TAB_QUEUE]
    col = bw.QUEUE_HEADERS.index("Required Fields") + 1
    assert str(ws.cell(bw.R_DATA, col).value).startswith("=")


def test_the_missing_column_names_each_absent_field(wb):
    ws = wb[bw.TAB_QUEUE]
    f = str(ws.cell(bw.R_DATA,
                    bw.QUEUE_HEADERS.index("Missing") + 1).value)
    for label in ("assignee", "publisher", "title", "deliverable",
                  "acceptance criteria", "priority", "deadline"):
        assert f'"{label}"' in f, label


def test_a_deadline_before_the_assignment_is_caught(wb):
    f = str(wb[bw.TAB_QUEUE].cell(
        bw.R_DATA, bw.QUEUE_HEADERS.index("Missing") + 1).value)
    assert "deadline before assignment" in f


def test_the_update_validation_checks_ownership_and_reasons(wb):
    f = str(wb[bw.TAB_UPDATES].cell(
        bw.R_DATA, bw.UPD_HEADERS.index("Why") + 1).value)
    assert "task id not in the queue" in f
    assert "this task belongs to" in f
    assert "a reason is required" in f
    assert "no proof link - stays REVIEW" in f


# --- identity, not row position -------------------------------------------

def test_phase_1_issues_temporary_ids_and_leaves_bp_ref_empty(wb):
    ws = wb[bw.TAB_QUEUE]
    tid = bw.QUEUE_HEADERS.index("Task ID") + 1
    bp = bw.QUEUE_HEADERS.index("BP Ref (Phase 2)") + 1
    seen = 0
    for r in range(bw.R_DATA, bw.R_DATA + 20):
        v = ws.cell(r, tid).value
        if not v:
            continue
        seen += 1
        assert ti.is_temp_ref(v), v
        assert not ws.cell(r, bp).value
    assert seen >= 9


def test_every_sample_task_id_is_unique():
    ids = [r[0] for r in bw.sample_queue()]
    assert len(ids) == len(set(ids))


def test_every_sample_update_points_at_a_real_task():
    ids = {r[0] for r in bw.sample_queue()}
    for u in bw.sample_updates():
        assert u[1] in ids, u


def test_the_no_update_count_requires_the_assignees_own_update(wb):
    """Two weaker formulas were wrong; this guards the fix."""
    f = str(wb[bw.TAB_EOD].cell(bw.R_DATA, 9).value)
    assert "COUNTIFS(" in f
    assert "Employee" in f or "$C$" in f
    assert "SUMPRODUCT" in f


def test_structured_counts_the_same_population_as_assigned(wb):
    """Structured must never exceed Assigned once a task completes."""
    ws = wb[bw.TAB_QA]
    structured = str(ws.cell(bw.R_DATA, 4).value)
    assert "<>VERIFIED_COMPLETED" in structured
    assert "<>SYSTEM_CLOSED" in structured


def test_highest_priority_does_not_use_minifs_on_text(wb):
    """MINIFS over a text column silently returns 0."""
    f = str(wb[bw.TAB_QA].cell(bw.R_DATA, 7).value)
    assert "MINIFS" not in f
    assert '"P0"' in f and '"P3"' in f


# --- reordering -----------------------------------------------------------

def test_reordering_the_rows_changes_no_formula(tmp_path):
    """Row order is presentation. Every formula must be identical."""
    a = tmp_path / "a.xlsx"
    b = tmp_path / "b.xlsx"
    bw.build(a)
    bw.build(b, shuffle_seed=7)
    wa, wbk = load_workbook(a), load_workbook(b)
    for tab in (bw.TAB_QA, bw.TAB_EOD, bw.TAB_PRIORITY):
        for row in wa[tab].iter_rows(min_row=bw.R_DATA):
            for cell in row:
                other = wbk[tab].cell(cell.row, cell.column).value
                assert other == cell.value, (tab, cell.coordinate)


def test_a_shuffled_queue_holds_the_same_task_ids(tmp_path):
    a, b = tmp_path / "a.xlsx", tmp_path / "b.xlsx"
    bw.build(a)
    bw.build(b, shuffle_seed=3)

    def ids(path):
        ws = load_workbook(path)[bw.TAB_QUEUE]
        col = bw.QUEUE_HEADERS.index("Task ID") + 1
        return {ws.cell(r, col).value
                for r in range(bw.R_DATA, bw.R_DATA + 30)
                if ws.cell(r, col).value}

    assert ids(a) == ids(b)


def test_the_extra_task_scenario_adds_one_task_and_one_update():
    base_q, base_u = bw.scenario_rows(None, False)
    more_q, more_u = bw.scenario_rows(None, True)
    assert len(more_q) == len(base_q) + 1
    assert len(more_u) == len(base_u) + 1
    assert more_q[-1][0] == "TMP-18-0010"


# --- the archive ----------------------------------------------------------

def test_the_archive_tab_has_a_header_and_no_rows(wb):
    ws = wb[bw.TAB_ARCHIVE]
    assert [c.value for c in ws[bw.R_HEAD]][0] == "Run Key"
    assert ws.cell(bw.R_DATA, 1).value is None


def test_the_archive_banner_says_append_only(wb):
    assert "APPEND ONLY" in str(wb[bw.TAB_ARCHIVE].cell(bw.R_TITLE, 1).value)


# --- escalation -----------------------------------------------------------

def test_all_five_tiers_appear_in_the_requested_order(wb):
    ws = wb[bw.TAB_ESC]
    got = [ws.cell(bw.R_DATA + i, 7).value for i in range(5)]
    assert got == ["Utharsika - Subleader", "Bietrick - Main leader",
                   "HR / Arun - Management", "Suman - Supervisor",
                   "Rajiv - Admin"]


def test_every_tier_is_suppressed_and_carries_a_blocker(wb):
    ws = wb[bw.TAB_ESC]
    for i in range(5):
        assert ws.cell(bw.R_DATA + i, 9).value == "SUPPRESSED_UNAPPROVED"
        assert ws.cell(bw.R_DATA + i, 13).value


# --- the sheet never scores anyone ---------------------------------------

def test_no_cell_anywhere_issues_a_pass_or_a_score(wb):
    for name in bw.TABS:
        ws = wb[name]
        for row in ws.iter_rows(min_row=bw.R_HEAD):
            for cell in row:
                v = str(cell.value or "").upper()
                if cell.row == bw.R_NOTE:
                    continue
                assert "PASS" not in v, (name, cell.coordinate)
                assert "SCORE" not in v, (name, cell.coordinate)
