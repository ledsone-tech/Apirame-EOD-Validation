"""The scheduled job that issues a Task ID and then enrols the row.

The two things these tests exist to hold down:

* it enrols ONLY ids it issued in the same run, so no historical queue
  row can be swept in - TMP-18-0005 and TMP-18-0010 by name;
* it is serialized, because the database uniqueness migration is not
  applied and a read-before-insert is not a lock.
"""

import json
import os
import pathlib
import sys
import time

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in (str(ROOT / "automation"), str(ROOT / "04_Build")):
    if p not in sys.path:
        sys.path.insert(0, p)

import run_team18_autopublish as job                    # noqa: E402
from department_eod import publish_departments as pdept  # noqa: E402
from department_eod import publish_enroll as pe          # noqa: E402

HEADERS = ["Task ID", "BP Ref (Phase 2)", "Assigned To", "Task Title",
           "Instructions", "Deliverable", "Acceptance Criteria",
           "Sync Status", "Current Status", "Assignment Date",
           "Priority", "Objective", "Objective How", "Value £/week",
           "Deadline"]


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Never touch the real lock or the real audit log."""
    monkeypatch.setattr(job, "LOCK", tmp_path / "lock")
    monkeypatch.setattr(job, "AUDIT", tmp_path / "audit.jsonl")
    for key in pdept.known_departments():
        monkeypatch.delenv(pdept.switch_for(key), raising=False)
    monkeypatch.delenv(pdept.GLOBAL_SWITCH, raising=False)


# --- serialization: the standing in for the index ---------------------------

def test_two_runs_cannot_hold_the_lock_at_once():
    """O_CREAT|O_EXCL is atomic at the filesystem. This is the
    serialization that stands in for the unapplied unique index."""
    with job._Lock():
        with pytest.raises(job.LockBusy):
            with job._Lock():
                pytest.fail("a second run acquired the lock")


def test_the_lock_is_released_even_when_the_run_raises():
    with pytest.raises(ValueError):
        with job._Lock():
            raise ValueError("boom")
    with job._Lock():
        pass  # must be free again


def test_a_busy_lock_reads_and_writes_nothing(monkeypatch, capsys):
    """An overlapped schedule is not a failure, and must not look like a
    source outage or a refusal."""
    def must_not_run(*a, **k):
        pytest.fail("the run body executed while the lock was held")
    monkeypatch.setattr(job, "_run", must_not_run)
    with job._Lock():
        rc = job.main(["--sheet-id", "x" * 40])
    assert rc == 0
    assert "holds the lock" in capsys.readouterr().out


def test_a_stale_lock_is_taken_over_not_obeyed(monkeypatch):
    """A crashed run must not block the schedule for ever."""
    job.LOCK.parent.mkdir(parents=True, exist_ok=True)
    job.LOCK.write_text(json.dumps({"pid": 1, "host": "old"}),
                        encoding="utf-8")
    old = time.time() - (job.LOCK_STALE_SECONDS + 60)
    os.utime(job.LOCK, (old, old))
    with job._Lock() as lock:
        assert "took over" in lock.took_over


def test_a_fresh_foreign_lock_is_obeyed():
    job.LOCK.parent.mkdir(parents=True, exist_ok=True)
    job.LOCK.write_text(json.dumps({"pid": 99999, "host": "other"}),
                        encoding="utf-8")
    with pytest.raises(job.LockBusy):
        with job._Lock():
            pytest.fail("a fresh foreign lock was ignored")


# --- arming is process-scoped, never deployed -------------------------------

def test_arming_is_scoped_to_this_process():
    assert pdept.is_armed(job.TEAM) is False
    job._arm_this_process()
    assert pdept.is_armed(job.TEAM) is True
    assert os.environ[pdept.switch_for("team18")] == "1"


def test_a_dry_run_never_arms(monkeypatch):
    """Nothing may be written without --live, so nothing may be armed."""
    calls = []
    monkeypatch.setattr(job, "_arm_this_process",
                        lambda: calls.append(1))
    monkeypatch.setattr(job.iti, "apply_to_sheet",
                        lambda *a, **k: pytest.fail("wrote in a dry run"))
    grid = (HEADERS, [["", "", "Jathisha", "A new task", "do it",
                       "a thing", "accepted when done", "", "", "2026-12-10",
                       "TASK", "OBJ-1", "how", "10", "2026-12-11"]], 5)
    monkeypatch.setattr(job, "open_reader", lambda *a, **k: _Reader(grid))
    rc = job.main(["--sheet-id", "s" * 40])
    assert rc == 0
    assert calls == []


def test_the_writer_paths_are_reported_either_way(monkeypatch):
    """Since database-first publishing, the dashboard is an EXPECTED
    second path, so this reports the configuration instead of calling it
    a fault - while still saying that none of the guards is a lock."""
    off = job.warn_if_second_writer()
    assert "is not set here" in off
    assert "reconciliation only" in off

    monkeypatch.setenv(pdept.GLOBAL_SWITCH, "1")
    on = job.warn_if_second_writer()
    assert "approved two-path design" in on
    assert "NOT a lock" in on, (
        "the outstanding reliability gap must stay stated out loud")


# --- only ids issued in this run ---------------------------------------------

class _Reader:
    COL_TASK_ID = "Task ID"

    def __init__(self, grid, after=None):
        self._g = grid
        self._after = after
        self.reads = 0

    def _grid(self):
        self.reads += 1
        if self._after is not None and self.reads > 1:
            return self._after
        return self._g

    def _cell(self, line, headers, name):
        i = headers.index(name)
        return line[i] if i < len(line) else ""

    def _worksheet(self):
        raise AssertionError("no test should write a cell directly")


def test_an_existing_id_is_never_a_candidate():
    """The structural history exclusion. A row that already has an id
    cannot be issued one, so it can never reach the enrolment list -
    which is how TMP-18-0005 and TMP-18-0010 stay out."""
    data = [
        ["TMP-18-0005", "", "Jathisha", "Review 5 eBay listings",
         "stale", "d", "a", "", "ASSIGNED", "2026-11-20",
         "URGENT", "OBJ-1", "how", "10", "2026-11-21"],
        ["TMP-18-0010", "", "Arudchelvi", "A cancelled test",
         "x", "d", "a", "PENDING_SYNC", "CANCELLED", "2026-12-10",
         "TASK", "OBJ-1", "how", "10", "2026-12-11"],
    ]
    rows, decisions, findings, owed, refused = job.candidates(
        HEADERS, data, 5)
    assert owed == [], "no historical row may be owed an id"
    assert all(not d.writes for d in decisions)


def test_only_confirmed_ids_are_enrolled(monkeypatch):
    """A request names a Task ID. If the cell does not hold it, the
    worker would be asked to publish something that is not there."""
    confirmed, missing = job.read_back(
        _Reader((HEADERS, [["TMP-18-0011", "", "J", "t", "i", "d", "a",
                            "PENDING_SYNC", "", "2026-12-10", "TASK",
                            "OBJ-1", "h", "10", "2026-12-11"]], 5)),
        {5: "TMP-18-0011"})
    assert set(confirmed) == {"TMP-18-0011"}
    assert missing == []


def test_an_id_that_did_not_land_is_not_enrolled():
    confirmed, missing = job.read_back(
        _Reader((HEADERS, [["", "", "J", "t", "i", "d", "a", "", "",
                            "2026-12-10", "TASK", "OBJ-1", "h", "10",
                            "2026-12-11"]], 5)),
        {5: "TMP-18-0011"})
    assert confirmed == {}
    assert missing == [(5, "TMP-18-0011", "")]


def test_enrolment_is_asked_for_each_confirmed_id_once(monkeypatch):
    seen = []

    def fake_enrol(**kw):
        seen.append(kw["temp_ref"])
        return pe.Enrolment(pe.ENROLLED, "ok", request_id="r")
    monkeypatch.setattr(job.pe, "enrol", fake_enrol)
    cells = {"Assignment Date": "2026-12-10", "Sync Status": "PENDING_SYNC",
             "Current Status": "", "BP Ref (Phase 2)": ""}
    job.enrol_confirmed({"TMP-18-0011": cells, "TMP-18-0012": cells},
                        live=True, requested_by="test")
    assert seen == ["TMP-18-0011", "TMP-18-0012"]
    assert len(seen) == len(set(seen)), "one request per task, not two"


def test_the_row_statuses_are_passed_through_to_enrol(monkeypatch):
    """`enrol` applies the closed-row and already-published refusals, and
    it can only do that if this job hands it the real cells."""
    got = {}
    monkeypatch.setattr(job.pe, "enrol",
                        lambda **kw: got.update(kw) or
                        pe.Enrolment(pe.ROW_CLOSED, "closed"))
    job.enrol_confirmed(
        {"TMP-18-0013": {"Current Status": "CANCELLED",
                         "Sync Status": "PENDING_SYNC",
                         "BP Ref (Phase 2)": "",
                         "Assignment Date": "2026-12-10"}},
        live=True, requested_by="test")
    assert got["current_status"] == "CANCELLED"
    assert got["commit"] is True


# --- quality gates are reused, not reimplemented -----------------------------

def test_a_row_failing_the_gates_is_not_given_an_id(monkeypatch):
    """`queue_intake.review` is the same judgement the publisher and the
    Apps Script menu apply, so an id this job issues is one they accept."""
    monkeypatch.setattr(job.queue_intake, "review",
                        lambda rows, **k: _Report({"5": ["Objective is "
                                                         "OBJ-9"]}))
    data = [["", "", "Jathisha", "t", "i", "d", "a", "", "", "2026-12-10",
             "TASK", "OBJ-9", "h", "10", "2026-12-11"]]
    rows, decisions, findings, owed, refused = job.candidates(
        HEADERS, data, 5)
    assert owed == []
    assert refused and refused[0][1] == ["Objective is OBJ-9"]


class _Report:
    def __init__(self, blockers):
        self._b = blockers

    def blockers(self):
        return self._b


def test_a_refused_row_exits_three(monkeypatch):
    """Exit 3 is this repository's 'a queue row is owed an action'."""
    monkeypatch.setattr(job.queue_intake, "review",
                        lambda rows, **k: _Report({"5": ["missing "
                                                         "Deliverable"]}))
    monkeypatch.setattr(job, "open_reader", lambda *a, **k: _Reader(
        (HEADERS, [["", "", "J", "t", "i", "", "a", "", "",
                    "2026-12-10", "TASK", "OBJ-1", "h", "10",
                    "2026-12-11"]], 5)))
    rc = job.main(["--sheet-id", "s" * 40])
    assert rc == 3


# --- a source that did not answer is not an empty queue ---------------------

def test_a_failed_read_is_not_reported_as_nothing_to_do(monkeypatch, capsys):
    class Boom:
        def _grid(self):
            raise RuntimeError("Google said 429")
    monkeypatch.setattr(job, "open_reader", lambda *a, **k: Boom())
    rc = job.main(["--sheet-id", "s" * 40, "--live"])
    assert rc == 4
    out = capsys.readouterr().out
    assert "SOURCE UNAVAILABLE" in out
    assert "not an empty queue" in out


# --- it is not a publisher ---------------------------------------------------

def test_the_job_holds_no_dsn_and_calls_no_submit():
    """Publication stays the worker's. This job writes two kinds of cell
    on a Google Sheet and nothing else."""
    src = pathlib.Path(job.__file__).read_text(encoding="utf-8")
    # Past the module docstring, which names the chain it feeds.
    code = src.split('"""', 2)[-1]
    for forbidden in ("fn_task_submit(", "psycopg", "dbname=",
                      "connect(", "execute("):
        assert forbidden not in code, f"{forbidden} must not appear here"


def test_status_names_both_excluded_tasks(capsys):
    rc = job.main(["--status"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "TMP-18-0005" in out
    assert "TMP-18-0010" in out


def test_a_manual_only_namespace_would_be_refused(monkeypatch, capsys):
    """The second of two guards. `apply_to_sheet` refuses as well."""
    class Manual:
        team_key = "team19"
        prefix = "TMP-19-"
        issuing = "MANUAL_ONLY"
        state = "APPROVED"
        issues_automatically = False
    monkeypatch.setattr(job.iti, "namespace", lambda *a, **k: Manual())
    rc = job.main(["--sheet-id", "s" * 40, "--live"])
    assert rc == 2
    assert "typed by a human" in capsys.readouterr().out
