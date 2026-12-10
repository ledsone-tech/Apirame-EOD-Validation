"""
The request queue and the local worker.

The assertions that matter are the ones about what must NOT happen:

* a request is never mistaken for a publication;
* `SUBMITTED` is impossible without a real BP Ref;
* a failed sheet write-back is `WRITEBACK_PENDING`, never `FAILED`,
  because the task exists and a retry would hunt for a second one;
* a gate or authorisation refusal is `REJECTED`, never retried;
* a dead worker's `PROCESSING` row is reported, never auto-retried;
* `PUBLISH_REQUESTED` is not in `task_identity.SYNC_STATES`, so it can
  never leak into the queue's own Sync Status column.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import sync_queue_to_board as sync                # noqa: E402
from collector import publish_requests as pr      # noqa: E402
from collector import task_identity as ti         # noqa: E402

SL = ZoneInfo("Asia/Colombo")
NOW = datetime(2026, 11, 19, 14, 0, tzinfo=SL)


def req(**over):
    base = dict(request_id="2026-11-19:REQ:TMP-18-0009:1",
                temp_ref="TMP-18-0009", requested_by="utharsika@example",
                requested_at=NOW.isoformat(timespec="seconds"),
                state=pr.PUBLISH_REQUESTED, attempts=0)
    base.update(over)
    return pr.Request(**base)


class FakeSync:
    """Shaped like sync_queue_to_board.SyncResult."""

    def __init__(self, *, bp_ref=None, reason="", recovered=False,
                 writeback=None, findings=None, state="CREATED"):
        self.bp_ref = bp_ref
        self.reason = reason
        self.recovered = recovered
        self.writeback = writeback
        self.findings = findings or []
        self.state = state


# ===========================================================================
# The separation that gives the design its point
# ===========================================================================

def test_publish_requested_is_not_a_sync_status():
    """If it were, the 17:45 pass would read the row as corrupt.

    `queue_intake` reports an unknown Sync Status as BAD_SYNC_STATUS and
    `eligible_rows` skips anything that is not PENDING_SYNC, so putting a
    request state in that column would make the task unpublishable and
    report it as broken. The tabs must stay separate.
    """
    for state in pr.STATES:
        assert state not in ti.SYNC_STATES, \
            f"{state} would collide with the queue's Sync Status vocabulary"


def test_the_request_tab_is_not_the_queue_tab():
    assert pr.TAB == "Publish Requests"
    assert pr.TAB != "Central Task Queue"


def test_a_fresh_request_is_claimable_but_not_terminal():
    r = req()
    assert r.claimable and r.open
    assert not r.terminal


# ===========================================================================
# Translating a submission into a request state
# ===========================================================================

def test_a_real_bp_ref_is_the_only_route_to_submitted():
    out = pr.outcome_from_sync(
        FakeSync(bp_ref="BP-999001", reason="submitted"),
        writeback_failed_marker=sync.WRITEBACK_FAILED)
    assert out.state == pr.SUBMITTED
    assert out.bp_ref == "BP-999001"
    assert out.task_exists


def test_no_bp_ref_can_never_be_submitted():
    for reason in ("timeout", "connection refused", ""):
        out = pr.outcome_from_sync(
            FakeSync(bp_ref=None, reason=reason),
            writeback_failed_marker=sync.WRITEBACK_FAILED)
        assert out.state != pr.SUBMITTED
        assert out.bp_ref is None
        assert not out.task_exists


def test_a_failed_writeback_is_pending_not_failed():
    """The task EXISTS. Retrying would look for a second one."""
    out = pr.outcome_from_sync(
        FakeSync(bp_ref="BP-999002", reason="the cell could not be written",
                 writeback=sync.WRITEBACK_FAILED),
        writeback_failed_marker=sync.WRITEBACK_FAILED)
    assert out.state == pr.WRITEBACK_PENDING
    assert out.bp_ref == "BP-999002"
    assert out.task_exists
    assert "EXISTS" in out.detail
    assert "Do NOT retry" in out.detail
    assert pr.WRITEBACK_PENDING in pr.TERMINAL


def test_a_recovered_reference_inserted_nothing():
    out = pr.outcome_from_sync(
        FakeSync(bp_ref="BP-999003", recovered=True, reason="already there"),
        writeback_failed_marker=sync.WRITEBACK_FAILED)
    assert out.state == pr.RECOVERED
    assert out.task_exists
    assert "nothing was inserted" in out.detail


@pytest.mark.parametrize("code", [
    "PUBLISHER_NOT_AUTHORISED", "MISSING_TEMP_REF",
    "REQUIRED_FIELDS_MISSING", "HELD_BY_GATE", "WRONG_EMPLOYEE_ROUTING",
    "DUPLICATE_UNPROVEN"])
def test_a_refusal_is_rejected_and_never_retried(code):
    out = pr.outcome_from_sync(
        FakeSync(bp_ref=None, findings=[{"code": code}], reason="refused"),
        writeback_failed_marker=sync.WRITEBACK_FAILED)
    assert out.state == pr.REJECTED
    assert pr.REJECTED in pr.TERMINAL
    assert not pr.Request(request_id="x", temp_ref="y",
                          state=pr.REJECTED).retryable


def test_a_gate_hold_phrased_in_the_reason_is_also_rejected():
    out = pr.outcome_from_sync(
        FakeSync(bp_ref=None,
                 reason="not submitted, the Prime gate would hold it: Q2"),
        writeback_failed_marker=sync.WRITEBACK_FAILED)
    assert out.state == pr.REJECTED


def test_a_transient_failure_stays_retryable_up_to_the_ceiling():
    out = pr.outcome_from_sync(
        FakeSync(bp_ref=None, reason="connection reset"),
        writeback_failed_marker=sync.WRITEBACK_FAILED)
    assert out.state == pr.FAILED
    assert req(state=pr.FAILED, attempts=1).retryable
    assert req(state=pr.FAILED, attempts=pr.MAX_ATTEMPTS).retryable is False


# ===========================================================================
# Duplicate protection
# ===========================================================================

def test_an_open_request_blocks_a_second_one_for_the_same_task():
    for state in pr.OPEN:
        assert pr.has_open_request([req(state=state)], "TMP-18-0009"), state


def test_a_terminal_request_does_not_block_a_new_one():
    for state in pr.TERMINAL:
        assert not pr.has_open_request([req(state=state)], "TMP-18-0009"), \
            state


def test_the_request_id_round_trips():
    rid = pr.request_id("2026-11-19", "TMP-18-0009", 2)
    assert rid == "2026-11-19:REQ:TMP-18-0009:2"
    assert pr.parse_request_id(rid) == ("2026-11-19", "TMP-18-0009", 2)


@pytest.mark.parametrize("bad", ["", "nonsense", "2026-11-19:REQ:X:1",
                                 "REQ:TMP-18-0009:1"])
def test_a_malformed_request_id_is_not_guessed(bad):
    assert pr.parse_request_id(bad) is None


def test_the_sequence_advances_per_task_and_per_day():
    existing = [req(request_id="2026-11-19:REQ:TMP-18-0009:1"),
                req(request_id="2026-11-19:REQ:TMP-18-0009:2")]
    assert pr.next_sequence(existing, "2026-11-19", "TMP-18-0009") == 3
    assert pr.next_sequence(existing, "2026-11-20", "TMP-18-0009") == 1
    assert pr.next_sequence(existing, "2026-11-19", "TMP-18-0010") == 1


# ===========================================================================
# A worker that died
# ===========================================================================

def test_a_long_processing_row_is_reported_not_retried():
    old = (NOW - timedelta(minutes=30)).isoformat(timespec="seconds")
    rows = [req(state=pr.PROCESSING, processed_at=old)]
    stale = pr.stale_processing(rows, now=NOW)
    assert len(stale) == 1
    # And crucially it is NOT claimable, so no pass picks it up blindly.
    assert pr.claimable(rows) == []


def test_a_recent_processing_row_is_left_alone():
    recent = (NOW - timedelta(minutes=2)).isoformat(timespec="seconds")
    assert pr.stale_processing([req(state=pr.PROCESSING,
                                    processed_at=recent)], now=NOW) == []


def test_an_unreadable_timestamp_is_treated_as_suspect():
    """Never read a broken stamp as 'recent'."""
    rows = [req(state=pr.PROCESSING, processed_at="not a date",
                requested_at="")]
    assert len(pr.stale_processing(rows, now=NOW)) == 1


def test_an_unknown_state_is_reported_rather_than_ignored():
    """A typo must not make a request invisible."""
    rows = [req(state="PUBLSIH_REQUESTED")]
    assert len(pr.unknown_states(rows)) == 1
    assert pr.claimable(rows) == []


# ===========================================================================
# Ordering and parsing
# ===========================================================================

def test_the_backlog_is_cleared_in_click_order():
    a = req(request_id="r-a", requested_at="2026-11-19T10:00:00+05:30")
    b = req(request_id="r-b", requested_at="2026-11-19T09:00:00+05:30")
    c = req(request_id="r-c", requested_at="2026-11-19T11:00:00+05:30")
    assert [r.request_id for r in pr.claimable([a, b, c])] == \
        ["r-b", "r-a", "r-c"]


def test_a_request_with_no_task_id_is_not_claimable():
    assert pr.claimable([req(temp_ref="")]) == []


def test_cells_parse_into_a_request():
    r = pr.from_cells({
        "Request ID": " 2026-11-19:REQ:TMP-18-0009:1 ",
        "Task ID": " TMP-18-0009 ", "Requested By": "u@x",
        "Requested At": "2026-11-19T14:00:00+05:30",
        "State": " PUBLISH_REQUESTED ", "Attempts": "2",
        "BP Ref": "", "Processed At": "", "Worker Run": "", "Detail": "",
    }, row_hint=7)
    assert r.request_id == "2026-11-19:REQ:TMP-18-0009:1"
    assert r.temp_ref == "TMP-18-0009"
    assert r.attempts == 2
    assert r.bp_ref is None
    assert r.row_hint == 7


@pytest.mark.parametrize("raw,expect", [("", 0), ("x", 0), ("3", 3),
                                        ("2.0", 2)])
def test_a_bad_attempts_cell_never_crashes_the_worker(raw, expect):
    assert pr.from_cells({"Attempts": raw, "Task ID": "T"}).attempts == expect


def test_as_row_matches_the_column_order():
    r = req(bp_ref="BP-1", state=pr.SUBMITTED, attempts=1,
            processed_at="t", worker_run="run", detail="d")
    row = r.as_row()
    assert len(row) == len(pr.COLUMNS)
    assert row[pr.COLUMNS.index("Request ID")] == r.request_id
    assert row[pr.COLUMNS.index("BP Ref")] == "BP-1"
    assert row[pr.COLUMNS.index("State")] == pr.SUBMITTED


def test_the_detail_is_truncated_so_one_row_cannot_blow_the_cell_limit():
    r = req(detail="x" * 5000)
    assert len(r.as_row()[pr.COLUMNS.index("Detail")]) <= 500


# -- the delivery merge, which used to crash on the live path only --------

class _FakeDelivery:
    def __init__(self, state, reason):
        self.state, self.reason = state, reason


def test_outcome_has_detail_and_has_never_had_reason():
    """The attribute the worker read for weeks does not exist.

    `Outcome.reason` was read in `process_one` AFTER a live submission had
    already created the task, so the AttributeError turned a real
    submission into FAILED / SYNC_FAILED. Pinning the shape itself means a
    future rename cannot reintroduce it silently.
    """
    o = pr.Outcome(pr.SUBMITTED, "submitted", "BP-1")
    assert o.detail == "submitted"
    assert not hasattr(o, "reason")


def test_with_delivery_keeps_the_outcome_and_appends_the_report():
    """SHEET_REFRESH_PENDING says in its own words that it is NOT a failed
    delivery, so it must not be able to change SUBMITTED into anything."""
    o = pr.Outcome(pr.SUBMITTED, "submitted", "BP-715105",
                   [{"rule": "Q5", "detail": "x"}])
    d = _FakeDelivery("SHEET_REFRESH_PENDING",
                      "BP-715105 was not on staff 144's sheet within 6 reads")
    merged = pr.with_delivery(o, d)
    assert merged.state == pr.SUBMITTED
    assert merged.bp_ref == "BP-715105"
    assert merged.findings == o.findings
    assert "submitted" in merged.detail
    assert "SHEET_REFRESH_PENDING" in merged.detail
    assert "staff 144" in merged.detail
    assert merged.task_exists is True


def test_with_delivery_is_a_no_op_without_a_report():
    o = pr.Outcome(pr.RECOVERED, "recovered", "BP-2")
    assert pr.with_delivery(o, None) is o


def test_with_delivery_truncates_rather_than_losing_the_state():
    o = pr.Outcome(pr.SUBMITTED, "x" * 400, "BP-3")
    merged = pr.with_delivery(o, _FakeDelivery("DELIVERY_FAILED", "y" * 400))
    assert len(merged.detail) == 500
    assert merged.state == pr.SUBMITTED


# --- concurrency: two appends must not become two publications ---------------

def _req(request_id, temp_ref, state=pr.PUBLISH_REQUESTED, at="09:00",
         row=2):
    return pr.Request(request_id=request_id, temp_ref=temp_ref, state=state,
                      requested_at=at, row_hint=row)


def test_duplicate_request_ids_finds_an_id_written_twice():
    rows = [_req("D:REQ:TMP-18-1:1", "TMP-18-1", row=2),
            _req("D:REQ:TMP-18-1:1", "TMP-18-1", row=3),
            _req("D:REQ:TMP-18-2:1", "TMP-18-2", row=4)]
    dupes = pr.duplicate_request_ids(rows)
    assert list(dupes) == ["D:REQ:TMP-18-1:1"]
    assert len(dupes["D:REQ:TMP-18-1:1"]) == 2


def test_a_blank_request_id_is_not_counted_as_a_duplicate_of_another():
    rows = [_req("", "TMP-18-1", row=2), _req("", "TMP-18-2", row=3)]
    assert pr.duplicate_request_ids(rows) == {}


def test_dedupe_claimable_leaves_one_row_for_a_doubled_id():
    rows = [_req("D:REQ:TMP-18-1:1", "TMP-18-1", row=2),
            _req("D:REQ:TMP-18-1:1", "TMP-18-1", row=3)]
    assert len(pr.claimable(rows)) == 2
    kept = pr.dedupe_claimable(rows)
    assert len(kept) == 1
    assert kept[0].row_hint == 2, "the lowest row, deterministically"


def test_dedupe_claimable_leaves_one_row_per_task_even_with_different_ids():
    """Two sequences for one Task ID are still one task."""
    rows = [_req("D:REQ:TMP-18-1:1", "TMP-18-1", row=2),
            _req("D:REQ:TMP-18-1:2", "TMP-18-1", row=3)]
    kept = pr.dedupe_claimable(rows)
    assert len(kept) == 1
    assert kept[0].temp_ref == "TMP-18-1"


def test_dedupe_claimable_is_stable_across_calls():
    """Every worker and every retry must choose the same row. An
    arbitrary choice could work both rows over two passes."""
    rows = [_req("D:REQ:TMP-18-1:1", "TMP-18-1", row=7),
            _req("D:REQ:TMP-18-1:1", "TMP-18-1", row=3)]
    first = pr.dedupe_claimable(rows)
    second = pr.dedupe_claimable(list(reversed(rows)))
    assert [r.row_hint for r in first] == [r.row_hint for r in second] == [3]


def test_dedupe_claimable_keeps_distinct_tasks():
    rows = [_req("D:REQ:TMP-18-1:1", "TMP-18-1", row=2),
            _req("D:REQ:TMP-18-2:1", "TMP-18-2", row=3)]
    assert len(pr.dedupe_claimable(rows)) == 2


def test_superseded_duplicates_are_exactly_what_dedupe_set_aside():
    rows = [_req("D:REQ:TMP-18-1:1", "TMP-18-1", row=2),
            _req("D:REQ:TMP-18-1:1", "TMP-18-1", row=3),
            _req("D:REQ:TMP-18-2:1", "TMP-18-2", row=4)]
    kept = pr.dedupe_claimable(rows)
    extra = pr.superseded_duplicates(rows)
    assert len(kept) == 2 and len(extra) == 1
    assert extra[0].row_hint == 3
    assert not ({id(r) for r in kept} & {id(r) for r in extra})


def test_dedupe_claimable_still_clears_a_backlog_in_click_order():
    rows = [_req("D:REQ:TMP-18-2:1", "TMP-18-2", at="10:00", row=2),
            _req("D:REQ:TMP-18-1:1", "TMP-18-1", at="09:00", row=3)]
    assert [r.temp_ref for r in pr.dedupe_claimable(rows)] == [
        "TMP-18-1", "TMP-18-2"]


def test_dedupe_claimable_ignores_rows_that_are_not_claimable():
    rows = [_req("D:REQ:TMP-18-1:1", "TMP-18-1", state=pr.SUBMITTED, row=2),
            _req("D:REQ:TMP-18-1:2", "TMP-18-1", row=3)]
    kept = pr.dedupe_claimable(rows)
    assert len(kept) == 1 and kept[0].row_hint == 3
