"""The three roles as the SERVER enforces them, not as a template draws them.

A correct access model that some view forgets to ask is the whole of the
vulnerability, so every test here goes through a real Django view with a
real request and asserts on what the view does - raises, or renders - and
never on `resolve_scope` alone. `test_access_roles.py` is the model; this
is the enforcement.

The specific thing being pinned: **no role may reach another team's or
another department's data by editing a URL, a query parameter or a form
field.** Before this work `views.ph_workspace` resolved its team with
`workspace.team_for(request.GET.get("team"))`, which honours whatever the
parameter says, so every signed-in reader could page through all five PH
teams' workbooks one query string at a time. The module's own comment
recorded the gap: "the access model has no per-TEAM granularity today".

`settings.configure` is not called here. `test_department_eod_views.py`
owns the single call for the whole suite, and a second one in a module
that happens to sort earlier wins the process and breaks thirty tests in
the first - which is exactly what happened once. Importing it is how this
file gets a configured Django without becoming a second owner of it.
"""

import sys
from pathlib import Path

import pytest
from django.conf import settings

TESTS = Path(__file__).resolve().parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

if not settings.configured:            # pragma: no cover - ordering only
    import test_department_eod_views   # noqa: F401

from django.core.exceptions import PermissionDenied                # noqa: E402
from django.http import Http404                                    # noqa: E402
from django.test import RequestFactory                             # noqa: E402

from test_department_eod_views import User                         # noqa: E402

from department_eod import access, contracts, ph_sheet, ph_teams, views  # noqa: E402

RF = RequestFactory()

ADMIN = "an-admin"
PH_HEAD = "a-ph-head"
EBAY_HEAD = "an-ebay-head"
LEAD_23 = "a-team-23-lead"
LEAD_19 = "a-team-19-lead"
NOBODY = "a-stranger"

CONFIG = {"users": {
    ADMIN: {"role": "MAIN_ADMIN"},
    PH_HEAD: {"role": "DEPARTMENT_HEAD", "departments": ["ph-utharsika"]},
    EBAY_HEAD: {"role": "DEPARTMENT_HEAD", "departments": ["ebay"]},
    LEAD_23: {"role": "TEAM_LEADER", "teams": ["team23"]},
    LEAD_19: {"role": "TEAM_LEADER", "teams": ["team19"]},
}}


@pytest.fixture(autouse=True)
def _rbac(monkeypatch):
    """The access file, and a clean roster cache.

    `all_teams` is `lru_cache(maxsize=1)`; a roster resolved here would
    otherwise leak into every later test in the session.
    """
    ph_teams.all_teams.cache_clear()
    monkeypatch.setattr(views.access, "load_config", lambda *a, **k: CONFIG)
    yield
    ph_teams.all_teams.cache_clear()


@pytest.fixture
def no_sheet(monkeypatch):
    """A source that answers "unavailable", so a page renders without
    touching Google. The page is required to say so rather than show a
    reassuring zero, which is what makes it safe to render here."""
    monkeypatch.setattr(
        views.ph_sheet, "cached",
        lambda *a, **k: ph_sheet.Reading(ph_sheet.UNAVAILABLE,
                                         error="not read in this test"))


def workspace(username, **params):
    request = RF.get("/department-eod/ph/", params)
    request.user = User(username)
    return views.ph_workspace(request)


def add_task(username, method="get", **params):
    url = "/department-eod/ph/add-task/"
    request = (RF.post(url, params) if method == "post"
               else RF.get(url, params))
    request.user = User(username)
    return views.ph_add_task(request)


def department_page(username, slug):
    request = RF.get(f"/department-eod/{slug}/")
    request.user = User(username)
    return views.department(request, slug)


# --- the hole this work closed ----------------------------------------

def test_a_team_leader_cannot_read_another_team_by_changing_the_url():
    """The whole point. `?team=18` from the leader of team 23."""
    with pytest.raises(Http404):
        workspace(LEAD_23, team="18")


@pytest.mark.parametrize("other", ["18", "19", "20", "22",
                                   "team18", "team19", "team20", "team22"])
def test_no_spelling_of_another_team_gets_through(other):
    """`workspace.team_for` accepts an id or a slug, so both spellings
    are ways in and both are checked."""
    with pytest.raises(Http404):
        workspace(LEAD_23, team=other)


def test_a_department_head_outside_ph_cannot_reach_any_ph_team():
    for key in ("18", "19", "20", "22", "23", "team18", "team23"):
        with pytest.raises(Http404):
            workspace(EBAY_HEAD, team=key)


def test_an_unauthorised_team_answers_exactly_as_a_nonexistent_one():
    """A 403 on `?team=23` confirms that team 23 exists and has a
    workbook, which is the first thing worth learning if you are trying
    the parameter at all. Both answers must be the same answer."""
    with pytest.raises(Http404) as unauthorised:
        workspace(LEAD_19, team="23")
    with pytest.raises(Http404) as nonexistent:
        workspace(LEAD_19, team="99")
    assert type(unauthorised.value) is type(nonexistent.value)


def test_a_nonsense_team_does_not_fall_back_to_someone_elses_workbook():
    """`workspace.team_for` answers an unrecognised value with the
    registry's DEFAULT team - team 18 - and a note. Unchecked, that error
    path hands team 18's workbook to anyone who types rubbish."""
    with pytest.raises(Http404):
        workspace(LEAD_23, team="../../team18")
    with pytest.raises(Http404):
        workspace(LEAD_23, team="not-a-team-at-all")

    # An EMPTY value is not a wrong team, it is no team named at all, so
    # it takes the default path and the eBay head is told plainly that
    # they hold no PH team. Two different refusals on purpose: a 404
    # declines to confirm that a named team exists, while a reader who
    # holds nothing is owed the reason. Both are refusals, and neither
    # hands over the registry's default team.
    with pytest.raises(PermissionDenied):
        workspace(EBAY_HEAD, team="")


def test_the_check_is_not_bypassed_by_an_empty_or_odd_parameter(no_sheet):
    """An empty `?team=` means "no team named", which must resolve to the
    user's OWN default, never to the registry's."""
    response = workspace(LEAD_23, team="")
    assert response.status_code == 200
    body = response.content.decode()
    assert "Jasmini" in body
    assert "Utharsika" not in body


# --- each role lands where it should ----------------------------------

def test_a_team_leader_with_no_team_parameter_lands_on_their_own_team(no_sheet):
    """Without a scope-aware default every user lands on team 18, so the
    leader of team 23 is refused on their own home page."""
    body = workspace(LEAD_23).content.decode()
    assert "Jasmini" in body
    assert "Utharsika" not in body


def test_a_ph_department_head_may_open_every_ph_team(no_sheet):
    for key in ("18", "19", "20", "22", "23"):
        assert workspace(PH_HEAD, team=key).status_code == 200


def test_a_main_admin_may_open_every_ph_team(no_sheet):
    for key in ("18", "19", "20", "22", "23"):
        assert workspace(ADMIN, team=key).status_code == 200


def test_a_user_with_no_entry_is_refused_the_workspace_with_a_reason():
    """A 404 here would read as a broken link and be reported as a bug.
    The page's existence is not the secret; the data is."""
    with pytest.raises(PermissionDenied) as refused:
        workspace(NOBODY)
    assert "any PH team" in str(refused.value)


# --- the department pages ---------------------------------------------

def test_a_team_leader_may_open_no_department_page():
    """Every department page is department-wide or narrowed to ONE team's
    roster: `ph-utharsika` shows team 18's five people. Giving it to the
    leader of team 23 would show them another team's rows."""
    for d in contracts.DEPARTMENTS:
        with pytest.raises(Http404):
            department_page(LEAD_23, d.slug)


def test_a_department_head_may_open_their_own_department_only():
    for d in contracts.DEPARTMENTS:
        if d.slug == "ebay":
            continue
        with pytest.raises(Http404):
            department_page(EBAY_HEAD, d.slug)


def test_the_four_named_departments_are_all_assignable_and_reachable():
    """PH, eBay, Amazon and Digital Marketing. Digital Marketing had no
    registry entry before this work, so no head could be given it - the
    assignment was accepted and then silently dropped as unknown."""
    for slug in ("ph-utharsika", "ebay", "amazon-ah", "digital-marketing"):
        head = access.resolve_scope(
            "h", {"users": {"h": {"role": "DEPARTMENT_HEAD",
                                  "departments": [slug]}}})
        assert head.may_open(slug), slug


# --- the write path ---------------------------------------------------

@pytest.fixture
def rules(monkeypatch):
    """The publisher's rules, present. Without this the view answers 404
    for everyone before it reaches a permission check, and a test that
    expected PermissionDenied would pass for the wrong reason."""
    monkeypatch.setattr(views.task_form, "rules_available", lambda: True)


def test_a_team_leader_may_not_create_a_task_even_in_their_own_team(rules):
    """The requester's wording for TEAM_LEADER is "view": their team
    members, tasks and EOD reports. Creating work for someone is not
    reading, and no approved rule grants it, so the conservative default
    stands and is reported as PROVISIONAL on the page."""
    with pytest.raises(PermissionDenied) as refused:
        add_task(LEAD_23, method="post", team="23")
    assert "not create tasks" in str(refused.value)


def test_a_team_leader_may_not_create_a_task_in_another_team(rules):
    """Refused at team resolution, before the write gate is even asked."""
    with pytest.raises(Http404):
        add_task(LEAD_23, method="post", team="18")


def test_a_department_head_outside_ph_may_not_write_to_a_ph_team(rules):
    with pytest.raises(Http404):
        add_task(EBAY_HEAD, method="post", team="18")


def test_the_form_field_is_not_a_way_round_the_url(rules):
    """The team is read from POST first, so the form field is its own
    attack surface and gets its own test."""
    request = RF.post("/department-eod/ph/add-task/", {"team": "18"})
    request.user = User(LEAD_23)
    with pytest.raises(Http404):
        views.ph_add_task(request)


def test_a_user_with_no_entry_may_not_write(rules):
    with pytest.raises((PermissionDenied, Http404)):
        add_task(NOBODY, method="post", team="23")


def test_only_the_two_wider_roles_may_write_and_team_leader_is_not_one():
    assert access.TEAM not in views.WRITE_SCOPES
    assert access.SELF not in views.WRITE_SCOPES
    assert set(views.WRITE_SCOPES) == {access.ALL, access.DEPARTMENT}


# --- the pages that used to show everybody everything -----------------

def test_the_group_overview_shows_only_the_groups_in_scope():
    """It used to render all eight to every signed-in user - names,
    roster sizes and readiness - with the scope used for the nav only."""
    body = views.group_overview(_request("/department-eod/groups/",
                                         LEAD_23)).content.decode()
    assert "Jasmini" in body
    for other in ("Utharsika", "Thuwaraga", "Renuha", "Jubista"):
        assert other not in body


def test_the_group_overview_says_how_many_it_is_hiding():
    """A short list must not be mistaken for the whole company."""
    body = views.group_overview(_request("/department-eod/groups/",
                                         LEAD_23)).content.decode()
    assert "not shown" in body


def test_the_group_overview_header_counts_only_what_is_shown():
    """A header reading "8 configured groups covering 24 people" above
    two rows reports the whole company's headcount to someone who may
    read one team of it."""
    from department_eod import groups
    lead = access.resolve_scope(LEAD_23, CONFIG)
    shown = tuple(g for g in groups.all_groups()
                  if access.may_open_group(lead, g.key))
    narrowed = groups.summary(shown)
    assert narrowed["groups"] == len(shown) == 1
    assert narrowed["people_configured"] <= groups.summary()[
        "people_configured"]


def test_a_main_admin_still_sees_every_group():
    body = views.group_overview(_request("/department-eod/groups/",
                                         ADMIN)).content.decode()
    for name in ("Utharsika", "Jasmini"):
        assert name in body


def test_the_schedule_monitor_shows_only_jobs_in_scope(monkeypatch):
    """It used to hand every signed-in user all 26 Windows jobs across
    every department: their names, their last run and their failures."""
    from department_eod import schedules

    snapshot = schedules.Snapshot(jobs=(
        schedules.Job(name="Team23_Thing", state=schedules.OK,
                      reason="", group="team23"),
        schedules.Job(name="Team18_Thing", state=schedules.OK,
                      reason="", group="team18"),
        schedules.Job(name="DM_Thing", state=schedules.OK,
                      reason="", group="dm"),
        schedules.Job(name="Unplaceable", state=schedules.OK,
                      reason="", group=""),
    ), taken_at="2026-12-10T06:00:00", host="SL02", age_seconds=10)
    monkeypatch.setattr(views.schedules, "load", lambda *a, **k: snapshot)

    body = views.schedule_monitor(
        _request("/department-eod/schedules/", LEAD_23)).content.decode()
    assert "Team23_Thing" in body
    for hidden in ("Team18_Thing", "DM_Thing", "Unplaceable"):
        assert hidden not in body
    assert "not shown" in body

    admin_body = views.schedule_monitor(
        _request("/department-eod/schedules/", ADMIN)).content.decode()
    for name in ("Team23_Thing", "Team18_Thing", "DM_Thing", "Unplaceable"):
        assert name in admin_body


def test_the_schedule_counts_narrow_with_the_jobs(monkeypatch):
    """`Snapshot` derives its counts, `not_covered` and
    `needing_attention` from `jobs`, so a page that narrowed only the
    table would still publish company-wide totals above it."""
    from dataclasses import replace
    from department_eod import schedules

    full = schedules.Snapshot(jobs=(
        schedules.Job(name="a", state=schedules.OK, reason="", group="team23"),
        schedules.Job(name="b", state=schedules.FAILED, reason="",
                      group="team18"),
    ), taken_at="x", age_seconds=1)
    assert full.counts()["total"] == 2
    narrowed = replace(full, jobs=full.jobs[:1])
    assert narrowed.counts()["total"] == 1
    assert narrowed.counts()[schedules.FAILED] == 0


# --- the switcher, and server-side-ness -------------------------------

def test_the_team_switcher_offers_only_authorised_teams(no_sheet):
    """Cosmetic - the server refuses an unauthorised `?team=` whatever is
    drawn - but a switcher offering four teams that answer 404 is its own
    bug report."""
    body = workspace(LEAD_23).content.decode()
    assert body.count("?team=team18") == 0
    assert "?team=team23" in body or "Jasmini" in body


def test_enforcement_does_not_depend_on_the_template():
    """The view raises before anything is rendered. A template that
    forgot a condition would otherwise be the only thing standing between
    a leader and another team's figures."""
    import inspect
    body = inspect.getsource(views._team_for)
    assert "Http404" in body
    assert "may_open_team" in body

    for name in ("ph_workspace", "ph_add_task"):
        src = inspect.getsource(getattr(views, name))
        assert "_team_for" in src, name
        assert "workspace.team_for(" not in src, (
            f"{name} resolves a team without the scope check")


def test_both_ph_views_check_the_team_and_neither_resolves_it_any_other_way():
    """One resolver, two call sites. The read path and the write path must
    not be able to disagree about who may touch a team."""
    import inspect
    module = inspect.getsource(views)
    assert module.count("workspace.team_for(") == 1, (
        "team_for should be reached only from views._team_for")


def test_the_scope_is_read_from_the_request_user_not_a_parameter():
    """A role in a query string would be the whole vulnerability."""
    import inspect
    src = inspect.getsource(views._scope)
    assert "request.user" in src
    for forbidden in ("GET", "POST", "role=", "scope="):
        assert forbidden not in src


def _request(url, username):
    request = RF.get(url)
    request.user = User(username)
    return request
