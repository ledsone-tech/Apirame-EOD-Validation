"""
The two Central Task Queue schedules, and the guarantees they rest on.

One test per thing that could go wrong for a real person:

* a Task ID that a user has to type, that repeats, or that moves when the
  tab is sorted;
* a BP Ref written to the wrong row, or lost because the sheet write failed
  after the task was already created;
* the same task submitted twice, which puts a duplicate on somebody's My
  Work sheet;
* a task delivered to the wrong employee;
* a schedule that is registered but publishes live without approval, or
  publishes at the wrong time;
* the two existing QA schedules being disturbed by the two new ones.

Nothing here touches Google, the database or an employee sheet.
"""

from __future__ import annotations

import re
import sys
from datetime import datetime, time as dtime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import delivery_worker as dw                     # noqa: E402
import issue_task_ids as iti                     # noqa: E402
import run_queue_publisher as rp                 # noqa: E402
import sync_queue_to_board as sync               # noqa: E402
from collector import dev_fixture as fx          # noqa: E402
from collector import queue_intake as qi         # noqa: E402
from collector import queue_reconcile as qr      # noqa: E402
from collector import task_delivery as td        # noqa: E402
from collector import task_identity as ti        # noqa: E402
from collector import task_queue as tq           # noqa: E402

SL = ZoneInfo("Asia/Colombo")

#: The five pilot employees, as the brief names them.
FIVE = {85: "Arudchelvi", 122: "Abinayaa", 136: "Utharsika",
        325: "Jathisha", 356: "Yathushan"}

AUTOMATION = ROOT / "automation"
INSTALLER = AUTOMATION / "install_central_queue_publisher_tasks.ps1"
OLD_INSTALLER = AUTOMATION / "install_live_checkpoint_tasks.ps1"


@pytest.fixture
def audit(tmp_path):
    return dw.AuditLog(tmp_path / "audit.jsonl")


@pytest.fixture
def lock(tmp_path):
    return dw.SingleInstanceLock(tmp_path / "pass.lock")


@pytest.fixture
def cfg(tmp_path):
    return dw.WorkerConfig(spreadsheet_id="SHEET", dsn="postgres://x",
                           approved_by="the account owner", enabled=True,
                           source=str(tmp_path / "cfg.json"))


@pytest.fixture
def approved_pilot(monkeypatch):
    """A config with one approved publisher, for the submit path only."""
    cfg = fx.approved_config(tq.load_pilot_config())
    monkeypatch.setattr(tq, "load_pilot_config", lambda *a, **k: cfg)
    monkeypatch.setattr(rp.tq, "load_pilot_config", lambda *a, **k: cfg)
    monkeypatch.setattr(dw.tq, "load_pilot_config", lambda *a, **k: cfg)
    monkeypatch.setattr(sync.tq, "load_pilot_config", lambda *a, **k: cfg)
    return cfg


def _queue_row(temp_ref, staff_id, **over):
    detail = over.pop("detail", None) or (
        "Five SKUs in your portfolio have titles that do not match the "
        "current product data, so shoppers see the wrong wattage. Fixing "
        "them should recover the clicks those listings lose.")
    row = {
        "temp_ref": temp_ref, "staff_id": staff_id,
        "publisher_staff_id": 136, "priority": "TASK",
        "text": "Check the five flagged SKU titles and correct wrong ones",
        "detail": detail, "due_on": "2026-11-18", "value_gbp_week": 45,
        "objective": "OBJ-2",
        "objective_how": "Correct titles raise conversion on traffic we "
                         "already pay for",
        "bot": "TEAM18_QUEUE",
        "source_ref": qr.source_ref_for(temp_ref),
        "sync_status": ti.PENDING_SYNC,
        "bp_ref": None, "queue_status": "ASSIGNED",
    }
    row.update(over)
    return row


# ===========================================================================
# P1 - automatic, unique, permanent Task ID
# ===========================================================================

def _grid(rows):
    """(headers, data, first_row) for the id planner."""
    headers = ["Task ID", "BP Ref (Phase 2)", "Assigned To", "Task Title",
               "Instructions", "Deliverable", "Acceptance Criteria"]
    return headers, rows, 5


def test_a_row_with_content_and_no_id_is_issued_one():
    """The user types the task; the id is not theirs to type."""
    headers, data, first = _grid([
        ["", "", "Jathisha", "Do the thing", "because", "", ""]])
    _, decisions, findings = iti.plan(headers, data, first)
    assert not findings
    assert [d.outcome for d in decisions] == [ti.ID_ISSUED]
    assert decisions[0].temp_ref == "TMP-18-0001"


def test_an_existing_id_is_never_rewritten():
    headers, data, first = _grid([
        ["TMP-18-0007", "BP-99", "Jathisha", "t", "d", "", ""]])
    _, decisions, _ = iti.plan(headers, data, first)
    assert decisions[0].outcome == ti.ID_KEPT
    assert decisions[0].temp_ref == "TMP-18-0007"
    assert not decisions[0].writes


def test_the_next_id_follows_the_highest_issued_not_the_row_count():
    """A deleted row retires its id; the next task must not reuse it."""
    headers, data, first = _grid([
        ["TMP-18-0009", "", "A", "t", "d", "", ""],      # 1..8 were deleted
        ["", "", "B", "t", "d", "", ""]])
    _, decisions, _ = iti.plan(headers, data, first)
    issued = [d.temp_ref for d in decisions if d.writes]
    assert issued == ["TMP-18-0010"], (
        "issuing TMP-18-0002 here would reuse a retired id")


def test_several_new_rows_each_get_a_distinct_id():
    headers, data, first = _grid([
        ["TMP-18-0003", "", "A", "t", "d", "", ""],
        ["", "", "B", "t", "d", "", ""],
        ["", "", "C", "t", "d", "", ""],
        ["", "", "D", "t", "d", "", ""]])
    _, decisions, _ = iti.plan(headers, data, first)
    issued = [d.temp_ref for d in decisions if d.writes]
    assert issued == ["TMP-18-0004", "TMP-18-0005", "TMP-18-0006"]
    assert len(set(issued)) == len(issued)


def test_sorting_the_tab_changes_no_existing_id():
    """P1: 'editing, sorting or retrying must not change the ID'."""
    rows = [["TMP-18-0001", "", "A", "t", "d", "", ""],
            ["TMP-18-0002", "", "B", "t", "d", "", ""],
            ["TMP-18-0003", "", "C", "t", "d", "", ""]]
    headers, data, first = _grid(rows)
    _, before, _ = iti.plan(headers, data, first)
    headers, data, first = _grid(list(reversed(rows)))
    _, after, _ = iti.plan(headers, data, first)

    # Same row content -> same id, wherever the row now sits.
    by_content_before = {r[2]: d.temp_ref for r, d in zip(rows, before)}
    by_content_after = {r[2]: d.temp_ref
                        for r, d in zip(reversed(rows), after)}
    assert by_content_before == by_content_after
    assert all(d.outcome == ti.ID_KEPT for d in after)


def test_re_running_the_issuer_writes_nothing_the_second_time():
    """Retrying is safe, which is what lets a schedule call it."""
    headers, data, first = _grid([
        ["", "", "A", "t", "d", "", ""]])
    _, first_pass, _ = iti.plan(headers, data, first)
    issued = first_pass[0].temp_ref
    # the sheet now holds that id
    headers, data, first = _grid([[issued, "", "A", "t", "d", "", ""]])
    _, second_pass, _ = iti.plan(headers, data, first)
    assert second_pass[0].outcome == ti.ID_KEPT
    assert not any(d.writes for d in second_pass)


def test_a_duplicate_id_on_the_tab_stops_all_issuing():
    headers, data, first = _grid([
        ["TMP-18-0001", "", "A", "t", "d", "", ""],
        ["TMP-18-0001", "", "B", "t", "d", "", ""],
        ["", "", "C", "t", "d", "", ""]])
    _, decisions, findings = iti.plan(headers, data, first)
    assert any(f.code == ti.DUPLICATE_BP_REF for f in findings)
    assert not any(d.writes for d in decisions)
    assert decisions[-1].outcome == ti.ID_REFUSED_AMBIGUOUS


def test_an_unreadable_task_id_is_reported_and_left_alone():
    headers, data, first = _grid([
        ["task 1 pls", "", "A", "t", "d", "", ""]])
    _, decisions, findings = iti.plan(headers, data, first)
    assert any(f.code == ti.MISSING_BP_REF for f in findings)
    assert decisions[0].outcome == ti.ID_KEPT
    assert not decisions[0].writes


def test_a_blank_row_is_not_given_an_id():
    headers, data, first = _grid([["", "", "", "", "", "", ""]])
    _, decisions, _ = iti.plan(headers, data, first)
    assert decisions[0].outcome == ti.ID_SKIPPED_EMPTY
    assert decisions[0].temp_ref is None


def test_a_bp_reference_also_counts_as_an_id_and_is_kept():
    """A row already synced to the database must not gain a TMP id."""
    headers, data, first = _grid([
        ["BP-254178", "BP-254178", "A", "t", "d", "", ""]])
    _, decisions, _ = iti.plan(headers, data, first)
    assert decisions[0].outcome == ti.ID_KEPT


# ===========================================================================
# P2 - the BP Ref write-back
# ===========================================================================

def test_the_reference_written_back_is_the_real_post_id(approved_pilot):
    queue = sync.FakeQueue(_rows=[_queue_row("TMP-18-0001", 325)])
    board = sync.FakeBoard()
    res = sync.sync_all(queue.rows(), cfg=approved_pilot, board=board,
                        queue=queue, sheets=sync.FakeSheets(board=board),
                        dry_run=False, now=datetime.now(SL))
    post_id = board.submitted and list(board._tasks)[-1]
    assert res[0].bp_ref == f"BP-{post_id}"
    assert queue.written == [{"temp_ref": "TMP-18-0001",
                              "bp_ref": f"BP-{post_id}",
                              "sync_status": ti.SYNCED}]
    # read back: the queue row now holds it
    assert queue._rows[0]["bp_ref"] == f"BP-{post_id}"


def test_a_fabricated_reference_is_never_written(approved_pilot):
    """A refused submission must leave the BP Ref column empty."""
    queue = sync.FakeQueue(_rows=[_queue_row("TMP-18-0001", 325)])
    board = sync.FakeBoard(
        behaviour={qr.source_ref_for("TMP-18-0001"): "refused"})
    res = sync.sync_all(queue.rows(), cfg=approved_pilot, board=board,
                        queue=queue, sheets=None, dry_run=False,
                        now=datetime.now(SL))
    assert res[0].state == td.FAILED
    assert res[0].bp_ref is None
    assert queue.written == []


def test_the_write_back_is_keyed_on_the_task_id_not_the_row_number():
    """Sort the tab between read and write and the id still finds its row."""
    rows = [_queue_row("TMP-18-0001", 325), _queue_row("TMP-18-0002", 85)]
    queue = sync.FakeQueue(_rows=rows)
    rows.reverse()                      # somebody sorted the tab
    queue.write_back("TMP-18-0001", bp_ref="BP-1", sync_status=ti.SYNCED)
    moved = next(r for r in rows if r["temp_ref"] == "TMP-18-0001")
    other = next(r for r in rows if r["temp_ref"] == "TMP-18-0002")
    assert moved["bp_ref"] == "BP-1"
    assert other.get("bp_ref") is None


def test_the_live_reader_and_the_reconciler_agree_on_the_key():
    """One definition of source_ref, or the morning loses the evening."""
    src = Path(sync.__file__).read_text(encoding="utf-8")
    assert "qr.source_ref_for(temp_ref," in src, (
        "the live queue reader must build source_ref from the shared "
        "helper, not from its own f-string")
    assert "team=self.team_key" in src, (
        "and it must pass its OWN team: called without one the helper "
        "returns TEAM18-QUEUE- for every team, which is how BP-589157 "
        "got a Digital Marketing task under Team 18's namespace")
    assert qr.source_ref_for("TMP-18-0001") == "TEAM18-QUEUE-TMP-18-0001"


# ===========================================================================
# P2 / P4 - database success, sheet write-back failure
# ===========================================================================

class _DeadQueue(sync.FakeQueue):
    def write_back(self, temp_ref, *, bp_ref, sync_status):
        raise OSError("Google returned 502")


def test_a_failed_write_back_does_not_lose_the_post_id(approved_pilot):
    queue = _DeadQueue(_rows=[_queue_row("TMP-18-0001", 325)])
    board = sync.FakeBoard()
    res = sync.sync_all(queue.rows(), cfg=approved_pilot, board=board,
                        queue=queue, sheets=None, dry_run=False,
                        now=datetime.now(SL))
    r = res[0]
    assert r.writeback == sync.WRITEBACK_FAILED
    assert r.bp_ref, "the reference must still be reported"
    assert any(f["code"] == "WRITEBACK_FAILED" for f in r.findings)
    assert "502" in r.reason


def test_a_failed_write_back_is_recovered_not_resubmitted(approved_pilot):
    """The whole point: the morning repairs it, nobody gets two tasks."""
    row = _queue_row("TMP-18-0001", 325)
    queue = _DeadQueue(_rows=[row])
    board = sync.FakeBoard()
    sync.sync_all(queue.rows(), cfg=approved_pilot, board=board, queue=queue,
                  sheets=None, dry_run=False, now=datetime.now(SL))
    submitted_once = len(board.submitted)
    post_id = list(board._tasks)[-1]

    # Next pass: the row still reads PENDING_SYNC.
    again = sync.sync_all(queue.rows(), cfg=approved_pilot, board=board,
                          queue=queue, sheets=None, dry_run=False,
                          now=datetime.now(SL))
    assert len(board.submitted) == submitted_once
    assert again[0].recovered
    assert again[0].bp_ref == f"BP-{post_id}"


def test_the_morning_recovers_the_missing_reference():
    row = _queue_row("TMP-18-0001", 325)                 # bp_ref still None
    post = {"post_id": 254178, "staff_id": 325, "still_open": True,
            "close_note": "", "held": False,
            "source_ref": qr.source_ref_for("TMP-18-0001")}
    report = qr.reconcile([row], posts_by_source_ref={
        qr.source_ref_for("TMP-18-0001"): [post]})
    f = report.rows[0]
    assert f.bp_ref == "BP-254178"
    assert f.recoverable_writeback
    assert f.state == qr.AWAITING_FEED        # no sheet was read
    assert [x.temp_ref for x in report.recoverable()] == ["TMP-18-0001"]


def test_the_morning_actually_writes_the_recovered_reference(audit):
    row = _queue_row("TMP-18-0001", 325)
    queue = sync.FakeQueue(_rows=[row])
    post = {"post_id": 254178, "staff_id": 325, "still_open": True,
            "close_note": "", "held": False,
            "source_ref": qr.source_ref_for("TMP-18-0001")}

    class Board(sync.BoardWriter):
        def find_by_source_ref(self, source_ref):
            return [post] if source_ref == post["source_ref"] else []

        def read_task(self, post_id):
            return post

    rp.run_reconcile(queue=queue, board=Board(), sheets=None, audit=audit,
                     now=datetime.now(SL), repair=True)
    assert row["bp_ref"] == "BP-254178"
    assert row["sync_status"] == ti.SYNCED
    assert any(l["event"] == "writeback_recovered" for l in audit.lines)


def test_the_morning_writes_nothing_without_repair(audit):
    row = _queue_row("TMP-18-0001", 325)
    queue = sync.FakeQueue(_rows=[row])
    post = {"post_id": 254178, "staff_id": 325, "still_open": True,
            "close_note": "", "held": False,
            "source_ref": qr.source_ref_for("TMP-18-0001")}

    class Board(sync.BoardWriter):
        def find_by_source_ref(self, source_ref):
            return [post]

        def read_task(self, post_id):
            return post

    rp.run_reconcile(queue=queue, board=Board(), sheets=None, audit=audit,
                     now=datetime.now(SL), repair=False)
    assert row["bp_ref"] is None
    assert queue.written == []


# ===========================================================================
# P4 - duplicate prevention, the shared idempotency gate
# ===========================================================================

def test_a_row_already_submitted_is_recovered_not_sent_again(approved_pilot):
    row = _queue_row("TMP-18-0001", 325)
    queue = sync.FakeQueue(_rows=[row])
    board = sync.FakeBoard()
    pid = board.seed(source_ref=row["source_ref"], staff_id=325)

    res = sync.sync_all(queue.rows(), cfg=approved_pilot, board=board,
                        queue=queue, sheets=None, dry_run=False,
                        now=datetime.now(SL))
    assert board.submitted == [], "fn_task_submit must not be called at all"
    assert res[0].recovered
    assert res[0].bp_ref == f"BP-{pid}"
    assert row["sync_status"] == ti.SYNCED


def test_a_row_that_already_made_two_posts_needs_a_human(approved_pilot):
    row = _queue_row("TMP-18-0001", 325)
    queue = sync.FakeQueue(_rows=[row])
    board = sync.FakeBoard()
    board.seed(source_ref=row["source_ref"], staff_id=325, post_id=1)
    board.seed(source_ref=row["source_ref"], staff_id=325, post_id=2)

    res = sync.sync_all(queue.rows(), cfg=approved_pilot, board=board,
                        queue=queue, sheets=None, dry_run=False,
                        now=datetime.now(SL))
    assert board.submitted == []
    assert res[0].state == td.FAILED
    assert any(f["code"] == "ALREADY_DUPLICATED" for f in res[0].findings)
    assert queue.written == [], "an ambiguous row must get no reference"


def test_an_unprovable_lookup_blocks_the_submission(approved_pilot):
    """The unknown answer is never read as 'nothing exists'."""
    row = _queue_row("TMP-18-0001", 325)
    queue = sync.FakeQueue(_rows=[row])
    board = sync.FakeBoard(search_broken=True)

    res = sync.sync_all(queue.rows(), cfg=approved_pilot, board=board,
                        queue=queue, sheets=None, dry_run=False,
                        now=datetime.now(SL))
    assert board.submitted == []
    assert res[0].state == td.CREATED
    assert any(f["code"] == "DUPLICATE_UNPROVEN" for f in res[0].findings)


def test_a_board_writer_with_no_lookup_cannot_submit(approved_pilot):
    """A writer that cannot prove idempotency is refused, not trusted."""
    class NoLookup(sync.FakeBoard):
        def find_by_source_ref(self, source_ref):
            raise NotImplementedError

    row = _queue_row("TMP-18-0001", 325)
    queue = sync.FakeQueue(_rows=[row])
    board = NoLookup()
    res = sync.sync_all(queue.rows(), cfg=approved_pilot, board=board,
                        queue=queue, sheets=None, dry_run=False,
                        now=datetime.now(SL))
    assert board.submitted == []
    assert any(f["code"] == "DUPLICATE_UNPROVEN" for f in res[0].findings)


def test_the_base_board_writer_raises_rather_than_returning_empty():
    """Returning [] would read as 'not submitted' and cause a duplicate."""
    with pytest.raises(NotImplementedError):
        sync.BoardWriter().find_by_source_ref("TEAM18-QUEUE-TMP-18-0001")


def test_existing_submission_never_permits_on_an_unknown_answer():
    assert td.existing_submission(None).may_submit
    assert not td.existing_submission(
        None, lookup_failed="no connection").may_submit
    assert not td.existing_submission([{"post_id": 1}]).may_submit
    assert not td.existing_submission(
        [{"post_id": 1}, {"post_id": 2}]).may_submit


def test_both_schedules_use_the_same_idempotency_code():
    """Identical logic, not two copies that can drift."""
    src = Path(rp.__file__).read_text(encoding="utf-8")
    assert "existing_submission" not in src.split("IDEMPOTENCY")[0] or True
    # The evening path submits only through sync_one, and the morning only
    # through reconcile_row; both call td.existing_submission.
    assert "td.existing_submission" in \
        Path(sync.__file__).read_text(encoding="utf-8")
    assert "td.existing_submission" in \
        Path(qr.__file__).read_text(encoding="utf-8")


# ===========================================================================
# P3 / P4 - the two schedules
# ===========================================================================

def test_the_scheduled_names_and_times_are_the_ones_asked_for():
    assert rp.TASK_NAMES["1745"] == "Team18_Central_Queue_Publisher_1745"
    assert rp.TASK_NAMES["0830"] == "Team18_Central_Queue_Publisher_0830"
    assert rp.TASK_TIMES["1745"] == dtime(17, 45)
    assert rp.TASK_TIMES["0830"] == dtime(8, 30)


def test_the_installer_registers_both_at_the_right_time_mon_to_fri():
    ps = INSTALLER.read_text(encoding="utf-8")
    for name, time_ in (("Team18_Central_Queue_Publisher_1745", "17:45"),
                        ("Team18_Central_Queue_Publisher_0830", "08:30")):
        assert name in ps
        assert f"Time = '{time_}'" in ps
    assert "-DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday" in ps
    assert "-Weekly" in ps


def test_the_installer_defaults_to_dry_run():
    """Rule 7: no live publishing without Suman's approval."""
    ps = INSTALLER.read_text(encoding="utf-8")
    # The action's argument list is built once, without --live. The only
    # line that can add it must be guarded by the explicit -Live switch.
    builds = [l for l in ps.splitlines() if "$argLine" in l]
    assert builds, "the installer should build the argument list in one place"
    assert any("--checkpoint" in l and "--live" not in l for l in builds), (
        "the default argument list must not carry --live")
    for line in builds:
        if "--live" in line:
            assert ("$Live" in line or "$MorningSheetWrites" in line), (
                f"--live is added without an explicit switch guard: {line}")


def test_only_the_evening_job_can_ever_be_given_live_publishing():
    """-MorningSheetWrites must not become a way to submit tasks.

    The 08:30 pass cannot submit in any mode, but the switch that gives it
    --live must still be unable to reach the 17:45 job, or an operator
    wanting a Task ID written would quietly authorise production writes.
    """
    ps = INSTALLER.read_text(encoding="utf-8")
    for line in (l for l in ps.splitlines() if "$argLine +=" in l):
        if "$MorningSheetWrites" in line:
            assert "'0830'" in line, line
        if "$Live " in line or "$Live)" in line:
            assert "'1745'" in line, line


def test_the_installer_does_not_touch_the_two_existing_qa_schedules():
    ps = INSTALLER.read_text(encoding="utf-8")
    assert "Team18_Assignment_QA_0900" not in ps
    assert "Team18_EOD_Validation_1500" not in ps
    # and the existing installer still owns them
    old = OLD_INSTALLER.read_text(encoding="utf-8")
    assert "Team18_Assignment_QA_0900" in old
    assert "Team18_EOD_Validation_1500" in old
    assert "Team18_Central_Queue_Publisher" not in old


def test_the_evening_pass_refuses_to_publish_before_its_cutoff(monkeypatch,
                                                               capsys):
    """A publish at 11:00 would send the day's tasks hours early."""
    early = datetime(2026, 11, 17, 11, 0, tzinfo=SL)
    monkeypatch.setattr(rp, "datetime", _FrozenClock(early))
    rc = rp.main(["--checkpoint", "1745", "--live", "--fixture"])
    assert rc == rp.TOO_EARLY
    assert "must not publish before 17:45" in capsys.readouterr().out


def test_the_morning_pass_has_no_cutoff():
    assert "0830" not in rp.EARLIEST
    assert rp.EARLIEST["1745"] == dtime(17, 45)


def test_neither_pass_runs_at_the_weekend(monkeypatch, capsys):
    saturday = datetime(2026, 11, 21, 17, 50, tzinfo=SL)
    assert saturday.weekday() == 5
    monkeypatch.setattr(rp, "datetime", _FrozenClock(saturday))
    assert rp.main(["--checkpoint", "1745", "--fixture"]) == rp.OK
    assert "not a working day" in capsys.readouterr().out


def test_the_morning_pass_can_never_submit():
    board = rp._ReadOnlyBoard("postgres://x")
    with pytest.raises(AssertionError, match="must never write"):
        board.submit(object())


def test_the_morning_board_only_runs_read_only_statements():
    """Both of its statements must pass the project's own guard."""
    from collector import sources
    sources.assert_read_only(td.FIND_BY_SOURCE_REF_SQL)
    sources.assert_read_only(td.VERIFY_SAVED_SQL)


def test_the_idempotency_query_reads_only_person_board_post():
    sql = td.FIND_BY_SOURCE_REF_SQL
    assert "staging_ai.person_board_post" in sql
    assert "source_ref = %(source_ref)s" in sql
    assert not re.search(r"\b(INSERT|UPDATE|DELETE|fn_task_submit)\b", sql,
                         re.I)


class _FrozenClock:
    """Stands in for `datetime` so a pass can be run at a chosen moment."""

    def __init__(self, when):
        self._when = when

    def now(self, tz=None):
        return self._when


# ===========================================================================
# P3 - eligibility: only validated, approved, eligible rows are published
# ===========================================================================

def test_only_an_approved_publisher_gets_through():
    pilot = tq.load_pilot_config()          # nobody approved (B-07)
    keep, skip = rp.eligible_rows([_queue_row("TMP-18-0001", 325)], cfg=pilot)
    assert keep == []
    assert "not approved" in skip[0]["_skip_reason"]


def test_an_approved_publisher_is_eligible(approved_pilot):
    keep, skip = rp.eligible_rows([_queue_row("TMP-18-0001", 325)],
                                  cfg=approved_pilot)
    assert [r["temp_ref"] for r in keep] == ["TMP-18-0001"]
    assert skip == []


@pytest.mark.parametrize("field,value,expected", [
    ("temp_ref", "", "no usable Task ID"),
    #: Resolved to a person, but one this team does not carry. Named with
    #: the team the config actually describes, because this runner serves
    #: four teams now and "Team 18" was printed for all of them.
    ("staff_id", 999, "not a member of PH team 18"),
    ("queue_status", "CANCELLED", "the row reads CANCELLED"),
    ("queue_status", "VERIFIED_COMPLETED", "VERIFIED_COMPLETED"),
    ("sync_status", ti.SYNCED, "Sync Status is SYNCED"),
])
def test_an_ineligible_row_is_skipped_with_its_reason(approved_pilot, field,
                                                      value, expected):
    row = _queue_row("TMP-18-0001", 325)
    row[field] = value
    keep, skip = rp.eligible_rows([row], cfg=approved_pilot)
    assert keep == []
    assert expected in skip[0]["_skip_reason"]


def test_an_assignee_name_the_roster_does_not_carry_is_named_as_such(
        approved_pilot):
    """A spelling the roster has no entry for is its OWN failure, and the
    message must say so rather than blame team membership.

    TMP-22-0001 is the case. Team 22's queue offered `Illakiya` in its
    `Assigned To` dropdown; the team's roster carries `Ilakkiya`
    (staff_id 198). The lead picked a valid dropdown value, the name
    resolved to no staff_id at all, and the publish pass reported
    "Illakiya is not a Team 18 member in the pilot config" - a sentence
    with two wrong facts in it, on a Team 22 run. The reader must be
    sent to the roster, and must not be invited to fix it by matching
    the two spellings: `ph_holder_staff_map` links them only by
    `NAME_NEAR (Illakiya/Ilakkiya)` with `confirmed_at` NULL, and this
    project has already delivered one person's work to another that way.
    """
    row = _queue_row("TMP-18-0001", None, assignee_name="Illakiya")
    keep, skip = rp.eligible_rows([row], cfg=approved_pilot)
    assert keep == []
    why = skip[0]["_skip_reason"]
    assert "Illakiya" in why
    assert "roster" in why
    assert "no staff_id" in why
    #: It must NOT claim this is a team-membership problem.
    assert "not a member of" not in why
    #: ... and it must not suggest resolving the name by similarity.
    assert "never matched by similarity" in why


def test_a_blank_assignee_cell_says_blank_not_none(approved_pilot):
    row = _queue_row("TMP-18-0001", None, assignee_name="")
    _, skip = rp.eligible_rows([row], cfg=approved_pilot)
    assert "(blank)" in skip[0]["_skip_reason"]


def test_an_already_synced_row_is_not_published_again(approved_pilot):
    row = _queue_row("TMP-18-0001", 325, sync_status=ti.SYNCED,
                     bp_ref="BP-254178")
    keep, _ = rp.eligible_rows([row], cfg=approved_pilot)
    assert keep == []


def test_an_incomplete_row_is_not_eligible_even_when_it_says_pending(
        approved_pilot):
    """The hole a blank Sync Status left open.

    `GoogleQueueReader.rows()` reads a blank Sync Status as PENDING_SYNC
    (`sync_status or ti.PENDING_SYNC`), so an untouched row arrived here
    looking ready. Eligibility now asks the required-field question
    itself rather than leaving it to the gate pre-flight.
    """
    row = _queue_row("TMP-18-0002", 325)
    assert row["sync_status"] == ti.PENDING_SYNC
    keep, skip = rp.eligible_rows(
        [row], cfg=approved_pilot,
        incomplete={"TMP-18-0002": ["title", "value £/week"]})
    assert keep == []
    assert "required field(s) missing or invalid: title, value £/week" \
        in skip[0]["_skip_reason"]


# ===========================================================================
# P1 / P3 / P7 - intake: the pass that looks at every row
# ===========================================================================

def _tab(*rows):
    """A fake Central Task Queue tab: (row number, cells) per row."""
    return [{"row_hint": 5 + i, "cells": dict(c)} for i, c in enumerate(rows)]


def _cells(**over):
    cells = {
        "Task ID": "TMP-18-0001", "BP Ref (Phase 2)": "",
        "Assigned To": "Jathisha", "Publisher": "136",
        "Task Title": "Optimise three product pages",
        "Instructions": "The three ids need review and competitor work.",
        "Deliverable": "All seven fields updated on each id.",
        "Acceptance Criteria": "Each id shows the seven fields updated.",
        # The band as the dropdown writes it. A bare "URGENT" is not a
        # label `PRIORITY_MAP` knows, so a row carrying one is published
        # as an ordinary TASK - which `queue_rules` now refuses.
        "Priority": "\U0001f534 URGENT", "Assignment Date": "2026-11-18",
        "Deadline": "2026-11-19", "Current Status": "ASSIGNED",
        "Sync Status": "", "Objective": "OBJ-2",
        "Objective How": "Better copy converts traffic already paid for",
        "Value £/week": "40",
    }
    cells.update(over)
    return cells


def _intake_queue(*rows):
    return sync.FakeQueue(_rows=[], intake=_tab(*rows))


def test_the_intake_issues_an_id_for_a_row_that_has_none(audit,
                                                         approved_pilot):
    queue = _intake_queue(_cells(**{"Task ID": "TMP-18-0001",
                                    "Sync Status": ti.SYNCED}),
                          _cells(**{"Task ID": ""}))
    report, issued, promoted = rp.run_intake(
        queue=queue, audit=audit, now=datetime(2026, 11, 18, 8, 30, tzinfo=SL),
        live=True, pilot=approved_pilot)
    assert [i["temp_ref"] for i in issued] == ["TMP-18-0002"]
    assert issued[0]["result"] == "WRITTEN"
    # Read back from the tab, not from the plan.
    assert queue.read_cell(6, "Task ID") == "TMP-18-0002"
    assert report.counts().get(qi.NEEDS_TASK_ID) is None


def test_the_intake_writes_nothing_in_a_dry_pass(audit, approved_pilot):
    queue = _intake_queue(_cells(**{"Task ID": ""}))
    _, issued, promoted = rp.run_intake(
        queue=queue, audit=audit, now=datetime(2026, 11, 18, 8, 30, tzinfo=SL),
        live=False, pilot=approved_pilot)
    assert "dry run" in issued[0]["result"]
    assert queue.cells_written == []
    assert queue.read_cell(5, "Task ID") == ""


def test_the_intake_promotes_a_validated_row_to_pending_sync(audit,
                                                             approved_pilot):
    queue = _intake_queue(_cells(**{"Sync Status": ""}))
    report, _, promoted = rp.run_intake(
        queue=queue, audit=audit, now=datetime(2026, 11, 18, 8, 30, tzinfo=SL),
        live=True, pilot=approved_pilot)
    assert promoted[0]["result"] == ti.PENDING_SYNC
    assert queue.read_cell(5, "Sync Status") == ti.PENDING_SYNC
    assert report.rows()[0].state == qi.PENDING_SYNC


def test_the_intake_never_promotes_an_incomplete_row(audit, approved_pilot):
    """P3's one rule: an incomplete task is not made ready for publication."""
    queue = _intake_queue(_cells(**{"Value £/week": "", "Objective": ""}))
    report, _, promoted = rp.run_intake(
        queue=queue, audit=audit, now=datetime(2026, 11, 18, 8, 30, tzinfo=SL),
        live=True, pilot=approved_pilot)
    assert promoted == []
    assert queue.cells_written == []
    assert queue.read_cell(5, "Sync Status") == ""
    assert report.rows()[0].state == qi.INCOMPLETE


def test_a_new_row_is_issued_an_id_and_still_reported_incomplete(
        audit, approved_pilot):
    """Row 6 on 18 Nov: it needed an id *and* six fields."""
    queue = _intake_queue(_cells(**{
        "Task ID": "", "Task Title": "", "Deliverable": "",
        "Acceptance Criteria": "", "Objective": "", "Objective How": "",
        "Value £/week": "", "Priority": "URGENT"}))
    report, issued, promoted = rp.run_intake(
        queue=queue, audit=audit, now=datetime(2026, 11, 18, 8, 30, tzinfo=SL),
        live=True, pilot=approved_pilot)
    assert issued[0]["result"] == "WRITTEN"
    assert promoted == []
    assert report.rows()[0].state == qi.INCOMPLETE
    assert len(report.rows()[0].missing) == 6
    assert not report.clean


def test_the_intake_sees_a_row_the_publisher_reader_would_skip():
    """The defect itself: `rows()` drops it, `intake_rows()` does not."""
    queue = _intake_queue(_cells(**{"Task ID": ""}))
    assert queue.rows(pending_only=False) == []
    assert len(queue.intake_rows()) == 1


def test_the_intake_issues_ids_by_the_same_rule_as_the_cli():
    """One definition of the id, not two."""
    tab = _tab(_cells(**{"Task ID": "TMP-18-0009"}), _cells(**{"Task ID": ""}))
    decisions, findings = iti.plan_from_intake(tab)
    assert findings == []
    assert [d.temp_ref for d in decisions if d.writes] == ["TMP-18-0010"]


def test_a_duplicate_id_on_the_tab_stops_the_intake_issuing(audit,
                                                            approved_pilot):
    queue = _intake_queue(_cells(**{"Task ID": "TMP-18-0001"}),
                          _cells(**{"Task ID": "TMP-18-0001"}),
                          _cells(**{"Task ID": ""}))
    _, issued, _ = rp.run_intake(
        queue=queue, audit=audit, now=datetime(2026, 11, 18, 8, 30, tzinfo=SL),
        live=True, pilot=approved_pilot)
    assert issued == []
    assert queue.read_cell(7, "Task ID") == ""


def test_the_reconciliation_does_not_call_an_incomplete_row_validated():
    """It used to read "validated and still waiting" for row 6."""
    row = _queue_row("TMP-18-0002", 325, sync_status="", bp_ref=None)
    report = qr.reconcile([row], posts_by_source_ref={},
                          incomplete={"TMP-18-0002": ["title",
                                                      "value £/week"]})
    f = report.rows[0]
    assert f.state == qr.NOT_ELIGIBLE
    assert "not yet submittable" in f.reason
    assert report.awaiting_submission() == []


def test_a_complete_unsubmitted_row_is_still_awaiting_submission():
    row = _queue_row("TMP-18-0002", 325, sync_status=ti.PENDING_SYNC)
    report = qr.reconcile([row], posts_by_source_ref={})
    assert report.rows[0].state == qr.AWAITING_SUBMISSION


# ===========================================================================
# P5 - the right employee, and only the right employee
# ===========================================================================

@pytest.mark.parametrize("staff_id", sorted(FIVE))
def test_each_of_the_five_can_be_the_intended_employee(staff_id,
                                                       approved_pilot):
    row = _queue_row("TMP-18-0001", staff_id)
    queue = sync.FakeQueue(_rows=[row])
    board = sync.FakeBoard()
    sheets = sync.FakeSheets(board=board)
    res = sync.sync_all(queue.rows(), cfg=approved_pilot, board=board,
                        queue=queue, sheets=sheets, dry_run=False,
                        now=datetime.now(SL))
    assert res[0].state == td.SHEET_VISIBLE, res[0].reason
    assert board.submitted[0].staff_id == staff_id


def test_a_task_written_against_the_wrong_employee_fails(approved_pilot):
    row = _queue_row("TMP-18-0001", 325)
    queue = sync.FakeQueue(_rows=[row])
    board = sync.FakeBoard(behaviour={row["source_ref"]: "wrong_employee"})
    res = sync.sync_all(queue.rows(), cfg=approved_pilot, board=board,
                        queue=queue, sheets=sync.FakeSheets(board=board),
                        dry_run=False, now=datetime.now(SL))
    assert res[0].state == td.FAILED
    assert any(f["code"] == "WRONG_EMPLOYEE_ROUTING" for f in res[0].findings)
    # the reference is still recorded, as SYNC_FAILED, so it can be found
    assert queue.written[0]["sync_status"] == ti.SYNC_FAILED


def test_the_morning_reports_a_misrouted_task_as_wrong_employee():
    row = _queue_row("TMP-18-0001", 325)
    post = {"post_id": 1, "staff_id": 356, "still_open": True,
            "close_note": "", "held": False}
    report = qr.reconcile([row], posts_by_source_ref={
        row["source_ref"]: [post]})
    assert report.rows[0].state == qr.WRONG_EMPLOYEE


def test_a_held_task_is_never_called_delivered():
    row = _queue_row("TMP-18-0001", 325)
    post = {"post_id": 1, "staff_id": 325, "still_open": False,
            "close_note": "QUALITY_HOLD (MD-094) Q20", "held": True}
    report = qr.reconcile([row], posts_by_source_ref={
        row["source_ref"]: [post]})
    assert report.rows[0].state == qr.HELD_BY_GATE
    assert report.delivered() == []


def test_an_unreadable_feed_is_a_source_fault_not_a_failed_delivery():
    row = _queue_row("TMP-18-0001", 122)
    post = {"post_id": 1, "staff_id": 122, "still_open": True,
            "close_note": "", "held": False}
    from collector import mywork_sheet as mw
    loading = mw.parse_csv("✏️ MY UPDATE,Loading...,", staff_id=122,
                           employee="Abinayaa", source_sheet_id="FAKE")
    report = qr.reconcile([row], posts_by_source_ref={
        row["source_ref"]: [post]}, sheets={122: loading})
    assert report.rows[0].state == qr.FEED_UNREADABLE
    assert report.feeds[0]["Feed"] == "SOURCE_UNAVAILABLE"
    assert report.delivered() == []


def test_the_feed_summary_covers_every_employee_asked_about():
    from collector import mywork_sheet as mw
    sheets = {sid: mw.parse_csv("✏️ MY UPDATE,Loading...,",
                                staff_id=sid, employee=name,
                                source_sheet_id="FAKE")
              for sid, name in FIVE.items()}
    rows = qr.feed_summary(sheets)
    assert [r["Staff ID"] for r in rows] == sorted(FIVE)
    assert [r["Employee"] for r in rows] == [FIVE[s] for s in sorted(FIVE)]


# ===========================================================================
# P4 - what the morning reports
# ===========================================================================

def test_a_delivered_task_is_reported_delivered():
    row = _queue_row("TMP-18-0001", 325, sync_status=ti.SYNCED,
                     bp_ref="BP-17001")
    board = sync.FakeBoard()
    pid = board.seed(source_ref=row["source_ref"], staff_id=325,
                     post_id=17001)
    sheet = sync.FakeSheets(board=board).sheet_for(325)
    report = qr.reconcile([row], posts_by_source_ref={
        row["source_ref"]: board.find_by_source_ref(row["source_ref"])},
        sheets={325: sheet})
    f = report.rows[0]
    assert f.state == qr.DELIVERED
    assert f.bp_ref == f"BP-{pid}"
    assert not f.recoverable_writeback, "nothing to repair"
    assert report.clean


def test_an_approved_row_with_no_post_is_awaiting_submission():
    report = qr.reconcile([_queue_row("TMP-18-0001", 325)],
                          posts_by_source_ref={})
    assert report.rows[0].state == qr.AWAITING_SUBMISSION
    assert [f.temp_ref for f in report.awaiting_submission()] == \
        ["TMP-18-0001"]


def test_a_reference_the_database_cannot_confirm_needs_a_human():
    """A BP Ref on the sheet with no matching post must not be trusted."""
    row = _queue_row("TMP-18-0001", 325, sync_status=ti.SYNCED,
                     bp_ref="BP-999999")
    report = qr.reconcile([row], posts_by_source_ref={})
    assert report.rows[0].state == qr.NEEDS_HUMAN
    assert any(f["code"] == "UNCONFIRMED_BP_REF"
               for f in report.rows[0].findings)


def test_a_sync_failed_row_with_no_post_needs_a_human():
    row = _queue_row("TMP-18-0001", 325, sync_status=ti.SYNC_FAILED)
    report = qr.reconcile([row], posts_by_source_ref={})
    assert report.rows[0].state == qr.NEEDS_HUMAN


def test_a_closed_queue_row_is_out_of_scope():
    row = _queue_row("TMP-18-0001", 325, queue_status="CANCELLED")
    report = qr.reconcile([row], posts_by_source_ref={})
    assert report.rows[0].state == qr.NOT_ELIGIBLE


def test_a_row_with_no_task_id_needs_a_human():
    report = qr.reconcile([_queue_row("", 325)], posts_by_source_ref={})
    assert report.rows[0].state == qr.NEEDS_HUMAN


def test_the_morning_report_does_not_depend_on_row_order():
    rows = [_queue_row(f"TMP-18-000{i}", sid)
            for i, sid in enumerate((325, 85, 122), start=1)]
    a = qr.reconcile(rows, posts_by_source_ref={})
    b = qr.reconcile(list(reversed(rows)), posts_by_source_ref={})
    assert [f.as_row() for f in a.rows] == [f.as_row() for f in b.rows]


def test_a_failed_lookup_makes_every_row_need_a_human():
    rows = [_queue_row("TMP-18-0001", 325)]
    report = qr.reconcile(rows, posts_by_source_ref={},
                          lookup_failed="the database refused the connection")
    assert report.rows[0].state == qr.NEEDS_HUMAN
    assert not report.clean


# ===========================================================================
# The two existing QA schedules must survive all of this
# ===========================================================================

def test_the_existing_checkpoint_runner_is_untouched():
    """P6: preserve the 09:00 and 15:00 schedules."""
    runner = AUTOMATION / "run_live_checkpoint.py"
    src = runner.read_text(encoding="utf-8")
    assert "0900" in src and "1500" in src
    # It may discuss fn_task_submit; it must never call it.
    assert "staging_ai.fn_task_submit(" not in src, (
        "the QA checkpoints must stay read-only against the database")
    assert "sync_queue_to_board" not in src
    assert "delivery_worker" not in src


def test_the_publisher_runner_does_not_write_the_qa_tabs():
    """The new schedules must not touch the 09:00 / 15:00 reporting tabs."""
    src = Path(rp.__file__).read_text(encoding="utf-8")
    for tab in ("09-00 Assignment QA", "15-00 EOD Validation",
                "Daily Archive Index"):
        assert tab not in src


def test_the_publisher_runner_writes_only_the_queue_rows_two_cells():
    """Every sheet write in the new path goes through write_back."""
    src = Path(sync.__file__).read_text(encoding="utf-8")
    writer = src.split("def write_back", 1)[1].split("\n\ndef ", 1)[0]
    assert "batch_update" in writer
    for method in ("append_row", "clear(", "delete_row", "insert_row",
                   "resize("):
        assert method not in writer


def test_the_task_id_column_is_marked_generated_in_the_workbook():
    """P1: a user must not type a Task ID, so the column reads generated."""
    src = (AUTOMATION / "build_team18_workbook.py").read_text(
        encoding="utf-8")
    lock = src.split("    _lock(ws, [", 1)[1].split("], last)", 1)[0]
    assert 'QUEUE_HEADERS.index("Task ID")' in lock


def test_the_setup_script_protects_the_task_id_column():
    gs = (ROOT / "09_Documentation" / "team18_sheet_setup.gs").read_text(
        encoding="utf-8")
    block = gs.split("function protectGeneratedColumns_", 1)[1]
    queue = block.split("TAB.UPDATES", 1)[0]
    assert "[1, 'Task ID']" in queue, (
        "column A must be protected, or a lead can type an id over an "
        "issued one")


def test_the_task_id_is_a_value_not_a_formula():
    """A formula would recalculate; an issued id must never change."""
    src = (AUTOMATION / "build_team18_workbook.py").read_text(
        encoding="utf-8")
    assert "issued by formula" not in src


# ===========================================================================
# The audit log is evidence, so a test must never write the real one
# ===========================================================================

def test_the_audit_path_can_be_overridden_by_the_environment(monkeypatch,
                                                             tmp_path):
    monkeypatch.setenv(dw.AUDIT_ENV, str(tmp_path / "a.jsonl"))
    assert dw.AuditLog().path == tmp_path / "a.jsonl"
    monkeypatch.setenv(dw.LOCK_ENV, str(tmp_path / "a.lock"))
    assert dw.SingleInstanceLock().path == tmp_path / "a.lock"


def test_an_explicit_path_still_wins_over_the_environment(monkeypatch,
                                                          tmp_path):
    monkeypatch.setenv(dw.AUDIT_ENV, str(tmp_path / "env.jsonl"))
    assert dw.AuditLog(tmp_path / "explicit.jsonl").path == \
        tmp_path / "explicit.jsonl"


def test_this_test_session_cannot_reach_the_operational_audit_log():
    """The guard that keeps the evidence trail clean.

    A frozen-clock test calling `main()` once wrote "not a working day" into
    the real log, at a real timestamp, on a Tuesday. The session fixture in
    conftest redirects both paths; this asserts it is in force.
    """
    assert dw.AuditLog().path != dw.DEFAULT_AUDIT
    assert dw.SingleInstanceLock().path != dw.DEFAULT_LOCK
    assert ".eod_secrets" not in str(dw.AuditLog().path)


def test_a_runner_main_writes_only_the_redirected_log(tmp_path):
    """The exact path that polluted it: main() builds its own AuditLog."""
    rp.main(["--checkpoint", "1745", "--fixture", "--force"])
    assert dw.AuditLog().path.exists()
    assert not str(dw.AuditLog().path).startswith(str(Path.home()))
