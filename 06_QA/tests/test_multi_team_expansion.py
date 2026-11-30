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

NEW_TEAMS = ("team19", "team22", "team23")
ALL_TEAMS = ("team18", "dm") + NEW_TEAMS


# -- the registry ---------------------------------------------------------

def test_the_three_new_teams_are_registered():
    profiles = tp.load_profiles()
    for key in NEW_TEAMS:
        assert key in profiles, f"{key} is not a profile"


def test_renuha_team20_is_absent_because_the_requester_excluded_it():
    """Team 20 was in the original brief and then taken out of scope.

    A profile for it would let `--team team20` point the engine at a team
    nobody configured, which is how a run reports on people it was never
    authorised to read.
    """
    assert "team20" not in tp.load_profiles()
    with pytest.raises(tp.TeamProfileError):
        tp.get_profile("team20")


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


def test_live_writes_are_off_for_every_new_team():
    """No team-19/22/23 run may write to Google until a human flips
    `three_source_enabled`. A green dry run is not an authorisation."""
    for key in NEW_TEAMS:
        p = Path.home() / ".eod_secrets" / f"{key}_three_source.json"
        if not p.is_file():
            pytest.skip(f"{p.name} is not on this machine")
        cfg = json.loads(p.read_text(encoding="utf-8"))
        assert cfg.get("three_source_enabled") is False, (
            f"{key} has live writes enabled; the expansion was delivered "
            f"dry-run only")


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
    r.set_team("team18")


def test_each_new_team_has_its_own_task_id_namespace():
    from collector import task_id_namespace as tin

    spaces = tin.all_namespaces(reload=True)
    tokens = {k: v.prefix for k, v in spaces.items()}
    assert len(set(tokens.values())) == len(tokens), f"prefix collision: {tokens}"
    for key in NEW_TEAMS:
        assert spaces[key].prefix == f"TMP-{key.replace('team', '')}-"
        # MANUAL_ONLY writes no cell, which is what keeps an unapproved
        # publisher from ever stamping an id on a real queue row.
        assert spaces[key].issuing == "MANUAL_ONLY"


def test_no_new_team_has_an_approved_publisher():
    """Identity being resolved is not permission to publish."""
    for key in NEW_TEAMS:
        cfg = json.loads(tp.get_profile(key).config_file.read_text("utf-8"))
        assert not (cfg.get("publishers") or {}).get("entries")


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
            assert row.get("state", "").startswith("REVIEW")
            assert row.get("reason")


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
