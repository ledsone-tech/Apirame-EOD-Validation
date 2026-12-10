"""The seven dashboard publishing states.

What these protect is one claim: the page says PUBLISHED only when a BP
reference has been read back. Everything else - a successful Sheet
write, a queued request, a worker that claimed the row, a `Sync Status`
cell reading SYNCED - is a step on the way and must not read as the
destination.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "04_Build"))

from collector import publish_requests as pr                    # noqa: E402
from department_eod import ph_tabs                               # noqa: E402


def row(**kw):
    base = {"Task ID": "TMP-18-0001", "BP Ref (Phase 2)": "",
            "Sync Status": "", "Current Status": "", "Task Title": "t"}
    base.update(kw)
    return base


def request(**kw):
    base = {"request_id": "2026-12-10:REQ:TMP-18-0001:1",
            "temp_ref": "TMP-18-0001", "state": pr.PUBLISH_REQUESTED,
            "attempts": 0}
    base.update(kw)
    return pr.Request(**base)


# --- the fallback vocabulary cannot drift ------------------------------------

def test_the_fallback_state_names_equal_collectors():
    """`ph_tabs` falls back to literals where `collector` is not
    importable. If those literals ever differ from collector's, the
    dashboard would read a live request tab and recognise nothing."""
    assert ph_tabs.pr_PUBLISH_REQUESTED == pr.PUBLISH_REQUESTED
    assert ph_tabs.pr_PROCESSING == pr.PROCESSING
    assert ph_tabs.pr_SUBMITTED == pr.SUBMITTED
    assert ph_tabs.pr_RECOVERED == pr.RECOVERED
    assert ph_tabs.pr_WRITEBACK_PENDING == pr.WRITEBACK_PENDING
    assert ph_tabs.pr_FAILED == pr.FAILED
    assert ph_tabs.pr_REJECTED == pr.REJECTED
    assert ph_tabs.pr_MAX_ATTEMPTS == pr.MAX_ATTEMPTS
    assert ph_tabs.PUBLISH_REQUESTS_TAB == pr.TAB


def test_every_dashboard_state_has_a_pill():
    for state in ph_tabs.DASHBOARD_STATES:
        assert state in ph_tabs.STATE_PILL, state


def test_the_seven_states_the_instruction_names_all_exist():
    for state in ("SAVED_TO_SHEET", "PENDING_SYNC", "PUBLISH_REQUESTED",
                  "PUBLISHING", "PUBLISHED", "FAILED", "CLOSED"):
        assert state in ph_tabs.DASHBOARD_STATES, state


# --- PUBLISHED needs a reference, nothing less -------------------------------

def test_published_requires_a_bp_reference():
    got = ph_tabs.publish_state(row(**{"BP Ref (Phase 2)": "BP-254178"}))
    assert got.state == ph_tabs.PUBLISHED
    assert got.has_reference is True
    assert got.bp_ref == "BP-254178"


def test_a_sync_status_of_SYNCED_alone_is_not_published():
    """The cell is written by the same code that would be wrong about
    it. Only the reference is evidence."""
    got = ph_tabs.publish_state(row(**{"Sync Status": "SYNCED"}))
    assert got.state != ph_tabs.PUBLISHED
    assert got.has_reference is False


def test_a_submitted_request_without_a_reference_is_not_claimed_as_unpublished():
    """SUBMITTED means fn_task_submit returned a post_id. The task
    exists even though the write-back is owed."""
    got = ph_tabs.publish_state(
        row(), [request(state=pr.SUBMITTED)])
    assert got.state == ph_tabs.PUBLISHED
    # ... but there is no reference to show, so it must not claim one.
    assert got.bp_ref == ""
    assert got.has_reference is False
    assert "write-back is owed" in got.detail


def test_writeback_pending_says_the_task_exists():
    got = ph_tabs.publish_state(
        row(), [request(state=pr.WRITEBACK_PENDING)])
    assert got.state == ph_tabs.PUBLISHED
    assert "task exists" in got.detail
    assert "08:30" in got.detail
    assert got.bp_ref == ""


# --- the in-flight states ----------------------------------------------------

def test_a_queued_request_reads_PUBLISH_REQUESTED():
    got = ph_tabs.publish_state(row(), [request()])
    assert got.state == ph_tabs.PUBLISH_REQUESTED
    assert got.request_id == "2026-12-10:REQ:TMP-18-0001:1"


def test_a_queued_request_says_the_worker_may_be_off():
    """Requirement 11: nothing here is PC-independent."""
    got = ph_tabs.publish_state(row(), [request()])
    assert "machine is off" in got.detail


def test_a_claimed_request_reads_PUBLISHING_and_not_PUBLISHED():
    got = ph_tabs.publish_state(
        row(), [request(state=pr.PROCESSING, worker_run="run-7")])
    assert got.state == ph_tabs.PUBLISHING
    assert got.has_reference is False
    assert "Claimed is not published" in got.detail
    assert "run-7" in got.detail


def test_PUBLISHING_is_a_label_for_PROCESSING_not_a_new_state():
    """Nothing writes the word PUBLISHING anywhere."""
    assert ph_tabs.PUBLISHING not in pr.STATES
    got = ph_tabs.publish_state(row(), [request(state=pr.PROCESSING)])
    assert got.request_state == pr.PROCESSING


# --- failure, with the exact error and the retry position --------------------

def test_a_failed_request_reports_the_attempt_and_the_ceiling():
    got = ph_tabs.publish_state(
        row(), [request(state=pr.FAILED, attempts=1,
                        detail="connection refused")])
    assert got.state == ph_tabs.STATE_FAILED
    assert got.attempts == 1
    assert f"of {pr.MAX_ATTEMPTS}" in got.detail
    assert "will be retried" in got.detail
    assert got.error == "connection refused"


def test_at_the_ceiling_it_says_a_human_is_needed():
    got = ph_tabs.publish_state(
        row(), [request(state=pr.FAILED, attempts=pr.MAX_ATTEMPTS,
                        detail="gate shut")])
    assert "human is needed" in got.detail


def test_a_rejected_request_is_not_retried():
    got = ph_tabs.publish_state(
        row(), [request(state=pr.REJECTED, detail="MD-094 Q19")])
    assert got.state == ph_tabs.STATE_FAILED
    assert "not retried" in got.detail
    assert got.error == "MD-094 Q19"


def test_the_exact_error_is_carried_verbatim():
    got = ph_tabs.publish_state(
        row(), [request(state=pr.FAILED, detail="fn_task_submit: 42501")])
    assert got.error == "fn_task_submit: 42501"


# --- closure outranks a request ----------------------------------------------

def test_a_cancelled_row_reads_CLOSED_even_with_a_request_queued():
    """Requirement 8: TMP-18-0010 stays CANCELLED."""
    got = ph_tabs.publish_state(
        row(**{"Task ID": "TMP-18-0010", "Current Status": "CANCELLED"}),
        [request(temp_ref="TMP-18-0010")])
    assert got.state == ph_tabs.CLOSED
    assert got.has_reference is False


@pytest.mark.parametrize("status", ph_tabs.SYSTEM_CLOSED)
def test_every_system_closed_status_reads_CLOSED(status):
    got = ph_tabs.publish_state(row(**{"Current Status": status}))
    assert got.state == ph_tabs.CLOSED


def test_a_reference_outranks_a_request_but_not_a_closure():
    published = ph_tabs.publish_state(
        row(**{"BP Ref (Phase 2)": "BP-1"}), [request()])
    assert published.state == ph_tabs.PUBLISHED
    closed = ph_tabs.publish_state(
        row(**{"BP Ref (Phase 2)": "BP-1", "Current Status": "CANCELLED"}),
        [request()])
    assert closed.state == ph_tabs.CLOSED


# --- the states that need no request tab -------------------------------------

def test_no_task_id_is_AWAITING_TASK_ID_not_an_error():
    got = ph_tabs.publish_state(row(**{"Task ID": ""}))
    assert got.state == ph_tabs.AWAITING_TASK_ID
    assert "not skipped" in got.detail


def test_with_a_task_id_and_no_request_it_is_PENDING_SYNC():
    got = ph_tabs.publish_state(row())
    assert got.state == ph_tabs.PENDING_SYNC
    assert "17:45" in got.detail


def test_without_the_request_tab_it_never_guesses_an_in_flight_state():
    """Requirement 7: no state is displayed without evidence for it."""
    for state in (ph_tabs.PUBLISH_REQUESTED, ph_tabs.PUBLISHING):
        assert ph_tabs.publish_state(row()).state != state


def test_a_request_for_another_task_is_not_read_onto_this_row():
    got = ph_tabs.publish_state(
        row(), [request(temp_ref="TMP-18-9999", state=pr.PROCESSING)])
    assert got.state == ph_tabs.PENDING_SYNC
    assert got.request_id == ""


def test_a_blank_task_id_never_matches_a_blank_request_ref():
    got = ph_tabs.publish_state(
        row(**{"Task ID": ""}), [request(temp_ref="")])
    assert got.state == ph_tabs.AWAITING_TASK_ID
    assert got.request_id == ""
