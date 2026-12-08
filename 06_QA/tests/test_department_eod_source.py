"""Every failure path, without a database - and no credential in any output.

A read layer is only as good as what it does when the read fails. These
tests drive each failure deliberately and assert two things each time: the
state is one the page can report, and nothing raised.
"""

import json

import pytest

from department_eod import contracts, source

AMAZON = contracts.department("amazon-ah")
PH = contracts.department("ph-utharsika")
NO_SOURCE = contracts.Department(
    slug="fixture-unmapped", label="Fixture Unmapped",
    source_department=None, mapping_status=contracts.UNMAPPED,
    mapping_note="none", mapping_owed="a source")
DAY = "2026-12-07"
SECRET = "postgresql://u:TOPSECRETPASSWORD@h:5435/order_management_copy"


# --- fakes ------------------------------------------------------------------

class FakeCursor:
    def __init__(self, rows, names, raise_on_execute=None):
        self._rows, self._names = rows, names
        self._raise = raise_on_execute
        self.description = [(n,) for n in names]
        self.executed = []

    def execute(self, sql, params=None):
        if self._raise:
            raise self._raise
        self.executed.append((sql, params))

    def fetchall(self):
        return self._rows

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class FakeConn:
    def __init__(self, rows=(), names=("a",), raise_on_execute=None):
        self.cursor_obj = FakeCursor(list(rows), names, raise_on_execute)
        self.session = None
        self.closed = False

    def set_session(self, **kw):
        self.session = kw

    def cursor(self):
        return self.cursor_obj

    def close(self):
        self.closed = True


def connector(conn=None, raise_on_connect=None):
    captured = {}

    def connect(dsn, **kw):
        captured["dsn"] = dsn
        captured["kw"] = kw
        if raise_on_connect:
            raise raise_on_connect
        return conn or FakeConn()

    connect.captured = captured
    return connect


# --- the happy path, and what it guarantees --------------------------------

def test_a_successful_read_returns_rows_and_opens_the_session_read_only():
    conn = FakeConn(rows=[(1, "x")], names=("n", "s"))
    reading = source.read("SELECT n, s FROM t", {}, dsn=SECRET,
                          connect=connector(conn))

    assert reading.ok
    assert reading.state == source.COLLECTED
    assert reading.rows == ({"n": 1, "s": "x"},)
    # The guarantee that makes this module safe at all.
    assert conn.session == {"readonly": True, "autocommit": True}
    assert conn.closed


def test_the_connection_is_closed_even_when_the_query_fails():
    conn = FakeConn(raise_on_execute=RuntimeError("boom"))
    reading = source.read("SELECT 1", {}, dsn=SECRET,
                          connect=connector(conn))

    assert not reading.ok
    assert conn.closed


# --- failures, each one survivable -----------------------------------------

def test_a_refused_connection_is_a_state_not_an_exception():
    reading = source.read(
        "SELECT 1", {}, dsn=SECRET,
        connect=connector(raise_on_connect=OSError("connection refused")))

    assert reading.state == source.DB_UNAVAILABLE
    assert "connection refused" in reading.error
    assert reading.rows == ()


def test_a_rejected_password_is_a_state_not_an_exception():
    reading = source.read(
        "SELECT 1", {}, dsn=SECRET,
        connect=connector(raise_on_connect=Exception(
            'FATAL:  password authentication failed for user "eod"')))

    assert reading.state == source.DB_UNAVAILABLE
    assert "password authentication failed" in reading.error


def test_a_missing_grant_reads_as_unavailable_and_keeps_the_message():
    """The state this module is actually in today: no USAGE on staging_ai."""
    reading = source.read(
        "SELECT 1", {}, dsn=SECRET,
        connect=connector(raise_on_connect=Exception(
            "permission denied for schema staging_ai")))

    assert reading.state == source.DB_UNAVAILABLE
    assert "permission denied for schema staging_ai" in reading.error


def test_a_mutating_statement_is_refused_before_it_reaches_a_cursor():
    connect = connector()
    reading = source.read("DELETE FROM t", {}, dsn=SECRET, connect=connect)

    assert reading.state == source.COLLECTION_FAILED
    assert "refused by the guard" in reading.error
    assert connect.captured == {}, "it must not have connected at all"


def test_no_dsn_configured_says_which_variable_to_set():
    reading = source.read("SELECT 1", {}, dsn=None, connect=None)

    # Either no file exists (the expected state on a dev PC) or psycopg2 is
    # missing; both are reportable states, never a traceback.
    assert reading.state in (source.DB_UNAVAILABLE, source.COLLECTION_FAILED)
    if reading.state == source.DB_UNAVAILABLE:
        assert "DEPARTMENT_EOD_DSN_FILE" in reading.error


# --- the credential never appears anywhere ---------------------------------

@pytest.mark.parametrize("failure", [
    OSError("could not connect to server at 127.0.0.1:5435"),
    Exception('FATAL:  password authentication failed for user "eod"'),
    Exception("permission denied for schema staging_ai"),
])
def test_no_error_message_or_repr_carries_the_credential(failure):
    reading = source.read("SELECT 1", {}, dsn=SECRET,
                          connect=connector(raise_on_connect=failure))

    assert "TOPSECRETPASSWORD" not in reading.error
    assert "TOPSECRETPASSWORD" not in repr(reading)
    assert SECRET not in reading.error


def test_the_error_message_is_capped_so_a_dsn_cannot_ride_in_on_a_long_one():
    reading = source.read(
        "SELECT 1", {}, dsn=SECRET,
        connect=connector(raise_on_connect=Exception("x" * 5000)))

    assert len(reading.error) < 300


# --- the DSN file -----------------------------------------------------------

def test_a_missing_dsn_file_is_none_not_a_crash(tmp_path):
    assert source.load_dsn(tmp_path / "absent.json") is None


def test_a_malformed_dsn_file_is_none_not_a_crash(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")

    assert source.load_dsn(bad) is None


def test_a_dsn_file_without_the_key_is_none(tmp_path):
    f = tmp_path / "d.json"
    f.write_text(json.dumps({"host": "x"}), encoding="utf-8")

    assert source.load_dsn(f) is None


def test_a_good_dsn_file_is_read(tmp_path):
    f = tmp_path / "d.json"
    f.write_text(json.dumps({"dsn": SECRET}), encoding="utf-8")

    assert source.load_dsn(f) == SECRET


def test_the_dsn_file_location_is_overridable(tmp_path, monkeypatch):
    target = tmp_path / "elsewhere.json"
    monkeypatch.setenv("DEPARTMENT_EOD_DSN_FILE", str(target))

    assert source.dsn_file() == target


def test_the_default_dsn_file_sits_outside_the_repository():
    assert "eod_secrets" in str(source.DEFAULT_DSN_FILE)
    assert "Apirame-EOD-Validation" not in str(source.DEFAULT_DSN_FILE)


# --- reading a department ---------------------------------------------------

def test_an_unmapped_department_is_never_consulted():
    rows, latest = source.read_department(NO_SOURCE, DAY, dsn=SECRET,
                                          connect=connector())

    assert rows.state == source.NOT_CONSULTED
    assert latest.state == source.NOT_CONSULTED


def test_a_mapped_department_binds_its_name_and_day_as_parameters():
    conn = FakeConn(rows=[], names=("day_sl",))
    connect = connector(conn)
    source.read_department(AMAZON, DAY, dsn=SECRET, connect=connect)

    sql, params = conn.cursor_obj.executed[0]
    assert params == {"department": "Amazon", "day": DAY}
    assert "Amazon" not in sql, "the value must be bound, not interpolated"


def test_a_short_connect_timeout_is_applied():
    connect = connector()
    source.read("SELECT 1", {}, dsn=SECRET, connect=connect)

    assert connect.captured["kw"]["connect_timeout"] == source.CONNECT_TIMEOUT


# --- a roster tab: a team inside a department ------------------------------

def test_a_roster_tab_narrows_by_staff_id_as_well_as_department():
    """PH is five people inside Portfolio Holders, not a department."""
    conn = FakeConn(rows=[], names=("day_sl",))
    connect = connector(conn)
    source.read_department(PH, DAY, dsn=SECRET, connect=connect)

    sql, params = conn.cursor_obj.executed[0]
    assert params["department"] == "Portfolio Holders"
    assert sorted(params["staff_ids"]) == [85, 122, 136, 325, 356]
    assert "ANY" in sql
    # Bound, never interpolated - the ids must not appear in the SQL text.
    assert "136" not in sql


def test_a_roster_tab_passes_a_list_not_a_tuple():
    """psycopg2 adapts a list to an array; a tuple becomes a record.

    With a tuple the query fails at the server with a type error, which the
    read layer would report as DB_UNAVAILABLE - a configuration bug wearing
    the costume of an outage.
    """
    conn = FakeConn(rows=[], names=("day_sl",))
    connect = connector(conn)
    source.read_department(PH, DAY, dsn=SECRET, connect=connect)

    _sql, params = conn.cursor_obj.executed[0]
    assert isinstance(params["staff_ids"], list)


def test_a_roster_tabs_freshness_read_is_also_narrowed():
    """Otherwise the tab would report the whole department's newest day."""
    conn = FakeConn(rows=[], names=("max_day",))
    connect = connector(conn)
    source.read_department(PH, DAY, dsn=SECRET, connect=connect)

    _sql, params = conn.cursor_obj.executed[1]
    assert sorted(params["staff_ids"]) == [85, 122, 136, 325, 356]


def test_a_whole_department_tab_sends_no_staff_ids():
    conn = FakeConn(rows=[], names=("day_sl",))
    connect = connector(conn)
    source.read_department(AMAZON, DAY, dsn=SECRET, connect=connect)

    _sql, params = conn.cursor_obj.executed[0]
    assert "staff_ids" not in params


def test_a_roster_id_the_source_has_never_held_is_reported_as_missing():
    """A broken roster is not a quiet employee, and must not read as one."""
    conn = FakeConn(rows=[(85, DAY, 20), (122, DAY, 20), (136, DAY, 20)],
                    names=("staff_id", "last_day", "days_held"))
    reading, missing = source.roster_coverage(PH, dsn=SECRET,
                                              connect=connector(conn))

    assert reading.ok
    assert sorted(missing) == [325, 356]


def test_full_roster_coverage_reports_nothing_missing():
    rows = [(i, DAY, 20) for i in (85, 122, 136, 325, 356)]
    conn = FakeConn(rows=rows, names=("staff_id", "last_day", "days_held"))
    _reading, missing = source.roster_coverage(PH, dsn=SECRET,
                                               connect=connector(conn))

    assert missing == ()


def test_an_unanswered_coverage_read_claims_nothing_is_missing():
    """An unknown answer must never be read as 'the roster is broken'."""
    reading, missing = source.roster_coverage(
        PH, dsn=SECRET,
        connect=connector(raise_on_connect=OSError("refused")))

    assert reading.state == source.DB_UNAVAILABLE
    assert missing == ()


def test_coverage_is_not_attempted_for_a_whole_department_tab():
    connect = connector()
    reading, missing = source.roster_coverage(AMAZON, dsn=SECRET,
                                              connect=connect)

    assert reading.state == source.NOT_CONSULTED
    assert missing == ()
    assert connect.captured == {}
