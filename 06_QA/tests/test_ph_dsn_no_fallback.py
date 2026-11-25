"""Source C must never open a database other than ph_dashboard.

The bug this pins, found 2026-11-25 while validating the 17:50 checkpoint:
`collector.live_team18.LiveDb.__init__` does `dsn or read_dsn()`, and
`read_dsn()` returns the **order_management_copy** credential. The runner
passed `cfg["ph_dashboard_dsn"]` straight through, so with no PH credential
configured source C silently connected to order_management_copy as
`ops_admin` - a role `ph_reader.FORBIDDEN_USERS` exists to keep out of this
job - and ran the allocation query there.

It surfaced only because `ph_allocation_employee` does not exist in that
database. A table name that happened to collide would have attributed one
database's rows to the other's people, and the run would have reported OK.

So these tests assert the refusal, not the connection.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "automation", ROOT / "04_Build"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run_three_source_checkpoint as rt   # noqa: E402
from collector import ph_reader as pr      # noqa: E402


GOOD = "postgresql://dbhub_readonly:x@169.58.91.229:5432/ph_dashboard"


def test_a_good_read_only_dsn_is_returned():
    assert rt._require_ph_dsn({"ph_dashboard_dsn": GOOD}) == GOOD


@pytest.mark.parametrize("cfg", [
    {},
    {"ph_dashboard_dsn": None},
    {"ph_dashboard_dsn": ""},
    {"ph_dashboard_dsn": "   "},
])
def test_an_absent_dsn_refuses_instead_of_falling_back(cfg):
    """It must RAISE, never return something `LiveDb` would turn into the
    order_management_copy credential. The message wording is free to change
    (an absent DSN now falls through to `ph_reader.build_dsn`, which
    complains about the missing parts); the refusal is not.
    """
    with pytest.raises(RuntimeError) as exc:
        rt._require_ph_dsn(cfg)
    assert "order_management_copy" not in str(exc.value)


@pytest.mark.parametrize("role", ["ops_admin", "postgres", "ph_pgsql"])
def test_every_forbidden_role_is_refused_by_name(role):
    dsn = f"postgresql://{role}:x@169.58.91.229:5432/ph_dashboard"
    with pytest.raises(RuntimeError, match="privileged"):
        rt._require_ph_dsn({"ph_dashboard_dsn": dsn})


def test_the_guard_reads_the_one_forbidden_list():
    """No second opinion about which roles are privileged."""
    for role in pr.FORBIDDEN_USERS:
        dsn = f"postgresql://{role}:x@169.58.91.229:5432/ph_dashboard"
        with pytest.raises(RuntimeError):
            rt._require_ph_dsn({"ph_dashboard_dsn": dsn})


def test_the_owner_role_is_on_that_list():
    """ph_pgsql owns ph_dashboard; a credential for it sits in Downloads."""
    assert "ph_pgsql" in pr.FORBIDDEN_USERS
    assert "ops_admin" in pr.FORBIDDEN_USERS
    assert "postgres" in pr.FORBIDDEN_USERS


def test_a_forbidden_role_is_refused_whatever_its_case():
    dsn = "postgresql://PH_PgSQL:x@169.58.91.229:5432/ph_dashboard"
    with pytest.raises(RuntimeError, match="privileged"):
        rt._require_ph_dsn({"ph_dashboard_dsn": dsn})
