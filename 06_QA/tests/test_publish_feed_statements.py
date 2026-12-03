"""`PostgresBoardWriter.publish_feed`: which statements run, and what a
refused one does.

Measured on 2026-12-02: `fn_job_person_sheet_feed_v2` is SECURITY DEFINER
and this role may run it; `..._v3` is NOT, and running it as this role gives
"permission denied for table mywork_feed_slot". A task published to a v3
employee is still saved and still gets its v2 feed, so a refused v3 build is
reported, not raised.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import sync_queue_to_board as sync                  # noqa: E402

V3_DENIED = "permission denied for table mywork_feed_slot"


class Cursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        self.conn.executed.append((sql, dict(params or {})))
        if "feed_v3" in sql and self.conn.deny_v3:
            raise PermissionError(V3_DENIED)
        if "feed_v2" in sql and self.conn.deny_v2:
            raise PermissionError("permission denied for v2")
        self.conn.last = sql

    def fetchone(self):
        if "config_value" in self.conn.last:
            return [self.conn.v3_ids]
        return ["1 person boards pushed"]

    def fetchall(self):
        return [self.fetchone()]

    @property
    def description(self):
        if "config_value" in self.conn.last:
            return [("config_value",)]
        return [("result",)]


class Conn:
    def __init__(self, v3_ids="33,198", deny_v3=False, deny_v2=False):
        self.v3_ids = v3_ids
        self.deny_v3 = deny_v3
        self.deny_v2 = deny_v2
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


def feed_calls(conn):
    return [s for s, _p in conn.executed if "person_sheet_feed" in s]


def test_a_v2_employee_gets_exactly_one_build():
    conn = Conn()
    out = writer(conn).publish_feed(216)
    assert "(v2)" in out and "1 person boards pushed" in out
    calls = feed_calls(conn)
    assert len(calls) == 1 and "feed_v2" in calls[0]
    assert conn.executed[-1][1] == {"staff_id": 216}


def test_a_v3_employee_gets_both_builds_in_the_jobs_own_order():
    conn = Conn()
    out = writer(conn).publish_feed(198)
    calls = feed_calls(conn)
    assert len(calls) == 2
    assert "feed_v2" in calls[0] and "feed_v3" in calls[1]
    assert "(v2+v3)" in out


def test_a_refused_v3_build_is_reported_and_the_v2_build_stands():
    conn = Conn(deny_v3=True)
    out = writer(conn).publish_feed(198)
    assert "v2: 1 person boards pushed" in out
    assert "v3 NOT BUILT" in out and "permission denied" in out
    assert conn.commits == 1 and conn.rollbacks == 1


def test_a_refused_v2_build_is_a_real_failure():
    conn = Conn(deny_v2=True)
    with pytest.raises(PermissionError):
        writer(conn).publish_feed(216)


def test_the_build_is_always_scoped_to_one_employee():
    conn = Conn()
    writer(conn).publish_feed(198)
    for sql, params in conn.executed:
        if "person_sheet_feed" in sql:
            assert "p_only" in sql
            assert params == {"staff_id": 198}


def test_the_version_is_read_from_the_live_config_not_assumed():
    conn = Conn(v3_ids="30,33")
    w = writer(conn)
    assert w.feed_version(198) == "v2"      # not in this list today
    assert w.feed_version(33) == "v2+v3"
    assert any("engine_config" in s for s, _p in conn.executed)


def test_a_tampered_statement_is_refused():
    conn = Conn()
    w = writer(conn)
    w.FEED_SQL_V2 = "SELECT staging_ai.fn_job_person_sheet_feed_v2(NULL)"
    with pytest.raises(sync.NotConfigured):
        w.publish_feed(216)
    assert feed_calls(conn) == []
