"""A privileged role is refused unless an explicit authorisation is recorded.

The account owner authorised `ph_pgsql` - the ph_dashboard OWNER - for the
scheduled job on 2026-11-25, having stated the risk themselves. The way that
was implemented matters more than the fact of it:

`ph_pgsql` was NOT removed from `FORBIDDEN_USERS`. The guard still refuses by
default, and a recorded authorisation naming that one role is what opens it.
Three properties follow, and these tests pin all three:

  1. the default is still refusal, for every privileged role;
  2. a partial authorisation (one field missing) authorises nothing, so
     deleting either field revokes it with no code change;
  3. an authorisation for one role does not open the gate for another.

If someone later "simplifies" this by editing FORBIDDEN_USERS, tests here and
in test_ph_dsn_no_fallback.py fail.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "automation", ROOT / "04_Build"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from collector import ph_reader as pr                # noqa: E402
import run_three_source_checkpoint as rt            # noqa: E402

PARTS = {
    "ph_dashboard_host": "169.58.91.229",
    "ph_dashboard_port": 5432,
    "ph_dashboard_database": "ph_dashboard",
    "ph_dashboard_password": "x",
    "ph_dashboard_sslmode": "require",
}


def _cfg(role, *, by="Account owner", at="2026-11-25T11:53:09+05:30",
         auth_role=None):
    cfg = dict(PARTS, ph_dashboard_user=role)
    if auth_role is not None or by or at:
        cfg[pr.PRIVILEGED_OVERRIDE_KEY] = {
            "role": auth_role if auth_role is not None else role,
            "authorised_by": by, "authorised_at": at}
    return cfg


# ------------------------------------------------- the guard still refuses
@pytest.mark.parametrize("role", ["ph_pgsql", "ops_admin", "postgres"])
def test_a_privileged_role_is_refused_with_no_authorisation(role):
    cfg = dict(PARTS, ph_dashboard_user=role)
    with pytest.raises(pr.ReaderError) as exc:
        pr.build_dsn(cfg)
    assert exc.value.code == pr.FORBIDDEN_ROLE


def test_the_owner_is_still_in_the_forbidden_list():
    """The override must not have been implemented by deleting the entry."""
    assert "ph_pgsql" in pr.FORBIDDEN_USERS
    assert "ops_admin" in pr.FORBIDDEN_USERS
    assert "postgres" in pr.FORBIDDEN_USERS


# ----------------------------------------------- a partial one authorises nothing
@pytest.mark.parametrize("by,at", [
    ("", "2026-11-25T11:53:09+05:30"),
    ("Account owner", ""),
    ("", ""),
    ("   ", "2026-11-25T11:53:09+05:30"),
])
def test_half_an_authorisation_still_refuses(by, at):
    with pytest.raises(pr.ReaderError) as exc:
        pr.build_dsn(_cfg("ph_pgsql", by=by, at=at))
    assert exc.value.code == pr.FORBIDDEN_ROLE


def test_revocation_needs_no_code_change():
    """Deleting a field is the documented way to withdraw."""
    cfg = _cfg("ph_pgsql")
    assert pr.build_dsn(cfg)                      # authorised
    del cfg[pr.PRIVILEGED_OVERRIDE_KEY]["authorised_at"]
    with pytest.raises(pr.ReaderError):           # revoked
        pr.build_dsn(cfg)


# ------------------------------------------------- it authorises ONE role
def test_an_authorisation_for_another_role_does_not_open_the_gate():
    cfg = _cfg("ph_pgsql", auth_role="dbhub_readonly")
    with pytest.raises(pr.ReaderError) as exc:
        pr.build_dsn(cfg)
    assert exc.value.code == pr.FORBIDDEN_ROLE


def test_the_authorised_role_is_permitted():
    dsn = pr.build_dsn(_cfg("ph_pgsql"))
    assert dsn.startswith("postgresql://ph_pgsql:")
    assert "/ph_dashboard" in dsn


def test_a_non_privileged_role_needs_no_authorisation():
    cfg = dict(PARTS, ph_dashboard_user="dbhub_readonly")
    assert pr.build_dsn(cfg).startswith("postgresql://dbhub_readonly:")


# --------------------------------------------------- the runner agrees
def test_the_runner_honours_the_same_authorisation():
    """One opinion about which roles are allowed, not two."""
    assert rt._require_ph_dsn(_cfg("ph_pgsql")).startswith(
        "postgresql://ph_pgsql:")


def test_the_runner_refuses_an_unauthorised_privileged_role():
    cfg = dict(PARTS, ph_dashboard_user="ph_pgsql")
    with pytest.raises(RuntimeError):
        rt._require_ph_dsn(cfg)


def test_provenance_is_reported_for_the_log_line():
    role, why = pr.privileged_override(_cfg("ph_pgsql"))
    assert role == "ph_pgsql"
    assert "Account owner" in why and "2026-11-25" in why


def test_no_block_reports_why_not():
    role, why = pr.privileged_override({})
    assert role is None and "no privileged-role authorisation" in why
