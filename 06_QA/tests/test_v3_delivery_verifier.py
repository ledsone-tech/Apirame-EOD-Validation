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


def test_the_migration_records_that_it_was_applied_and_rolled_back():
    """Applied 2026-12-02 on the recorded approval, then found non-viable
    and rolled back. The file must say all three, and must not claim a
    named approver that was never supplied."""
    text = MIGRATION.read_text(encoding="utf-8")
    assert "APPLIED 2026-12-02" in text
    assert "ROLLED BACK" in text
    assert "NO NAMED DATABASE OWNER" in text


def test_no_statement_in_the_migration_is_live_any_more():
    """Everything is commented out now, including Option A. A future run
    of this file must be a no-op rather than silently re-breaking the
    live push."""
    text = MIGRATION.read_text(encoding="utf-8")
    live = [ln for ln in text.splitlines()
            if ln.strip() and not ln.strip().startswith("--")]
    assert live == [], live


def test_the_migration_names_the_exact_reason_option_a_failed():
    """The whole point of the file now. A dry run passed and every static
    check passed; only the live push failed, on a dblink user mapping."""
    text = MIGRATION.read_text(encoding="utf-8")
    assert "user mapping not found" in text
    assert "supabase_discord" in text
    assert "dblink" in text
    #: and the trap that made it look like a success
    assert "p_dry" in text
    assert "DRY run" in text or "DRY run passes" in text


def test_the_migration_warns_that_a_green_job_row_is_not_evidence():
    """`PERSON_SHEET_FEED` reported OK while the inner push was failing,
    because the wrapper has an EXCEPTION handler. Anyone re-attempting
    this must not read that OK as success."""
    text = MIGRATION.read_text(encoding="utf-8")
    assert "EXCEPTION handler" in text
    assert "PERSON_SHEET_FEED" in text
    assert "swallow" in text.lower()


def test_the_migration_offers_a_corrected_fix_without_a_credential():
    """Option C is the missing half, and it must be written with the
    secret redacted rather than committed."""
    text = MIGRATION.read_text(encoding="utf-8")
    assert "OPTION C" in text
    assert "CREATE USER MAPPING FOR mcp_dbhub" in text
    assert "<<REDACTED>>" in text
    #: and the superuser shortcut must be recorded as rejected
    assert "OPTION D" in text
    assert "REJECTED" in text


def test_the_rejected_table_grant_is_recorded_as_also_insufficient():
    """Option B was rejected on privilege grounds before the live test;
    afterwards it is known it would not even have worked."""
    text = MIGRATION.read_text(encoding="utf-8")
    assert "WOULD NOT HAVE WORKED EITHER" in text


def test_the_rollback_file_records_that_it_was_run():
    text = ROLLBACK.read_text(encoding="utf-8")
    assert "RUN on 2026-12-02" in text
    assert "post-rollback state" in text
    #: and corrects the cadence it used to state wrongly
    assert "5-minute" in text or "5 minutes" in text


def test_the_indirect_read_path_through_the_return_value_is_recorded():
    """Option A grants no table privilege - but the function RETURNS feed
    content drawn from the two answer tables. A file that claimed only the
    first half would be telling half the truth, so the second half is
    pinned here."""
    text = MIGRATION.read_text(encoding="utf-8")
    assert "mywork_note_answer" in text and "mywork_llm_answer" in text
    assert "DERIVED" in text
    #: and the gate that currently narrows it, named so a future reader
    #: knows opening it widens this
    assert "mywork_llm_gate_open" in text
    assert "A2" in text


def test_every_option_is_still_written_down_even_though_none_is_live():
    """The file's value now is the record, not the statement. Option A
    must still be readable (it is half the fix), and the table-GRANT
    option must survive only as a rejected alternative - a reader who
    uncommented it would hand the publishing role standing read access to
    employees' own answers, and still not get a working push."""
    text = MIGRATION.read_text(encoding="utf-8")
    assert "ALTER FUNCTION" in text
    assert "SECURITY DEFINER" in text
    for option in ("OPTION A", "OPTION A2", "OPTION B", "OPTION C",
                   "OPTION D"):
        assert option in text, option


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
    """Checked by VALUE, not by key name. Option C has to show the shape
    of a `CREATE USER MAPPING`, which means the word `password` appears
    legitimately - so the rule is that any line mentioning one carries a
    redaction marker instead of a value."""
    for path in (MIGRATION, ROLLBACK):
        for n, line in enumerate(path.read_text(encoding="utf-8")
                                 .splitlines(), 1):
            low = line.lower()
            names_one = any(k in low for k in ("password", "secret",
                                               "bearer", "postgresql://"))
            #: prose may discuss a credential; only a line that also
            #: carries a quoted literal is in a position to leak a value
            if names_one and "'" in line:
                assert "<<REDACTED>>" in line, (path.name, n, line.strip())
            #: a long opaque token is a credential whatever it is called
            for word in line.replace("'", " ").replace('"', " ").split():
                if len(word) >= 24 and word.isalnum() and not word.isupper():
                    raise AssertionError(
                        f"{path.name}:{n} looks like a secret: {word[:8]}...")


# ---------------------------------------------------------------------------
# the permission checker: it must not mistake its own console for a refusal
# ---------------------------------------------------------------------------

_pspec = importlib.util.spec_from_file_location(
    "verify_v3_feed_permission",
    ROOT / "06_QA" / "verify_v3_feed_permission.py")
perm = importlib.util.module_from_spec(_pspec)
_pspec.loader.exec_module(perm)


def test_the_emoji_in_the_builders_output_cannot_be_read_as_a_failure():
    """The v3 builder returns a status string containing U+1F517. On a
    cp1252 Windows console printing it raised UnicodeEncodeError AFTER the
    rebuild had already succeeded, and the first run reported all three
    employees as FAIL - a permission conclusion drawn from a terminal
    encoding. `printable` is what stops that recurring."""
    raw = "=== staff 36 ===\nRef,Colour,What to do,\U0001f517 Details"
    out = perm.printable(raw)
    out.encode("cp1252")          # must not raise
    out.encode("ascii")           # must not raise
    assert "staff 36" in out
    assert "\U0001f517" not in out


def test_printable_never_hides_the_text_it_cannot_encode():
    """It must escape rather than drop, so evidence is not silently lost.

    Asserted without writing an escape literal: a doubled backslash in a
    source line is exactly what got collapsed while this file was being
    written, which made the two sides of the comparison identical and the
    test pass for the wrong reason.
    """
    backslash = chr(92)
    out = perm.printable(chr(0x1F517))
    assert out.startswith(backslash)
    assert "U0001f517" in out
    assert out.isascii()
    assert perm.printable("plain") == "plain"
    assert perm.printable(None) == "None"


def test_the_checker_names_both_employee_answer_tables():
    """These are the two the whole least-privilege argument rests on."""
    assert "staging_ai.mywork_note_answer" in perm.ANSWER_TABLES
    assert "staging_ai.mywork_llm_answer" in perm.ANSWER_TABLES


def test_the_checker_defaults_to_dry_and_to_the_three_v3_members():
    """A rebuild must need --live to be real."""
    src = (ROOT / "06_QA" / "verify_v3_feed_permission.py").read_text(
        encoding="utf-8")
    #: p_dry is the inverse of --live, so omitting --live means dry
    assert "(sid, not args.live)" in src
    assert "[36, 144, 324]" in src


def test_the_checker_prints_no_dsn():
    """It reads a DSN from the delivery file; it must echo only the user."""
    src = (ROOT / "06_QA" / "verify_v3_feed_permission.py").read_text(
        encoding="utf-8")
    assert "the DSN itself is not printed" in src
    #: the only thing taken off the parsed DSN is the username
    assert "urlparse(dsn).username" in src
    for bad in ("print(dsn", "print(f\"{dsn", "{dsn}"):
        assert bad not in src, bad


# ---------------------------------------------------------------------------
# the authorization handover: it must stay truthful about who is blocked
# ---------------------------------------------------------------------------

HANDOVER = (ROOT / "11_Closure" /
            "2026-12-02_RENUHA_IMMEDIATE_DELIVERY_AUTHORIZATION_REQUESTS.md")


def test_the_handover_exists_and_names_both_owners():
    assert HANDOVER.is_file(), HANDOVER
    text = HANDOVER.read_text(encoding="utf-8")
    assert "REQUEST 1" in text and "REQUEST 2" in text
    assert "database owner" in text
    assert "Apps Script owner" in text


def test_the_handover_says_the_database_half_is_not_sufficient():
    """The most important sentence in it. A reader who fixes only the
    database half would hand over a Supabase credential and still see no
    change on any employee's sheet."""
    text = HANDOVER.read_text(encoding="utf-8")
    assert "binding constraint" in text
    assert "necessary and not sufficient" in text


def test_the_handover_lists_all_three_database_gaps():
    """One gap was found per attempt; reporting fewer would send the owner
    back for a second round."""
    text = HANDOVER.read_text(encoding="utf-8")
    assert "GRANT USAGE ON FOREIGN SERVER" in text
    assert "CREATE USER MAPPING FOR mcp_dbhub" in text
    assert "umoptions" in text
    #: and the rollback order, which is the part that bites
    assert "Order matters" in text


def test_the_handover_carries_no_credential_and_asks_for_none_back():
    text = HANDOVER.read_text(encoding="utf-8")
    assert "<<REDACTED>>" in text
    assert "DO NOT send them back to us" in text
    for n, line in enumerate(text.splitlines(), 1):
        low = line.lower()
        if any(k in low for k in ("password", "secret")) and "'" in line:
            assert "<<REDACTED>>" in line, (n, line.strip())


def test_the_handover_promises_no_sheet_damage():
    """The three things the brief forbids, restated as commitments."""
    text = HANDOVER.read_text(encoding="utf-8")
    assert "will not convert these" in text
    assert "B4" in text
    assert "asking for a publicly writable one" in text


def test_the_handover_does_not_claim_an_unmeasured_timing():
    """It must publish the gap rather than fill it with a guess."""
    text = HANDOVER.read_text(encoding="utf-8")
    assert "unmeasured" in text
    assert "NOT MET" in text
    #: and the one number it does give is labelled as the job's cadence
    assert "every_minutes = 5" in text
