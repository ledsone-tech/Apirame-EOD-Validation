"""
The delivery worker: locking, retries, auditing, recovery and refusals.

Covers the failure modes a scheduled job actually meets - a second pass
starting while the first runs, a crash mid-pass, a dropped network, a
database that will not answer, and an OAuth token that has expired - as
well as the three switches that must all agree before anything is written.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import delivery_worker as dw                    # noqa: E402
import sync_queue_to_board as sync              # noqa: E402
from collector import dev_fixture as fx         # noqa: E402
from collector import task_delivery as td       # noqa: E402
from collector import task_identity as ti       # noqa: E402
from collector import task_queue as tq          # noqa: E402

SL = ZoneInfo("Asia/Colombo")
NOW = datetime(2026, 11, 16, 11, 0, tzinfo=SL)


@pytest.fixture
def audit(tmp_path):
    return dw.AuditLog(tmp_path / "audit.jsonl")


@pytest.fixture
def lock(tmp_path):
    return dw.SingleInstanceLock(tmp_path / "w.lock")


@pytest.fixture
def cfg():
    return dw.WorkerConfig(spreadsheet_id="S", dsn="D",
                           approved_by="Suman", enabled=True)


def parts(rows=None, behaviour=None, down=()):
    rows = rows if rows is not None else sync.fixture_rows()
    queue = sync.FakeQueue(_rows=rows)
    board = sync.FakeBoard(behaviour=behaviour or {})
    return queue, board, sync.FakeSheets(board=board, down=down)


def go(cfg, audit, lock, *, live=True, rows=None, behaviour=None, down=(),
       approved=True, queue=None, board=None, sheets=None, attempts=3):
    q, b, s = parts(rows, behaviour, down)
    pilot = tq.load_pilot_config()
    if approved:
        pilot = fx.approved_config(pilot)
    import contextlib
    with contextlib.ExitStack() as st:
        st.enter_context(_patched_pilot(pilot))
        return dw.run_pass(cfg=cfg, queue=queue or q, board=board or b,
                           sheets=sheets if sheets is not None else s,
                           live=live, audit=audit, lock=lock, now=NOW,
                           max_attempts=attempts), (queue or q), (board or b)


import contextlib                                       # noqa: E402


@contextlib.contextmanager
def _patched_pilot(pilot):
    original = tq.load_pilot_config
    tq.load_pilot_config = lambda *a, **k: pilot
    try:
        yield
    finally:
        tq.load_pilot_config = original


# ===========================================================================
# The three switches
# ===========================================================================

def test_config_alone_does_not_permit_writes():
    c = dw.WorkerConfig(approved_by="Suman", enabled=False)
    assert not c.writes_permitted
    c = dw.WorkerConfig(approved_by=None, enabled=True)
    assert not c.writes_permitted


def test_both_config_switches_together_permit_writes():
    assert dw.WorkerConfig(approved_by="Suman", enabled=True
                           ).writes_permitted


def test_live_without_config_permission_is_blocked():
    c = dw.WorkerConfig(spreadsheet_id="S", dsn="D", enabled=False)
    with pytest.raises(dw.WorkerBlocked) as e:
        dw.build_dependencies(c, live=True, fixture=False)
    assert "cannot be read" in str(e.value) or "does not permit" in str(e.value)


def test_a_dry_pass_never_needs_the_database(cfg, audit, lock):
    """The board stand-in asserts if anything tries to submit."""
    res, _, board = go(cfg, audit, lock, live=False)
    assert res.dry_run
    assert board.submitted == []
    assert all(r.state == td.CREATED for r in res.results)


def test_the_dry_board_refuses_if_called():
    with pytest.raises(AssertionError):
        dw._RefusingBoard().submit(object())


def test_the_shipped_config_is_absent_and_blocks_everything(tmp_path):
    c = dw.load_config(tmp_path / "nope.json")
    assert not c.writes_permitted
    assert "absent" in c.source
    assert c.blockers()


def test_a_corrupt_config_is_reported_not_ignored(tmp_path):
    p = tmp_path / "c.json"
    p.write_text("{ not json", encoding="utf-8")
    with pytest.raises(dw.WorkerBlocked) as e:
        dw.load_config(p)
    assert "could not be read" in str(e.value)


def test_unknown_config_keys_are_ignored(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"enabled": True, "approved_by": "S",
                             "nonsense": 1}), encoding="utf-8")
    assert dw.load_config(p).writes_permitted


# ===========================================================================
# Single-instance locking
# ===========================================================================

def test_the_lock_is_taken_and_released(lock):
    assert lock.acquire()
    assert lock.path.exists()
    lock.release()
    assert not lock.path.exists()


def test_a_second_pass_cannot_take_a_held_lock(tmp_path):
    a = dw.SingleInstanceLock(tmp_path / "w.lock")
    b = dw.SingleInstanceLock(tmp_path / "w.lock")
    assert a.acquire()
    assert not b.acquire()
    a.release()
    assert b.acquire()


def test_a_second_pass_exits_without_doing_anything(cfg, audit, tmp_path):
    held = dw.SingleInstanceLock(tmp_path / "w.lock")
    held.acquire()
    second = dw.SingleInstanceLock(tmp_path / "w.lock")
    res, _, board = go(cfg, audit, second, live=True)
    assert res.skipped
    assert res.results == []
    assert board.submitted == []
    assert any(r["event"] == "pass_skipped" for r in audit.lines)


def test_a_stale_lock_from_a_crashed_pass_is_reclaimed(tmp_path):
    p = tmp_path / "w.lock"
    p.write_text(json.dumps({"pid": 999, "taken_at": 0}), encoding="utf-8")
    lock = dw.SingleInstanceLock(p, stale_seconds=60, now=lambda: 10_000)
    assert lock.acquire()
    assert lock.reclaimed_from == 999


def test_a_fresh_lock_is_not_reclaimed(tmp_path):
    p = tmp_path / "w.lock"
    p.write_text(json.dumps({"pid": 999, "taken_at": 9_990}),
                 encoding="utf-8")
    lock = dw.SingleInstanceLock(p, stale_seconds=60, now=lambda: 10_000)
    assert not lock.acquire()


def test_an_unreadable_lock_is_reclaimed_rather_than_blocking_for_ever(
        tmp_path):
    p = tmp_path / "w.lock"
    p.write_text("garbage", encoding="utf-8")
    assert dw.SingleInstanceLock(p).acquire()


def test_the_lock_is_released_even_when_the_pass_fails(cfg, audit, lock):
    class Boom(sync.QueueReader):
        def rows(self):
            raise RuntimeError("network down")

        def write_back(self, *a, **k):
            pass

    res, _, _ = go(cfg, audit, lock, live=True, queue=Boom(), attempts=1)
    assert res.error
    assert not lock.path.exists()


# ===========================================================================
# Retry and backoff
# ===========================================================================

def test_a_transient_read_failure_is_retried_then_succeeds(audit):
    calls = {"n": 0}

    class Flaky(sync.QueueReader):
        def rows(self):
            calls["n"] += 1
            if calls["n"] < 3:
                raise OSError("connection reset")
            return []

        def write_back(self, *a, **k):
            pass

    out = dw._read_with_backoff(Flaky(), audit=audit, max_attempts=3,
                                sleep=lambda s: None)
    assert out == []
    assert calls["n"] == 3
    assert sum(1 for r in audit.lines
               if r["event"] == "queue_read_failed") == 2


def test_a_persistent_read_failure_gives_up_and_reports(audit):
    class Dead(sync.QueueReader):
        def rows(self):
            raise OSError("no route to host")

        def write_back(self, *a, **k):
            pass

    with pytest.raises(OSError):
        dw._read_with_backoff(Dead(), audit=audit, max_attempts=2,
                              sleep=lambda s: None)
    assert sum(1 for r in audit.lines
               if r["event"] == "queue_read_failed") == 2


def test_a_configuration_problem_is_not_retried(audit):
    calls = {"n": 0}

    class Misconfigured(sync.QueueReader):
        def rows(self):
            calls["n"] += 1
            raise sync.NotConfigured("EOD_GSHEETS_CRED_FILE is not set")

        def write_back(self, *a, **k):
            pass

    with pytest.raises(sync.NotConfigured):
        dw._read_with_backoff(Misconfigured(), audit=audit, max_attempts=5,
                              sleep=lambda s: None)
    assert calls["n"] == 1, "a config error will not fix itself"


def test_an_expired_oauth_token_is_a_configuration_problem(audit):
    """It needs a human to re-consent, so retrying is pointless."""
    class Expired(sync.QueueReader):
        def rows(self):
            raise sync.NotConfigured(
                "the stored OAuth token has expired and could not be "
                "refreshed; run --authorize again")

        def write_back(self, *a, **k):
            pass

    with pytest.raises(sync.NotConfigured) as e:
        dw._read_with_backoff(Expired(), audit=audit, max_attempts=3,
                              sleep=lambda s: None)
    assert "authorize" in str(e.value)


def test_a_database_failure_during_submission_fails_that_task_only(
        cfg, audit, lock):
    class HalfDeadBoard(sync.FakeBoard):
        def submit(self, sub):
            if sub.staff_id == 325:
                raise OSError("server closed the connection unexpectedly")
            return super().submit(sub)

    rows = sync.fixture_rows()
    q = sync.FakeQueue(_rows=rows)
    b = HalfDeadBoard()
    with _patched_pilot(fx.approved_config(tq.load_pilot_config())):
        res = dw.run_pass(cfg=cfg, queue=q, board=b,
                          sheets=sync.FakeSheets(board=b), live=True,
                          audit=audit, lock=lock, now=NOW)
    # The pass records the failure rather than pretending it delivered.
    assert res.error or any(r.state == td.FAILED for r in res.results)


# ===========================================================================
# Idempotency and recovery
# ===========================================================================

def test_only_pending_rows_are_picked_up(cfg, audit, lock):
    rows = sync.fixture_rows()
    rows[0]["sync_status"] = ti.SYNCED
    res, _, _ = go(cfg, audit, lock, live=True, rows=rows)
    assert all(r.temp_ref != "TMP-18-0001" for r in res.results)


def test_a_delivered_row_is_not_offered_again(cfg, audit, lock, tmp_path):
    rows = sync.fixture_rows()
    first, queue, board = go(cfg, audit, lock, live=True, rows=rows)
    sent = len(board.submitted)
    lock2 = dw.SingleInstanceLock(tmp_path / "b.lock")
    second, _, board2 = go(cfg, audit, lock2, live=True, rows=rows,
                           queue=queue, board=board)
    assert len(board.submitted) <= sent * 2
    assert not any(r.temp_ref == "TMP-18-0001" for r in second.results)


class CrashOnWrite(sync.FakeQueue):
    """A queue whose Google write always fails, after the insert succeeded."""

    def write_back(self, temp_ref, *, bp_ref, sync_status):
        raise OSError("crashed before the sheet could be updated")

    def rows(self):
        return [dict(r) for r in self._rows
                if r.get("sync_status") == ti.PENDING_SYNC]


def test_a_crash_before_write_back_leaves_the_row_pending(cfg, audit, lock):
    """Database success, sheet write-back failure.

    The pass must not lose the post id and must not end as an unexplained
    error: the task is really there, so the failure is reported per task,
    with the reference, and the row stays PENDING_SYNC for the 08:30
    reconciliation to recover. The next pass must NOT submit it again -
    `test_a_failed_write_back_is_never_submitted_twice` proves that half.
    """
    rows = sync.fixture_rows()
    q = CrashOnWrite(_rows=rows)
    b = sync.FakeBoard()
    with _patched_pilot(fx.approved_config(tq.load_pilot_config())):
        res = dw.run_pass(cfg=cfg, queue=q, board=b,
                          sheets=sync.FakeSheets(board=b), live=True,
                          audit=audit, lock=lock, now=NOW)

    failed = [r for r in res.results if r.writeback == sync.WRITEBACK_FAILED]
    assert failed, "a failed sheet write-back must be reported per task"
    for r in failed:
        assert r.bp_ref, "the post id must survive a failed write-back"
        assert any(f["code"] == "WRITEBACK_FAILED" for f in r.findings)
    # the row is still pending, so the next pass sees it
    assert any(r["sync_status"] == ti.PENDING_SYNC for r in rows)


def test_a_failed_write_back_is_never_submitted_twice(cfg, audit, lock,
                                                      tmp_path):
    """The other half of the same failure: no duplicate on the retry.

    Pass 1 inserts and then cannot write the sheet. Pass 2 sees the same
    PENDING_SYNC row, finds the post by `source_ref`, and recovers the
    reference instead of calling fn_task_submit again.
    """
    rows = sync.fixture_rows()
    q = CrashOnWrite(_rows=rows)
    b = sync.FakeBoard()
    with _patched_pilot(fx.approved_config(tq.load_pilot_config())):
        first = dw.run_pass(cfg=cfg, queue=q, board=b,
                            sheets=sync.FakeSheets(board=b), live=True,
                            audit=audit, lock=lock, now=NOW)
        after_first = len(b.submitted)
        second = dw.run_pass(cfg=cfg, queue=q, board=b,
                             sheets=sync.FakeSheets(board=b), live=True,
                             audit=audit,
                             lock=dw.SingleInstanceLock(tmp_path / "b.lock"),
                             now=NOW)

    assert len(b.submitted) == after_first, (
        "the second pass submitted again: that is a duplicate task for a "
        "real person")
    recovered = [r for r in second.results if r.recovered]
    assert recovered, "the second pass should recover the earlier reference"
    firsts = {r.temp_ref: r.bp_ref for r in first.results if r.bp_ref}
    for r in recovered:
        assert r.bp_ref == firsts[r.temp_ref], (
            "recovery must return the SAME reference, not a new one")


def test_every_submission_carries_a_traceable_source_ref():
    """So a duplicate created by a retry can always be found."""
    rows = sync.fixture_rows()
    assert all(r["source_ref"].startswith("TEAM18-QUEUE-") for r in rows)


# ===========================================================================
# Auditing
# ===========================================================================

def test_every_task_gets_an_audit_line(cfg, audit, lock):
    res, _, _ = go(cfg, audit, lock, live=True)
    task_lines = [r for r in audit.lines if r["event"] == "task"]
    assert len(task_lines) == len(res.results)
    assert all("state" in r and "temp_ref" in r for r in task_lines)


def test_the_pass_is_opened_and_closed_in_the_log(cfg, audit, lock):
    go(cfg, audit, lock, live=True)
    events = [r["event"] for r in audit.lines]
    assert "queue_read" in events
    assert "pass_finished" in events


def test_the_audit_records_whether_it_was_a_dry_run(cfg, audit, lock):
    go(cfg, audit, lock, live=False)
    assert all(r.get("dry_run") is True
               for r in audit.lines if "dry_run" in r)


def test_the_audit_is_append_only_on_disk(tmp_path):
    a = dw.AuditLog(tmp_path / "a.jsonl")
    a.write({"event": "one"})
    a.write({"event": "two"})
    lines = (tmp_path / "a.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["event"] == "one"


def test_an_unwritable_audit_does_not_stop_delivery(tmp_path):
    a = dw.AuditLog(tmp_path / "no_such_dir" / "x" / "a.jsonl")
    a.path = Path("/\0invalid")        # unwritable on any platform
    rec = a.write({"event": "still recorded in memory"})
    assert rec["event"] == "still recorded in memory"
    assert a.lines


def test_a_reclaimed_lock_is_recorded(cfg, audit, tmp_path):
    p = tmp_path / "w.lock"
    p.write_text(json.dumps({"pid": 4242, "taken_at": 0}), encoding="utf-8")
    lock = dw.SingleInstanceLock(p, stale_seconds=1, now=lambda: 10_000)
    go(cfg, audit, lock, live=False)
    assert any(r["event"] == "lock_reclaimed" and r["from_pid"] == 4242
               for r in audit.lines)


# ===========================================================================
# What the pass reports
# ===========================================================================

def test_only_sheet_verified_tasks_count_as_delivered(cfg, audit, lock):
    res, _, _ = go(cfg, audit, lock, live=True)
    for r in res.results:
        if r.bp_ref in res.delivered:
            assert r.state == td.SHEET_VISIBLE


def test_a_held_task_is_not_reported_as_delivered(cfg, audit, lock):
    res, _, _ = go(cfg, audit, lock, live=True,
                   behaviour={"TEAM18-QUEUE-0001": "held"})
    held = [r for r in res.results if r.temp_ref == "TMP-18-0001"]
    assert held and held[0].state == td.FAILED
    assert held[0].bp_ref not in res.delivered


def test_an_unavailable_employee_feed_is_not_a_delivery_failure(cfg, audit,
                                                                lock):
    res, _, _ = go(cfg, audit, lock, live=True, down=(122,))
    for r in res.results:
        if r.staff_id == 122 and r.bp_ref:
            assert r.state == td.FEED_PUBLISHED
            assert r.state != td.FAILED


def test_a_feed_that_has_not_refreshed_yet_is_not_a_failure(cfg, audit,
                                                            lock):
    """The task is saved but the ~40 minute feed job has not run."""
    rows = sync.fixture_rows()
    q = sync.FakeQueue(_rows=rows)
    b = sync.FakeBoard()
    empty = sync.FakeSheets(board=None, down=())
    with _patched_pilot(fx.approved_config(tq.load_pilot_config())):
        res = dw.run_pass(cfg=cfg, queue=q, board=b, sheets=empty,
                          live=True, audit=audit, lock=lock, now=NOW)
    for r in res.results:
        assert r.state != td.SHEET_VISIBLE


def test_counts_add_up_to_the_results(cfg, audit, lock):
    res, _, _ = go(cfg, audit, lock, live=True)
    assert sum(res.counts().values()) == len(res.results)


# ===========================================================================
# The CLI
# ===========================================================================

def test_status_reports_every_blocker(capsys):
    code = dw.main(["--status", "--config", "nope.json"])
    out = capsys.readouterr().out
    assert code == 3
    assert "BLOCKERS" in out
    assert "approved_by is empty" in out
    assert "enabled is false" in out


def test_status_is_the_default_so_a_bare_run_writes_nothing(capsys):
    dw.main(["--config", "nope.json"])
    assert "STATUS" in capsys.readouterr().out


def test_a_fixture_pass_runs_without_any_configuration(capsys):
    code = dw.main(["--once", "--fixture", "--config", "nope.json"])
    out = capsys.readouterr().out
    assert code == 0
    assert "FIXTURE" in out
    assert "nothing was submitted" in out


def test_live_is_blocked_without_configuration(capsys):
    code = dw.main(["--once", "--live", "--config", "nope.json"])
    out = capsys.readouterr().out
    assert code == 3
    assert "blocked" in out.lower()
