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


# --- auditing a LIVE configuration without exposing anybody -----------
#
# The production configuration is an environment variable that names
# people. These pin that an audit of it can be reported safely, because
# the first version of --redact leaked every denied user's name through
# the resolver's own reason text and the leak was found by running it.

def test_redacting_replaces_every_username_including_in_a_deny_reason(
        monkeypatch, capsys, path):
    names = ["alice-mgmt", "bob-ebay", "carol-typo", "dave-self"]
    monkeypatch.setenv("DEPARTMENT_EOD_ACCESS_JSON", json.dumps({"users": {
        names[0]: {"scope": "ALL"},
        names[1]: {"role": "DEPARTMENT_HEAD", "departments": ["ebay"]},
        names[2]: {"role": "DEPARTMENT_HEAD", "departments": ["nope"]},
        names[3]: {"scope": "SELF", "departments": ["ph-utharsika"],
                   "staff_id": "85"},
    }}))
    monkeypatch.delenv("PH_USERS", raising=False)

    manage_access.main(["--from-env", "--check", "--redact"])
    out = capsys.readouterr().out

    for name in names:
        assert name not in out, (
            f"{name} survived redaction - the resolver's reason text "
            f"quotes the username, so a pseudonymised label is not "
            f"enough on its own")
    for name in names:
        assert manage_access.pseudonym(name) in out


def test_a_pseudonym_is_stable_and_distinct():
    assert manage_access.pseudonym("a") == manage_access.pseudonym("a")
    assert manage_access.pseudonym("a") != manage_access.pseudonym("b")
    assert manage_access.pseudonym("a").startswith("user-")


def test_without_redact_the_real_names_are_shown(monkeypatch, capsys):
    monkeypatch.setenv("DEPARTMENT_EOD_ACCESS_JSON",
                       json.dumps({"users": {"zoe": {"scope": "ALL"}}}))
    monkeypatch.delenv("PH_USERS", raising=False)
    manage_access.main(["--from-env", "--check"])
    assert "zoe" in capsys.readouterr().out


def test_an_unset_variable_is_reported_not_treated_as_a_clean_audit(
        monkeypatch, capsys):
    monkeypatch.delenv("DEPARTMENT_EOD_ACCESS_JSON", raising=False)
    assert manage_access.main(
        ["--from-env", "--check"]) == manage_access.EXIT_SETUP
    assert "not set" in capsys.readouterr().out


def test_unreadable_live_json_says_it_means_default_deny(monkeypatch,
                                                         capsys):
    monkeypatch.setenv("DEPARTMENT_EOD_ACCESS_JSON", "{not json")
    assert manage_access.main(
        ["--from-env", "--check"]) == manage_access.EXIT_SETUP
    assert "DEFAULT DENY" in capsys.readouterr().out


def test_from_env_refuses_to_write_the_live_value_into_the_repo(monkeypatch,
                                                               capsys):
    """`--write` with no `--file` would drop a file naming people into the
    working tree, which is the one thing the variable exists to avoid."""
    monkeypatch.setenv("DEPARTMENT_EOD_ACCESS_JSON",
                       json.dumps({"users": {"u": {"scope": "ALL"}}}))
    assert manage_access.main(
        ["--from-env", "--migrate", "--write"]) == manage_access.EXIT_SETUP
    assert "REFUSING" in capsys.readouterr().out


# --- the Django superuser bypass, which an access audit must show -----

def test_a_django_superuser_is_reported_as_an_unaudited_main_admin(
        monkeypatch, capsys):
    """`resolve_scope(..., is_superuser=True)` is ALL whatever the access
    file says, so PH_USERS carries MAIN_ADMIN authority the access file
    never mentions. An audit reading only the file reports one main admin
    while production has two."""
    monkeypatch.setenv("DEPARTMENT_EOD_ACCESS_JSON",
                       json.dumps({"users": {"lead": {
                           "role": "TEAM_LEADER", "teams": ["team23"]}}}))
    monkeypatch.setenv("PH_USERS", json.dumps({
        "root": {"password": "x", "superuser": True},
        "helper": {"password": "x", "staff": True},
        "plain": {"password": "x"},
    }))
    manage_access.main(["--from-env", "--check", "--redact"])
    out = capsys.readouterr().out

    assert "DJANGO SUPERUSERS" in out
    assert manage_access.pseudonym("root") in out
    assert "unaudited MAIN_ADMIN" in out
    assert "/admin/" in out
    assert manage_access.pseudonym("helper") in out
    assert "root" not in out and "helper" not in out


def test_superusers_from_env_separates_superuser_from_staff(monkeypatch):
    monkeypatch.setenv("PH_USERS", json.dumps({
        "a": {"superuser": True}, "b": {"staff": True},
        "c": {"superuser": True, "staff": True}, "d": {},
    }))
    supers, staff, _note = manage_access.superusers_from_env()
    assert supers == ("a", "c")
    assert staff == ("b",), "a superuser is not also listed as mere staff"


@pytest.mark.parametrize("raw", [None, "", "not json", "[]", '"x"'])
def test_unreadable_ph_users_is_reported_not_assumed_empty(monkeypatch, raw):
    if raw is None:
        monkeypatch.delenv("PH_USERS", raising=False)
    else:
        monkeypatch.setenv("PH_USERS", raw)
    supers, staff, note = manage_access.superusers_from_env()
    assert supers == () and staff == ()
    assert note, "an audit must say why it found nothing"


def test_check_says_so_when_nobody_can_reach_everything(monkeypatch, capsys):
    monkeypatch.setenv("DEPARTMENT_EOD_ACCESS_JSON",
                       json.dumps({"users": {"lead": {
                           "role": "TEAM_LEADER", "teams": ["team23"]}}}))
    monkeypatch.delenv("PH_USERS", raising=False)
    assert manage_access.main(
        ["--from-env", "--check"]) == manage_access.EXIT_NOTHING_TO_DO
    assert "No entry is a MAIN_ADMIN" in capsys.readouterr().out


def test_a_superuser_satisfies_the_main_admin_check(monkeypatch, capsys):
    monkeypatch.setenv("DEPARTMENT_EOD_ACCESS_JSON",
                       json.dumps({"users": {"lead": {
                           "role": "TEAM_LEADER", "teams": ["team23"]}}}))
    monkeypatch.setenv("PH_USERS", json.dumps({"root": {"superuser": True}}))
    manage_access.main(["--from-env", "--check"])
    assert "No entry is a MAIN_ADMIN" not in capsys.readouterr().out


# --- the migration: it changes spelling, never access -----------------

LEGACY = {"users": {
    "mgmt": {"scope": "ALL"},
    "ebay-head": {"scope": "DEPARTMENT", "departments": ["ebay"]},
    "ph-head": {"scope": "DEPARTMENT", "departments": ["ph-utharsika"]},
    "employee": {"scope": "SELF", "departments": ["ph-utharsika"],
                 "staff_id": "85"},
    "typo": {"scope": "DEPARTMENT", "departments": ["ebya"]},
    "already": {"role": "TEAM_LEADER", "teams": ["team23"]},
}}


def test_the_migration_maps_the_two_old_scopes_onto_their_roles(path):
    path.write_text(json.dumps(LEGACY), encoding="utf-8")
    assert run(path, "--migrate", "--write") == manage_access.EXIT_OK
    users = stored(path)["users"]

    assert users["mgmt"] == {"role": "MAIN_ADMIN"}
    assert users["ebay-head"] == {"role": "DEPARTMENT_HEAD",
                                  "departments": ["ebay"]}
    assert "scope" not in users["mgmt"]
    assert "scope" not in users["ebay-head"]


def test_the_migration_changes_nobodys_access(path):
    """The guarantee that makes it safe to run against production."""
    path.write_text(json.dumps(LEGACY), encoding="utf-8")
    before = {u: manage_access.effective(u, LEGACY)
              for u in LEGACY["users"]}
    run(path, "--migrate", "--write")
    after = {u: manage_access.effective(u, stored(path))
             for u in LEGACY["users"]}
    assert before == after


def test_the_migration_leaves_self_alone_and_says_why(path, capsys):
    """Nothing to migrate it to: TEAM_LEADER would widen one person's own
    rows to a whole team, and deleting it would lock the holder out."""
    path.write_text(json.dumps(LEGACY), encoding="utf-8")
    run(path, "--migrate", "--write")
    assert stored(path)["users"]["employee"] == LEGACY["users"]["employee"]
    out = capsys.readouterr().out
    assert "SELF" in out and "requester's decision" in out


def test_the_migration_leaves_an_entry_that_already_has_a_role(path):
    path.write_text(json.dumps(LEGACY), encoding="utf-8")
    run(path, "--migrate", "--write")
    assert stored(path)["users"]["already"] == LEGACY["users"]["already"]


def test_the_migration_preserves_an_entry_that_grants_nothing(path):
    """A typo keeps granting nothing. Preserving access means preserving
    the absence of it, not quietly repairing a slug nobody approved."""
    path.write_text(json.dumps(LEGACY), encoding="utf-8")
    run(path, "--migrate", "--write")
    cfg = stored(path)
    assert access.resolve_scope("typo", cfg).kind == access.NONE


def test_the_migration_is_a_dry_run_by_default(path):
    path.write_text(json.dumps(LEGACY), encoding="utf-8")
    before = path.read_text(encoding="utf-8")
    assert run(path, "--migrate") == manage_access.EXIT_NOTHING_TO_DO
    assert path.read_text(encoding="utf-8") == before


def test_a_migration_with_nothing_to_move_is_nothing_to_do(path, capsys):
    path.write_text(json.dumps({"users": {
        "a": {"role": "MAIN_ADMIN"}}}), encoding="utf-8")
    assert run(path, "--migrate") == manage_access.EXIT_NOTHING_TO_DO
    assert "Nothing to move" in capsys.readouterr().out


def test_the_whole_migration_is_refused_if_one_entry_would_change(path,
                                                                  capsys,
                                                                  monkeypatch):
    """All or nothing. A half-applied access migration is the state
    nobody can reason about.

    The wrong mapping used here is a WIDENING - DEPARTMENT onto
    MAIN_ADMIN - because that is the mistake worth catching: it would
    hand two department heads every department, and it would not fail
    anywhere else. SELF cannot be used to provoke this: `migrate` guards
    it explicitly before the mapping is consulted."""
    path.write_text(json.dumps(LEGACY), encoding="utf-8")
    monkeypatch.setitem(manage_access.SCOPE_ROLE_MIGRATION,
                        access.DEPARTMENT, access.MAIN_ADMIN)
    assert run(path, "--migrate", "--write") == manage_access.EXIT_FAILED
    out = capsys.readouterr().out
    assert "REFUSING the whole migration" in out
    assert json.loads(path.read_text(encoding="utf-8")) == LEGACY


def test_the_refusal_redacts_the_name_it_names(path, monkeypatch, capsys):
    path.write_text(json.dumps(LEGACY), encoding="utf-8")
    monkeypatch.setitem(manage_access.SCOPE_ROLE_MIGRATION,
                        access.DEPARTMENT, access.MAIN_ADMIN)
    run(path, "--migrate", "--write", "--redact")
    out = capsys.readouterr().out
    assert "REFUSING the whole migration" in out
    for name in ("ebay-head", "ph-head"):
        assert name not in out
    assert any(manage_access.pseudonym(n) in out
               for n in ("ebay-head", "ph-head"))


def test_self_cannot_be_migrated_even_if_the_mapping_names_it(path,
                                                              monkeypatch):
    """The guard is in `migrate`, before the mapping is consulted, so a
    future edit to the table cannot quietly promote an employee to a
    team leader."""
    path.write_text(json.dumps(LEGACY), encoding="utf-8")
    monkeypatch.setitem(manage_access.SCOPE_ROLE_MIGRATION,
                        access.SELF, access.TEAM_LEADER)
    run(path, "--migrate", "--write")
    assert stored(path)["users"]["employee"] == LEGACY["users"]["employee"]
