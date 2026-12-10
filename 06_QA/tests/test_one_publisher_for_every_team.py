"""There is one publisher, and every team is gated identically.

WHY THIS FILE EXISTS

On 2026-12-10 it was reported that Team 23 had a publishing mechanism
able to work while `KIND:GENERAL` was CLOSED, and that Team 18 should
reuse it. The investigation found no such mechanism. The belief is
understandable - Team 23 published successfully as recently as
2026-12-09 09:55, which was before the permit shut at 05:45 the next
morning - but the records say plainly that the difference was the date,
not the code.

Measured in `order_management_copy`, 2026-12-10:

* Team 23's 11 posts all came from `TEAM23_QUEUE via fn_task_submit`,
  the same door as every other team. Nine of them resolved to
  `GENERAL`, the kind now closed, and were SENT on 2, 4, 8 and 9
  December - while that permit was OPEN.
* Since the closure at 05:45, `GENERAL` has 92 posts and **zero** SENT,
  across every bot. Team 23 can no more publish a GENERAL task now than
  Team 18 can.
* `LISTING_CONTENT` got 9 through in the same window, because that
  permit is OPEN. That is the gate working, not a route around it.

These tests pin the structural half of that finding, so a future reading
of "Team 23 can publish and Team 18 cannot" has something to fail
against. The database half cannot be asserted here - this suite never
reaches a live database - and lives in `CONTRACT.md` 1.41.
"""

import dataclasses
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import publish_profile as pp      # noqa: E402

#: The only fields a team is allowed to differ in: who it is and where
#: its own files live. Anything else would be a second publisher.
IDENTITY_FIELDS = {
    "team_key", "queue_ref_prefix", "bot",
    "log_name", "heartbeat_name", "log_env", "heartbeat_env",
    "overlay_name", "overlay_env",
}


def test_a_profile_carries_nothing_but_identity():
    """If a field is ever added that is not identity, this fails - and it
    should, because that is where a per-team publishing difference would
    first appear."""
    names = {f.name for f in dataclasses.fields(pp.PublishProfile)}
    assert names == IDENTITY_FIELDS, (
        f"PublishProfile grew {names - IDENTITY_FIELDS}; a team may "
        f"differ in who it is, not in how it publishes")


@pytest.mark.parametrize("key", ["team19", "team20", "team22", "team23",
                                 "dm", "ebay"])
def test_every_team_differs_from_team18_in_identity_only(key):
    base = pp.get_profile("team18")
    other = pp.get_profile(key)
    for field in dataclasses.fields(pp.PublishProfile):
        a = getattr(base, field.name)
        b = getattr(other, field.name)
        if field.name in IDENTITY_FIELDS:
            continue
        assert a == b, (
            f"{key} differs from team18 in {field.name}: {a!r} vs {b!r}")


#: The only two modules allowed to name the submit statement, and what
#: each is allowed to do with it. Judged by content, not by filename:
#: `run_team18_autopublish.py` and `authorise_team20_publisher.py` both
#: read like publishers and neither touches the database.
SUBMIT_SQL_HOLDERS = {
    # Returns the statement as TEXT so it can be reviewed and approved.
    # It never executes it.
    "04_Build/collector/task_delivery.py",
    # The one writer. Carries its own gate, because
    # `sources.assert_read_only` only checks a statement STARTS with
    # SELECT, and `SELECT fn_task_submit(...)` sails through that.
    "automation/sync_queue_to_board.py",
}


def _modules_naming_the_submit_statement():
    return {
        p.relative_to(ROOT).as_posix()
        for p in list((ROOT / "04_Build").rglob("*.py"))
        + list((ROOT / "automation").glob("*.py"))
        if "fn_task_submit(" in p.read_text(encoding="utf-8")
    }


def test_only_two_modules_name_the_submit_statement():
    """A third would be the second publisher nobody authorised."""
    found = _modules_naming_the_submit_statement()
    assert found == SUBMIT_SQL_HOLDERS, (
        f"unexpected: {sorted(found - SUBMIT_SQL_HOLDERS)}; "
        f"missing: {sorted(SUBMIT_SQL_HOLDERS - found)}")


def test_the_reviewing_module_returns_the_statement_and_never_runs_it():
    src = (ROOT / "04_Build/collector/task_delivery.py").read_text(
        encoding="utf-8")
    assert "def call_sql" in src
    for runner in ("cursor(", "psycopg", ".execute("):
        assert runner not in src, (
            f"task_delivery names {runner!r}; it exists to RETURN the "
            f"statement for review, not to run it")


def test_the_one_writer_keeps_its_own_gate():
    """Its gate is what stands in for `assert_read_only`, which cannot
    see that `SELECT fn_task_submit(...)` writes."""
    src = (ROOT / "automation/sync_queue_to_board.py").read_text(
        encoding="utf-8")
    assert "class PostgresBoardWriter" in src
    assert "SUBMIT_SQL" in src
    for gate in ("approved_by", "enable_writes"):
        assert gate in src, f"the writer lost its {gate} gate"


def test_no_per_team_publisher_exists():
    """Judged by what a file DOES: a per-team publisher would name the
    submit statement or open its own connection."""
    offenders = sorted(
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / "automation").glob("*.py")
        if any(t in p.name.lower() for t in
               ("team18", "team19", "team20", "team22", "team23",
                "jasmini", "utharsika", "renuha", "jubista", "thuwaraga"))
        and ("fn_task_submit(" in p.read_text(encoding="utf-8")
             or "psycopg" in p.read_text(encoding="utf-8")))
    assert offenders == [], (
        f"these name a database write and are team-specific: {offenders}")


def test_the_permit_check_is_not_optional_per_team():
    """`send_permit.check` takes a text and an owner bot. It has no
    parameter that could skip the check for one team."""
    import inspect
    from collector import send_permit
    params = inspect.signature(send_permit.check).parameters
    for banned in ("skip", "force", "bypass", "override", "ignore"):
        assert not any(banned in p for p in params), (
            f"send_permit.check accepts {banned!r}")


def test_the_kind_comes_from_the_task_text_not_from_the_team():
    """`scopes_for` takes kinds and an owner bot. A team cannot choose
    its own kind, which is what stops a closed permit being dodged by
    publishing from somewhere else."""
    import inspect
    from collector import send_permit
    params = list(inspect.signature(send_permit.scopes_for).parameters)
    assert params == ["kinds", "owner_bot"]
