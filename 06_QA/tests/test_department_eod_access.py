"""Default deny, and a blank field must never widen anyone's access.

The expensive failure in an access model is not a refusal - someone
complains and it gets fixed the same hour. It is a silent widening: a
missing field, an unknown slug or a typo'd scope that resolves to *more*
than intended and nobody notices. Every test here pushes a malformed entry
at `resolve_scope` and asserts it resolves **downwards**.
"""

import pytest

from department_eod import access, contracts

ALL_SLUGS = tuple(d.slug for d in contracts.DEPARTMENTS)


def cfg(**users):
    return {"users": dict(users)}


# --- default deny -----------------------------------------------------------

def test_a_user_with_no_entry_sees_nothing():
    scope = access.resolve_scope("nobody", cfg())

    assert scope.kind == access.NONE
    assert scope.departments == ()
    assert not scope.allows_anything
    assert "default is deny" in scope.reason
    assert all(not scope.may_open(s) for s in ALL_SLUGS)


@pytest.mark.parametrize("config", [None, {}, {"users": None}, {"users": {}}])
def test_a_missing_or_empty_config_denies_rather_than_opens(config):
    scope = access.resolve_scope("someone", config)

    assert scope.kind == access.NONE


@pytest.mark.parametrize("entry", [
    {},                                        # no scope named
    {"scope": "ADMIN"},                        # not a scope this build knows
    {"scope": "NONE"},                         # explicit no-access
    {"scope": None},
    {"scope": "DEPARTMENT"},                   # no departments listed
    {"scope": "DEPARTMENT", "departments": []},
    {"scope": "DEPARTMENT", "departments": "ebay"},   # string, not a list
    {"scope": "DEPARTMENT", "departments": ["finance"]},  # unknown slug only
])
def test_a_malformed_entry_resolves_to_no_access(entry):
    scope = access.resolve_scope("u", cfg(u=entry))

    assert scope.kind == access.NONE, entry
    assert scope.departments == ()


def test_a_self_entry_without_a_staff_id_denies_instead_of_widening():
    """The one that matters most.

    Treating SELF-with-no-staff_id as department-wide would hand an employee
    their colleagues' rows because a field was left blank.
    """
    scope = access.resolve_scope(
        "u", cfg(u={"scope": "SELF", "departments": ["ebay"]}))

    assert scope.kind == access.NONE
    assert "no staff_id" in scope.reason


# --- the scopes that do work ------------------------------------------------

def test_department_scope_opens_only_the_named_departments():
    scope = access.resolve_scope(
        "lead", cfg(lead={"scope": "DEPARTMENT",
                          "departments": ["ebay", "amazon-ah"]}))

    assert scope.kind == access.DEPARTMENT
    assert scope.may_open("ebay")
    assert scope.may_open("amazon-ah")
    assert not scope.may_open("graphic-designing")
    assert not scope.may_open("ph-utharsika")


def test_an_unknown_slug_is_dropped_without_taking_the_valid_ones_with_it():
    scope = access.resolve_scope(
        "lead", cfg(lead={"scope": "DEPARTMENT",
                          "departments": ["ebay", "finance"]}))

    assert scope.departments == ("ebay",)
    assert not scope.may_open("finance")


def test_all_scope_opens_every_department_in_the_registry():
    scope = access.resolve_scope("mgmt", cfg(mgmt={"scope": "ALL"}))

    assert scope.kind == access.ALL
    assert set(scope.departments) == set(ALL_SLUGS)


def test_a_superuser_is_declared_at_the_call_site_not_in_the_file():
    scope = access.resolve_scope("admin", cfg(), is_superuser=True)

    assert scope.kind == access.ALL
    assert "superuser" in scope.reason


# --- row narrowing ----------------------------------------------------------

class Row:
    def __init__(self, staff_id):
        self.staff_id = staff_id


ROWS = (Row("S1"), Row("S2"), Row("S3"))


def test_self_scope_returns_only_that_persons_row():
    scope = access.resolve_scope(
        "e", cfg(e={"scope": "SELF", "departments": ["ebay"],
                    "staff_id": "S2"}))

    assert [r.staff_id for r in access.filter_rows(scope, ROWS)] == ["S2"]


def test_self_scope_matches_a_staff_id_given_as_a_number():
    scope = access.resolve_scope(
        "e", cfg(e={"scope": "SELF", "departments": ["ebay"], "staff_id": 2}))

    assert [r.staff_id for r in access.filter_rows(scope, (Row(2), Row(3)))] \
        == [2]


def test_department_and_all_scopes_do_not_narrow_rows():
    for entry in ({"scope": "DEPARTMENT", "departments": ["ebay"]},
                  {"scope": "ALL"}):
        scope = access.resolve_scope("u", cfg(u=entry))
        assert len(access.filter_rows(scope, ROWS)) == 3


def test_no_access_returns_no_rows_even_if_rows_are_handed_in():
    scope = access.resolve_scope("nobody", cfg())

    assert access.filter_rows(scope, ROWS) == ()


# --- navigation -------------------------------------------------------------

def test_the_navigation_shows_only_what_the_user_may_open():
    scope = access.resolve_scope(
        "lead", cfg(lead={"scope": "DEPARTMENT", "departments": ["ebay"]}))

    assert [d.slug for d in access.visible_departments(scope)] == ["ebay"]


def test_the_navigation_is_empty_for_a_denied_user():
    scope = access.resolve_scope("nobody", cfg())

    assert access.visible_departments(scope) == ()


def test_the_navigation_keeps_registry_order():
    scope = access.resolve_scope("mgmt", cfg(mgmt={"scope": "ALL"}))

    # Registry order, minus the departments that have not started.
    # `visible` is not an access decision: it says a tab would be
    # empty because the team has not begun, which is a different
    # statement from 'not yours'.
    expected = [d.slug for d in contracts.DEPARTMENTS if d.visible]
    assert [d.slug for d in access.visible_departments(scope)] == expected
    assert 'graphic-designing' not in expected


# --- the shipped template ---------------------------------------------------

REPO = __import__("pathlib").Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "config" / "department_eod_access.example.json"


def test_the_example_access_file_is_valid_and_loadable():
    cfg = access.load_config(EXAMPLE)

    assert cfg, "the template must parse"
    assert set(cfg["users"]) == {"example-main-admin",
                                 "example-department-head",
                                 "example-ph-department-head",
                                 "example-team-leader",
                                 "example-team-leader-two-teams",
                                 "example-legacy-employee"}


def test_the_example_access_file_names_no_real_person():
    """It is tracked in git, so it must name nobody. House rule."""
    text = EXAMPLE.read_text(encoding="utf-8")

    assert all(name.startswith("example-") for name in
               access.load_config(EXAMPLE)["users"])
    assert "@" not in text, "no email address belongs in a tracked file"


def test_the_example_access_file_names_no_permission_yet():
    assert access.load_config(EXAMPLE).get("permission") is None


def test_the_real_access_file_is_git_ignored():
    """If this is ever committed it publishes usernames and staff ids."""
    ignore = (REPO / ".gitignore").read_text(encoding="utf-8")

    assert "config/department_eod_access.json" in ignore


def test_the_examples_three_roles_resolve_as_documented():
    """The three the requester approved on 2026-12-10, as the template
    shows them. A template whose own examples do not resolve is worse
    than none: it is read as the reference for how to write an entry."""
    cfg = access.load_config(EXAMPLE)

    admin = access.resolve_scope("example-main-admin", cfg)
    assert admin.kind == access.ALL
    assert admin.role == access.MAIN_ADMIN

    head = access.resolve_scope("example-department-head", cfg)
    assert head.role == access.DEPARTMENT_HEAD
    assert head.departments == ("ebay",)
    assert head.teams == (), "eBay has no team registry, so no team pages"

    ph_head = access.resolve_scope("example-ph-department-head", cfg)
    assert ph_head.role == access.DEPARTMENT_HEAD
    assert len(ph_head.teams) == 5, "a PH head holds all five PH teams"

    lead = access.resolve_scope("example-team-leader", cfg)
    assert lead.role == access.TEAM_LEADER
    assert lead.teams == ("team23",)
    assert lead.departments == (), (
        "a team leader holds no department page - see resolve_scope")

    two = access.resolve_scope("example-team-leader-two-teams", cfg)
    assert set(two.teams) == {"team19", "team20"}


def test_the_templates_legacy_example_is_not_shown_as_one_of_the_roles():
    """`SELF` predates the three-role decision and grants less than any
    of them. The template keeps an example of it because the live file
    uses it, and must not present it as a fourth role."""
    cfg = access.load_config(EXAMPLE)
    old = access.resolve_scope("example-legacy-employee", cfg)

    assert old.kind == access.SELF
    assert old.staff_id == "000"
    assert old.role == ""
    assert old.teams == (), (
        "staff_id 000 is in no approved roster, so no team is reachable")
