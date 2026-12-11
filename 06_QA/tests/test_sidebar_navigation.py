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


# --- D7: the hidden-department switch ---------------------------------------
#
# "Which departments have started" is a business switch, so D7 refuses to
# have it written into code. These pin that the value comes from the store
# and that the registry flags are only its default.

def test_the_hidden_list_defaults_to_the_registry_flags(monkeypatch):
    from department_eod import contracts
    monkeypatch.delenv(contracts.HIDDEN_ENV, raising=False)
    expected = frozenset(d.slug for d in contracts.DEPARTMENTS
                         if not d.visible)
    assert contracts.hidden_departments() == expected


def test_the_store_overrides_the_registry_flag(monkeypatch):
    """An operator can reveal a department whose team has started, and
    hide one whose team has not, without a deploy."""
    from department_eod import contracts
    started = next(d.slug for d in contracts.DEPARTMENTS if not d.visible)
    other = next(d.slug for d in contracts.DEPARTMENTS if d.visible)

    monkeypatch.setenv(contracts.HIDDEN_ENV, other)
    hidden = contracts.hidden_departments()
    assert started not in hidden, "the store did not reveal the department"
    assert other in hidden, "the store did not hide the department"


def test_an_empty_store_value_hides_nothing(monkeypatch):
    """Explicitly empty is a decision, not a missing setting."""
    from department_eod import contracts
    monkeypatch.setenv(contracts.HIDDEN_ENV, "")
    assert contracts.hidden_departments() == frozenset()


def test_an_unknown_slug_raises_rather_than_being_skipped(monkeypatch):
    """A typo in the name of a department someone meant to hide must not
    leave that department on display, and must not do it silently."""
    from department_eod import contracts
    monkeypatch.setenv(contracts.HIDDEN_ENV, "graphic-desigining")
    with pytest.raises(ValueError) as caught:
        contracts.hidden_departments()
    assert "graphic-desigining" in str(caught.value)


def test_the_navigation_honours_the_store_not_the_flag(monkeypatch):
    """The whole point: the switch reaches the sidebar from the store."""
    from department_eod import contracts
    # Built the way the code builds it: `may_open` requires the slug to
    # be in `scope.departments`, which `resolve_scope` fills.
    def admin():
        return access.resolve_scope("admin", {"users": {}},
                                    is_superuser=True)

    shown = [d.slug for d in access.visible_departments(admin())]
    assert shown, "an admin scope should see departments; nothing to test"
    hide = shown[0]
    monkeypatch.setenv(contracts.HIDDEN_ENV, hide)
    after = [d.slug for d in access.visible_departments(admin())]
    assert hide not in after, "the store did not reach the navigation"
    # The store REPLACES the registry default rather than adding to it,
    # so naming one slug also reveals the department the flag had hidden.
    # That is the point of the key: starting a department is a settings
    # change, not a deploy.
    flagged = [d.slug for d in contracts.DEPARTMENTS if not d.visible]
    for slug in flagged:
        assert slug in after, (
            f"{slug} is hidden by a code flag the store cannot override")


# --- the template-comment trap, in the HOST templates too -------------------

def test_no_host_template_carries_a_multiline_django_comment():
    """`{# ... #}` closes only on its own line. Spread over two it is not
    a comment and renders as visible text - which is what it did inside a
    <tr> on the Digital Marketing panel, where the browser hoisted the
    text out of the table and printed it above. The module templates have
    had this guard; the host templates had not, and the sidebar nearly
    reintroduced it.
    """
    import re
    folder = (ROOT / "10_Deployment" / "render_standalone" / "dashboard"
              / "templates")
    bad = []
    for path in folder.rglob("*.html"):
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"\{#", text):
            rest = text[match.start():]
            close = rest.find("#}")
            if close == -1 or "\n" in rest[:close]:
                bad.append(path.name)
                break
    assert not bad, f"multi-line {{# #}} comments render as text in: {bad}"


# --- the sidebar as rendered, not as intended -------------------------------
#
# The context tests above prove the right departments are OFFERED. They
# cannot see a template that then declines to draw them, which is exactly
# what `{% if nav_departments|length > 1 %}` did: a head scoped to one
# department was offered it and shown nothing. So this renders the real
# host template.

def _render_nav(context):
    """Render the deployed `_nav.html`, not a copy of it."""
    from django.template import Engine
    host_templates = (ROOT / "10_Deployment" / "render_standalone"
                      / "dashboard" / "templates")
    engine = Engine(dirs=[str(host_templates)], libraries={})
    return engine.get_template("dashboard/_nav.html").render(
        __import__("django.template", fromlist=["Context"]).Context(context))


def _departments(n):
    from department_eod import contracts
    return [d for d in contracts.DEPARTMENTS][:n]


@pytest.mark.parametrize("count", [1, 2, 4])
def test_every_department_offered_is_actually_drawn(count):
    """A link the sidebar withholds is a page the reader cannot reach.

    One department is the case that regressed, and it is the reader most
    dependent on the link: a department head with a single department has
    no other route to it from the chrome.
    """
    depts = _departments(count)
    html = _render_nav({"nav_sections": (), "nav_departments": depts,
                        "nav_teams": (), "section": "department_eod"})
    missing = [d.slug for d in depts if d.slug not in html]
    assert not missing, (
        f"{count} offered, these were not drawn: {missing}")


def test_the_departments_heading_is_drawn_for_a_single_department():
    html = _render_nav({"nav_sections": (), "nav_departments": _departments(1),
                        "nav_teams": (), "section": "department_eod"})
    assert "nav-depts-heading" in html, (
        "the list has no heading, so its items belong to nothing")
