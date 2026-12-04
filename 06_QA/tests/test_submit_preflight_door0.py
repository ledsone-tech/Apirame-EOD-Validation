"""`PostgresBoardWriter.submit`: the gate is asked BEFORE anything is written.

A held task is not a failed write. It is a successful write of a post the
employee will never see, and `source_ref = TEAM<N>-QUEUE-<Task ID>` is
spent on the way. `existing_submission` then finds that held post for ever
afterwards and recovers it instead of submitting, so the queue row can
never be published again under its own Task ID - not even after the lead
fixes exactly what the gate objected to. CLAUDE.md records the same
failure for BP-294275: "accepted into person_board_post and closed the
same instant with QUALITY_HOLD - the employee never sees the task and
nothing fails loudly".

It happened twice on 2026-12-04, both caught only after the fact:

    BP-714994  TMP-22-0002  Q18 deadline already passed: due 2026-12-01
    BP-714995  TMP-22-0006  Q8 already done: Ilakkiya finished this before

Replayed through `fn_mywork_task_check` on the live database the same
afternoon, both answered `HELD` with those same rules, and left no rows
behind. So the hold was knowable before the write in both cases.

These tests pin the consequence: no SUBMIT_SQL, no post, and an answer
the existing state machine already reads as "no row written".
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import sync_queue_to_board as sync                   # noqa: E402
from collector import task_delivery as td            # noqa: E402


class Cursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        self.conn.executed.append((sql, dict(params or {})))
        self.conn.last = sql
        if "fn_mywork_task_check" in sql and self.conn.check_raises:
            raise PermissionError(self.conn.check_raises)

    def fetchone(self):
        if "fn_mywork_task_check" in self.conn.last:
            return [self.conn.check_answer]
        return [{"post_id": 999123, "outcome": "SENT"}]


class Conn:
    def __init__(self, check_answer, check_raises=None):
        self.check_answer = check_answer
        self.check_raises = check_raises
        self.executed = []
        self.commits = 0
        self.rollbacks = 0
        self.last = ""

    def cursor(self):
        return Cursor(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        pass


def writer(conn):
    return sync.PostgresBoardWriter("dsn", approved_by="a test",
                                    enable_writes=True,
                                    connect=lambda _dsn: conn)


def submission(**kw):
    base = dict(staff_id=198, text="Review Buy Box Loss for Bot-Flagged ASINs",
                detail="do the thing", objective="OBJ-2",
                objective_how="by doing it", bot="TEAM22_QUEUE",
                source_ref="TEAM22-QUEUE-TMP-22-0006")
    base.update(kw)
    return td.Submission(**base)


def submits(conn):
    return [s for s, _p in conn.executed if "fn_task_submit" in s]


def checks(conn):
    return [s for s, _p in conn.executed if "fn_mywork_task_check" in s]


# --- the task the gate would hold is never written ------------------------

Q8 = {"would_be": "HELD", "rule": "Q8",
      "reason": "QUALITY_HOLD (MD-067): Q8 already done: Ilakkiya finished "
                "this task before - do not send finished work again.",
      "note": "check only - nothing written"}


def test_a_task_the_gate_would_hold_is_not_submitted():
    conn = Conn(Q8)
    out = writer(conn).submit(submission())
    assert checks(conn), "the gate must be asked"
    assert submits(conn) == [], "nothing may be written when it would be held"
    assert out["outcome"] == "NOT_WRITTEN"
    assert conn.commits == 0


def test_the_answer_carries_the_gate_s_own_rule_and_reason():
    out = writer(Conn(Q8)).submit(submission())
    assert out["rule"] == "Q8"
    assert "already done" in out["reason"]
    #: and says the reference survived, because that is what makes the row
    #: fixable rather than dead
    assert "TEAM22-QUEUE-TMP-22-0006" in out["reason"]
    assert "unspent" in out["reason"]


def test_the_existing_state_machine_reads_it_as_no_row_written():
    """No change to `read_submit_result` was needed, and that is the point."""
    out = writer(Conn(Q8)).submit(submission())
    res = td.read_submit_result(out)
    assert res.state == td.FAILED
    assert res.post_id is None and res.bp_ref is None
    assert res.rule == "Q8"


def test_the_queue_row_is_never_marked_synced_for_a_refused_task():
    res = td.read_submit_result(writer(Conn(Q8)).submit(submission()))
    assert res.state != td.SAVED


# --- the task the gate accepts goes through unchanged ---------------------

def test_an_acceptable_task_is_submitted_and_committed():
    conn = Conn({"would_be": "SENT", "rule": None, "reason": None})
    out = writer(conn).submit(submission())
    assert len(checks(conn)) == 1
    assert len(submits(conn)) == 1
    assert out["post_id"] == 999123
    assert conn.commits == 1
    #: asking rolls back; writing commits. Both happened, in that order.
    assert conn.rollbacks == 1


def test_the_check_runs_before_the_write_not_after():
    conn = Conn({"would_be": "SENT"})
    writer(conn).submit(submission())
    order = [("check" if "task_check" in s else
              "submit" if "task_submit" in s else "other")
             for s, _p in conn.executed]
    assert order.index("check") < order.index("submit")


def test_the_check_is_asked_about_the_same_task_that_would_be_written():
    """A check about different values would be worthless."""
    conn = Conn({"would_be": "SENT"})
    sub = submission()
    writer(conn).submit(sub)
    check_params = next(p for s, p in conn.executed if "task_check" in s)
    submit_params = next(p for s, p in conn.executed if "task_submit" in s)
    for key in ("staff_id", "text", "detail", "priority", "due_on",
                "value_gbp_week", "bot", "source_ref", "objective",
                "objective_how"):
        assert check_params[key] == submit_params[key], key


# --- failing closed -------------------------------------------------------

@pytest.mark.parametrize("answer", [
    {},                                     # no answer at all
    {"would_be": None},
    {"would_be": ""},
    {"would_be": "NOT_WRITTEN"},
    {"would_be": "REFUSED"},
    {"would_be": "sent "},                  # not an exact SENT
])
def test_anything_that_is_not_SENT_blocks_the_write(answer):
    """The restrictive direction. An unclear answer is not permission."""
    conn = Conn(answer)
    out = writer(conn).submit(submission())
    assert submits(conn) == []
    assert out["outcome"] == "NOT_WRITTEN"


def test_a_check_that_cannot_run_blocks_the_write_rather_than_guessing():
    """If DOOR 0 is unavailable, publishing stops and says so.

    Loudly, on purpose: the alternative is submitting blind, which is the
    behaviour this whole module exists to end. A stopped publish is
    visible in the pass output and fixable; a held post is not.
    """
    conn = Conn(Q8, check_raises="permission denied for function "
                                 "fn_mywork_task_check")
    with pytest.raises(PermissionError):
        writer(conn).submit(submission())
    assert submits(conn) == []


def test_asking_can_never_write_even_if_the_check_raises():
    conn = Conn(Q8, check_raises="boom")
    with pytest.raises(PermissionError):
        writer(conn).submit(submission())
    assert conn.rollbacks == 1, "the surrounding transaction is thrown away"
    assert conn.commits == 0


# --- the statement itself -------------------------------------------------

def test_the_check_statement_cannot_be_swapped_for_something_else():
    conn = Conn({"would_be": "SENT"})
    w = writer(conn)
    w.CHECK_SQL = "SELECT 1 AS result"
    with pytest.raises(sync.NotConfigured):
        w.submit(submission())
    assert conn.executed == []


def test_the_check_calls_door_0_and_binds_every_parameter():
    sql = sync.PostgresBoardWriter.CHECK_SQL
    assert "staging_ai.fn_mywork_task_check" in sql
    assert "fn_task_submit" not in sql, "the check must not be the write"
    for name in ("staff_id", "text", "detail", "priority", "due_on",
                 "value_gbp_week", "bot", "source_ref", "objective",
                 "objective_how"):
        assert f"%({name})s" in sql, name
