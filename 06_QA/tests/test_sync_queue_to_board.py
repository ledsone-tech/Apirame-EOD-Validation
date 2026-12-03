"""
The bridge from the Central Task Queue to the employee's My Work sheet.

Every decision is exercised against a fake gate and a fake feed, so the
whole chain is tested without touching production.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import sync_queue_to_board as sync              # noqa: E402
from collector import dev_fixture as fx         # noqa: E402
from collector import task_delivery as td       # noqa: E402
from collector import task_identity as ti       # noqa: E402
from collector import task_queue as tq          # noqa: E402

SL = ZoneInfo("Asia/Colombo")
NOW = datetime(2026, 11, 16, 11, 0, tzinfo=SL)


@pytest.fixture
def cfg():
    return tq.load_pilot_config()


@pytest.fixture
def approved(cfg):
    return fx.approved_config(cfg)


def run(rows, *, cfg, dry_run=False, behaviour=None, down=(),
        with_sheets=True):
    queue = sync.FakeQueue(_rows=rows)
    board = sync.FakeBoard(behaviour=behaviour or {})
    sheets = sync.FakeSheets(board=board, down=down) if with_sheets else None
    results = sync.sync_all(queue.rows(), cfg=cfg, board=board, queue=queue,
                            sheets=sheets, dry_run=dry_run, now=NOW)
    return results, queue, board


def row(**over):
    base = sync.fixture_rows()[0]
    base.update(over)
    return base


#: A sentinel `source_ref` that drives `FakeBoard.behaviour`, in Team 18's
#: REAL namespace.
#:
#: These were bare words - `HOLD-ME`, `NOPE`, `GUARD`, `WRONG` - and a bare
#: word is now refused before submission: `publish_profile.assert_identity`
#: will not send a task whose `source_ref` belongs to no configured team,
#: because a reference nobody owns cannot be checked against any roster.
#: The fixture rows this file builds are Team 18 rows, so their sentinels
#: carry Team 18's prefix and the behaviour each test is about is reached
#: exactly as before.
def sentinel(word: str) -> str:
    return f"TEAM18-QUEUE-{word}"


# ===========================================================================
# Nothing moves without an approved publisher
# ===========================================================================

def test_with_no_approved_publisher_nothing_is_submitted(cfg):
    results, queue, board = run(sync.fixture_rows(), cfg=cfg)
    assert {r.state for r in results} == {td.CREATED}
    assert board.submitted == []
    assert queue.written == []


def test_the_reason_names_the_publisher_blocker(cfg):
    results, _, _ = run([row()], cfg=cfg)
    assert "not approved" in results[0].reason


def test_a_dry_run_submits_nothing_even_when_approved(approved):
    results, queue, board = run([row()], cfg=approved, dry_run=True)
    assert results[0].state == td.CREATED
    assert "Dry run" in results[0].reason
    assert board.submitted == []
    assert queue.written == []


# ===========================================================================
# The gate pre-flight stops a task that would be silently held
# ===========================================================================

def test_a_short_detail_never_reaches_the_gate(approved):
    results, queue, board = run([row(detail="too short")], cfg=approved)
    assert results[0].state == td.CREATED
    assert "Q1" in results[0].reason
    assert board.submitted == []


def test_an_assignee_outside_the_team_never_reaches_the_gate(approved):
    """Still refused, now by the cross-team check that runs first.

    `publish_profile.assert_identity` asks the same question earlier and
    answers it with the team named, so the reason no longer spells the
    gate's `ROUTING` rule. The gate's own rule is asserted below, on the
    same row, so moving the refusal earlier cannot quietly retire it.
    """
    results, _, board = run([row(staff_id=999)], cfg=approved)
    assert results[0].state == td.CREATED
    assert board.submitted == []
    assert [f["code"] for f in results[0].findings] == ["CROSS_TEAM_IDENTITY"]
    assert "not on the 'team18' roster" in results[0].reason


def test_the_gates_own_routing_rule_still_refuses_that_assignee(approved):
    """The second line of defence, exercised directly."""
    pf = td.preflight(dict(row(staff_id=999)), roster=approved.roster)
    assert not pf.ok
    assert "ROUTING" in pf.message()


def test_a_missing_objective_never_reaches_the_gate(approved):
    results, _, board = run([row(objective="")], cfg=approved)
    assert "Q19" in results[0].reason
    assert board.submitted == []


def test_a_clean_task_does_reach_the_gate(approved):
    _, _, board = run([row()], cfg=approved)
    assert len(board.submitted) == 1
    assert board.submitted[0].staff_id == 325


# ===========================================================================
# Identity
# ===========================================================================

def test_a_row_with_no_temp_id_is_refused(approved):
    results, _, board = run([row(temp_ref="")], cfg=approved)
    assert results[0].state == td.FAILED
    assert "temporary task id" in results[0].reason
    assert board.submitted == []


def test_the_bp_reference_is_written_back_against_the_temp_id(approved):
    results, queue, _ = run([row()], cfg=approved)
    assert queue.written[0]["temp_ref"] == "TMP-18-0001"
    assert queue.written[0]["bp_ref"] == results[0].bp_ref
    assert queue.written[0]["sync_status"] == ti.SYNCED


def test_write_back_never_depends_on_row_order(approved):
    rows = [row(temp_ref="TMP-18-0009", staff_id=325),
            row(temp_ref="TMP-18-0001", staff_id=85)]
    _, queue, _ = run(rows, cfg=approved)
    by_ref = {w["temp_ref"]: w for w in queue.written}
    assert set(by_ref) == {"TMP-18-0001", "TMP-18-0009"}


# ===========================================================================
# SAVED is not DELIVERED
# ===========================================================================

def test_a_held_task_is_a_failure_and_is_marked_sync_failed(approved):
    results, queue, _ = run(
        [row(source_ref=sentinel("HOLD-ME"))], cfg=approved,
        behaviour={sentinel("HOLD-ME"): "held"})
    assert results[0].state == td.FAILED
    assert "never reach the employee" in results[0].reason
    assert queue.written[0]["sync_status"] == ti.SYNC_FAILED


def test_a_held_tasks_reference_is_still_recorded_not_lost(approved):
    results, queue, _ = run(
        [row(source_ref=sentinel("HOLD-ME"))], cfg=approved,
        behaviour={sentinel("HOLD-ME"): "held"})
    assert results[0].bp_ref
    assert queue.written[0]["bp_ref"] == results[0].bp_ref


def test_a_refused_submission_writes_nothing_back(approved):
    results, queue, _ = run(
        [row(source_ref=sentinel("NOPE"))], cfg=approved,
        behaviour={sentinel("NOPE"): "refused"})
    assert results[0].state == td.FAILED
    assert queue.written == []


def test_a_guard_refusal_is_a_failure(approved):
    results, _, _ = run([row(source_ref=sentinel("GUARD"))], cfg=approved,
                        behaviour={sentinel("GUARD"): "not_written"})
    assert results[0].state == td.FAILED


def test_routing_to_the_wrong_employee_is_caught_after_submission(approved):
    results, queue, _ = run(
        [row(source_ref=sentinel("WRONG"))], cfg=approved,
        behaviour={sentinel("WRONG"): "wrong_employee"})
    assert results[0].state == td.FAILED
    assert "wrong employee" in results[0].reason
    assert queue.written[0]["sync_status"] == ti.SYNC_FAILED


# ===========================================================================
# Only a sheet read gives SHEET_VISIBLE
# ===========================================================================

def test_a_delivered_task_reaches_sheet_visible(approved):
    results, _, _ = run([row()], cfg=approved)
    assert results[0].state == td.SHEET_VISIBLE
    assert "own My Work sheet" in results[0].reason


def test_without_reading_a_sheet_it_stops_at_saved(approved):
    results, _, _ = run([row()], cfg=approved, with_sheets=False)
    assert results[0].state == td.SAVED
    assert "Delivery not checked" in results[0].reason


def test_a_down_feed_is_not_a_failed_delivery(approved):
    """staff 85's feed is unreadable; that is a source fault."""
    results, _, _ = run([row(staff_id=85)], cfg=approved, down=(85,))
    assert results[0].state == td.FEED_PUBLISHED
    assert results[0].state != td.FAILED
    assert "source fault" in results[0].reason


def test_a_held_task_never_appears_on_the_sheet(approved):
    """The fake feed publishes only what the gate accepted."""
    _, _, board = run([row(source_ref="HOLD-ME")], cfg=approved,
                      behaviour={"HOLD-ME": "held"})
    sheets = sync.FakeSheets(board=board)
    sheet = sheets.sheet_for(325)
    assert sheet is None or sheet.by_ref() == {}


# ===========================================================================
# The whole fixture
# ===========================================================================

def test_the_fixture_exercises_four_distinct_outcomes(approved):
    results, _, _ = run(sync.fixture_rows(), cfg=approved,
                        behaviour={"TEAM18-QUEUE-0003": "held"})
    states = [r.state for r in results]
    assert states[0] == td.SHEET_VISIBLE     # clean, delivered
    assert states[1] == td.CREATED           # Q1 too short
    assert states[2] == td.FAILED            # held by the gate
    assert states[3] == td.CREATED           # staff 999


def test_only_pending_sync_rows_are_picked_up(approved):
    rows = [row(temp_ref="TMP-18-0001", sync_status=ti.SYNCED),
            row(temp_ref="TMP-18-0002", sync_status=ti.PENDING_SYNC)]
    queue = sync.FakeQueue(_rows=rows)
    assert [r["temp_ref"] for r in queue.rows()] == ["TMP-18-0002"]


def test_a_second_run_does_not_resubmit_a_synced_row(approved):
    rows = sync.fixture_rows()
    queue = sync.FakeQueue(_rows=rows)
    board = sync.FakeBoard()
    sheets = sync.FakeSheets(board=board)
    sync.sync_all(queue.rows(), cfg=approved, board=board, queue=queue,
                  sheets=sheets, dry_run=False, now=NOW)
    first = len(board.submitted)
    sync.sync_all(queue.rows(), cfg=approved, board=board, queue=queue,
                  sheets=sheets, dry_run=False, now=NOW)
    # The clean row is SYNCED now, so it is not offered again.
    assert len(board.submitted) < first * 2


# ===========================================================================
# The live path refuses to construct
# ===========================================================================

def test_the_live_queue_reader_refuses_without_a_credential():
    with pytest.raises(sync.NotConfigured) as e:
        sync.GoogleQueueReader(None, None)
    assert "EOD_GSHEETS_CRED_FILE" in str(e.value)


def test_the_live_board_writer_refuses_without_an_approval():
    with pytest.raises(sync.NotConfigured) as e:
        sync.PostgresBoardWriter("dsn", approved_by=None)
    assert "approval" in str(e.value)


def test_the_live_board_writer_refuses_while_writes_are_disabled():
    """Approval alone is not enough: writes must also be switched on."""
    with pytest.raises(sync.NotConfigured) as e:
        sync.PostgresBoardWriter("dsn", approved_by="Suman")
    assert "writes are disabled" in str(e.value)


def test_the_live_board_writer_refuses_without_a_connection():
    with pytest.raises(sync.NotConfigured) as e:
        sync.PostgresBoardWriter(None, approved_by="Suman",
                                 enable_writes=True)
    assert "connection" in str(e.value)


def test_the_submit_statement_is_the_only_write_and_is_fixed():
    """assert_read_only cannot catch a function that writes, so the
    statement is whitelisted instead of screened."""
    sql = sync.PostgresBoardWriter.SUBMIT_SQL
    assert sql.startswith("SELECT staging_ai.fn_task_submit(")
    assert "INSERT" not in sql.upper()
    for name in ("staff_id", "text", "detail", "priority", "due_on",
                 "value_gbp_week", "bot", "author_llm", "source_ref",
                 "objective", "objective_how"):
        assert f"%({name})s" in sql, name


def test_read_task_is_screened_by_the_read_only_guard():
    sys.path.insert(0, str(ROOT / "04_Build"))
    from collector import sources
    from collector import task_delivery as _td
    sources.assert_read_only(_td.VERIFY_SAVED_SQL)   # must not raise


def test_the_cli_refuses_live(capsys):
    code = sync.main(["--live"])
    out = capsys.readouterr().out
    assert code == 3
    assert "REFUSED" in out
    assert "EOD_GSHEETS_CRED_FILE" in out
    assert "fn_task_submit" in out


# ---------------------------------------------------------------------------
# The dropdown and the gate mapping must never drift apart
# ---------------------------------------------------------------------------

def test_every_priority_the_dropdown_offers_is_in_the_gate_mapping():
    """`rows()` reads PRIORITY_MAP with a TASK fallback, so a label missing
    from it is not an error - it is urgent work published as routine, with
    nothing in any log to say so."""
    import set_queue_dropdowns as sd
    from sync_queue_to_board import GoogleQueueReader
    missing = [o for o in sd.PRIORITY_OPTIONS
               if o not in GoogleQueueReader.PRIORITY_MAP]
    assert not missing, f"the dropdown can produce {missing}, the gate map cannot"


def test_only_the_red_band_becomes_urgent_at_the_gate():
    import set_queue_dropdowns as sd
    from sync_queue_to_board import GoogleQueueReader
    m = GoogleQueueReader.PRIORITY_MAP
    red, amber, yellow, green = sd.PRIORITY_OPTIONS
    assert m[red] == "URGENT"
    assert m[amber] == m[yellow] == m[green] == "TASK"


def test_the_legacy_codes_still_map_the_way_they_always_did():
    from sync_queue_to_board import GoogleQueueReader
    m = GoogleQueueReader.PRIORITY_MAP
    assert m["P0"] == "URGENT"
    assert m["P1"] == m["P2"] == m["P3"] == "TASK"


def test_a_band_and_its_legacy_code_reach_the_gate_identically():
    import set_queue_dropdowns as sd
    from sync_queue_to_board import GoogleQueueReader
    m = GoogleQueueReader.PRIORITY_MAP
    for code, band in sd.LEGACY_EQUIVALENT.items():
        assert m[code] == m[band], code
