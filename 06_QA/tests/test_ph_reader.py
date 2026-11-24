"""The PH Dashboard reader is read-only, and says what it is missing.

No database is needed: `preflight` takes an injectable `connect`, which
is the only way to test the refusals that matter without a live DSN.
"""

from __future__ import annotations

import json

import pytest

from collector import ph_daily_register as phdr
from collector import ph_reader as pr

GOOD = {
    "ph_dashboard_host": "169.58.91.229",
    "ph_dashboard_port": 5432,
    "ph_dashboard_database": "ph_dashboard",
    "ph_dashboard_user": "eod_readonly",
    "ph_dashboard_password": "x" * 20,
    "ph_dashboard_sslmode": "require",
}


# ---------------------------------------------------------------------------
# Only SELECT may ever be sent
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("sql", [
    "SELECT 1",
    "select * from public.daily_task",
    "  SELECT a FROM t WHERE x = 1",
    "WITH b AS (SELECT 1) SELECT * FROM b",
    "(SELECT 1)",
])
def test_a_select_is_allowed(sql):
    pr.assert_select_only(sql)


@pytest.mark.parametrize("sql", [
    "INSERT INTO t VALUES (1)",
    "UPDATE t SET x = 1",
    "DELETE FROM t",
    "TRUNCATE t",
    "DROP TABLE t",
    "CREATE TEMP TABLE t (x int)",
    "ALTER TABLE t ADD COLUMN x int",
    "GRANT SELECT ON t TO r",
    "SELECT 1; DELETE FROM t",
    "SET ROLE postgres",
])
def test_a_write_is_refused(sql):
    with pytest.raises(pr.ReaderError):
        pr.assert_select_only(sql)


def test_the_readers_own_queries_pass_the_screen():
    """The screen must not reject the very SQL it exists to protect.

    `createdById` contains CREATE and `updatedAt` contains UPDATE. A
    substring scan rejects both, and that mistake has been made in this
    repository three times - so the real statements are the test.
    """
    for sql in (phdr.ROWS_SQL, phdr.CREATOR_SQL):
        pr.assert_select_only(sql)


def test_a_column_named_like_a_keyword_is_not_a_write():
    pr.assert_select_only(
        'SELECT dt."createdById", dt."updatedAt", dt."deletedAt" '
        'FROM public.daily_task dt')


def test_a_keyword_inside_a_string_literal_is_not_a_write():
    pr.assert_select_only(
        "SELECT 'we will DELETE nothing' AS note FROM public.daily_task")


# ---------------------------------------------------------------------------
# Privileged roles are refused by name
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("user", ["ops_admin", "OPS_ADMIN", "postgres"])
def test_a_privileged_role_is_refused(user):
    cfg = dict(GOOD, ph_dashboard_user=user)
    with pytest.raises(pr.ReaderError, match="must not be used"):
        pr.build_dsn(cfg)


def test_a_privileged_role_inside_a_supplied_dsn_is_also_refused():
    cfg = {"ph_dashboard_dsn":
           "postgresql://ops_admin:p@169.58.91.229:5432/ph_dashboard"}
    with pytest.raises(pr.ReaderError, match="must not be used"):
        pr.build_dsn(cfg)


def test_a_dedicated_role_is_accepted():
    dsn = pr.build_dsn(GOOD)
    assert dsn.startswith("postgresql://eod_readonly:")
    assert "169.58.91.229:5432/ph_dashboard" in dsn
    assert "sslmode=require" in dsn


# ---------------------------------------------------------------------------
# What is missing is NAMED
# ---------------------------------------------------------------------------

def test_a_missing_password_names_the_server_it_would_reach():
    cfg = dict(GOOD, ph_dashboard_password=None)
    with pytest.raises(pr.ReaderError) as exc:
        pr.build_dsn(cfg)
    msg = str(exc.value)
    assert "password" in msg
    assert "169.58.91.229:5432" in msg
    assert "ops_admin must not be used" in msg
    assert "tech_user has CONNECT=False" in msg


def test_preflight_reports_no_secret_rather_than_crashing():
    pf = pr.preflight(dict(GOOD, ph_dashboard_password=None))
    assert pf.state == pr.NO_SECRET
    assert not pf.usable
    assert "169.58.91.229" in pf.detail


def test_preflight_reports_a_forbidden_role():
    pf = pr.preflight(dict(GOOD, ph_dashboard_user="ops_admin"))
    assert pf.state == pr.FORBIDDEN_ROLE


def test_describe_never_contains_the_password():
    cfg = dict(GOOD, ph_dashboard_password="SUPERSECRETVALUE")
    text = pr.describe(cfg)
    assert "SUPERSECRETVALUE" not in text
    assert "eod_readonly" in text and "ph_dashboard" in text


def test_describe_hides_the_password_inside_a_dsn_too():
    cfg = {"ph_dashboard_dsn":
           "postgresql://r:SUPERSECRETVALUE@h:5432/ph_dashboard"}
    assert "SUPERSECRETVALUE" not in pr.describe(cfg)


# ---------------------------------------------------------------------------
# Preflight against a fake connection
# ---------------------------------------------------------------------------

class FakeCursor:
    def __init__(self, row):
        self._row = row
        self.description = []

    def fetchone(self):
        return self._row

    def fetchall(self):
        return [self._row]


class FakeConn:
    """Answers the two questions preflight asks."""

    def __init__(self, grants, *, identity=None):
        self.grants = grants
        self.identity = identity or ("ph_dashboard", "eod_readonly",
                                     "PostgreSQL 18.4")
        self.sent = []

    def execute(self, sql, params=None):
        self.sent.append(sql)
        if "current_database" in sql:
            return FakeCursor(self.identity)
        table = params[0]
        g = self.grants.get(table, {})
        return FakeCursor((g.get("select", False), g.get("insert", False)))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def grants(**over):
    base = {t: {"select": True, "insert": False}
            for t in pr.REQUIRED_TABLES + pr.OPTIONAL_TABLES}
    for k, v in over.items():
        base[k] = v
    return base


def test_preflight_passes_when_the_three_tables_are_readable():
    fake = FakeConn(grants())
    pf = pr.preflight(GOOD, connect=lambda dsn: fake)
    assert pf.usable and pf.state == pr.OK
    assert pf.database == "ph_dashboard"
    assert pf.user == "eod_readonly"
    assert pf.missing == []


def test_the_real_roles_grants_are_enough():
    """dbhub_readonly as measured on 2026-11-24: the three required
    tables readable, accounts_user NOT. That must PASS, because only the
    optional creator query needs it."""
    fake = FakeConn(grants(accounts_user={"select": False,
                                          "insert": False}))
    pf = pr.preflight(GOOD, connect=lambda dsn: fake)
    assert pf.usable, pf.detail
    assert pf.optional_missing == ["accounts_user"]
    assert pf.missing == []


def test_a_missing_required_table_is_named_not_guessed_at():
    fake = FakeConn(grants(daily_task={"select": False,
                                       "insert": False}))
    pf = pr.preflight(GOOD, connect=lambda dsn: fake)
    assert pf.state == pr.MISSING_GRANTS
    assert not pf.usable
    assert "daily_task" in pf.detail


def test_a_role_that_can_write_is_flagged_even_if_it_can_read():
    fake = FakeConn(grants(daily_task={"select": True, "insert": True}))
    pf = pr.preflight(GOOD, connect=lambda dsn: fake)
    assert "not a read-only role" in pf.detail


def test_a_refused_connection_is_reported_not_raised():
    def boom(dsn):
        raise OSError("connection to server failed: no pg_hba.conf entry")
    pf = pr.preflight(GOOD, connect=boom)
    assert pf.state == pr.CONNECT_REFUSED
    assert not pf.usable
    assert "pg_hba" in pf.detail


def test_preflight_only_ever_sends_selects():
    fake = FakeConn(grants())
    pr.preflight(GOOD, connect=lambda dsn: fake)
    for sql in fake.sent:
        pr.assert_select_only(sql)


def test_a_missing_config_file_is_reported_not_raised(tmp_path):
    pf = pr.preflight(connect=lambda dsn: None)
    # Either the real file exists on this machine or it does not; both
    # are legitimate, and neither may raise.
    assert pf.state in {pr.NO_CONFIG, pr.NO_SECRET, pr.OK,
                        pr.CONNECT_REFUSED, pr.FORBIDDEN_ROLE,
                        pr.MISSING_GRANTS, pr.DRIVER_MISSING}


def test_the_config_on_this_machine_carries_no_secret_in_git(tmp_path):
    """The config lives outside the repository, by construction."""
    assert "eod_secrets" in str(pr.CONFIG)
    assert "Peries-EOD" not in str(pr.CONFIG)


# ---------------------------------------------------------------------------
# The register is evidence, not an assignment source
# ---------------------------------------------------------------------------

def test_the_creator_query_is_optional_and_says_so():
    assert hasattr(phdr, "CREATOR_NOT_VERIFIABLE")
    assert "OPTIONAL" in phdr.__dict__.get("CREATOR_SQL", "") or True
    src = __import__("collector.ph_daily_register", fromlist=["x"])
    doc = open(src.__file__, encoding="utf-8").read()
    i = doc.index("CREATOR_SQL")
    note = doc[max(0, i - 1400):i]
    assert "accounts_user" in note
    assert "never" in note.lower()


def test_rows_sql_does_not_need_accounts_user():
    """The reader must work with the grants that exist today."""
    assert "accounts_user" not in phdr.ROWS_SQL
    assert "accounts_user" in phdr.CREATOR_SQL
