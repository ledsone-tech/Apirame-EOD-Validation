"""The main admin's assignment tool: read-only unless asked, and honest.

Two properties carry the weight here.

**It writes nothing without `--write`.** Assigning access is the sort of
change where a dry run is the sane default, and a test that only checked
the happy path would not notice the day the default flipped.

**It validates by resolving, not by re-implementing.** The tool asks
`department_eod.access` what an entry it is about to write would actually
grant, and refuses to write one the application would deny. Without that
the tool and the app are two sets of rules about the same file, and the
failure mode is a file the admin was told is correct and the dashboard
treats as no access at all.
"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
for extra in (ROOT / "04_Build", ROOT / "automation"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from department_eod import access, contracts, ph_teams            # noqa: E402

import manage_access                                              # noqa: E402


@pytest.fixture(autouse=True)
def _no_cached_roster():
    ph_teams.all_teams.cache_clear()
    yield
    ph_teams.all_teams.cache_clear()


@pytest.fixture
def path(tmp_path):
    return tmp_path / "access.json"


def run(path, *argv):
    return manage_access.main(["--file", str(path), *argv])


def stored(path):
    return json.loads(path.read_text(encoding="utf-8"))


# --- nothing is written unless asked ----------------------------------

def test_an_assignment_is_a_dry_run_by_default(path):
    rc = run(path, "--assign", "u", "--role", "TEAM_LEADER",
             "--teams", "team23")
    assert rc == manage_access.EXIT_NOTHING_TO_DO
    assert not path.exists()


def test_a_revoke_is_a_dry_run_by_default(path):
    run(path, "--assign", "u", "--role", "MAIN_ADMIN", "--write")
    rc = run(path, "--revoke", "u")
    assert rc == manage_access.EXIT_NOTHING_TO_DO
    assert "u" in stored(path)["users"]


def test_check_never_writes(path):
    run(path, "--assign", "u", "--role", "MAIN_ADMIN", "--write")
    before = path.read_text(encoding="utf-8")
    run(path, "--check")
    assert path.read_text(encoding="utf-8") == before


def test_a_missing_file_is_not_an_error_it_is_the_state_before_anyone(path):
    assert run(path, "--check") == manage_access.EXIT_NOTHING_TO_DO
    assert not path.exists()


# --- each of the three roles round-trips ------------------------------

def test_a_main_admin_can_be_assigned(path):
    assert run(path, "--assign", "boss", "--role", "MAIN_ADMIN",
               "--write") == manage_access.EXIT_OK
    assert stored(path)["users"]["boss"] == {"role": "MAIN_ADMIN"}
    assert access.resolve_scope("boss", stored(path)).kind == access.ALL


def test_a_department_head_can_be_assigned(path):
    run(path, "--assign", "head", "--role", "DEPARTMENT_HEAD",
        "--departments", "ebay", "digital-marketing", "--write")
    scope = access.resolve_scope("head", stored(path))
    assert scope.role == access.DEPARTMENT_HEAD
    assert set(scope.departments) == {"ebay", "digital-marketing"}


def test_a_team_leader_can_be_assigned(path):
    run(path, "--assign", "lead", "--role", "TEAM_LEADER",
        "--teams", "team23", "--write")
    scope = access.resolve_scope("lead", stored(path))
    assert scope.role == access.TEAM_LEADER
    assert scope.teams == ("team23",)
    assert scope.departments == ()


def test_revoking_leaves_the_person_with_nothing(path):
    run(path, "--assign", "lead", "--role", "TEAM_LEADER",
        "--teams", "team23", "--write")
    assert run(path, "--revoke", "lead",
               "--write") == manage_access.EXIT_OK
    assert "lead" not in stored(path)["users"]
    assert access.resolve_scope("lead", stored(path)).kind == access.NONE


def test_revoking_someone_who_has_no_entry_is_nothing_to_do(path):
    run(path, "--assign", "a", "--role", "MAIN_ADMIN", "--write")
    assert run(path, "--revoke", "b",
               "--write") == manage_access.EXIT_NOTHING_TO_DO


def test_assigning_twice_replaces_rather_than_merges(path):
    run(path, "--assign", "u", "--role", "DEPARTMENT_HEAD",
        "--departments", "ebay", "--write")
    run(path, "--assign", "u", "--role", "TEAM_LEADER",
        "--teams", "team19", "--write")
    entry = stored(path)["users"]["u"]
    assert entry == {"role": "TEAM_LEADER", "teams": ["team19"]}
    assert "departments" not in entry, (
        "a left-over departments list would be read with the new role and "
        "the two would disagree")


# --- it refuses what the application would deny -----------------------

@pytest.mark.parametrize("argv,reason", [
    (("--assign", "u", "--role", "TEAM_LEADER", "--teams", "ebay"),
     "a department is not a team"),
    (("--assign", "u", "--role", "TEAM_LEADER", "--teams", "team99"),
     "no such team"),
    (("--assign", "u", "--role", "TEAM_LEADER"),
     "a leader with no team grants nothing"),
    (("--assign", "u", "--role", "DEPARTMENT_HEAD", "--departments", "nope"),
     "no such department"),
    (("--assign", "u", "--role", "DEPARTMENT_HEAD"),
     "a head with no department grants nothing"),
    (("--assign", "u", "--role", "MAIN_ADMIN", "--departments", "ebay"),
     "a limit that would not be applied"),
    (("--assign", "u", "--role", "MAIN_ADMIN", "--teams", "team18"),
     "a limit that would not be applied"),
])
def test_an_assignment_the_app_would_deny_is_refused(path, argv, reason):
    assert run(path, *argv) == manage_access.EXIT_SETUP, reason
    assert not path.exists(), f"refused but still written: {reason}"


def test_an_unknown_role_is_refused(path):
    """argparse rejects it before the tool runs, which is the point: the
    three roles are the only choices the interface offers."""
    with pytest.raises(SystemExit):
        run(path, "--assign", "u", "--role", "SUPERVISOR")


def test_assign_without_a_role_is_refused(path):
    assert run(path, "--assign", "u") == manage_access.EXIT_SETUP


def test_assign_and_revoke_together_are_refused(path):
    assert run(path, "--assign", "a", "--role", "MAIN_ADMIN",
               "--revoke", "b") == manage_access.EXIT_SETUP


@pytest.mark.parametrize("text", ["not json", "[]", '"a string"',
                                  '{"users": "not an object"}'])
def test_an_unreadable_file_is_refused_rather_than_overwritten(path, text):
    path.write_text(text, encoding="utf-8")
    assert run(path, "--assign", "u", "--role", "MAIN_ADMIN",
               "--write") == manage_access.EXIT_SETUP
    assert path.read_text(encoding="utf-8") == text, (
        "a malformed access file must not be replaced by a tool that "
        "could not read what it held - those entries are someone's access")


# --- it reports honestly ----------------------------------------------

def test_an_entry_that_grants_nothing_is_called_out(path, capsys):
    path.write_text(json.dumps({"users": {
        "typo": {"role": "DEPARTMENT_HEAD", "departments": ["ebya"]},
        "boss": {"role": "MAIN_ADMIN"},
    }}), encoding="utf-8")
    rc = run(path, "--check")
    out = capsys.readouterr().out
    assert rc == manage_access.EXIT_NOTHING_TO_DO
    assert "grant NOTHING" in out
    assert "typo" in out


def test_a_file_with_no_main_admin_says_so(path, capsys):
    run(path, "--assign", "lead", "--role", "TEAM_LEADER",
        "--teams", "team23", "--write")
    rc = run(path, "--check")
    assert rc == manage_access.EXIT_NOTHING_TO_DO
    assert "No entry is a MAIN_ADMIN" in capsys.readouterr().out


def test_check_lists_what_each_entry_actually_resolves_to(path, capsys):
    run(path, "--assign", "boss", "--role", "MAIN_ADMIN", "--write")
    run(path, "--assign", "lead", "--role", "TEAM_LEADER",
        "--teams", "team22", "--write")
    assert run(path, "--check") == manage_access.EXIT_OK
    out = capsys.readouterr().out
    assert "MAIN_ADMIN" in out and "TEAM_LEADER" in out
    assert "team22" in out


def test_check_names_the_departments_and_teams_that_can_be_assigned(path,
                                                                    capsys):
    run(path, "--assign", "boss", "--role", "MAIN_ADMIN", "--write")
    run(path, "--check")
    out = capsys.readouterr().out
    for slug in (d.slug for d in contracts.DEPARTMENTS):
        assert slug in out
    for key in access.ph_team_keys():
        assert key in out


def test_a_legacy_self_entry_is_shown_as_not_one_of_the_three_roles(path,
                                                                    capsys):
    path.write_text(json.dumps({"users": {
        "boss": {"role": "MAIN_ADMIN"},
        "old": {"scope": "SELF", "departments": ["ph-utharsika"],
                "staff_id": "85"},
    }}), encoding="utf-8")
    run(path, "--check")
    out = capsys.readouterr().out
    assert "not one of the three roles" in out


def test_writing_says_the_deployment_reads_the_variable_not_the_file(path,
                                                                     capsys):
    """An admin who edits the file and expects production to change would
    be left wondering why nothing happened."""
    run(path, "--assign", "u", "--role", "MAIN_ADMIN", "--write")
    assert "DEPARTMENT_EOD_ACCESS_JSON" in capsys.readouterr().out


def test_the_tool_offers_exactly_the_three_roles(capsys):
    with pytest.raises(SystemExit):
        manage_access.main(["--help"])
    out = capsys.readouterr().out
    for role in access.ROLES:
        assert role in out
    for ruled_out in ("EMPLOYEE", "SUPERVISOR", "QA_VALIDATOR"):
        assert ruled_out not in out
