"""Read the generated workbook back and validate it against the stored snapshot.

Phase 5 item 9: every task id and every employee mapping is checked against the
source records, not against the code that wrote them.
"""
from __future__ import annotations

import json
from pathlib import Path

import openpyxl
import pytest

ROOT = Path(__file__).resolve().parent.parent
SNAP_DIR = ROOT / "snapshots" / "2026-12-03"
REPORTS = ROOT / "reports"
HEADER_ROW = 4
FIRST = 5

ORIGINAL_TABS = ["Daily Overview", "Assigned Tasks", "Activity & EOD",
                 "Task Reconciliation", "Rules & Access"]
TEMPLATE = Path.home() / "Downloads" / "eBay_Daily_Task_EOD_Validation_Template_2026-12-03.xlsx"


def _latest():
    files = sorted(REPORTS.glob("eBay_EOD_Validation_*.xlsx"))
    if not files:
        pytest.skip("no generated workbook yet; run python -m collector.workbook")
    return files[-1]


@pytest.fixture(scope="module")
def wb():
    return openpyxl.load_workbook(_latest(), data_only=True)


@pytest.fixture(scope="module")
def bundle():
    path = SNAP_DIR / "details.json"
    if not path.exists():
        pytest.skip("no details.json yet")
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def snap():
    return json.loads((SNAP_DIR / "0900.json").read_text(encoding="utf-8"))


def _rows(ws):
    headers = [c.value for c in ws[HEADER_ROW]]
    out = []
    for row in ws.iter_rows(min_row=FIRST, values_only=True):
        if not any(v not in (None, "") for v in row):
            continue
        out.append({h: v for h, v in zip(headers, row) if h})
    return out


# --- structure --------------------------------------------------------------------------------

def test_all_five_original_tabs_survive(wb):
    for tab in ORIGINAL_TABS:
        assert tab in wb.sheetnames


def test_extra_tabs_were_added_not_substituted(wb):
    assert "Task Evidence Details" in wb.sheetnames
    assert "READ ME FIRST" in wb.sheetnames
    assert len(wb.sheetnames) == len(ORIGINAL_TABS) + 2


def test_read_me_is_the_first_tab(wb):
    assert wb.sheetnames[0] == "READ ME FIRST"


def test_read_me_states_the_review_count_and_never_a_fail(wb, bundle):
    review = sum(1 for e in bundle["evaluations"].values() if e["qa_provisional"] == "REVIEW")
    ws = wb["READ ME FIRST"]
    found = {}
    for row in ws.iter_rows(min_row=1, max_col=2, values_only=True):
        # setdefault, not assignment: the LEGEND section repeats these words as
        # labels with no value, and would otherwise clear the counts above it.
        if row[0]:
            found.setdefault(str(row[0]).strip(), row[1])
    assert found.get("REVIEW") == review
    assert found.get("FAIL") == 0


@pytest.mark.skipif(not TEMPLATE.exists(), reason="template not present")
def test_headers_match_the_template_exactly(wb):
    tpl = openpyxl.load_workbook(TEMPLATE)
    for tab in ORIGINAL_TABS:
        want = [c.value for c in tpl[tab][HEADER_ROW]]
        got = [c.value for c in wb[tab][HEADER_ROW]]
        assert got[:len(want)] == want, tab


# --- every task id and employee ---------------------------------------------------------------

@pytest.mark.parametrize("tab,column", [
    ("Assigned Tasks", "Task ID"),
    ("Task Reconciliation", "Task ID"),
    ("Task Evidence Details", "Task ID"),
])
def test_every_task_id_appears_exactly_once(wb, bundle, tab, column):
    ids = [str(r[column]) for r in _rows(wb[tab])]
    assert len(ids) == len(set(ids)), "duplicate task id in %s" % tab
    assert set(ids) == set(bundle["details"]), "task ids differ from the source in %s" % tab


def test_every_employee_maps_to_the_source_key(wb, bundle):
    """Name and key must agree with the API record for that exact task."""
    for row in _rows(wb["Task Evidence Details"]):
        task = bundle["details"][str(row["Task ID"])]["task"]
        assert str(row["Employee"]) == str(task["assignee_name"])
        assert str(row["Employee Key"]) == str(task["assignee"])


def test_overview_covers_every_employee_and_totals_to_the_task_count(wb, bundle):
    rows = _rows(wb["Daily Overview"])
    source = {}
    for t in bundle["details"].values():
        source.setdefault(t["task"]["assignee_name"], 0)
        source[t["task"]["assignee_name"]] += 1
    assert {r["Employee"] for r in rows} == set(source)
    for r in rows:
        assert int(r["Assigned Tasks"]) == source[r["Employee"]]
    assert sum(int(r["Assigned Tasks"]) for r in rows) == len(bundle["details"])


def test_task_type_counts_add_up_per_employee(wb):
    for r in _rows(wb["Daily Overview"]):
        parts = int(r["Optimization"]) + int(r["New Listing"]) + int(r["Manual / Other"])
        assert parts == int(r["Assigned Tasks"]), r["Employee"]


# --- the EOD columns stay empty ---------------------------------------------------------------

@pytest.mark.parametrize("tab,column", [
    ("Daily Overview", "EOD Submitted At"),
    ("Activity & EOD", "EOD Submitted At"),
    ("Task Reconciliation", "EOD Submitted At"),
])
def test_eod_timestamp_columns_are_empty(wb, tab, column):
    for row in _rows(wb[tab]):
        assert row.get(column) in (None, ""), "%s!%s was filled in" % (tab, column)


@pytest.mark.parametrize("tab,column", [
    ("Daily Overview", "EOD Status"),
    ("Task Reconciliation", "EOD Recorded?"),
    ("Task Reconciliation", "Submitted by 17:45?"),
])
def test_eod_judgement_columns_say_no_source(wb, tab, column):
    for row in _rows(wb[tab]):
        assert "NO SOURCE" in str(row.get(column) or ""), "%s!%s" % (tab, column)


def test_no_work_submitted_timestamp_leaked_into_an_eod_column(wb, bundle):
    submitted = {
        str(t["task"].get("work_submitted_at"))
        for t in bundle["details"].values() if t["task"].get("work_submitted_at")
    }
    for tab in ("Daily Overview", "Activity & EOD", "Task Reconciliation"):
        for row in _rows(wb[tab]):
            assert str(row.get("EOD Submitted At") or "") not in submitted or not row.get("EOD Submitted At")


# --- no fabricated verdicts -------------------------------------------------------------------

def test_no_fail_appears_anywhere_in_the_qa_columns(wb):
    for row in _rows(wb["Task Reconciliation"]):
        assert str(row["Final QA Decision"]).upper() != "FAIL"


def test_qa_is_labelled_provisional(wb):
    assert any("PROVISIONAL" in str(r.get("Reviewer Notes") or "")
               for r in _rows(wb["Daily Overview"]))


def test_capture_time_is_disclosed_not_rounded_to_0900(wb, snap):
    actual = snap["captured_at_colombo"][11:19]
    banner = str(wb["Assigned Tasks"].cell(2, 1).value)
    assert snap["captured_at_colombo"] in banner
    assert actual != "09:00:00"


def test_assignment_created_at_is_reported_absent_not_guessed(wb):
    for row in _rows(wb["Assigned Tasks"]):
        assert "NO SOURCE" in str(row["Assignment Created At"])


def test_every_evidence_row_carries_its_source_endpoint(wb):
    for row in _rows(wb["Task Evidence Details"]):
        assert str(row["Source Endpoint"]) == "GET /api/v1/lod/tasks/%s" % row["Task ID"]


def test_the_known_mismatch_is_recorded(wb, bundle):
    """Task 1351 asked for title and images; item_specifics moved instead."""
    if "1351" not in bundle["details"]:
        pytest.skip("task 1351 not in this snapshot")
    row = next(r for r in _rows(wb["Task Evidence Details"]) if str(r["Task ID"]) == "1351")
    assert row["Instruction Coverage"] == "MISMATCH"
    assert str(row["QA (PROVISIONAL)"]) == "REVIEW"
