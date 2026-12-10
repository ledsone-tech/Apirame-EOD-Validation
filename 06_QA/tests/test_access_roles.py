"""The three-role access model: MAIN_ADMIN, DEPARTMENT_HEAD, TEAM_LEADER.

The requester confirmed these three on 2026-12-10 and ruled out Employee,
QA Validator and Supervisor. These tests pin the three, pin that nothing
silently becomes a fourth, and pin the property that matters more than any
of them: **a role never widens by accident**. Every malformed, unknown,
contradictory or half-filled entry has a test here, and every one of them
asserts NONE rather than asserting "not ALL" - the difference being that
the second passes when a typo quietly turns a team leader into a
department head.

`access.py` is plain Python, so none of this needs Django, a database or a
request. The enforcement of these scopes in the views is a separate file,
`test_rbac_enforcement.py`, because a correct model applied by nobody is
the failure that this pair exists to make impossible to ship.
"""

import sys
from pathlib import Path

import pytest

BUILD = Path(__file__).resolve().parents[2] / "04_Build"
if str(BUILD) not in sys.path:
    sys.path.insert(0, str(BUILD))

from department_eod import access, contracts, ph_teams            # noqa: E402


@pytest.fixture(autouse=True)
def _no_cached_roster():
    """`all_teams` is `lru_cache(maxsize=1)`.

    A roster resolved inside one test is visible to every later one,
    including tests in other files that set the sheet configuration
    first. Learned the hard way: four unrelated render tests failed with
    nothing in the failure naming a cache.
    """
    ph_teams.all_teams.cache_clear()
    yield
    ph_teams.all_teams.cache_clear()


def cfg(**users):
    return {"users": dict(users)}


def scope_for(entry, username="u"):
    return access.resolve_scope(username, cfg(**{username: entry}))


# --- the three, and only the three ------------------------------------

def test_exactly_three_roles_are_offered():
    assert access.ROLES == (access.MAIN_ADMIN, access.DEPARTMENT_HEAD,
                            access.TEAM_LEADER)
    assert len(access.ROLES) == 3


def test_no_employee_qa_validator_or_supervisor_role_exists():
    """The requester ruled these three out by name."""
    for ruled_out in ("EMPLOYEE", "QA_VALIDATOR", "QA VALIDATOR",
                      "SUPERVISOR"):
        assert ruled_out not in access.ROLES
        assert access.resolve_scope(
            "u", cfg(u={"role": ruled_out})).kind == access.NONE


def test_every_role_maps_to_exactly_one_scope_and_back():
    assert set(access.ROLE_SCOPE) == set(access.ROLES)
    assert len(set(access.ROLE_SCOPE.values())) == 3
    for role in access.ROLES:
        assert access.SCOPE_ROLE[access.ROLE_SCOPE[role]] == role


def test_self_is_not_presented_as_one_of_the_roles():
    """It predates the decision and grants less. Naming it like a role on
    a page would misreport what was approved."""
    assert access.SELF not in access.ROLE_SCOPE.values()
    assert access.Scope(access.SELF, ("ebay",)).role == ""


# --- default deny ------------------------------------------------------

def test_a_user_with_no_entry_gets_nothing():
    s = access.resolve_scope("stranger", cfg())
    assert s.kind == access.NONE
    assert s.departments == () and s.teams == ()
    assert s.allows_anything is False


@pytest.mark.parametrize("config", [
    None, {}, {"users": None}, {"users": []}, {"users": "x"},
    {"nothing": {}},
])
def test_a_missing_or_malformed_config_grants_nothing(config):
    assert access.resolve_scope("u", config).kind == access.NONE


@pytest.mark.parametrize("entry", [
    None, [], "ALL", 7, True,
    {}, {"role": None, "scope": None},
    {"departments": ["ebay"]},                    # no role at all
    {"teams": ["team18"]},                        # no role at all
    {"role": "MAIN ADMIN"},                       # a space, not an underscore
    {"role": "main_admin"},                       # wrong case
    {"role": "DEPARTMENT_HEAD", "departments": "ebay"},   # not a list
    {"role": "DEPARTMENT_HEAD", "departments": []},
    {"role": "DEPARTMENT_HEAD", "departments": ["nope"]},
    {"role": "TEAM_LEADER", "teams": "team18"},           # not a list
    {"role": "TEAM_LEADER", "teams": []},
    {"role": "TEAM_LEADER", "teams": ["team99"]},
    {"role": "TEAM_LEADER", "teams": ["ebay"]},   # a department, not a team
    {"role": "TEAM_LEADER"},                      # no teams named
    {"scope": "NONE"},
    {"scope": "self"},
])
def test_every_unusable_entry_denies_rather_than_widening(entry):
    assert scope_for(entry).kind == access.NONE


# --- MAIN ADMIN --------------------------------------------------------

def test_main_admin_gets_every_department_and_every_team():
    s = scope_for({"role": "MAIN_ADMIN"})
    assert s.kind == access.ALL
    assert s.role == access.MAIN_ADMIN
    assert set(s.departments) == {d.slug for d in contracts.DEPARTMENTS}
    assert set(s.teams) == set(access.ph_team_keys())
    for d in contracts.DEPARTMENTS:
        assert s.may_open(d.slug)
    for key in access.ph_team_keys():
        assert s.may_open_team(key)


def test_a_django_superuser_gets_the_same_without_an_entry():
    s = access.resolve_scope("root", cfg(), is_superuser=True)
    assert s.kind == access.ALL
    assert set(s.teams) == set(access.ph_team_keys())


def test_main_admin_needs_no_departments_list():
    """Listing departments for MAIN_ADMIN must not be able to narrow it."""
    s = scope_for({"role": "MAIN_ADMIN", "departments": ["ebay"],
                   "teams": ["team18"]})
    assert set(s.departments) == {d.slug for d in contracts.DEPARTMENTS}
    assert set(s.teams) == set(access.ph_team_keys())


# --- DEPARTMENT HEAD ---------------------------------------------------

def test_a_department_head_gets_their_department_and_no_other():
    s = scope_for({"role": "DEPARTMENT_HEAD", "departments": ["ebay"]})
    assert s.kind == access.DEPARTMENT
    assert s.role == access.DEPARTMENT_HEAD
    assert s.departments == ("ebay",)
    assert s.may_open("ebay")
    for other in ("ph-utharsika", "amazon-ah", "digital-marketing",
                  "graphic-designing"):
        assert not s.may_open(other)


def test_a_ph_department_head_gets_all_five_ph_teams():
    s = scope_for({"role": "DEPARTMENT_HEAD",
                   "departments": ["ph-utharsika"]})
    assert set(s.teams) == set(access.ph_team_keys())
    assert len(s.teams) == 5


def test_a_department_head_outside_ph_gets_no_team_at_all():
    """Not a denial of their department - there are simply no team pages
    outside PH, and inventing one would be inventing a roster."""
    s = scope_for({"role": "DEPARTMENT_HEAD", "departments": ["ebay"]})
    assert s.teams == ()
    assert s.may_open("ebay") is True
    assert s.allows_anything is True
    for key in access.ph_team_keys():
        assert not s.may_open_team(key)
    assert access.covers_ph(s) is False


def test_a_department_head_of_several_departments_gets_each():
    s = scope_for({"role": "DEPARTMENT_HEAD",
                   "departments": ["ebay", "digital-marketing"]})
    assert set(s.departments) == {"ebay", "digital-marketing"}
    assert not s.may_open("ph-utharsika")


def test_an_unknown_department_is_dropped_not_honoured():
    s = scope_for({"role": "DEPARTMENT_HEAD",
                   "departments": ["ebay", "renamed-last-week"]})
    assert s.departments == ("ebay",)
    assert not s.may_open("renamed-last-week")


# --- TEAM LEADER -------------------------------------------------------

def test_a_team_leader_gets_their_team_and_no_other():
    s = scope_for({"role": "TEAM_LEADER", "teams": ["team23"]})
    assert s.kind == access.TEAM
    assert s.role == access.TEAM_LEADER
    assert s.teams == ("team23",)
    assert s.may_open_team("team23")
    for other in ("team18", "team19", "team20", "team22"):
        assert not s.may_open_team(other)


def test_a_team_leader_holds_no_department_page():
    """Deliberate, and the reason is in `resolve_scope`: every department
    page is department-wide or narrowed to ONE team's roster, so handing
    the PH department page to the leader of team 23 would show them team
    18's five people."""
    s = scope_for({"role": "TEAM_LEADER", "teams": ["team23"]})
    assert s.departments == ()
    for d in contracts.DEPARTMENTS:
        assert not s.may_open(d.slug)


def test_a_team_leader_still_counts_as_having_access():
    """`allows_anything` asked only about departments once. A team leader
    holds none, so a page that asks this first would have treated them as
    locked out entirely."""
    s = scope_for({"role": "TEAM_LEADER", "teams": ["team23"]})
    assert s.allows_anything is True
    assert access.covers_ph(s) is True


def test_a_team_leader_may_hold_more_than_one_team():
    s = scope_for({"role": "TEAM_LEADER", "teams": ["team19", "team20"]})
    assert set(s.teams) == {"team19", "team20"}
    assert not s.may_open_team("team18")


def test_an_unknown_team_is_dropped_and_a_leader_left_with_none_is_denied():
    s = scope_for({"role": "TEAM_LEADER", "teams": ["team23", "team99"]})
    assert s.teams == ("team23",)
    assert scope_for({"role": "TEAM_LEADER",
                      "teams": ["team99"]}).kind == access.NONE


def test_team_keys_come_from_the_registry_not_a_literal():
    """A sixth PH team must not be unreachable by every role because a
    second list of team names was never updated."""
    assert access.ph_team_keys() == tuple(
        f"team{n}" for n in ph_teams.PH_TEAM_IDS)
    assert set(access.ph_team_keys()) == {
        t.key for t in ph_teams.all_teams()}


# --- role and scope must not disagree ----------------------------------

def test_an_entry_whose_role_and_scope_disagree_grants_nothing():
    """Not the narrower of the two, and not the newer field: two answers
    about one person's access is a question for a human. Taking the
    narrower one would let a typo in the wider field pass unnoticed."""
    s = scope_for({"role": "TEAM_LEADER", "scope": "ALL",
                   "teams": ["team23"]})
    assert s.kind == access.NONE
    assert "do not agree" in s.reason


def test_an_entry_whose_role_and_scope_agree_is_honoured():
    s = scope_for({"role": "DEPARTMENT_HEAD", "scope": "DEPARTMENT",
                   "departments": ["ebay"]})
    assert s.kind == access.DEPARTMENT
    assert s.departments == ("ebay",)


def test_the_old_scope_spelling_still_works():
    """The live access file uses it. A redeploy must not lock anyone out."""
    assert scope_for({"scope": "ALL"}).kind == access.ALL
    assert scope_for({"scope": "DEPARTMENT",
                      "departments": ["ebay"]}).kind == access.DEPARTMENT


# --- SELF: legacy, and it must never escalate --------------------------

def test_self_sees_only_the_teams_whose_approved_roster_names_them():
    """A PH employee handed all five team keys could read four other
    teams' rosters and workbook titles from the page shell, before any
    row filter applies."""
    team18 = ph_teams.team(18)
    known = [str(s) for s in team18.expected_staff_ids]
    assert known, "team 18's roster is the one approved roster; test is moot"

    s = scope_for({"scope": "SELF", "departments": ["ph-utharsika"],
                   "staff_id": known[0]})
    assert s.kind == access.SELF
    assert s.teams == ("team18",)
    for other in ("team19", "team20", "team22", "team23"):
        assert not s.may_open_team(other)


def test_self_with_an_unrecognised_staff_id_reaches_no_team():
    s = scope_for({"scope": "SELF", "departments": ["ph-utharsika"],
                   "staff_id": "this-is-nobody"})
    assert s.kind == access.SELF
    assert s.teams == ()
    assert access.covers_ph(s) is False


def test_self_without_a_staff_id_is_denied_not_widened():
    s = scope_for({"scope": "SELF", "departments": ["ph-utharsika"]})
    assert s.kind == access.NONE


def test_a_team_with_no_established_roster_is_excluded_never_assumed():
    """`expected_staff_ids` is empty for every team but 18, and empty
    means *not established*, not *nobody*. A team whose roster is unknown
    must not match an arbitrary staff_id."""
    for team in ph_teams.all_teams():
        if team.expected_staff_ids:
            continue
        assert access.teams_for_staff(
            "85", ("ph-utharsika",)).count(team.key) == 0


# --- helpers used by the pages -----------------------------------------

def test_visible_teams_lists_only_what_the_scope_may_open():
    s = scope_for({"role": "TEAM_LEADER", "teams": ["team20"]})
    assert [t.key for t in access.visible_teams(s)] == ["team20"]

    head = scope_for({"role": "DEPARTMENT_HEAD",
                      "departments": ["ph-utharsika"]})
    assert len(access.visible_teams(head)) == 5

    assert access.visible_teams(access.Scope(access.NONE)) == ()


def test_the_default_team_is_the_users_own_not_the_registrys():
    """Without this the workspace lands everyone on team 18, so the
    leader of team 23 is refused on their own home page."""
    s = scope_for({"role": "TEAM_LEADER", "teams": ["team23"]})
    assert access.default_team_for(s).key == "team23"
    assert access.default_team_for(access.Scope(access.NONE)) is None


def test_filter_teams_drops_what_the_scope_may_not_open():
    s = scope_for({"role": "TEAM_LEADER", "teams": ["team22"]})
    assert access.filter_teams(s, access.ph_team_keys()) == ("team22",)


def test_teams_of_and_departments_of_are_inverses_for_ph():
    assert access.teams_of(("ph-utharsika",)) == access.ph_team_keys()
    assert access.departments_of(("team22",)) == ("ph-utharsika",)
    assert access.teams_of(("ebay",)) == ()
    assert access.departments_of(("team99",)) == ()


# --- the group vocabulary shared with the schedule monitor -------------

def test_a_group_is_opened_only_by_whoever_holds_its_team_or_department():
    admin = scope_for({"role": "MAIN_ADMIN"})
    ph = scope_for({"role": "DEPARTMENT_HEAD",
                    "departments": ["ph-utharsika"]})
    lead = scope_for({"role": "TEAM_LEADER", "teams": ["team23"]})
    ebay = scope_for({"role": "DEPARTMENT_HEAD", "departments": ["ebay"]})

    assert access.may_open_group(admin, "dm")
    assert access.may_open_group(ph, "team23")
    assert not access.may_open_group(ph, "dm")
    assert access.may_open_group(lead, "team23")
    assert not access.may_open_group(lead, "team18")
    assert not access.may_open_group(lead, "ebay")
    assert access.may_open_group(ebay, "ebay")
    assert not access.may_open_group(ebay, "team18")


def test_a_job_this_build_cannot_place_is_shown_to_the_main_admin_only():
    """`group_of` returns "" for a job name it matches to nothing. An
    unplaceable job is infrastructure-wide or misnamed; neither is a
    department head's to read."""
    assert access.may_open_group(scope_for({"role": "MAIN_ADMIN"}), "")
    for entry in ({"role": "DEPARTMENT_HEAD", "departments": ["ebay"]},
                  {"role": "TEAM_LEADER", "teams": ["team23"]}):
        assert not access.may_open_group(scope_for(entry), "")
    assert not access.may_open_group(scope_for({"role": "MAIN_ADMIN"}),
                                     "not-a-group")


def test_every_group_key_maps_to_a_team_or_a_real_department():
    """A group key mapped to a department slug that does not exist would
    be invisible to everyone, including the main admin, with nothing to
    say why."""
    from department_eod import groups
    slugs = {d.slug for d in contracts.DEPARTMENTS}
    for key, _filename in groups.PILOT_FILES:
        placed = (key in access.ph_team_keys()
                  or access.GROUP_DEPARTMENT.get(key) in slugs)
        assert placed, f"group '{key}' belongs to no known team or department"


# --- the department registry the brief names ---------------------------

def test_the_four_named_departments_can_all_be_assigned():
    """PH, eBay, Amazon and Digital Marketing. Digital Marketing had no
    entry before 2026-12-10, so no DEPARTMENT_HEAD could be given it."""
    for slug in ("ph-utharsika", "ebay", "amazon-ah", "digital-marketing"):
        s = scope_for({"role": "DEPARTMENT_HEAD", "departments": [slug]})
        assert s.kind == access.DEPARTMENT, slug
        assert s.may_open(slug), slug


def test_no_department_claims_a_confirmed_mapping_it_does_not_have():
    """Including the one added for this work."""
    for d in contracts.DEPARTMENTS:
        if d.mapping_status != contracts.CONFIRMED:
            assert d.mapping_note
            assert d.mapping_owed
