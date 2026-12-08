"""`department_eod.readonly` is a mirror, and a mirror is allowed to drift.

The module cannot import `collector.sources`, because it is vendored into
Tamilselvan's `digitweb-eod` repository where `collector` does not exist. So
the guard is copied - and a copied guard is one that silently stops matching
its original the first time someone hardens the original.

This is the same arrangement as the Apps Script menu and
`test_queue_rules_gs_parity.py`: change `collector/sources.py` first, and
this test tells you what else to change.
"""

import pytest

from collector import sources
from department_eod import readonly

#: Statements both guards must agree on. Rejections first, because an
#: agreement on acceptance is the cheap half.
CORPUS = (
    # --- must be refused ---
    "INSERT INTO t VALUES (1)",
    "UPDATE t SET a = 1",
    "DELETE FROM t",
    "DROP TABLE t",
    "ALTER TABLE t ADD COLUMN a int",
    "CREATE TABLE t (a int)",
    "TRUNCATE t",
    "GRANT SELECT ON t TO u",
    "REVOKE SELECT ON t FROM u",
    "COPY t FROM '/tmp/x'",
    "CALL p()",
    "MERGE INTO t USING s ON true",
    "REINDEX TABLE t",
    "VACUUM t",
    "CLUSTER t",
    "COMMENT ON TABLE t IS 'x'",
    "LOCK TABLE t",
    "NOTIFY c",
    "LISTEN c",
    "SELECT 1; SELECT 2",
    "SELECT 1; DROP TABLE t",
    "  \n  ",
    "",
    "WITH x AS (DELETE FROM t RETURNING *) SELECT * FROM x",
    "SELECT * FROM t /* then */ DROP TABLE t",
    "SELECT * FROM t -- ok\nDROP TABLE t",
    "select 1 where x = 'a' and insert_me = 1",   # keyword as a whole word
    # --- must be accepted ---
    "SELECT 1",
    "select 1",
    "  SELECT 1  ",
    "SELECT created_at, updated_at, close_note FROM t",
    "WITH d AS (SELECT 1) SELECT * FROM d",
    "TABLE t",
    "EXPLAIN SELECT 1",
    "SELECT 'drop table t' AS literal",
    "SELECT 'it''s an update' AS literal",
    "SELECT 1;",
    "SELECT * FROM t -- insert\n",
    "SELECT * FROM t /* update */",
)


def _verdict(fn, sql):
    """PASS, or the guard's own complaint."""
    try:
        fn(sql)
        return "PASS"
    except Exception as exc:                       # noqa: BLE001
        return f"{type(exc).__name__}: {exc}"


@pytest.mark.parametrize("sql", CORPUS, ids=range(len(CORPUS)))
def test_both_guards_reach_the_same_verdict(sql):
    original = _verdict(sources.assert_read_only, sql)
    mirror = _verdict(readonly.assert_read_only, sql)

    assert mirror == original, (
        f"the mirror and collector.sources disagree on {sql!r}:\n"
        f"  collector.sources: {original}\n"
        f"  department_eod   : {mirror}\n"
        "Change collector/sources.py first, then this mirror.")


def test_the_mirror_carries_every_keyword_the_original_screens():
    """A keyword added to the original must be added here too."""
    original = {kw for kw, _ in sources._MUTATING_RE}
    mirror = {kw for kw, _ in readonly._MUTATING_RE}

    assert original - mirror == set(), (
        f"collector.sources screens keywords this mirror does not: "
        f"{sorted(original - mirror)}")


def test_the_mirror_screens_no_keyword_the_original_lacks():
    """Dropped the other way round it is still a drift, and still a bug."""
    original = {kw for kw, _ in sources._MUTATING_RE}
    mirror = {kw for kw, _ in readonly._MUTATING_RE}

    assert mirror - original == set(), (
        f"this mirror screens keywords collector.sources does not: "
        f"{sorted(mirror - original)}")


def test_the_read_verb_patterns_are_identical():
    assert readonly._READ_VERBS.pattern == sources._READ_VERBS.pattern


def test_the_violation_types_are_named_the_same():
    """Different classes, but a caller catching either reads the same."""
    assert readonly.ReadOnlyViolation.__name__ == \
        sources.ReadOnlyViolation.__name__
    assert issubclass(readonly.ReadOnlyViolation, RuntimeError)


# --- the module's own SQL must survive its own guard ------------------------

def test_every_shipped_statement_passes_both_guards():
    from department_eod import contracts

    statements = {
        "ALIGNMENT_FOR_DAY": contracts.ALIGNMENT_FOR_DAY,
        "LATEST_DAY": contracts.LATEST_DAY,
        "KNOWN_DEPARTMENTS": contracts.KNOWN_DEPARTMENTS,
    }
    for name, sql in statements.items():
        readonly.assert_read_only(sql)
        sources.assert_read_only(sql)


def test_no_shipped_statement_interpolates_a_value():
    """Parameters are bound. A shipped statement must carry no f-string hole."""
    from department_eod import contracts

    for sql in (contracts.ALIGNMENT_FOR_DAY, contracts.LATEST_DAY,
                contracts.KNOWN_DEPARTMENTS):
        assert "{" not in sql and "}" not in sql
        assert "%s" not in sql, "use named parameters, not positional"
