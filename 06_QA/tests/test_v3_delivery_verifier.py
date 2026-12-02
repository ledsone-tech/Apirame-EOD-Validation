"""The v3 delivery verifier, and the v3 feed migration that is NOT applied.

`06_QA/verify_v3_delivery.py` decides whether a BP reference has reached a
v3 employee's My Work sheet. It exists because a v3 sheet turned out to be
observable after all: its `B4` is the header word `Ref` and carries no
formula, but **`B3` still holds that employee's own feed URL**, so the feed
and the written rows can both be read without writing anything.

Nothing here touches Google, PostgreSQL or the network: `classify` is pure
and the rest is checked against the files on disk.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

#: Loaded by path: `06_QA` is not a package and the script is a CLI.
_spec = importlib.util.spec_from_file_location(
    "verify_v3_delivery", ROOT / "06_QA" / "verify_v3_delivery.py")
v3 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v3)

SQL_DIR = ROOT / "11_Closure" / "sql"
MIGRATION = SQL_DIR / "2026-12-02_v3_feed_security_definer.sql"
ROLLBACK = SQL_DIR / "2026-12-02_v3_feed_security_definer_rollback.sql"


# ---------------------------------------------------------------------------
# the four states, and the one that must never be reached by accident
# ---------------------------------------------------------------------------

def test_a_reference_in_neither_place_is_not_built():
    assert v3.classify("BP-1", in_feed=False, on_sheet=False,
                       on_other_sheet=[]) == v3.V3_FEED_NOT_BUILT


def test_a_reference_in_the_feed_only_is_pending_never_delivered():
    """The distinction the brief turns on: a built feed is not a delivery."""
    state = v3.classify("BP-1", in_feed=True, on_sheet=False,
                        on_other_sheet=[])
    assert state == v3.FEED_PUBLISHED
    assert state != v3.DELIVERED


def test_a_reference_on_the_correct_sheet_is_delivered():
    assert v3.classify("BP-1", in_feed=True, on_sheet=True,
                       on_other_sheet=[]) == v3.DELIVERED


def test_a_reference_on_someone_elses_sheet_is_misrouted_not_delivered():
    """Wrong-employee routing must never read as success, even when the
    reference is on the right person's sheet as well."""
    for on_sheet in (True, False):
        state = v3.classify("BP-1", in_feed=True, on_sheet=on_sheet,
                            on_other_sheet=[36])
        assert state == v3.MISROUTED, on_sheet
        assert state != v3.DELIVERED


def test_delivered_requires_the_sheet_not_merely_the_feed():
    """Guards the one inversion that would make the tool lie: being in the
    feed must not be sufficient for DELIVERED under any combination."""
    assert v3.classify("BP-1", in_feed=True, on_sheet=False,
                       on_other_sheet=[]) != v3.DELIVERED
    #: and the reverse is allowed - written but feed already rotated on
    assert v3.classify("BP-1", in_feed=False, on_sheet=True,
                       on_other_sheet=[]) == v3.DELIVERED


# ---------------------------------------------------------------------------
# it must not leak a feed key, and must not write
# ---------------------------------------------------------------------------

def test_the_fingerprint_hides_the_url_and_still_distinguishes_feeds():
    a = "https://x.supabase.co/functions/v1/ph-sheet-feed?k=" + "a" * 32
    b = "https://x.supabase.co/functions/v1/ph-sheet-feed?k=" + "b" * 32
    fa, fb = v3.fingerprint(a), v3.fingerprint(b)
    assert fa != fb
    assert len(fa) == 8
    for f, url in ((fa, a), (fb, b)):
        assert f not in url
        assert "supabase" not in f and "k=" not in f
        assert "a" * 32 not in f and "b" * 32 not in f


def test_the_verifier_contains_no_sheet_write_call():
    """The whole safety property, asserted against the source: a v3 sheet
    must never be written to, because its B4 is an employee's header."""
    src = (ROOT / "06_QA" / "verify_v3_delivery.py").read_text(
        encoding="utf-8")
    for forbidden in ("update_cell", "update_acell", ".update(",
                      "batch_update", "append_row", "batch_clear",
                      "del_worksheet", "insert_row"):
        assert forbidden not in src, forbidden


def test_the_verifier_names_no_employee_column():
    """Columns A, J and K are the employee's own."""
    assert v3.URL_CELL == "B3"
    assert v3.REF_COLUMN == "B"
    assert v3.REF_FIRST_ROW > 5, "row 4 is the header and row 5 is BP-MSG"


def test_only_a_real_bp_reference_is_counted():
    assert v3.BP_RE.fullmatch("BP-710301")
    for bad in ("BP-", "BP-abc", "XBP-1", "BP-1-2", "", "BOT-BP-1"):
        assert not v3.BP_RE.fullmatch(bad), bad


def test_a_feed_that_cannot_be_fetched_is_reported_not_raised():
    """One unreachable feed must not end a sweep over four employees."""
    body, note = v3.fetch_feed("http://127.0.0.1:9/nothing", timeout=1)
    assert body == ""
    assert note


# ---------------------------------------------------------------------------
# the migration: present, reversible, and NOT applied
# ---------------------------------------------------------------------------

def test_the_migration_and_its_rollback_are_both_committed():
    assert MIGRATION.is_file(), MIGRATION
    assert ROLLBACK.is_file(), ROLLBACK


def test_the_migration_says_it_is_not_applied_and_needs_the_owner():
    text = MIGRATION.read_text(encoding="utf-8")
    assert "NOT APPLIED" in text
    assert "approval" in text.lower()
    #: it must name the privilege it does NOT want
    assert "least-privilege" in text.lower() or "least privilege" in text.lower()


def test_the_recommended_option_grants_ops_admin_no_table_privilege():
    """Option A must be the SECURITY DEFINER one, and the GRANT option must
    be present only as a rejected alternative - a future reader who
    uncomments it would hand the publishing role standing read access to
    employees' own answers."""
    text = MIGRATION.read_text(encoding="utf-8")
    assert "ALTER FUNCTION" in text
    assert "SECURITY DEFINER" in text
    live = [ln for ln in text.splitlines()
            if ln.strip() and not ln.strip().startswith("--")]
    body = "\n".join(live)
    #: the only uncommented statement is the ALTER
    assert "GRANT" not in body.upper(), body
    assert "REVOKE" not in body.upper(), body
    assert body.count("ALTER FUNCTION") == 1, body


def test_the_rollback_restores_security_invoker():
    text = ROLLBACK.read_text(encoding="utf-8")
    assert "SECURITY INVOKER" in text
    live = [ln for ln in text.splitlines()
            if ln.strip() and not ln.strip().startswith("--")]
    body = "\n".join(live)
    assert "ALTER FUNCTION" in body
    #: the optional re-GRANT must stay commented, or a rollback would
    #: WIDEN access rather than restore it
    assert "GRANT" not in body.upper(), body


def test_the_rollback_says_it_loses_no_data():
    text = ROLLBACK.read_text(encoding="utf-8")
    assert "LOSES NOTHING" in text.upper() or "loses nothing" in text


def test_neither_file_contains_a_credential():
    for path in (MIGRATION, ROLLBACK):
        text = path.read_text(encoding="utf-8").lower()
        for forbidden in ("password", "postgresql://", "secret", "bearer"):
            assert forbidden not in text, (path.name, forbidden)
