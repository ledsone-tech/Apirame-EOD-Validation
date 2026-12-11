"""The sidebar may only offer what the server would actually serve.

A nav built from its own list of departments is a second opinion about
access, and second opinions drift. These tests pin that it is built from
`access.visible_departments` / `access.visible_teams` - the same calls
the views make before serving - and that it fails closed.

Hiding a link is not the access control: the last test here types the
URL of a team the sidebar did not offer and expects the server to refuse
it anyway.
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "10_Deployment" / "render_standalone"))

import pytest                                                    # noqa: E402

sys.path.insert(0, str(ROOT / "06_QA" / "tests"))
import test_department_eod_views as host                          # noqa: E402

from department_eod import access, views                          # noqa: E402
from dashboard import nav                                        # noqa: E402


class _User:
    def __init__(self, username="someone", authenticated=True,
                 superuser=False):
        self._name = username
        self.is_authenticated = authenticated
        self.is_superuser = superuser

    def get_username(self):
        return self._name


class _Request:
    def __init__(self, user):
        self.user = user


def test_an_anonymous_request_is_offered_nothing():
    """The login page must not advertise the estate."""
    assert nav.sidebar(_Request(_User(authenticated=False))) == {}


def test_a_request_with_no_user_at_all_is_offered_nothing():
    class Bare:
        pass
    assert nav.sidebar(Bare()) == {}


def test_an_unresolvable_scope_offers_nothing_rather_than_everything(
        monkeypatch):
    """Fail closed. An error while working out who someone is must not
    end in a sidebar listing every team."""
    monkeypatch.setattr(access, "resolve_scope",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError))
    assert nav.sidebar(_Request(_User())) == {}


def test_the_teams_listed_are_exactly_the_teams_the_scope_may_open(
        monkeypatch):
    """Not a copy of the registry, and not a hand-kept list."""
    wanted = ("team18", "team22")
    monkeypatch.setattr(
        access, "visible_teams",
        lambda scope: tuple(t for t in _all_teams() if t.key in wanted))
    got = nav.sidebar(_Request(_User(superuser=True)))
    assert tuple(t.key for t in got["nav_teams"]) == wanted


def _all_teams():
    from department_eod import ph_teams
    return ph_teams.all_teams()


def test_a_leader_is_not_offered_another_leaders_team(monkeypatch):
    """The scope decides, so a TEAM_LEADER sees one entry."""
    only = _all_teams()[0]
    monkeypatch.setattr(access, "visible_teams", lambda scope: (only,))
    got = nav.sidebar(_Request(_User()))
    assert [t.key for t in got["nav_teams"]] == [only.key]
    assert len(got["nav_teams"]) < len(_all_teams())


def test_the_sidebar_calls_the_same_functions_the_views_authorise_with(
        monkeypatch):
    """If this ever stops being true the two can disagree, which is the
    failure the whole design is meant to make impossible."""
    called = []
    monkeypatch.setattr(access, "visible_teams",
                        lambda s: called.append("teams") or ())
    monkeypatch.setattr(access, "visible_departments",
                        lambda s: called.append("departments") or ())
    nav.sidebar(_Request(_User()))
    assert called == ["teams", "departments"] or \
           sorted(called) == ["departments", "teams"]


def test_the_role_is_named_in_the_deployed_three_role_vocabulary():
    labels = set(nav.ROLE_LABELS.values())
    assert {"Main admin", "Department head", "Team leader"} <= labels


def test_every_scope_kind_has_a_label():
    """An unlabelled kind would render as a raw constant to a user."""
    for kind in (access.ALL, access.DEPARTMENT, access.TEAM,
                 access.SELF, access.NONE):
        assert str(kind) in nav.ROLE_LABELS


def test_hiding_the_link_is_not_the_access_control(monkeypatch):
    """The sidebar omitting a team must not be the only thing stopping
    someone opening it.

    Differential on purpose: the SAME request, same user, same scope,
    differing only in ?team=. The team the sidebar offered is served;
    the one it withheld is refused. Asserting only the refusal would
    pass for a user who can open nothing at all, which would prove
    nothing about the sidebar.
    """
    from django.http import Http404
    from department_eod import ph_sheet

    teams = _all_teams()
    mine, theirs = teams[0], teams[1]
    config = {"users": {"leader": {"role": access.TEAM_LEADER,
                                   "teams": [mine.key]}}}
    monkeypatch.setattr(views.access, "load_config", lambda *a, **k: config)
    monkeypatch.setattr(access, "load_config", lambda *a, **k: config)
    # No Google: the workspace renders from a cached reading.
    monkeypatch.setattr(views.ph_sheet, "cached",
                        lambda **_k: ph_sheet.Reading(
                            ph_sheet.FRESH, tabs={}, read_at=1.0,
                            title="Fake workbook"))

    offered = nav.sidebar(_Request(_User("leader")))["nav_teams"]
    assert [t.key for t in offered] == [mine.key], (
        "the sidebar should offer exactly the leader's own team")

    def ask(team_key):
        request = host.RF.get("/department-eod/ph/", {"team": team_key})
        request.user = host.User("leader", perms=(views.PERMISSION,))
        return views.ph_workspace(request)

    assert ask(mine.key).status_code == 200, (
        "the leader cannot open their own team, so the refusal below "
        "would prove nothing")

    with pytest.raises(Http404):
        ask(theirs.key)
