"""`collect()` must open the task-database session before querying it.

The defect this file pins
-------------------------
`run_dm_eod_validation.collect()` built `LiveDb(dms.read_dsn())` and called
`db.query(...)` straight away. `LiveDb.query` does not open the session - it
raises `RuntimeError("the task database is not connected")` - so **every run
of this script since it was written** reported:

    sources : {'order_management_copy': 'UNAVAILABLE'}
    ERROR   : source A/B unavailable: RuntimeError
    DECISION: NOT VERIFIED

and drew no conclusion at all. It never read a single assigned task.

Two things made that hard to see. The handler logged `type(exc).__name__`
and nothing else, so the message naming the real cause was discarded; and
the cause was written down as a credential problem - the `postgres`
password changed server-side on 2026-11-18 - which is a plausible story for
an UNAVAILABLE and was the wrong one. With the `connect()` call and the
same unchanged credential, the three queries return the directory row, 76
posts and 0 reviews for the pilot employee.

Why there was no test to catch it
---------------------------------
`test_dm_eod_validation.py` covers the pure helpers - classification,
overdue, the matcher - and never calls `collect()`. The connection path had
no test, so the one line that made the whole runner a no-op was invisible.
These tests stub `LiveDb` entirely: nothing here opens a socket.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import run_dm_eod_validation as rv                      # noqa: E402

WORK_DATE = date(2026, 1, 2)


class FakeDb:
    """A `LiveDb` that refuses to answer before `connect()`, as the real
    one does. The whole point of the fixture is that it is that strict."""

    def __init__(self, dsn, *, connects=True,
                 blocker="OperationalError: password authentication failed"):
        self.dsn = dsn
        self.calls: list[str] = []
        self._connected = False
        self._connects = connects
        self.status = "NOT_CONNECTED"
        self.blocker = None
        self._blocker_text = blocker

    def connect(self, timeout=30, *, attempts=3, **kw):
        self.calls.append("connect")
        if not self._connects:
            self.status = "UNAVAILABLE"
            self.blocker = self._blocker_text
            return False
        self._connected = True
        self.status = "CONNECTED"
        return True

    def query(self, sql, params):
        if not self._connected:
            raise RuntimeError("the task database is not connected")
        self.calls.append("query")
        if "v_staff_directory" in sql:
            return [{"staff_id": 51, "name": "MEMBER_X",
                     "department": "Digital Marketing", "team": "seo"}]
        if "completion_review" in sql:
            return []
        return []

    def close(self):
        self.calls.append("close")
        self._connected = False


@pytest.fixture
def stub_db(monkeypatch):
    """Install `FakeDb` in place of `LiveDb`, and stub the DSN read."""
    made: list[FakeDb] = []

    def install(**kw):
        def factory(dsn):
            db = FakeDb(dsn, **kw)
            made.append(db)
            return db

        monkeypatch.setattr(rv, "LiveDb", factory)
        monkeypatch.setattr(rv.dms, "read_dsn",
                            lambda *a, **k: "postgresql://stub/stub")
        # Source D is a separate server; these tests are about source A/B.
        monkeypatch.setattr(rv.dd, "DmDashboardReader", _NoDashboard)
        return made

    return install


class _NoDashboard:
    """The DM Dashboard reported unavailable, so these tests isolate the
    task-database path without pretending a report exists."""

    def __enter__(self):
        raise rv.dd.DmDashboardError("stubbed: not this test's subject")

    def __exit__(self, *exc):
        return False


# --------------------------------------------------------------------------
# the defect
# --------------------------------------------------------------------------

def test_collect_connects_before_it_queries(stub_db):
    """The one line whose absence made the whole runner a no-op."""
    made = stub_db()
    v = rv.collect("MEMBER_X", 51, WORK_DATE)
    assert made, "LiveDb was never constructed"
    calls = made[0].calls
    assert calls[0] == "connect", (
        f"collect() queried before connecting: {calls}")
    assert "query" in calls


def test_the_task_database_is_reported_OK_when_it_answers(stub_db):
    stub_db()
    v = rv.collect("MEMBER_X", 51, WORK_DATE)
    assert v.source_states["order_management_copy"] == "OK"
    assert not any("source A/B unavailable" in e for e in v.errors), v.errors


def test_the_identity_resolves_once_the_directory_can_be_read(stub_db):
    """`identity_state` was UNRESOLVED on every real run, because the
    directory query never ran - not because the name did not match."""
    stub_db()
    v = rv.collect("MEMBER_X", 51, WORK_DATE)
    assert v.directory_name == "MEMBER_X"
    assert v.identity_state != "UNRESOLVED"


def test_the_session_is_closed_even_though_the_rows_are_kept(stub_db):
    made = stub_db()
    rv.collect("MEMBER_X", 51, WORK_DATE)
    assert "close" in made[0].calls


# --------------------------------------------------------------------------
# a refused connection must still say WHY
# --------------------------------------------------------------------------

def test_a_refused_connection_reports_the_blocker_not_just_a_type(stub_db):
    """`"source A/B unavailable: RuntimeError"` is what hid this bug for a
    week: an exception type with the message thrown away reads the same
    whether the cause is a password or a missing method call."""
    stub_db(connects=False)
    v = rv.collect("MEMBER_X", 51, WORK_DATE)
    assert v.source_states["order_management_copy"] == "UNAVAILABLE"
    assert v.errors
    msg = " ".join(v.errors)
    assert "password authentication failed" in msg, msg
    assert msg.strip() != "source A/B unavailable: RuntimeError"


def test_a_refused_connection_draws_no_conclusion_about_the_employee(stub_db):
    """An unavailable source is never zero work and never a failure."""
    stub_db(connects=False)
    v = rv.collect("MEMBER_X", 51, WORK_DATE)
    assert v.assigned == []
    assert v.actionable == []
    decision, reason = rv.decide(v) if hasattr(rv, "decide") else (None, None)
    if decision is not None:
        assert decision in ("NOT VERIFIED", "REVIEW")
        assert "PASS" not in str(decision).upper()


def test_an_unexpected_error_keeps_its_message_too(stub_db, monkeypatch):
    """Not only the refusal path: the except branch logged the type alone."""
    made = stub_db()

    def boom(sql, params):
        raise RuntimeError("relation \"staging_ai.person_board_post\" "
                           "does not exist")

    v_db: list = []

    def factory(dsn):
        db = FakeDb(dsn)
        db.query = boom
        v_db.append(db)
        return db

    monkeypatch.setattr(rv, "LiveDb", factory)
    v = rv.collect("MEMBER_X", 51, WORK_DATE)
    assert v.source_states["order_management_copy"] == "UNAVAILABLE"
    assert "does not exist" in " ".join(v.errors), v.errors
