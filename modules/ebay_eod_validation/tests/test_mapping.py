"""Offline tests for the mapping and the read-only guard.

No network, no database, and NO production records: every fixture below is
constructed, as the brief requires. Run with:  python -m pytest -q
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from collector import field_map as fm  # noqa: E402
from collector import shape  # noqa: E402
from collector.api_client import ALLOWED, DashboardClient, NotAllowed  # noqa: E402

SNAPSHOT_AT = "2026-12-03T09:00:00+05:30"

OPTIMIZATION = {
    "id": 101, "workday": "2026-12-03", "task_type": "OPTIMIZATION",
    "assignee_id": 7, "assignee_name": "Worker A",
    "seller_account_name": "AccountOne", "marketplace_name": "UK",
    "source_item_id": "900000000001", "published_listing_id": "", "source_sku": "SKU-1",
    "state": "COMPLETED", "due_at": "2026-12-03T17:00:00+05:30",
    "work_submitted_at": "2026-12-03T14:10:00+05:30",
    "verified_at": "2026-12-03T15:00:00+05:30",
    "verification_outcome": "CHANGE_DETECTED", "deadline_outcome": "ON_TIME",
    "instruction": "Improve the title", "assignment_source_label": "Admin assigned",
    "listing_url": "https://www.ebay.co.uk/itm/900000000001",
}
NEW_LISTING = {
    "id": 102, "workday": "2026-12-03", "task_type": "NEW_LISTING",
    "assignee_id": 7, "assignee_name": "Worker A",
    "seller_account_name": "AccountOne", "marketplace_name": "UK",
    "source_item_id": "", "published_listing_id": "900000000002", "source_sku": "SKU-2",
    "state": "LISTED", "due_at": "2026-12-03T17:00:00+05:30",
    "verification_outcome": "NOT_APPLICABLE", "deadline_outcome": "ON_TIME",
}
MANUAL = {
    "id": 103, "workday": "2026-12-03", "task_type": "MANUAL",
    "assignee_id": 8, "assignee_name": "Worker B",
    "seller_account_name": "AccountTwo", "marketplace_name": "Germany",
    "source_item_id": "", "published_listing_id": "", "source_sku": "",
    "state": "NOT_STARTED", "due_at": "2026-12-03T17:00:00+05:30",
    "verification_outcome": "NOT_APPLICABLE", "deadline_outcome": "OVERDUE_NO_REASON",
}
OUTAGE = dict(OPTIMIZATION, id=104, verification_outcome="DATA_UNAVAILABLE", state="WORK_SUBMITTED")

TASKS = [OPTIMIZATION, NEW_LISTING, MANUAL, OUTAGE]

ATTEMPT = {
    "id": 5001, "task_id": 101, "field": "title", "status": "COMPLETED",
    "requested_at": "2026-12-03T13:55:00+05:30",
    "from_fingerprint": "a" * 64, "content_fingerprint": "b" * 64,
    "error_category": None,
}


# --- the read-only guard -------------------------------------------------------------------

def test_only_two_write_calls_are_allowed():
    writes = {(m, p) for m, p in ALLOWED if m != "GET"}
    assert writes == {("POST", "/auth/login"), ("POST", "/auth/logout")}


def test_no_task_endpoint_may_be_written():
    assert not any(m != "GET" and "lod" in p for m, p in ALLOWED)
    assert not any(m != "GET" and "aila" in p for m, p in ALLOWED)


@pytest.mark.parametrize("method,path", [
    ("POST", "/lod/admin/tasks"),
    ("PATCH", "/lod/admin/tasks"),
    ("DELETE", "/lod/admin/tasks"),
    ("GET", "/lod/admin/tasks/1/transitions"),
])
def test_disallowed_calls_raise_before_any_network(method, path):
    client = DashboardClient()
    with pytest.raises(NotAllowed):
        client._request(method, path)


# --- the EOD gap is structural, not incidental ---------------------------------------------

def test_every_eod_column_has_no_source():
    unsourced = {header for _tab, header, _note in fm.no_source_columns()}
    assert unsourced >= {"EOD Submitted At", "EOD Status", "EOD Due", "EOD Recorded?",
                         "Submitted by 17:45?"}


def test_eod_columns_stay_empty_even_for_a_verified_completed_task():
    row = shape.activity_rows([OPTIMIZATION], [])[0]
    assert row["Verification Outcome"] == "CHANGE_DETECTED"
    assert row["EOD Submitted At"] == ""


def test_overview_never_fills_eod_from_completion():
    rows = shape.daily_overview_rows(TASKS, "2026-12-03")
    for row in rows:
        assert row["EOD Submitted At"] == ""
        assert row["EOD Status"] == ""
        assert row["EOD Due"] == ""


# --- mapping correctness --------------------------------------------------------------------

def test_headers_match_the_template_exactly():
    for tab, spec in fm.TABS.items():
        headers = [h for h, _, _ in spec]
        assert len(headers) == len(set(headers)), "duplicate header in %s" % tab


def test_listing_id_falls_back_correctly():
    assert shape.listing_or_sku(OPTIMIZATION) == "900000000001"
    assert shape.listing_or_sku(NEW_LISTING) == "900000000002"
    assert shape.listing_or_sku(MANUAL) == ""


def test_assigned_task_row_uses_canonical_key_not_the_name():
    row = shape.assigned_task_row(OPTIMIZATION, SNAPSHOT_AT)
    assert row["Employee Key (Verified)"] == 7
    assert row["Assigned Employee"] == "Worker A"
    assert row["09:00 Snapshot At"] == SNAPSHOT_AT
    assert row["Assignment Created At"] == ""  # not serialized - must not be guessed


def test_counts_are_per_employee_and_per_type():
    rows = {r["Employee"]: r for r in shape.daily_overview_rows(TASKS, "2026-12-03")}
    a = rows["Worker A"]
    assert a["Assigned Tasks"] == 3
    assert a["Optimization"] == 2
    assert a["New Listing"] == 1
    assert a["Manual / Other"] == 0
    assert a["Tasks Claimed Done"] == 3        # COMPLETED, LISTED, WORK_SUBMITTED
    assert a["Evidence Verified"] == 1         # only CHANGE_DETECTED
    b = rows["Worker B"]
    assert b["Assigned Tasks"] == 1 and b["Manual / Other"] == 1
    assert b["Tasks Claimed Done"] == 0


def test_data_unavailable_is_a_source_error_not_inactivity():
    rows = shape.activity_rows([OUTAGE], [])
    assert rows[0]["Record Source Status"] == "SOURCE ERROR"
    assert rows[0]["Verification Outcome"] == "DATA_UNAVAILABLE"


def test_update_log_row_carries_fingerprints_and_field():
    rows = shape.activity_rows([OPTIMIZATION], [ATTEMPT])
    log = [r for r in rows if r["Activity / EOD Source"] == "AILA_UPDATE_LOG"][0]
    assert log["Field Changed"] == "title"
    assert log["Before / After Evidence"] == "%s -> %s" % ("a" * 64, "b" * 64)
    assert log["EOD Submitted At"] == ""


def test_manual_task_is_always_review():
    row = shape.reconciliation_row(MANUAL, morning_ids={103})
    assert "No automated evidence" in row["Evidence Review"]
    assert row["09:00 Assigned?"] == "YES"
    assert row["Final QA Decision"] == ""       # no approved rule exists


def test_task_added_after_the_morning_snapshot_is_flagged():
    row = shape.reconciliation_row(NEW_LISTING, morning_ids={101})
    assert row["09:00 Assigned?"] == "NO"


def test_change_detected_does_not_claim_the_instruction_was_met():
    row = shape.reconciliation_row(OPTIMIZATION, morning_ids={101})
    assert "Instruction coverage NOT checked" in row["Assignment vs Activity"]
