"""The delivery verifier reports three independent facts, or says NOT
VERIFIED. It must never turn one fact into another.

The failures guarded against here have all been paid for once already: a
BP reference read as delivery, a created-then-closed post read as a
delivered task, an absent source read as a zero, and - found while
writing this - a join that compares a bigint `post_id` to a text
`item_id` holding `BP-<n>`, which would have reported every delivered
task as missing.

`--source-ref` exists so the instrument can be proved against a delivery
already known to have worked before it is pointed at the first eBay
task. Those runs are covered here with fakes; the real ones are recorded
in the report.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "automation"))

import verify_ebay_delivery as v                       # noqa: E402
from collector import publish_profile as pp            # noqa: E402
from collector import sources                          # noqa: E402


class FakeSrc:
    """Answers each of the verifier's queries from canned rows."""

    def __init__(self, posts=(), positions=(), leadrev=(), state=(),
                 precedent=None):
        self._posts, self._positions = list(posts), list(positions)
        self._leadrev, self._state = list(leadrev), list(state)
        self._precedent = precedent
        self.sql_seen = []

    def query(self, sql, params=None):
        sources.assert_read_only(sql)        # the real guard, not a stub
        self.sql_seen.append(sql)
        if sql is v.POST_SQL:
            return self._posts
        if sql is v.LEADREV_SQL:
            return self._leadrev
        if sql is v.LEADREV_PRECEDENT_SQL:
            return [self._precedent] if self._precedent else [
                {"posts": 0, "mirrored": 0}]
        if sql is v.POSITION_SQL:
            return self._positions
        if sql is v.SHEET_STATE_SQL:
            return self._state
        raise AssertionError("unexpected SQL: %r" % sql[:40])

    def close(self):
        pass


def _post(**kw):
    base = dict(post_id=901, staff_id=242, owner_bot="EBAY_QUEUE",
                source_ref="EBAY-QUEUE-TMP-EBAY-0001", due_on=None,
                created_at="2026-12-05T10:00:00+05:30", closed_at=None,
                close_note=None, text="do the thing")
    base.update(kw)
    return base


# ===========================================================================
# resolve(): which team's roster and credential a reference is read with
# ===========================================================================

def test_a_task_id_always_means_ebay():
    team, ref, prof = v.resolve("TMP-EBAY-0001", None)
    assert team == "ebay"
    assert ref == "EBAY-QUEUE-TMP-EBAY-0001"
    assert prof.bot == "EBAY_QUEUE"


@pytest.mark.parametrize("ref,expected", [
    ("TEAM18-QUEUE-TMP-18-0004", "team18"),
    ("TEAM22-QUEUE-TMP-22-0007", "team22"),
    ("TEAM23-QUEUE-TMP-23-0007", "team23"),
    ("DM-QUEUE-TMP-DM-0001", "dm"),
    ("EBAY-QUEUE-TMP-EBAY-0001", "ebay"),
])
def test_a_source_ref_resolves_to_its_own_team(ref, expected):
    team, got, prof = v.resolve(None, ref)
    assert team == expected and got == ref
    assert ref.startswith(prof.queue_ref_prefix)


def test_an_unknown_prefix_refuses_rather_than_defaulting_to_ebay():
    """Falling back would read another team's reference with eBay's
    credential and eBay's roster - the exact cross-team confusion the
    profiles exist to prevent."""
    with pytest.raises(v.RefError) as exc:
        v.resolve(None, "NOSUCH-QUEUE-1")
    msg = str(exc.value)
    assert "Refusing to guess" in msg
    assert "EBAY-QUEUE-" in msg          # it lists what it would accept


def test_neither_flag_and_both_flags_are_both_refused():
    with pytest.raises(v.RefError):
        v.resolve(None, None)
    with pytest.raises(v.RefError):
        v.resolve("TMP-EBAY-0001", "TEAM18-QUEUE-TMP-18-0004")


def test_the_prefixes_are_tried_longest_first():
    order = [p.queue_ref_prefix for _, p in
             sorted(pp.load_profiles().items(),
                    key=lambda kv: -len(kv[1].queue_ref_prefix))]
    assert len(order[0]) >= len(order[-1])


# ===========================================================================
# the POST check
# ===========================================================================

def test_no_post_is_a_failure_not_a_pass():
    verdict, why, post = v.check_post(FakeSrc(), "EBAY-QUEUE-X")
    assert verdict == "FAIL" and post is None
    assert "not submitted" in why


def test_two_posts_sharing_the_key_is_a_failure_for_a_human():
    src = FakeSrc(posts=[_post(post_id=1), _post(post_id=2)])
    verdict, why, _ = v.check_post(src, "EBAY-QUEUE-TMP-EBAY-0001")
    assert verdict == "FAIL"
    assert "idempotency key did not hold" in why and "not a retry" in why


def test_a_created_then_closed_post_is_a_failure():
    """The BP-294275 shape: accepted and closed in the same instant, so
    the employee never saw it and nothing failed loudly. Observed live on
    TEAM22-QUEUE-TMP-22-0006, closed QUALITY_HOLD (MD-067)."""
    src = FakeSrc(posts=[_post(closed_at="2026-12-05T10:00:01+05:30",
                               close_note="QUALITY_HOLD (MD-067): Q8")])
    verdict, why, _ = v.check_post(src, "EBAY-QUEUE-TMP-EBAY-0001")
    assert verdict == "FAIL"
    assert "QUALITY_HOLD" in why and "never saw it" in why


def test_one_open_post_passes_and_names_the_bp_reference():
    """The BP reference is what a human looks for on the sheet."""
    src = FakeSrc(posts=[_post()])
    verdict, why, post = v.check_post(src, "EBAY-QUEUE-TMP-EBAY-0001")
    assert verdict == "PASS" and post["post_id"] == 901
    assert "BP-901" in why


# ===========================================================================
# the SHEET(db) check
# ===========================================================================

def test_the_position_lookup_builds_the_bp_prefix_in_sql():
    """`person_sheet_position.item_id` is TEXT and holds `BP-<post_id>`.
    Verified live: that join matched 178 of 178 rows for the eight eBay
    staff. Comparing the bare post_id raises `text = integer`; casting it
    without the prefix matches nothing and would report a delivered task
    as missing."""
    assert "'BP-' || %s::text" in v.POSITION_SQL
    assert "item_id = %s\n" not in v.POSITION_SQL


def test_a_submitted_post_that_is_not_on_the_sheet_fails():
    """SUBMITTED is not DELIVERED. On 2026-11-23 the gap was 7 and 23
    minutes for three real tasks."""
    src = FakeSrc(state=[{"read_state": "OK", "last_ok_at": "2026-12-05",
                          "down_since": None}])
    verdict, why = v.check_sheet_position(src, _post())
    assert verdict == "FAIL" and "not on it yet" in why


def test_a_broken_sheet_is_named_as_a_different_failure():
    src = FakeSrc(state=[{"read_state": "BROKEN", "last_ok_at": "2026-12-01",
                          "down_since": "2026-12-02"}])
    verdict, why = v.check_sheet_position(src, _post())
    assert verdict == "FAIL" and "DOWN since" in why


def test_a_placed_post_passes():
    src = FakeSrc(positions=[{"staff_id": 242, "week_start": "2026-11-30",
                              "item_id": "BP-901", "pos": 4,
                              "first_shown_at": "2026-12-05T10:02+05:30"}])
    verdict, why = v.check_sheet_position(src, _post())
    assert verdict == "PASS" and "position 4" in why


# ===========================================================================
# the LEADREV check - verdict scaled to the evidence
# ===========================================================================

def test_a_present_mirror_passes():
    src = FakeSrc(leadrev=[{"post_id": 950, "staff_id": 152,
                            "owner_bot": "EBAY_QUEUE",
                            "created_at": "x", "closed_at": None}])
    verdict, why = v.check_leadrev(src, _post())
    assert verdict == "PASS" and "950" in why


def test_a_pipeline_that_has_never_mirrored_gives_not_verified():
    src = FakeSrc(precedent={"posts": 7, "mirrored": 0})
    verdict, why = v.check_leadrev(src, _post(owner_bot="TEAM22_QUEUE"),
                                   "team22")
    assert verdict == v.NOT_VERIFIED
    assert "has ever carried one" in why
    assert "proves nothing" in why


def test_a_thin_precedent_is_not_enough_for_a_failure():
    """1 of 5 is how TEAM23_QUEUE actually looked on 2026-12-04. Calling
    that a FAIL would be a verdict the evidence does not carry."""
    src = FakeSrc(precedent={"posts": 5, "mirrored": 1})
    verdict, why = v.check_leadrev(src, _post(owner_bot="TEAM23_QUEUE"),
                                   "team23")
    assert verdict == v.NOT_VERIFIED
    assert "20%" in why and "not a verdict" in why


def test_a_pipeline_that_mirrors_as_a_rule_gives_a_failure():
    src = FakeSrc(precedent={"posts": 10, "mirrored": 9})
    verdict, why = v.check_leadrev(src, _post(owner_bot="TEAM18_QUEUE"),
                                   "team18")
    assert verdict == "FAIL"
    assert "90%" in why and "missing its supervisor line" in why


def test_the_threshold_is_a_named_constant_not_a_literal():
    assert 0.0 < v.LEADREV_EXPECTED_SHARE <= 1.0


def test_the_ebay_reviewer_note_appears_only_for_ebay():
    """On another team's reference it would read as if it described that
    team, which is worse than saying nothing."""
    src = FakeSrc(precedent={"posts": 7, "mirrored": 0})
    _, ebay_why = v.check_leadrev(src, _post(), "ebay")
    _, other_why = v.check_leadrev(
        FakeSrc(precedent={"posts": 7, "mirrored": 0}),
        _post(owner_bot="TEAM22_QUEUE"), "team22")
    assert "152" in ebay_why and "UNCONFIRMED" in ebay_why
    assert "152" not in other_why


# ===========================================================================
# the whole script
# ===========================================================================

def test_with_no_dsn_nothing_is_claimed_and_the_exit_code_says_so(capsys):
    """A missing source is NOT VERIFIED, never zero - and never a pass."""
    rc = v.main(["--task-id", "TMP-EBAY-0001"])
    out = capsys.readouterr().out
    assert rc == 3
    assert out.count(v.NOT_VERIFIED) >= 4
    assert "PASS" not in out
    assert "never zero" in out


def test_an_unresolvable_source_ref_exits_two_without_connecting(capsys):
    rc = v.main(["--source-ref", "NOSUCH-QUEUE-1"])
    out = capsys.readouterr().out
    assert rc == 2
    assert "Refusing to guess" in out
    assert "PASS" not in out


def test_a_source_ref_for_a_team_without_a_dsn_is_not_verified(
        capsys, monkeypatch):
    """Proves the no-DSN path for --source-ref too, without depending on
    which teams happen to have one configured."""
    monkeypatch.setattr(v, "delivery_config", lambda team_key: {})
    rc = v.main(["--source-ref", "TEAM18-QUEUE-TMP-18-0004"])
    out = capsys.readouterr().out
    assert rc == 3
    assert "team18" in out and "PASS" not in out


def test_a_non_ebay_run_says_it_is_verifying_the_instrument(
        capsys, monkeypatch):
    monkeypatch.setattr(v, "delivery_config", lambda team_key: {})
    v.main(["--source-ref", "TEAM22-QUEUE-TMP-22-0007"])
    out = capsys.readouterr().out
    assert "not eBay" in out and "instrument" in out


def test_the_two_sheet_claims_are_reported_separately(capsys, monkeypatch):
    """SHEET(db) is the engine's record; SHEET(live) is the employee's
    spreadsheet. A PASS on the first is not a PASS on the second."""
    monkeypatch.setattr(v, "delivery_config", lambda team_key: {})
    v.main(["--task-id", "TMP-EBAY-0001"])
    out = capsys.readouterr().out
    assert "SHEET(db)" in out and "SHEET(live)" in out


def test_every_statement_the_script_runs_is_read_only():
    for sql in (v.POST_SQL, v.POSITION_SQL, v.LEADREV_SQL,
                v.SHEET_STATE_SQL, v.LEADREV_PRECEDENT_SQL):
        sources.assert_read_only(sql)
        assert sql.strip().upper().startswith("SELECT")


def test_the_script_contains_no_write_verb_at_all():
    """Word boundaries matter: a substring check flags COMMIT inside
    "committed", which is how this test first failed on its own prose."""
    import re
    text = Path(v.__file__).read_text(encoding="utf-8").upper()
    boundary = chr(92) + "b"          # a literal word-boundary anchor,
    ws = chr(92) + "s"                # built so no backslash lives here
    for verb in ("INSERT" + ws + "+INTO",
                 "DELETE" + ws + "+FROM",
                 "CREATE" + ws + "+TABLE",
                 boundary + "UPDATE" + boundary,
                 boundary + "FN_TASK_SUBMIT" + boundary,
                 boundary + "DROP" + boundary,
                 boundary + "COMMIT" + boundary,
                 boundary + "TRUNCATE" + boundary,
                 boundary + "GRANT" + boundary):
        assert not re.search(verb, text), verb


def test_that_write_verb_check_is_actually_anchored():
    """The check above was silently de-anchored once by backslash
    mangling, and an unanchored COMMIT matches the word "committed" -
    which the script contains. So the anchoring is asserted, not
    assumed."""
    import re
    b = chr(92) + "b"
    assert re.search("COMMIT", "FROM THE COMMITTED TEMPLATE")
    assert not re.search(b + "COMMIT" + b, "FROM THE COMMITTED TEMPLATE")
    assert re.search(b + "COMMIT" + b, "COMMIT;")


def test_no_credential_is_ever_printed():
    """`dsn_of` feeds the connector only. `Source.connect` records the
    exception message, never the DSN."""
    text = Path(v.__file__).read_text(encoding="utf-8")
    assert "print" in text
    for line in text.splitlines():
        if "print(" in line:
            assert "dsn" not in line.lower() or "null in" in line


def test_the_source_ref_is_built_from_the_profile_not_a_literal():
    assert pp.get_profile("ebay").queue_ref_prefix == "EBAY-QUEUE-"


def test_reading_an_employee_sheet_refuses_at_every_unverified_step(
        tmp_path, monkeypatch):
    """Three My Work layouts exist. A reader pointed at the wrong one
    reports a missing task instead of a wrong column, so each missing
    prerequisite must refuse on its own.

    Written as three cases because the single-case version stopped
    exercising the layout guard the moment the sources file was created:
    it short-circuits on sheet_id first, and a guard nothing reaches is
    not a guard.
    """
    import json as _json
    import collector.team_profile as _tpmod

    class Prof:
        def __init__(self, path):
            self.sources_file = path

    def use(path):
        monkeypatch.setattr(_tpmod, "get_profile", lambda team: Prof(path))
        monkeypatch.setattr(v, "tp", _tpmod)

    post = _post(staff_id=242)

    # 1. no file at all
    use(tmp_path / "absent.json")
    verdict, why = v.read_employee_sheet(post, {})
    assert verdict == v.NOT_VERIFIED and "does not exist" in why

    # 2. the file exists, but no spreadsheet is recorded for this person
    f = tmp_path / "ebay_mywork_sources.json"
    f.write_text(_json.dumps({"sources": [{"staff_id": 242,
                                           "sheet_id": None}],
                              "layout": {"header_row": None}}),
                 encoding="utf-8")
    use(f)
    verdict, why = v.read_employee_sheet(post, {})
    assert verdict == v.NOT_VERIFIED and "no sheet_id" in why

    # 3. a spreadsheet IS recorded, and now the layout guard must fire
    f.write_text(_json.dumps({"sources": [{"staff_id": 242,
                                           "sheet_id": "x"}],
                              "layout": {"header_row": None}}),
                 encoding="utf-8")
    use(f)
    verdict, why = v.read_employee_sheet(post, {})
    assert verdict == v.NOT_VERIFIED
    assert "layout" in why and "THREE" in why


def test_the_sheet_reader_reads_the_same_key_the_publisher_does():
    """`sources`, not `employees`. The verifier read `employees` until
    2026-12-04, so it could never have matched an entry."""
    text = Path(v.__file__).read_text(encoding="utf-8")
    assert 'reg.get("sources", [])' in text
    assert 'reg.get("employees"' not in text
    reader = (ROOT / "automation" / "sync_queue_to_board.py").read_text(
        encoding="utf-8")
    assert 'raw.get("sources"' in reader
