"""Connect-time read-only enforcement, for a write-capable credential.

The Utharsika pilot runs on `ops_admin`, which can write 1,126 tables in
`order_management_copy` - including every table this module reads. The
statement guard alone is one point of failure in front of a production
source, so `source.read` also asks the SERVER to refuse writes.

These tests pin the part that does not depend on this repository being
correct: that the option is sent at connect time, that it cannot be
weakened by whatever the credential file contains, and that the probe used
to verify it mutates nothing.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "04_Build"))

from department_eod import readonly, source  # noqa: E402


class FakeCursor:
    def __init__(self, recorder):
        self.recorder = recorder
        self.description = [("transaction_read_only",),
                            ("default_transaction_read_only",), ("who",)]

    def execute(self, sql, params=None):
        self.recorder["sql"] = sql

    def fetchall(self):
        return [("on", "on", "ops_admin")]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeConn:
    def __init__(self, recorder):
        self.recorder = recorder

    def set_session(self, **kw):
        self.recorder["set_session"] = kw

    def cursor(self):
        return FakeCursor(self.recorder)

    def close(self):
        self.recorder["closed"] = True


@pytest.fixture
def recorder():
    return {}


@pytest.fixture
def connect(recorder):
    def _connect(dsn, **kw):
        recorder["dsn"] = dsn
        recorder["kwargs"] = kw
        return FakeConn(recorder)
    return _connect


# --- the option is sent at connect time -------------------------------------

def test_the_read_only_option_is_sent_when_the_connection_opens(
        recorder, connect):
    source.read("SELECT 1", {}, dsn="postgresql://x/y", connect=connect)
    assert recorder["kwargs"]["options"] == source.READ_ONLY_OPTIONS


def test_the_option_actually_sets_default_transaction_read_only():
    assert "default_transaction_read_only=on" in source.READ_ONLY_OPTIONS
    assert source.READ_ONLY_OPTIONS.startswith("-c ")


def test_the_session_flag_is_still_set_as_well(recorder, connect):
    """Two levels, not one: the connect option closes the window before
    `set_session` runs, and `set_session` is what psycopg2 enforces."""
    source.read("SELECT 1", {}, dsn="postgresql://x/y", connect=connect)
    assert recorder["set_session"] == {"readonly": True, "autocommit": True}


def test_a_dsn_cannot_weaken_the_option(recorder, connect):
    """A keyword argument wins over the same parameter in the DSN, so a
    credential file carrying `options=...` cannot turn this off."""
    source.read("SELECT 1", {},
                dsn="postgresql://x/y?options=-c%20default_transaction_read_only%3Doff",
                connect=connect)
    assert recorder["kwargs"]["options"] == source.READ_ONLY_OPTIONS


# --- the probe proves it without mutating anything --------------------------

def test_the_probe_is_a_select_and_passes_the_statement_guard():
    readonly.assert_read_only(source.READ_ONLY_PROBE)


def test_the_probe_contains_no_mutating_statement():
    lowered = source.READ_ONLY_PROBE.lower()
    for verb in ("insert", "update", "delete", "create", "drop", "truncate",
                 "alter", "grant"):
        assert verb not in lowered


def test_verify_read_only_reports_what_the_server_allows(recorder, connect):
    out = source.verify_read_only(dsn="postgresql://x/y", connect=connect)
    assert out.ok
    assert out.rows[0]["transaction_read_only"] == "on"
    assert out.rows[0]["default_transaction_read_only"] == "on"


def test_verify_read_only_asks_the_server_rather_than_assuming(
        recorder, connect):
    source.verify_read_only(dsn="postgresql://x/y", connect=connect)
    assert "current_setting" in recorder["sql"]


# --- a write never reaches the network --------------------------------------

@pytest.mark.parametrize("sql", [
    "INSERT INTO staging_ai.person_board_post (post_id) VALUES (1)",
    "UPDATE staging_ai.person_eod_daily SET score = 1",
    "DELETE FROM staging_ai.completion_review",
    "TRUNCATE staging_ai.sub_team_member",
    "DROP TABLE staging_ai.person_board_event",
    "ALTER TABLE staging_ai.ph_holder_staff_map ADD COLUMN c int",
    "GRANT ALL ON SCHEMA staging_ai TO public",
    "SELECT 1; DELETE FROM staging_ai.person_board_post",
])
def test_a_mutating_statement_is_refused_before_any_connection(
        sql, recorder, connect):
    out = source.read(sql, {}, dsn="postgresql://x/y", connect=connect)
    assert out.state == source.COLLECTION_FAILED
    assert "dsn" not in recorder, "the statement reached the connect call"


def test_the_refusal_names_the_guard_not_the_source(recorder, connect):
    out = source.read("DELETE FROM staging_ai.person_board_post", {},
                      dsn="postgresql://x/y", connect=connect)
    assert "guard" in out.error.lower()


def test_a_connection_is_always_closed(recorder, connect):
    source.read("SELECT 1", {}, dsn="postgresql://x/y", connect=connect)
    assert recorder.get("closed") is True


# --- an error must never carry the credential -------------------------------

def test_a_failure_does_not_repeat_the_dsn(recorder):
    def boom(dsn, **kw):
        raise RuntimeError("connection refused")

    out = source.read("SELECT 1", {},
                      dsn="postgresql://u:secretpw@h:5435/db", connect=boom)
    assert not out.ok
    assert "secretpw" not in out.error
    assert "secretpw" not in repr(out)
