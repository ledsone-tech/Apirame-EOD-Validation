"""The 2026-11-30 expansion to PH teams 19, 22 and 23.

These tests exist because the expansion's whole risk is CROSS-TEAM LEAK:
one team's report written into another team's workbook, or one team's
roster used to judge another team's employees. Every test below fails if
that becomes possible.

Nothing here opens a database or writes a sheet.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from collector import team_profile as tp

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "automation"))

#: team20 (Renuha) joined on 2026-12-02. It is in NEW_TEAMS so that every
#: cross-team leak test below covers it too - the isolation checks are the
#: whole reason this file exists, and a team added without them would be
#: the one team able to leak.
NEW_TEAMS = ("team19", "team20", "team22", "team23")
ALL_TEAMS = ("team18", "dm") + NEW_TEAMS


# -- the registry ---------------------------------------------------------

def test_the_three_new_teams_are_registered():
    profiles = tp.load_profiles()
    for key in NEW_TEAMS:
        assert key in profiles, f"{key} is not a profile"


def test_an_unconfigured_team_key_is_still_refused():
    """The engine must never run for a team nobody configured.

    This test used to assert that `team20` specifically was absent, because
    the requester took Renuha out of scope on 2026-11-30. On 2026-12-02
    they asked for the full Renuha integration, so team20 is now a
    configured team and that assertion would only have recorded a decision
    that had been reversed.

    What it was really protecting is the rule, not the team: `--team
    <key>` must refuse a key that has no profile, because otherwise a run
    reports on people it was never authorised to read. That rule is what
    is asserted here, with a key that cannot ever be configured.
    """
    assert "team21" not in tp.load_profiles()
    with pytest.raises(tp.TeamProfileError):
        tp.get_profile("team21")
    with pytest.raises(tp.TeamProfileError):
        tp.get_profile("not-a-team")


def test_renuha_team20_is_configured_and_is_ph_team_20():
    """Renuha is a real PH allocation team, and the id is not a label.

    `ph_allocation_team` row 20 is 'Renuha Team', read 2026-12-02, and the
    four members the roster claims are that table's own four rows. A wrong
    `team_id` here would read another team's allocation and attribute its
    work to these people.
    """
    p = tp.get_profile("team20")
    assert p.key == "team20"
    assert "Renuha" in p.display_name
    #: Every path and key the engine derives from the team NUMBER. A
    #: profile built with the wrong number would read team 2's or team
    #: 200's allocation while still calling itself Renuha.
    assert p.run_key_prefix == "TEAM20"
    assert p.config_file.name == "team20_pilot.json"
    assert p.sources_file.name == "team20_mywork_sources.json"
    assert p.delivery_file.name == "team20_delivery.json"
    assert p.log_name == "team20_live_checkpoint.log"

    #: And the number the SQL actually filters on, from the committed
    #: config rather than from a path.
    cfg = json.loads(p.config_file.read_text(encoding="utf-8"))
    assert cfg["team_id"] == 20
    assert cfg["team_name"] == "Renuha Team"


def test_renuha_publisher_entry_commits_no_approval():
    """Team 20 publishing was authorised on 2026-12-02.

    This test asserted `publishers.entries == []` until then - the right
    guard while publishing was unapproved, and deliberately reversed by
    the account owner's instruction. Keeping it would only have recorded a
    decision that has since been made, so it now guards the property that
    outlived that one: **the committed file must still approve nobody.**

    An entry may name the lead and her staff id, because the overlay keys
    on the label and cannot introduce a publisher. But `approved_by` and
    `approved_at` must stay null in git: the approval lives only in
    `~/.eod_secrets/team20_publishers.json`, on the one PC it was given
    on, so checking this repository out elsewhere grants nothing.
    """
    cfg = json.loads(tp.get_profile("team20").config_file
                     .read_text(encoding="utf-8"))
    entries = cfg["publishers"]["entries"]
    assert len(entries) == 1, entries
    entry = entries[0]
    assert entry["staff_id"] == 114, entry
    assert entry["approved_by"] is None, (
        "an approval has been COMMITTED. It belongs only in the "
        "git-ignored overlay; in git it would travel with the repository.")
    assert entry["approved_at"] is None, entry
    #: and the unevidenced management sign-off must stay recorded as such
    assert "PENDING" in entry["_management_signoff"], entry


def test_default_team_is_still_team18():
    """Every command line written before the expansion must keep meaning
    what it meant: Team 18 is production."""
    assert tp.DEFAULT_TEAM_KEY == "team18"
    assert tp.get_profile(None).key == "team18"


def test_no_two_teams_share_any_run_state():
    """`load_profiles` enforces this; this test says WHY it matters and
    fails loudly if a field is ever dropped from that check."""
    profiles = tp.load_profiles()
    for field in ("config_file", "sources_file", "ledger_file",
                  "run_key_prefix", "delivery_file", "delivery_env",
                  "log_name", "assignment_task_name", "eod_task_name"):
        values = [getattr(p, field) for p in profiles.values()]
        assert len(values) == len(set(values)), f"{field} collides"


def test_run_keys_cannot_collide_across_teams():
    keys = {p.run_key("EOD_1745", "2026-11-27")
            for p in tp.load_profiles().values()}
    assert len(keys) == len(tp.load_profiles())


# -- the workbooks --------------------------------------------------------

def _delivery(key):
    p = tp.get_profile(key).delivery_file
    if not p.is_file():
        pytest.skip(f"{p.name} is not on this machine")
    return json.loads(p.read_text(encoding="utf-8"))


def test_every_team_writes_to_a_different_workbook():
    """The single most expensive mistake available here: team 23's EOD
    landing on the Utharsika workbook."""
    seen = {}
    for key in ALL_TEAMS:
        sid = _delivery(key).get("spreadsheet_id")
        if not sid:
            continue
        assert sid not in seen, (
            f"{key} and {seen[sid]} share spreadsheet_id {sid}")
        seen[sid] = key
    assert len(seen) >= 4, "expected at least four distinct workbooks"


def test_the_new_teams_do_not_point_at_the_team18_workbook():
    t18 = _delivery("team18").get("spreadsheet_id")
    assert t18
    for key in NEW_TEAMS:
        assert _delivery(key).get("spreadsheet_id") != t18


def test_live_writes_are_never_enabled_without_a_recorded_authorisation():
    """`three_source_enabled` is the one switch that permits a write to a
    team's workbook.

    This used to assert the switch was OFF, which only described the
    delivery state of 2026-11-30 morning; the requester authorised live
    publishing that afternoon and the assertion became a statement about
    history rather than an invariant. The invariant that actually matters
    is that the switch is never true WITHOUT a recorded authorisation -
    so a future run cannot quietly turn writing on and leave no trace of
    who permitted it.
    """
    for key in NEW_TEAMS:
        p = Path.home() / ".eod_secrets" / f"{key}_three_source.json"
        if not p.is_file():
            pytest.skip(f"{p.name} is not on this machine")
        cfg = json.loads(p.read_text(encoding="utf-8"))
        if cfg.get("three_source_enabled") is True:
            assert str(cfg.get("_enabled_by") or "").strip(), (
                f"{key} permits live writes with no `_enabled_by` record. "
                f"Who authorised it must travel with the setting.")
            assert str(cfg.get("_enabled_at") or "").strip(), (
                f"{key} permits live writes with no `_enabled_at` date.")
        else:
            assert cfg.get("three_source_enabled") is False, (
                f"{key}: three_source_enabled must be a bool, got "
                f"{cfg.get('three_source_enabled')!r}")


def test_enabling_writes_is_not_a_schedule_approval():
    """Two different permissions, and conflating them is how an
    unapproved schedule gets registered. No new team may carry a
    `daily_0900_validation` approval it was not given."""
    for key in NEW_TEAMS:
        cfg = json.loads(tp.get_profile(key).config_file.read_text("utf-8"))
        block = cfg.get("daily_0900_validation")
        if block is None:
            continue            # the expected state: no schedule approved
        assert str(block.get("approved_by") or "").strip(), (
            f"{key} has a daily_0900_validation block with a blank "
            f"approved_by; the installer gate would read that as approved "
            f"only if both fields were filled, so a half-filled block is a "
            f"configuration error, not an approval.")


# -- set_team, the function that binds a run to one team ------------------

def test_set_team_binds_config_roster_and_team_id():
    import run_three_source_checkpoint as r

    for key in NEW_TEAMS:
        if not tp.get_profile(key).sources_file.is_file():
            pytest.skip(f"{key} source registry is not on this machine")
        assert r.set_team(key) == key
        assert r.TEAM_KEY == key
        assert r.CONFIG.name == f"{key}_three_source.json"
        assert r.TEAM_ID == int(key.replace("team", ""))
        assert r.STAFF_IDS, f"{key} resolved an empty roster"
    r.set_team("team18")
    assert r.TEAM_ID == 18


def test_set_team_ignores_the_team18_env_override_for_other_teams(monkeypatch):
    """`EOD_THREE_SOURCE_CONFIG` is a Team 18 convenience. If it also
    applied to the other teams, one variable would silently point every
    team's run at one credential file - and so at one workbook."""
    import run_three_source_checkpoint as r

    monkeypatch.setenv("EOD_THREE_SOURCE_CONFIG", r"C:\nope\team18_three_source.json")
    if not tp.get_profile("team23").sources_file.is_file():
        pytest.skip("team23 source registry is not on this machine")
    r.set_team("team23")
    assert r.CONFIG.name == "team23_three_source.json"
    r.set_team("team18")
    assert r.CONFIG.name == "team18_three_source.json"


def test_set_team_refuses_an_unknown_team():
    import run_three_source_checkpoint as r

    with pytest.raises(Exception):
        r.set_team("team99")
    # Restoring the default needs Team 18's git-ignored registry, which a
    # fresh clone does not have. The refusal above is the assertion; the
    # restore is only tidiness, so it must not fail the test.
    if tp.get_profile("team18").sources_file.is_file():
        r.set_team("team18")


def test_each_new_team_has_its_own_task_id_namespace():
    from collector import task_id_namespace as tin

    # DECLARED, not approved-only: a team registered with a PROPOSED
    # namespace (eBay, 2026-12-04) must still be covered by the collision
    # check, and `all_namespaces` raises for it by design.
    spaces = tin.declared_namespaces(reload=True)
    tokens = {k: v.prefix for k, v in spaces.items()}
    assert len(set(tokens.values())) == len(tokens), f"prefix collision: {tokens}"
    for key in NEW_TEAMS:
        assert spaces[key].prefix == f"TMP-{key.replace('team', '')}-"
        # MANUAL_ONLY writes no cell, which is what keeps an unapproved
        # publisher from ever stamping an id on a real queue row.
        assert spaces[key].issuing == "MANUAL_ONLY"


def test_no_new_team_has_an_approved_publisher():
    """Identity being resolved is not permission to publish.

    All three teams gained a publisher ENTRY on 2026-12-01 - team22
    Jubista (staff 110), team19 Thuwaraga (135), team23 Jasmini (139) -
    each authorised by the account owner. The invariant that matters is
    unchanged and is what this asserts: the COMMITTED file approves
    nobody. An entry names a candidate; only `approved_by` plus
    `approved_at` authorise one, and those live solely in a git-ignored
    overlay on the PC the approval was given on.
    """
    from pathlib import Path
    from collector import task_queue as tq
    for key in NEW_TEAMS:
        path = Path(tp.get_profile(key).config_file)
        cfg = tq.load_pilot_config(path=path, use_overlay=False)
        assert not tq.authorised_publishers(cfg), (
            f"{key}'s committed pilot config authorises a publisher; "
            f"publishing is no longer fail-closed in the repository")
    #: All three gained a publisher ENTRY on 2026-12-01 (team22 Jubista
    #: staff 110, team19 Thuwaraga staff 135, team23 Jasmini staff 139),
    #: each authorised by the account owner in a git-ignored overlay. The
    #: assertion above is the one that holds the gate; there is no longer
    #: a team here with an empty entries list, so asserting one would
    #: only pin today's roster of approvals.
    for key in NEW_TEAMS:
        raw = json.loads(Path(tp.get_profile(key).config_file)
                         .read_text("utf-8"))
        for entry in (raw.get("publishers") or {}).get("entries") or []:
            assert entry.get("approved_by") is None, (
                f"{key} commits an approval for {entry.get('label')!r}; "
                f"an approval belongs only in the overlay")
            assert entry.get("approved_at") is None


# -- the checkpoint runner, parameterised 2026-11-30 ---------------------

def _skip_unless_registry(*keys):
    """Skip unless EVERY named team's source registry is on this machine.

    The registries are git-ignored (they hold spreadsheet ids and staff
    names), so a fresh clone has none of them - **including Team 18's**.
    These tests used to guard only the new teams and then call
    `set_team("team18")` anyway, so six of them ERRORED rather than
    skipping in a clean checkout. A test that cannot run must skip; one
    that errors on a fresh machine reads as a broken build.
    """
    for key in keys:
        if not tp.get_profile(key).sources_file.is_file():
            pytest.skip(f"{key} source registry is not on this machine")


def test_live_checkpoint_set_team_rebinds_every_derived_global():
    """`CFG`, `SL` and `CHECKPOINTS` are built from the config at IMPORT
    time. Rebinding only the file paths would leave a second team running
    against Team 18's cutoffs - a wrong answer rather than a failure."""
    import run_live_checkpoint as r

    _skip_unless_registry("team18")
    for key in NEW_TEAMS:
        _skip_unless_registry(key)
        assert r.set_team(key) == key
        assert r.TEAM_ID == int(key.replace("team", ""))
        assert r.SOURCES.name == f"{key}_mywork_sources.json"
        assert r.LEDGER.name == f"{key}_live_runs.json"
        assert r.DELIVERY.name == f"{key}_delivery.json"
        assert r.SL is r.CFG.tz
        assert set(r.CHECKPOINTS) == {"0900", "1500"}
        assert r.CHECKPOINTS["0900"][1] == r.CFG.assignment_cutoff
        assert r.CHECKPOINTS["1500"][1] == r.CFG.eod_deadline
    r.set_team("team18")
    assert r.TEAM_ID == 18
    assert r.SOURCES.name == "team18_mywork_sources.json"


def test_run_keys_cannot_collide_between_teams_in_the_checkpoint_runner():
    """Two teams sharing a run key would let one team's finished run make
    the other's skip for that date."""
    import run_live_checkpoint as r

    _skip_unless_registry("team18", *NEW_TEAMS)
    teams = ("team18",) + NEW_TEAMS
    keys = set()
    for key in teams:
        r.set_team(key)
        keys.add(r.run_key("2026-11-27", "ASSIGNMENT_0900"))
    r.set_team("team18")
    #: One key per team, counted FROM the team list rather than against a
    #: literal. The literal was 4, and adding team20 made a passing
    #: isolation test fail while nothing had collided - the opposite of
    #: what this test is for.
    assert len(keys) == len(teams), f"run keys collided: {sorted(keys)}"


def test_team18_run_key_shape_is_unchanged():
    """15 Daily Archive Index rows already carry `...:T18`. Changing the
    shape would orphan every one of them."""
    import run_live_checkpoint as r

    _skip_unless_registry("team18")
    r.set_team("team18")
    assert r.run_key("2026-11-27", "ASSIGNMENT_0900") == \
        "2026-11-27:ASSIGNMENT_0900:T18"


def test_no_runner_binds_a_team_path_as_a_default_argument():
    """The 2026-11-30 ledger leak, as a rule.

    `def load_ledger(path: Path = LEDGER)` binds LEDGER when the function
    is DEFINED, so `set_team()` rebound the module global and every caller
    carried on using Team 18's file. That wrote three foreign run keys into
    Team 18's PRODUCTION ledger. A team-scoped path must be resolved at
    CALL time, which means the default has to be None.
    """
    import re

    auto = Path(__file__).resolve().parents[2] / "automation"
    bad = []
    pat = re.compile(r"def \w+\([^)]*?=\s*(LEDGER|SOURCES|DELIVERY|CONFIG|"
                     r"BOOK_ID|TEAM_ID|STAFF_IDS)\b", re.S)
    for name in OPERATIONAL_RUNNERS:
        py = auto / name
        if not py.is_file():
            continue
        for m in pat.finditer(py.read_text(encoding="utf-8")):
            bad.append("%s: default=%s" % (name, m.group(1)))
    assert not bad, (
        "a team-scoped global is bound as a default argument, so set_team() "
        "cannot reach it: %s" % bad)


def test_each_team_ledger_holds_only_its_own_run_keys():
    """A run key carries its team (`...:T18`). A ledger holding another
    team's key means two teams shared run state."""
    data = Path(__file__).resolve().parents[2] / "03_Data"
    expect = {"team18": ":T18", "team19": ":T19",
              "team22": ":T22", "team23": ":T23"}
    for team, suffix in expect.items():
        p = data / ("%s_live_runs.json" % team)
        if not p.is_file():
            continue
        runs = (json.loads(p.read_text(encoding="utf-8")).get("runs") or {})
        foreign = [k for k in runs if not k.endswith(suffix)]
        assert not foreign, (
            f"{p.name} holds run key(s) belonging to another team: "
            f"{foreign}")


def test_sheet_links_tab_name_is_per_team():
    """The workbook copies were renamed `<Team> Sheet Links`. Writing
    "Team 18 Sheet Links" into another team's book would create a stray
    tab and label their links with Team 18's name."""
    import build_sheet_links_tab as b

    _skip_unless_registry("team18")
    b.set_team("team18")
    assert b.TAB == "Team 18 Sheet Links"
    for key, want in (("team19", "Thuwaraga Team Sheet Links"),
                      ("team22", "Jubista Team Sheet Links"),
                      ("team23", "Jasmini Team Sheet Links")):
        _skip_unless_registry(key)
        b.set_team(key)
        assert b.TAB == want, f"{key} -> {b.TAB!r}"
        assert b.SOURCES.name == f"{key}_mywork_sources.json"
    b.set_team("team18")


def test_every_runner_that_writes_a_tab_accepts_team():
    """The audit of 2026-11-30 found four runners hard-bound to Team 18,
    which left 10 of 17 tabs unreachable for a new team. This fails if a
    runner loses `--team` again."""
    import build_sheet_links_tab, refresh_central_queue
    import run_live_checkpoint, write_eod_to_1500_tab

    for mod in (run_live_checkpoint, write_eod_to_1500_tab,
                build_sheet_links_tab, refresh_central_queue):
        src = Path(mod.__file__).read_text(encoding="utf-8")
        assert '"--team"' in src, f"{Path(mod.__file__).name} lost --team"


#: The runners in the DAILY OPERATIONAL path. These are the files a
#: scheduled job executes, and the ones a hard-coded workbook id would
#: point at the wrong team every weekday.
OPERATIONAL_RUNNERS = (
    "run_live_checkpoint.py", "run_three_source_checkpoint.py",
    "write_eod_to_1500_tab.py", "build_sheet_links_tab.py",
    "refresh_central_queue.py", "run_queue_publisher.py",
    "publish_request_worker.py", "run_dm_checkpoint.py",
    "run_dm_task_report.py", "run_dm_eod_validation.py",
)

#: KNOWN PRE-EXISTING VIOLATIONS, recorded rather than hidden. Eight
#: committed one-off scripts carry the master workbook id as a literal,
#: against CLAUDE.md ("never commit ... spreadsheet ids"). None is in the
#: daily path, so none can misroute a scheduled run, and clearing them is
#: its own change. This list must only ever SHRINK.
KNOWN_ID_LITERALS = {
    "backfill_corrected_semantics.py", "backfill_three_source_columns.py",
    "backup_team18_workbook.py", "correct_register_semantics.py",
    "migrate_qa_0900_to_17_columns.py", "migrate_team18_workbook.py",
    "run_ph_evidence.py", "style_three_source_columns.py",
}


def test_no_operational_runner_hard_codes_a_spreadsheet_id():
    """`refresh_central_queue.py` carried the master's id as a literal,
    which both bound it to Team 18 and committed a spreadsheet id to git.
    A Google file id is 40+ chars of [A-Za-z0-9_-]."""
    import re

    pat = re.compile(r"['\"][A-Za-z0-9_-]{40,}['\"]")
    auto = Path(__file__).resolve().parents[2] / "automation"
    offenders = []
    for name in OPERATIONAL_RUNNERS:
        py = auto / name
        if not py.is_file():
            continue
        for m in pat.finditer(py.read_text(encoding="utf-8")):
            offenders.append(f"{name}: {m.group(0)[:14]}...")
    assert not offenders, (
        f"an operational runner hard-codes a workbook id: {offenders}")


def test_the_known_id_literal_list_only_shrinks():
    """A guard on the guard: if a NEW file starts carrying a workbook id,
    this fails even though it is not an operational runner."""
    import re

    pat = re.compile(r"['\"][A-Za-z0-9_-]{40,}['\"]")
    auto = Path(__file__).resolve().parents[2] / "automation"
    found = {py.name for py in auto.glob("*.py")
             if pat.search(py.read_text(encoding="utf-8"))}
    new = found - KNOWN_ID_LITERALS
    assert not new, (
        f"new committed workbook-id literal(s): {sorted(new)}. Resolve the "
        f"id at run time from the team's credential file instead.")


def test_queue_refresh_resolves_its_workbook_and_roster_per_team():
    """This tool CLEARS and rewrites a queue tab, so resolving the wrong
    workbook is the most destructive mistake available in the repo."""
    import refresh_central_queue as q

    assert q.BOOK_ID is None, "BOOK_ID must start unresolved, never a literal"
    _skip_unless_registry("team18", *NEW_TEAMS)
    ids = {}
    for key in ("team18",) + NEW_TEAMS:
        q.set_team(key)
        assert q.BOOK_ID, f"{key} resolved no workbook"
        assert q.STAFF_IDS, f"{key} resolved an empty roster"
        assert q.BOOK_ID not in ids, \
            f"{key} shares a workbook with {ids[q.BOOK_ID]}"
        ids[q.BOOK_ID] = key
    q.set_team("team18")


def test_queue_refresh_refuses_an_unknown_team_rather_than_defaulting():
    import refresh_central_queue as q

    _skip_unless_registry("team18")
    #: `team20` used to be the unknown key here. It is a configured team
    #: since 2026-12-02, so using it would have tested nothing - the call
    #: now succeeds. `team21` is the key that has no profile.
    with pytest.raises(Exception):
        q.set_team("team21")
    q.set_team("team18")


# -- the source registries state their own gaps ---------------------------

def test_unresolved_members_are_recorded_not_dropped():
    """A member the id bridge cannot resolve must be visible in the
    registry. Dropping them silently is how a team looks fully covered
    while two people are missing from every report."""
    for key in NEW_TEAMS:
        p = tp.get_profile(key).sources_file
        if not p.is_file():
            pytest.skip(f"{key} source registry is not on this machine")
        reg = json.loads(p.read_text(encoding="utf-8"))
        assert "unresolved_members" in reg, f"{key} does not state its gap"
        for row in reg["unresolved_members"]:
            assert row.get("staff_id") is None
            # Two prefixes are allowed and they mean different things.
            # REVIEW_*            : an id probably exists; our mapping is
            #                       the gap, and it can be closed.
            # IDENTITY_UNRESOLVED*: requirement 10's own vocabulary, used
            #                       when no staff_id exists at all (no
            #                       directory row), so there is nothing to
            #                       resolve TO.
            # Either way the person is recorded and never dropped, which is
            # what this test exists to guarantee.
            state = row.get("state", "")
            assert state.startswith(("REVIEW", "IDENTITY_UNRESOLVED")), state
            assert row.get("reason") or row.get("display_decision")


def test_no_registry_claims_a_management_confirmed_mapping():
    """Every ph_holder_staff_map row has confirmed_by NULL, so no mapping
    may be recorded here as confirmed."""
    for key in NEW_TEAMS:
        p = tp.get_profile(key).sources_file
        if not p.is_file():
            pytest.skip(f"{key} source registry is not on this machine")
        reg = json.loads(p.read_text(encoding="utf-8"))
        for s in reg.get("sources", []):
            assert s.get("mapping_confirmed") is False, (
                f"{key}/{s.get('staff_id')} claims a confirmed mapping")
