"""
The worker's orchestration: claim, process, record - in that order.

`one_pass` is where an ordering mistake would live, so these tests watch
the *sequence* of writes, not just the final state. The two sequences that
must hold:

* a request goes PROCESSING before anything is attempted, so a worker
  that dies mid-flight leaves evidence rather than a row that still looks
  untouched;
* the queue's BP Ref / SYNCED write happens inside `sync_one`, after the
  database answers - never from this module, and never first.

The tab is a fake that records every write. No Google, no PostgreSQL.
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

import publish_request_worker as w                # noqa: E402
import sync_queue_to_board as sync                # noqa: E402
from collector import publish_requests as pr      # noqa: E402
from collector import queue_intake as qi         # noqa: E402
from collector import task_identity as ti     # noqa: E402

SL = ZoneInfo("Asia/Colombo")
NOW = datetime(2026, 11, 19, 14, 0, tzinfo=SL)


#: The operational paths, captured before any redirect, so the guard test
#: can prove the redirect is actually doing something.
REAL_LOG = w.LOG
REAL_HEARTBEAT = w.HEARTBEAT


@pytest.fixture(autouse=True)
def _never_touch_the_operational_files(tmp_path, monkeypatch):
    """Keep the suite out of the live log and heartbeat.

    This is not hygiene. Without it the live
    `%LOCALAPPDATA%/team18_publish_worker.log` fills with this file's
    fixtures - `-> SUBMITTED  BP-777001`, `by u@x`, State `WAT` - and an
    operator reading the log to find out what the worker did sees
    submissions that never happened. Worse, `beat()` would rewrite the
    heartbeat file *while the real worker is running*, so a health check
    would read this suite's state and call a live worker idle, or a dead
    one alive.

    Autouse, because the next test added here will call `one_pass` too and
    nobody will remember.
    """
    monkeypatch.setattr(w, "LOG", tmp_path / "worker.log")
    monkeypatch.setattr(w, "HEARTBEAT", tmp_path / "heartbeat.json")


def test_the_suite_never_writes_the_operational_files(tmp_path):
    """The redirect is real, and the defaults it replaces are the live ones."""
    assert w.LOG != REAL_LOG, "the autouse redirect is not in effect"
    assert w.HEARTBEAT != REAL_HEARTBEAT
    # ... and the thing being redirected away from is genuinely the
    # operational file, not already a temp path by accident.
    assert REAL_LOG.name == "team18_publish_worker.log"
    assert REAL_HEARTBEAT.name == "team18_publish_worker_heartbeat.json"
    assert REAL_HEARTBEAT.parent.name == ".eod_secrets"

    before = REAL_LOG.stat().st_mtime if REAL_LOG.exists() else None
    w.log("this line must not reach the operational log")
    w.beat("test", run="r", mode="DRY RUN")
    assert (tmp_path / "worker.log").read_text(encoding="utf-8").strip()
    assert (tmp_path / "heartbeat.json").exists()
    if before is not None:
        assert REAL_LOG.stat().st_mtime == before, (
            "the suite wrote to the operational log")


def test_the_log_and_heartbeat_honour_an_env_override(monkeypatch, tmp_path):
    """So a second worker, or a test runner, can be pointed elsewhere."""
    import importlib
    monkeypatch.setenv("EOD_PUBLISH_WORKER_LOG", str(tmp_path / "a.log"))
    monkeypatch.setenv("EOD_PUBLISH_WORKER_HEARTBEAT", str(tmp_path / "b.json"))
    reloaded = importlib.reload(w)
    try:
        assert reloaded.LOG == tmp_path / "a.log"
        assert reloaded.HEARTBEAT == tmp_path / "b.json"
    finally:
        monkeypatch.delenv("EOD_PUBLISH_WORKER_LOG")
        monkeypatch.delenv("EOD_PUBLISH_WORKER_HEARTBEAT")
        importlib.reload(w)                      # leave the module as found


# ---------------------------------------------------------------------------
# The tab heartbeat's write budget
# ---------------------------------------------------------------------------

class FakeWs:
    """Records heartbeat writes. `fail` makes the Sheets call raise."""

    def __init__(self, fail: bool = False):
        self.updates: list[tuple] = []
        self.fail = fail

    def update(self, values, rng):
        if self.fail:
            raise RuntimeError("quota")
        self.updates.append((values, rng))


def _bare_tab(fail: bool = False):
    """A RequestTab with no Google behind it."""
    tab = object.__new__(w.RequestTab)
    tab._ws = FakeWs(fail=fail)
    tab._last_beat = None
    return tab


def test_the_first_heartbeat_is_always_written():
    tab = _bare_tab()
    assert tab.heartbeat("run-1", "DRY RUN", now=NOW) is True
    assert len(tab._ws.updates) == 1
    values, rng = tab._ws.updates[0]
    assert rng == pr.HEARTBEAT_CELL
    assert pr.HEARTBEAT_LABEL in values[0][0]
    assert "run-1" in values[0][0] and "DRY RUN" in values[0][0]


def test_an_idle_pass_does_not_spend_a_write_every_time():
    """The whole point: 3 writes a minute of "nothing changed" is quota.

    The 09:00 checkpoint died on a 429. A worker polling every 20s beside
    it must not be a third of a read-quota incident on its own.
    """
    from datetime import timedelta
    tab = _bare_tab()
    tab.heartbeat("r", "DRY RUN", now=NOW)
    for extra in (20, 40, 59):
        assert tab.heartbeat(
            "r", "DRY RUN", now=NOW + timedelta(seconds=extra)) is False
    assert len(tab._ws.updates) == 1, "an idle pass wrote the cell again"


def test_the_heartbeat_is_written_again_once_the_interval_passes():
    from datetime import timedelta
    tab = _bare_tab()
    tab.heartbeat("r", "DRY RUN", now=NOW)
    later = NOW + timedelta(seconds=pr.HEARTBEAT_WRITE_SECONDS)
    assert tab.heartbeat("r", "DRY RUN", now=later) is True
    assert len(tab._ws.updates) == 2


def test_a_pass_that_did_something_is_stamped_immediately():
    """Then the timestamp is news, and the lead is probably watching."""
    from datetime import timedelta
    tab = _bare_tab()
    tab.heartbeat("r", "DRY RUN", now=NOW)
    assert tab.heartbeat("r", "DRY RUN", force=True,
                         now=NOW + timedelta(seconds=1)) is True
    assert len(tab._ws.updates) == 2


def test_a_failed_heartbeat_neither_raises_nor_goes_quiet():
    """A transient 429 must not buy the worker a minute of silence."""
    from datetime import timedelta
    tab = _bare_tab(fail=True)
    assert tab.heartbeat("r", "DRY RUN", now=NOW) is False
    assert tab._last_beat is None, (
        "a failed write moved the clock, so the next pass would skip too")
    tab._ws.fail = False
    assert tab.heartbeat("r", "DRY RUN",
                         now=NOW + timedelta(seconds=1)) is True


def test_the_write_interval_leaves_room_before_the_sheet_calls_it_stale():
    """Otherwise the throttle would invent a dead worker.

    Apps Script reads the cell and warns past HEARTBEAT_STALE_SECONDS. If
    the write interval ever crept up to it, a perfectly healthy worker
    would report itself down, which is the one thing this cell exists to
    get right.
    """
    assert pr.HEARTBEAT_WRITE_SECONDS < pr.HEARTBEAT_STALE_SECONDS
    assert pr.HEARTBEAT_WRITE_SECONDS * 2 <= pr.HEARTBEAT_STALE_SECONDS, (
        "one missed write should not be enough to look stale")


def test_an_eventful_pass_forces_the_heartbeat_through_one_pass(monkeypatch):
    """The force flag is wired from the loop, not just available."""
    import inspect
    src = inspect.getsource(w.main)
    assert "tab.heartbeat(run_id, mode, force=bool(" in src
    assert 'summary["claimable"]' in src
    assert 'summary["stale_processing"]' in src


class FakeTab:
    """Records every update in order."""

    def __init__(self, requests):
        self._requests = list(requests)
        self.writes: list[tuple[str, dict]] = []

    def read(self):
        return [pr.Request(**r.__dict__) for r in self._requests]

    def update(self, req, **changes):
        self.writes.append((req.request_id, dict(changes)))
        for r in self._requests:
            if r.request_id == req.request_id:
                for k, v in changes.items():
                    setattr(r, k, v)

    def states(self):
        return {r.request_id: r.state for r in self._requests}


class FakeAudit:
    def __init__(self):
        self.events = []
        self.path = "fake"

    def write(self, event):
        self.events.append(event)


class Cfg:
    spreadsheet_id = "SHEET"
    dsn = "postgresql://ro:pw@h/db"
    writes_permitted = True
    approved_by = "test"
    max_attempts = 3

    def blockers(self):
        return []


#: The Google account the fixture's Publish click comes from.
#:
#: One constant, used by both the request builders and the `patched`
#: fixture's `session_emails`. Two spellings of it would mean the
#: session check refused every fixture request and the tests below
#: would quietly stop testing what they are named for.
REQUESTER = "u@x"


def a_request(**over):
    base = dict(request_id="2026-11-19:REQ:TMP-18-0009:1",
                temp_ref="TMP-18-0009", requested_by=REQUESTER,
                requested_at=NOW.isoformat(timespec="seconds"),
                state=pr.PUBLISH_REQUESTED, attempts=0)
    base.update(over)
    return pr.Request(**base)


@pytest.fixture
def patched(monkeypatch):
    """Dependencies stubbed so no network is touched.

    The publisher is approved IN MEMORY ONLY. Without this the fixture
    row is ineligible and the three tests that actually matter - a real
    submission, a failed write-back, a mid-flight crash - would skip,
    which is the same as not having them. The committed
    config/team18_pilot.json is never modified: the guard test
    test_the_shipped_configuration_approves_nobody still holds.

    `session_emails` carries the fixture's own `requested_by` address,
    because `authorise_click` now refuses a Publish click whose Google
    account no approved publisher owns. Without it every test below
    would stop at that refusal rather than at the thing it is about -
    and the refusal is the subject of
    `test_dm_publisher_session_identity.py`, not of this file.
    """
    rows = sync.fixture_rows()
    queue = sync.FakeQueue(_rows=rows)
    monkeypatch.setattr(w.dw, "build_dependencies",
                        lambda cfg, live, fixture: (queue, object(), None))
    import collector.task_queue as tq_
    pilot = tq_.load_pilot_config()
    approved = []
    for pub in pilot.publishers:
        if pub.staff_id is not None:
            pub = type(pub)(**{**pub.__dict__, "approved_by": "test",
                               "approved_at": "2026-11-19", "blocker": None,
                               "session_emails": (REQUESTER,)})
        approved.append(pub)
    pilot = type(pilot)(**{**pilot.__dict__, "publishers": tuple(approved)})
    monkeypatch.setattr(w.tq, "load_pilot_config", lambda *a, **k: pilot)
    return queue


def _eligible_ref(queue):
    """A Task ID the real eligibility rules accept, or skip the test."""
    import run_queue_publisher as rqp_
    from collector import queue_intake as qi_
    pilot = w.tq.load_pilot_config()
    intake = qi_.review(queue.intake_rows(),
                        publisher_allowed=rqp_.publisher_check(pilot, queue))
    keep, _skip = rqp_.eligible_rows(queue.rows(), cfg=pilot,
                                     incomplete=intake.blockers())
    if not keep:
        pytest.skip("no eligible fixture row")
    return str(keep[0]["temp_ref"])


# ===========================================================================
# An empty or idle tab
# ===========================================================================

def test_an_empty_tab_reads_nothing_and_builds_no_dependencies(monkeypatch):
    """A quiet poll must not open a database connection."""
    built = []
    monkeypatch.setattr(w.dw, "build_dependencies",
                        lambda *a, **k: built.append(1) or (None, None, None))
    tab = FakeTab([])
    s = w.one_pass(tab=tab, cfg=Cfg(), live=False, run_id="r",
                   audit=FakeAudit(), now=NOW)
    assert s == {"read": 0, "claimable": 0, "superseded_duplicates": 0,
                 "stale_processing": 0, "unknown_state": 0, "outcomes": {}}
    assert built == [], "a poll with nothing to do must not connect"
    assert tab.writes == []


def test_a_terminal_request_is_not_reprocessed(monkeypatch):
    built = []
    monkeypatch.setattr(w.dw, "build_dependencies",
                        lambda *a, **k: built.append(1) or (None, None, None))
    tab = FakeTab([a_request(state=pr.SUBMITTED, bp_ref="BP-1")])
    s = w.one_pass(tab=tab, cfg=Cfg(), live=False, run_id="r",
                   audit=FakeAudit(), now=NOW)
    assert s["claimable"] == 0
    assert built == []
    assert tab.writes == []


# ===========================================================================
# Claim before attempt
# ===========================================================================

def test_the_request_is_marked_processing_before_anything_is_attempted(
        patched):
    """A worker that dies mid-flight must leave a trace."""
    tab = FakeTab([a_request()])
    w.one_pass(tab=tab, cfg=Cfg(), live=False, run_id="run-1",
               audit=FakeAudit(), now=NOW)
    assert tab.writes, "nothing was written"
    first = tab.writes[0][1]
    assert first["state"] == pr.PROCESSING
    assert first["worker_run"] == "run-1"
    assert first["attempts"] == 1, "the attempt is counted on claim"


def test_the_attempt_counter_advances_on_every_claim(patched):
    tab = FakeTab([a_request(attempts=1)])
    w.one_pass(tab=tab, cfg=Cfg(), live=False, run_id="r",
               audit=FakeAudit(), now=NOW)
    assert tab.writes[0][1]["attempts"] == 2


def test_a_terminal_state_is_written_after_processing(patched):
    tab = FakeTab([a_request()])
    w.one_pass(tab=tab, cfg=Cfg(), live=False, run_id="r",
               audit=FakeAudit(), now=NOW)
    assert len(tab.writes) == 2
    assert tab.writes[0][1]["state"] == pr.PROCESSING
    assert tab.writes[1][1]["state"] != pr.PROCESSING
    assert tab.writes[1][1]["processed_at"]


# ===========================================================================
# A dry pass cannot submit
# ===========================================================================

def test_a_dry_pass_never_calls_sync_one(patched, monkeypatch):
    called = []
    monkeypatch.setattr(w.sync, "sync_one",
                        lambda *a, **k: called.append(a))
    tab = FakeTab([a_request()])
    w.one_pass(tab=tab, cfg=Cfg(), live=False, run_id="r",
               audit=FakeAudit(), now=NOW)
    assert called == [], "a dry pass reached the submission path"


def test_a_dry_pass_says_it_would_have_submitted(patched):
    tab = FakeTab([a_request(temp_ref=_eligible_ref(patched))])
    w.one_pass(tab=tab, cfg=Cfg(), live=False, run_id="r",
               audit=FakeAudit(), now=NOW)
    last = tab.writes[-1][1]
    if last["state"] == pr.FAILED:
        assert "DRY RUN" in last["detail"]
        assert "WOULD be submitted" in last["detail"]


# ===========================================================================
# An unknown task, and a task that is not eligible
# ===========================================================================

def test_a_request_for_an_unknown_task_is_rejected_with_a_reason(patched):
    tab = FakeTab([a_request(temp_ref="TMP-18-9999")])
    w.one_pass(tab=tab, cfg=Cfg(), live=False, run_id="r",
               audit=FakeAudit(), now=NOW)
    last = tab.writes[-1][1]
    assert last["state"] == pr.REJECTED
    assert last["detail"], "a refusal with no reason is a silent failure"
    assert last["bp_ref"] is None


# ===========================================================================
# A live pass
# ===========================================================================

def test_a_live_submission_records_the_real_bp_ref(patched, monkeypatch):
    ref = _eligible_ref(patched)
    monkeypatch.setattr(
        w.sync, "sync_one",
        lambda *a, **k: type("R", (), {
            "bp_ref": "BP-777001", "reason": "submitted", "recovered": False,
            "writeback": sync.WRITEBACK_OK, "findings": [],
            "state": "SENT"})())
    tab = FakeTab([a_request(temp_ref=ref)])
    s = w.one_pass(tab=tab, cfg=Cfg(), live=True, run_id="r",
                   audit=FakeAudit(), now=NOW)
    last = tab.writes[-1][1]
    assert last["state"] == pr.SUBMITTED
    assert last["bp_ref"] == "BP-777001"
    assert s["outcomes"].get(pr.SUBMITTED) == 1


def test_a_failed_writeback_is_recorded_as_pending_with_the_reference(
        patched, monkeypatch):
    """The expensive case: the database said yes, the sheet said no."""
    ref = _eligible_ref(patched)
    monkeypatch.setattr(
        w.sync, "sync_one",
        lambda *a, **k: type("R", (), {
            "bp_ref": "BP-777002", "reason": "quota", "recovered": False,
            "writeback": sync.WRITEBACK_FAILED, "findings": [],
            "state": "SENT"})())
    tab = FakeTab([a_request(temp_ref=ref)])
    w.one_pass(tab=tab, cfg=Cfg(), live=True, run_id="r",
               audit=FakeAudit(), now=NOW)
    last = tab.writes[-1][1]
    assert last["state"] == pr.WRITEBACK_PENDING
    assert last["bp_ref"] == "BP-777002", \
        "the reference must be kept or the task becomes unfindable"
    assert "Do NOT retry" in last["detail"]


def test_an_exception_mid_flight_leaves_an_honest_unknown(patched,
                                                          monkeypatch):
    """'I do not know whether it was created' is the only honest answer."""
    ref = _eligible_ref(patched)

    def boom(*a, **k):
        raise RuntimeError("socket closed")

    monkeypatch.setattr(w.sync, "sync_one", boom)
    tab = FakeTab([a_request(temp_ref=ref)])
    audit = FakeAudit()
    w.one_pass(tab=tab, cfg=Cfg(), live=True, run_id="r", audit=audit,
               now=NOW)
    last = tab.writes[-1][1]
    assert last["state"] == pr.FAILED
    assert "UNKNOWN" in last["detail"]
    assert "source_ref" in last["detail"]
    assert any(e["event"] == "publish_request_worker_error"
               for e in audit.events)


# ===========================================================================
# Reporting rather than ignoring
# ===========================================================================

def test_a_stale_processing_row_is_counted_and_left_alone(patched):
    old = "2026-11-19T10:00:00+05:30"
    tab = FakeTab([a_request(state=pr.PROCESSING, processed_at=old)])
    s = w.one_pass(tab=tab, cfg=Cfg(), live=False, run_id="r",
                   audit=FakeAudit(), now=NOW)
    assert s["stale_processing"] == 1
    assert s["claimable"] == 0
    assert tab.writes == [], "a stale row must not be blindly retried"


def test_an_unknown_state_is_counted(patched):
    tab = FakeTab([a_request(state="WAT")])
    s = w.one_pass(tab=tab, cfg=Cfg(), live=False, run_id="r",
                   audit=FakeAudit(), now=NOW)
    assert s["unknown_state"] == 1
    assert tab.writes == []


# ===========================================================================
# Guard rails on the CLI
# ===========================================================================

def test_the_poll_interval_has_a_floor():
    """Sheets quota counts requests per minute; a 1s poll would trip it."""
    assert w.MIN_INTERVAL >= 15
    assert w.DEFAULT_INTERVAL >= w.MIN_INTERVAL


def test_live_without_permitted_writes_is_refused(monkeypatch, capsys):
    class Blocked(Cfg):
        writes_permitted = False

        def blockers(self):
            return ["enabled is false"]

    monkeypatch.setattr(w.dw, "load_config", lambda *a, **k: Blocked())
    monkeypatch.setattr(w, "RequestTab", lambda *a, **k: FakeTab([]))
    rc = w.main(["--once", "--live"])
    assert rc == w.BLOCKED
    out = capsys.readouterr().out
    assert "does not permit writes" in out
    assert "Nothing was polled" in out


# ---------------------------------------------------------------------------
# Promoting a brand-new row the lead has just typed
# ---------------------------------------------------------------------------
#
# The defect: a complete new row has a BLANK Sync Status, and
# `QueueReader.rows()` returns only PENDING_SYNC rows. So the first click of
# Publish Selected Task on any new task was refused with "not awaiting
# publication" - TMP-18-0005, 2026-11-19 17:48. The 08:30 intake pass
# promotes such a row; the button never did.


class FakeQueue:
    """Just enough queue to exercise the promotion."""

    def __init__(self, state):
        self.state = state
        self.writes: list[tuple] = []
        self.fail = False
        self.read_back = None

    def write_cell(self, row, col, value):
        if self.fail:
            raise RuntimeError("sheets said no")
        self.writes.append((row, col, value))
        self.state = value

    def read_cell(self, row, col):
        return self.read_back if self.read_back is not None else self.state


class Finding:
    def __init__(self, temp_ref, state, row_hint=25):
        self.temp_ref = temp_ref
        self.state = state
        self.row_hint = row_hint


class FakeIntake:
    def __init__(self, findings):
        self._f = findings

    def rows(self):
        return self._f


def _req(ref="TMP-18-0005"):
    return pr.Request(request_id=f"2026-11-19:REQ:{ref}:1", temp_ref=ref,
                      requested_by=REQUESTER, requested_at="2026-11-19T17:48:45",
                      state=pr.PUBLISH_REQUESTED, attempts=0)


def test_a_ready_row_is_promoted_to_pending_sync():
    q = FakeQueue("")
    audit = FakeAudit()
    got = w._promote_if_ready(
        _req(), intake=FakeIntake([Finding("TMP-18-0005", qi.READY_FOR_SYNC)]),
        queue=q, live=True, audit=audit, run_id="r")
    assert got == 25
    assert q.writes == [(25, "Sync Status", ti.PENDING_SYNC)]


def test_an_incomplete_row_is_never_promoted():
    """Promoting it would hand the gate a task missing required fields."""
    q = FakeQueue("")
    got = w._promote_if_ready(
        _req(), intake=FakeIntake([Finding("TMP-18-0005", qi.INCOMPLETE)]),
        queue=q, live=True, audit=FakeAudit(), run_id="r")
    assert got is None
    assert q.writes == []


def test_an_invalid_row_is_never_promoted():
    """`Objective = OBJ-9` reads OK on the tab and is held by MD-094 Q19.

    That is how BP-294275 was lost. The button must not route around it.
    """
    q = FakeQueue("")
    got = w._promote_if_ready(
        _req(), intake=FakeIntake([Finding("TMP-18-0005", qi.INVALID)]),
        queue=q, live=True, audit=FakeAudit(), run_id="r")
    assert got is None
    assert q.writes == []


def test_only_the_row_the_request_names_is_promoted():
    q = FakeQueue("")
    got = w._promote_if_ready(
        _req("TMP-18-0005"),
        intake=FakeIntake([Finding("TMP-18-0006", qi.READY_FOR_SYNC, 26)]),
        queue=q, live=True, audit=FakeAudit(), run_id="r")
    assert got is None
    assert q.writes == []


def test_a_dry_run_promotes_nothing():
    q = FakeQueue("")
    got = w._promote_if_ready(
        _req(), intake=FakeIntake([Finding("TMP-18-0005", qi.READY_FOR_SYNC)]),
        queue=q, live=False, audit=FakeAudit(), run_id="r")
    assert got is None
    assert q.writes == []


def test_a_write_that_does_not_stick_is_not_a_promotion():
    """Otherwise the lead gets the same confusing refusal twice."""
    q = FakeQueue("")
    q.read_back = ""                      # the cell did not change
    got = w._promote_if_ready(
        _req(), intake=FakeIntake([Finding("TMP-18-0005", qi.READY_FOR_SYNC)]),
        queue=q, live=True, audit=FakeAudit(), run_id="r")
    assert got is None


def test_a_failed_write_is_recorded_and_does_not_raise():
    q = FakeQueue("")
    q.fail = True
    audit = FakeAudit()
    got = w._promote_if_ready(
        _req(), intake=FakeIntake([Finding("TMP-18-0005", qi.READY_FOR_SYNC)]),
        queue=q, live=True, audit=audit, run_id="r")
    assert got is None
    events = [e.get("event") for e in audit.events]
    assert "publish_request_promote_failed" in events


def test_a_successful_promotion_is_audited_with_who_asked():
    q = FakeQueue("")
    audit = FakeAudit()
    w._promote_if_ready(
        _req(), intake=FakeIntake([Finding("TMP-18-0005", qi.READY_FOR_SYNC)]),
        queue=q, live=True, audit=audit, run_id="run-9")
    ev = [e for e in audit.events
          if e.get("event") == "publish_request_promoted"]
    assert len(ev) == 1
    assert ev[0]["temp_ref"] == "TMP-18-0005"
    assert ev[0]["requested_by"] == REQUESTER
    assert ev[0]["worker_run"] == "run-9"
    assert ev[0]["row"] == 25


def test_it_writes_only_the_sync_status_column():
    """One cell, one column. Task ID and BP Ref stay out of reach."""
    q = FakeQueue("")
    w._promote_if_ready(
        _req(), intake=FakeIntake([Finding("TMP-18-0005", qi.READY_FOR_SYNC)]),
        queue=q, live=True, audit=FakeAudit(), run_id="r")
    assert {c for _r, c, _v in q.writes} == {"Sync Status"}
    assert {v for _r, _c, v in q.writes} == {ti.PENDING_SYNC}


def test_an_already_pending_row_is_left_alone():
    q = FakeQueue(ti.PENDING_SYNC)
    got = w._promote_if_ready(
        _req(), intake=FakeIntake([Finding("TMP-18-0005", qi.PENDING_SYNC)]),
        queue=q, live=True, audit=FakeAudit(), run_id="r")
    assert got is None
    assert q.writes == []


# --- two concurrent appends, one claim ---------------------------------------

def test_a_duplicated_request_is_claimed_once(monkeypatch):
    """The dashboard can create requests now, and it runs where there is
    nothing to lock against. Two rows with the same deterministic id
    must cost one submission attempt, not two."""
    built = []
    monkeypatch.setattr(w.dw, "build_dependencies",
                        lambda *a, **k: built.append(1) or (None, None, None))
    monkeypatch.setattr(w.tq, "load_pilot_config", lambda **k: {})
    monkeypatch.setattr(w, "process_one",
                        lambda req, **k: w.pr.Outcome(w.pr.REJECTED, "stop"))

    rid = "2026-12-10:REQ:TMP-18-0001:1"
    rows = [w.pr.Request(request_id=rid, temp_ref="TMP-18-0001",
                         requested_at="09:00", row_hint=2),
            w.pr.Request(request_id=rid, temp_ref="TMP-18-0001",
                         requested_at="09:00", row_hint=3)]
    s = w.one_pass(tab=FakeTab(rows), cfg=Cfg(), live=False, run_id="r",
                   audit=FakeAudit(), now=NOW)
    assert s["claimable"] == 1
    assert s["superseded_duplicates"] == 1


def test_distinct_tasks_are_both_still_claimed(monkeypatch):
    """Deduping must not swallow real work."""
    monkeypatch.setattr(w.dw, "build_dependencies",
                        lambda *a, **k: (None, None, None))
    monkeypatch.setattr(w.tq, "load_pilot_config", lambda **k: {})
    monkeypatch.setattr(w, "process_one",
                        lambda req, **k: w.pr.Outcome(w.pr.REJECTED, "stop"))
    rows = [w.pr.Request(request_id="D:REQ:TMP-18-0001:1",
                         temp_ref="TMP-18-0001", requested_at="09:00",
                         row_hint=2),
            w.pr.Request(request_id="D:REQ:TMP-18-0002:1",
                         temp_ref="TMP-18-0002", requested_at="09:01",
                         row_hint=3)]
    s = w.one_pass(tab=FakeTab(rows), cfg=Cfg(), live=False, run_id="r",
                   audit=FakeAudit(), now=NOW)
    assert s["claimable"] == 2
    assert s["superseded_duplicates"] == 0


def test_a_FAILED_request_is_never_claimed(monkeypatch):
    """TMP-18-0010 is FAILED on the live tab with attempts 1 of 3.
    `retryable` is advisory: a human clicks Publish again, which makes a
    NEW request. Nothing here may pick a FAILED row up on its own."""
    built = []
    monkeypatch.setattr(w.dw, "build_dependencies",
                        lambda *a, **k: built.append(1) or (None, None, None))
    row = w.pr.Request(request_id="2026-12-10:REQ:TMP-18-0010:1",
                       temp_ref="TMP-18-0010", state=w.pr.FAILED,
                       attempts=1, requested_at="09:00", row_hint=2)
    assert row.retryable is True
    s = w.one_pass(tab=FakeTab([row]), cfg=Cfg(), live=True, run_id="r",
                   audit=FakeAudit(), now=NOW)
    assert s["claimable"] == 0
    assert built == [], "a FAILED row must not even open a connection"
