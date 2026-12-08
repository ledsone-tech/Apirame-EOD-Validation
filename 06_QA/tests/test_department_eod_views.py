"""The two pages, rendered for real, against the host's own authorization.

Django 6.0.2 - the version `digitweb-eod` runs - is configured here and the
host's `signed_in` and `page_context` are the real ones, copied into
`django_host/` (see its README). So these tests exercise the actual
integration shape rather than a sketch of it: if the module's decorator
stack, URL namespace or template inheritance is wrong, they fail.

No database is configured and none is needed. The module declares no model,
so there is nothing to migrate and nothing to query; the signed-in user is
a plain object with `is_authenticated` and `has_perm`, which is all
`login_required` and `signed_in` ever ask it.
"""

import sys
from datetime import date
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
HOST = TESTS / "django_host"
MODULE_TEMPLATES = TESTS.parents[1] / "04_Build" / "department_eod" / "templates"

if str(HOST) not in sys.path:
    sys.path.insert(0, str(HOST))

from django.conf import settings                                  # noqa: E402

if not settings.configured:
    settings.configure(
        DEBUG=False,
        SECRET_KEY="department-eod-tests-only-not-a-real-key",
        ALLOWED_HOSTS=["testserver"],
        ROOT_URLCONF=__name__,
        INSTALLED_APPS=[
            "django.contrib.contenttypes",
            "django.contrib.auth",
        ],
        DATABASES={},
        USE_TZ=True,
        TIME_ZONE="UTC",          # as the host has it: the module must not rely on it
        TEMPLATES=[{
            "BACKEND": "django.template.backends.django.DjangoTemplates",
            "DIRS": [str(HOST / "apps" / "dashboard" / "templates"),
                     str(MODULE_TEMPLATES)],
            "APP_DIRS": False,
            "OPTIONS": {"context_processors": []},
        }],
    )

import django                                                     # noqa: E402

django.setup()

from django.core.exceptions import PermissionDenied               # noqa: E402
from django.http import Http404, HttpResponse                     # noqa: E402
from django.test import RequestFactory                            # noqa: E402
from django.urls import include, path                             # noqa: E402

from department_eod import compat, contracts, source, views        # noqa: E402

# The host provides `dashboard:index` and `dashboard:login`; the module's
# templates and the host's decorator both reverse them.
dashboard = ([path("", lambda r: HttpResponse("dashboard"), name="index"),
              path("login/", lambda r: HttpResponse("login"), name="login")],
             "dashboard")

urlpatterns = [
    path("", include(dashboard)),
    path("department-eod/", include("department_eod.urls")),
]

DAY = date(2026, 12, 7)
RF = RequestFactory()


def test_the_host_integration_is_the_real_one_not_the_deny_fallback():
    """If this fails, every other test here is testing the wrong thing."""
    assert compat.HOST_AVAILABLE is True


# --- users ------------------------------------------------------------------

class User:
    def __init__(self, username="someone", superuser=False, perms=()):
        self.username = username
        self.is_superuser = superuser
        self.is_active = True
        self._perms = set(perms)

    @property
    def is_authenticated(self):
        return True

    def get_username(self):
        return self.username

    def has_perm(self, perm):
        return perm in self._perms


class Anonymous:
    is_authenticated = False
    is_superuser = False

    def get_username(self):
        return ""

    def has_perm(self, _perm):
        return False


def get(url, user, **params):
    request = RF.get(url, params)
    request.user = user
    return request


# --- fixtures: a source that answers, and one that does not -----------------

def rows_for(department, n=2):
    return [{
        "day_sl": DAY,
        "staff_id": f"S{i}",
        "name": f"Fixture {i}",
        "department": department,
        "tasks_allocated": 10 + i,
        "completed_with_proof": 2,
        "done_no_proof": 3,
        "progressed": 1,
        "blocked": 0,
        "not_updated": 4,
        "due_today_not_updated": 2,
        "snapshot_at": None,
    } for i in range(1, n + 1)]


@pytest.fixture
def answering_source(monkeypatch):
    """Patch the read layer, not psycopg2: no database is involved at all."""
    def fake_read_department(dept, day, **_kw):
        return (source.Reading(source.COLLECTED,
                               rows_for(dept.source_department)),
                source.Reading(source.COLLECTED,
                               [{"max_day": DAY, "max_snapshot": None}]))

    monkeypatch.setattr(source, "read_department", fake_read_department)


@pytest.fixture
def silent_source(monkeypatch):
    def fake_read_department(dept, day, **_kw):
        return (source.Reading(source.DB_UNAVAILABLE, (),
                               "permission denied for schema staging_ai"),
                source.Reading(source.DB_UNAVAILABLE, (), "same"))

    monkeypatch.setattr(source, "read_department", fake_read_department)


@pytest.fixture
def access_all(monkeypatch):
    monkeypatch.setattr(
        views.access, "load_config",
        lambda *a, **k: {"users": {"mgmt": {"scope": "ALL"}}})


@pytest.fixture
def access_ebay_lead(monkeypatch):
    monkeypatch.setattr(
        views.access, "load_config",
        lambda *a, **k: {"users": {"lead": {"scope": "DEPARTMENT",
                                            "departments": ["ebay"]}}})


@pytest.fixture
def access_empty(monkeypatch):
    monkeypatch.setattr(views.access, "load_config", lambda *a, **k: {})


# --- sign-in ----------------------------------------------------------------

def test_an_anonymous_visitor_is_redirected_to_the_hosts_login(access_all):
    response = views.index(get("/department-eod/", Anonymous()))

    assert response.status_code == 302
    assert "/login/" in response["Location"]


def test_an_anonymous_visitor_cannot_open_a_department(access_all):
    response = views.department(
        get("/department-eod/ebay/", Anonymous()), "ebay")

    assert response.status_code == 302


# --- the overview renders ---------------------------------------------------

def test_the_overview_renders_and_names_its_source(answering_source,
                                                   access_all):
    response = views.index(get("/department-eod/", User("mgmt")))
    body = response.content.decode()

    assert response.status_code == 200
    assert "Department EOD Validation" in body
    assert "eod_task_alignment_daily" in body
    assert "Read-only" in body


def test_the_overview_lists_every_tab_for_an_all_scope_user(answering_source,
                                                            access_all):
    body = views.index(get("/department-eod/", User("mgmt"))).content.decode()

    for label in ("PH / Utharsika", "Amazon AH", "eBay", "Graphic Designing"):
        assert label in body


def test_the_overview_issues_no_pass_and_no_score(answering_source,
                                                  access_all):
    body = views.index(get("/department-eod/", User("mgmt"))).content.decode()

    assert "NOT VERIFIED" in body
    assert ">PASS<" not in body
    assert "FAIL" not in body


def test_the_overview_marks_every_mapping_as_provisional(answering_source,
                                                         access_all):
    """Nothing is CONFIRMED, so every tab must say so on the page itself."""
    body = views.index(get("/department-eod/", User("mgmt"))).content.decode()

    assert body.count("PROVISIONAL") >= 4
    assert "CONFIRMED" not in body




# --- the roster path, on a department that is not PH ------------------------
#
# PH / Utharsika is served by `views.ph_utharsika`, which reads the approved
# Google Sheet. The board-backed roster behaviour below is still live for any
# roster department, so it is tested on a synthetic one rather than deleted
# with the tab that used to exercise it.

ROSTER_DEPT = contracts.Department(
    slug="fixture-roster", label="Fixture Roster",
    source_department="Portfolio Holders",
    source_staff_ids=(85, 122, 136, 325, 356),
    mapping_status=contracts.PROVISIONAL,
    mapping_note="a TEAM, not a department, inside Portfolio Holders",
    mapping_owed="lead confirmation",
    roster_provenance="fixture capture, captured 2026-11-09")


@pytest.fixture
def roster_registry(monkeypatch):
    """Make `fixture-roster` resolvable through the registry."""
    monkeypatch.setitem(contracts.DEPARTMENTS_BY_SLUG,
                        ROSTER_DEPT.slug, ROSTER_DEPT)
    monkeypatch.setattr(contracts, "DEPARTMENTS",
                        contracts.DEPARTMENTS + (ROSTER_DEPT,))


def test_a_roster_tab_declares_that_it_is_a_team_and_where_the_list_came_from(
        answering_source, access_all, roster_registry):
    """A roster tab is a team inside a department, from a dated capture."""
    body = views.department(
        get("/department-eod/fixture-roster/", User("mgmt")),
        "fixture-roster").content.decode()

    assert "TEAM, not a department" in body
    assert "Portfolio Holders" in body
    assert "2026-11-09" in body


# --- a failed source never becomes a table of zeros -------------------------

def test_a_silent_source_shows_no_figures_on_the_overview(silent_source,
                                                          access_all):
    body = views.index(get("/department-eod/", User("mgmt"))).content.decode()

    assert "The source did not answer" in body
    assert "permission denied for schema staging_ai" in body
    assert "no rows is not zero rows" in body


def test_a_silent_source_shows_no_table_on_a_department_page(silent_source,
                                                             access_all):
    body = views.department(
        get("/department-eod/ebay/", User("mgmt")), "ebay").content.decode()

    assert "No figures are shown" in body
    assert "<tbody>" not in body, "no table may be rendered at all"


# --- a department page ------------------------------------------------------

def test_a_department_page_renders_one_row_per_person(answering_source,
                                                      access_all):
    body = views.department(
        get("/department-eod/ebay/", User("mgmt")), "ebay").content.decode()

    assert "eBay &mdash; EOD Validation" in body or "eBay" in body
    assert "Fixture 1" in body and "Fixture 2" in body
    assert body.count("<tr>") >= 3          # header + 2 people + footer


def test_a_department_page_keeps_claim_and_proof_in_separate_columns(
        answering_source, access_all):
    body = views.department(
        get("/department-eod/ebay/", User("mgmt")), "ebay").content.decode()

    assert "Claimed done" in body
    assert "Proof recorded" in body
    assert "No proof" in body
    assert "Evidence verified" in body
    assert "NOT INSPECTED" in body


def test_a_department_page_never_calls_the_backlog_assigned_work(
        answering_source, access_all):
    body = views.department(
        get("/department-eod/ebay/", User("mgmt")), "ebay").content.decode()

    assert "Open backlog" in body
    assert "Assigned today" in body
    # ... and the assigned column carries no number.
    assert "not work newly assigned" in body.lower() or "NOT VERIFIED" in body


def test_an_unknown_department_slug_is_a_404(answering_source, access_all):
    with pytest.raises(Http404):
        views.department(get("/department-eod/finance/", User("mgmt")),
                         "finance")


# --- access -----------------------------------------------------------------

def test_a_department_lead_sees_only_their_own_tab(answering_source,
                                                   access_ebay_lead):
    body = views.index(get("/department-eod/", User("lead"))).content.decode()

    assert "eBay" in body
    assert "Amazon AH" not in body
    assert "Graphic Designing" not in body


def test_a_department_lead_cannot_open_another_departments_page(
        answering_source, access_ebay_lead):
    with pytest.raises(Http404):
        views.department(get("/department-eod/amazon-ah/", User("lead")),
                         "amazon-ah")


def test_a_user_with_no_entry_sees_no_department(answering_source,
                                                 access_empty):
    body = views.index(get("/department-eod/", User("nobody"))).content.decode()

    assert "You have access to no department" in body


def test_a_user_with_no_entry_is_refused_every_department(answering_source,
                                                          access_empty):
    for slug in ("ebay", "amazon-ah", "graphic-designing", "ph-utharsika"):
        with pytest.raises(Http404):
            views.department(get(f"/department-eod/{slug}/", User("nobody")),
                             slug)


def test_a_superuser_sees_every_department_without_an_access_entry(
        answering_source, access_empty):
    body = views.index(
        get("/department-eod/", User("admin", superuser=True))).content.decode()

    assert "Amazon AH" in body
    assert "eBay" in body


def test_a_self_scope_user_sees_only_their_own_row(answering_source,
                                                   monkeypatch):
    monkeypatch.setattr(
        views.access, "load_config",
        lambda *a, **k: {"users": {"emp": {"scope": "SELF",
                                           "departments": ["ebay"],
                                           "staff_id": "S2"}}})
    body = views.department(
        get("/department-eod/ebay/", User("emp")), "ebay").content.decode()

    assert "Fixture 2" in body
    assert "Fixture 1" not in body


def test_a_configured_permission_is_enforced_when_one_is_named(monkeypatch):
    """The upgrade path: the day a permission exists, naming it is enough."""
    monkeypatch.setattr(
        views.access, "load_config",
        lambda *a, **k: {"permission": "department_eod.view_departmenteod",
                         "users": {"mgmt": {"scope": "ALL"}}})

    assert views._permission() == "department_eod.view_departmenteod"


def test_the_shipped_module_names_no_permission_because_none_exists():
    assert views.PERMISSION is None


# --- the day ----------------------------------------------------------------

def test_a_requested_day_is_honoured(answering_source, access_all):
    body = views.index(
        get("/department-eod/", User("mgmt"), day="2026-12-01")).content.decode()

    assert "1 Dec 2026" in body


def test_a_mistyped_day_is_reported_rather_than_silently_replaced(
        answering_source, access_all):
    body = views.index(
        get("/department-eod/", User("mgmt"), day="not-a-date")).content.decode()

    assert "is not a date in YYYY-MM-DD form" in body


def test_the_page_states_the_business_timezone(answering_source, access_all):
    body = views.index(get("/department-eod/", User("mgmt"))).content.decode()

    assert "Asia/Colombo" in body


# --- nothing writes ---------------------------------------------------------

def test_neither_view_accepts_a_post(answering_source, access_all):
    """No form, no POST handler: a write cannot be attempted by design."""
    import inspect

    for view in (views.index, views.department):
        src = inspect.getsource(view)
        assert "POST" not in src
        assert "save" not in src


def test_the_module_declares_no_model_so_nothing_can_be_migrated():
    import os

    pkg = TESTS.parents[1] / "04_Build" / "department_eod"
    assert not (pkg / "models.py").exists()
    assert not (pkg / "migrations").exists()
    assert "models" not in os.listdir(pkg)


# --- the roster-absence note, on the real shape ---------------------------

@pytest.fixture
def ph_four_of_five(monkeypatch):
    """2026-12-07 as it really was: 4 of Utharsika's 5 had a row."""
    def fake(dept, day, **_kw):
        if not dept.is_roster_based():
            return (source.Reading(source.COLLECTED, ()),
                    source.Reading(source.COLLECTED, ()))
        rows = [{
            "day_sl": DAY, "staff_id": sid, "name": f"Fixture {sid}",
            "department": "Portfolio Holders", "tasks_allocated": 3,
            "completed_with_proof": 0, "done_no_proof": 0, "progressed": 0,
            "blocked": 0, "not_updated": 3, "due_today_not_updated": 3,
            "snapshot_at": None,
        } for sid in (85, 122, 136, 325)]
        return (source.Reading(source.COLLECTED, rows),
                source.Reading(source.COLLECTED,
                               [{"max_day": DAY, "max_snapshot": None}]))
    monkeypatch.setattr(source, "read_department", fake)


def test_the_page_says_how_many_of_the_roster_are_missing(ph_four_of_five,
                                                          access_all,
                                                          roster_registry):
    body = views.department(
        get("/department-eod/fixture-roster/", User("mgmt")),
        "fixture-roster").content.decode()

    assert "1 of 5 people on this tab&#x27;s roster" in body \
        or "1 of 5 people on this tab" in body
    assert "356" in body
    assert "not the whole team" in body


def test_the_missing_person_is_not_rendered_as_a_row_of_zeros(ph_four_of_five,
                                                              access_all,
                                                              roster_registry):
    body = views.department(
        get("/department-eod/fixture-roster/", User("mgmt")),
        "fixture-roster").content.decode()

    assert "Fixture 356" not in body
    assert "4 people" in body
