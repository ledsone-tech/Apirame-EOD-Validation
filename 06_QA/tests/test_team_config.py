"""Team configuration: the shipped config and the validation rules."""

from __future__ import annotations

import json

import pytest

from collector import team_config
from collector.team_config import TeamConfigError, get_team, load_teams

#: 24 people, not 23. Team 23 was five here and **six** in both the
#: Jasmini workbook and the authoritative source this config names in
#: its own provenance - ph_dashboard.ph_allocation_team joined to
#: ph_allocation_employee. Neethira Bens (alloc_emp_id 169,
#: staffUserId 273) was missing. Reconciled 2026-12-10 against that
#: table, read-only. Change this only with the same evidence.
EXPECTED_SIZES = {18: 5, 19: 6, 20: 4, 22: 3, 23: 6}


def test_shipped_config_covers_all_five_teams_and_24_people():
    teams = load_teams()
    assert {tid: len(t.members) for tid, t in teams.items()} == EXPECTED_SIZES
    assert sum(len(t.members) for t in teams.values()) == 24


@pytest.mark.parametrize("team_id", sorted(EXPECTED_SIZES))
def test_every_team_has_exactly_one_lead_in_its_members(team_id):
    team = get_team(team_id)
    assert team.lead in team.members
    assert len(team.staff_user_ids) == EXPECTED_SIZES[team_id]


def test_unknown_team_id_is_refused_and_lists_the_valid_ones():
    with pytest.raises(TeamConfigError, match="configured"):
        get_team(999)


def _write(tmp_path, teams):
    path = tmp_path / "teams.json"
    path.write_text(json.dumps({"teams": teams}), encoding="utf-8")
    return path


def _team(tid, uid, lead=True):
    return {"team_id": tid, "name": f"T{tid}", "sub_team": None,
            "members": [{"alloc_emp_id": uid, "name": "x",
                         "staff_user_id": uid, "is_lead": lead}]}


def test_team_without_a_lead_is_refused(tmp_path):
    with pytest.raises(TeamConfigError, match="exactly one lead"):
        load_teams(_write(tmp_path, [_team(1, 10, lead=False)]))


def test_duplicate_team_id_is_refused(tmp_path):
    with pytest.raises(TeamConfigError, match="duplicate team id"):
        load_teams(_write(tmp_path, [_team(1, 10), _team(1, 11)]))


def test_person_in_two_teams_is_refused(tmp_path):
    with pytest.raises(TeamConfigError, match="staff_user_id 10"):
        load_teams(_write(tmp_path, [_team(1, 10), _team(2, 10)]))


def test_missing_file_is_refused(tmp_path):
    with pytest.raises(TeamConfigError, match="not found"):
        load_teams(tmp_path / "nope.json")


def test_adding_a_team_needs_only_a_config_entry(tmp_path):
    path = _write(tmp_path, [_team(1, 10), _team(2, 11)])
    assert sorted(load_teams(path)) == [1, 2]


def test_module_default_path_is_the_repo_config():
    assert team_config.CONFIG_PATH.name == "teams.json"
    assert team_config.CONFIG_PATH.parent.name == "config"
