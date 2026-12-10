"""The scheduled endpoint: who may call it, what it answers, where it lives.

Three kinds of test here, and the third is the one that would otherwise be
nobody's job:

1. **Authorisation.** Missing, malformed, wrong, right - and the two server
   faults (no secret, a short secret) that must answer 503 and never 200.
2. **Read-only.** The endpoint is GET/HEAD only, nothing on its import
   graph can write a Sheet cell or a database row, and it never puts the
   secret in its own answer.
3. **Drift between `vercel.json` and Django.** A Vercel Cron Job is an
   HTTP GET to a path. If `crons[].path` and the URL pattern disagree by
   one character the schedule fires daily into a 404 and nothing in the
   application notices - and nothing else in this repository compares the
   two files. These also pin the Hobby plan's constraint: once a day, or
   the deployment itself is rejected.

Django is configured here only as far as `HttpResponse` and
`RequestFactory` need. The view is called directly rather than through
`ROOT_URLCONF`, because another test module in this suite configures
settings first and owns that setting; routing is checked against an
explicit `urlconf` instead, which is a real resolve either way.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "04_Build"
for _p in (str(ROOT), str(BUILD)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from django.conf import settings                                  # noqa: E402

if not settings.configured:
    # Django settings can be configured once per process, and
    # `test_department_eod_views` already owns that configuration for this
    # suite - templates, the host's `dashboard` stubs and the URLconf its
    # own tests reverse against. Configuring a second, smaller one here
    # would make whichever module pytest collected first decide what the
    # other gets, and a minimal config collected first takes the views
    # tests down with it. So this module does not have an opinion: it
    # imports the owner and uses whatever that sets up.
    #
    # Nothing here depends on those values. The view is called directly
    # with a `RequestFactory`, and the routing tests resolve against an
    # explicit `urlconf=`, so `ROOT_URLCONF` is irrelevant to them.
    import test_department_eod_views                        # noqa: F401

import django                                                     # noqa: E402

django.setup()

from django.test import RequestFactory                            # noqa: E402
from django.urls import Resolver404, path, resolve                # noqa: E402

from department_eod import ph_sheet, sheet_registry, source_health  # noqa: E402
from vercel_app import cron                                        # noqa: E402



GOOD = "x" * 32
RF = RequestFactory()


# --------------------------------------------------------------------------
# Fixtures: a secret, and a source that answers without Google
# --------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _leave_no_team_roster_cached():
    """`ph_teams.all_teams` is `lru_cache(maxsize=1)` - see the note in
    `test_source_health.py`. These tests resolve the real roster, so they
    must not leave their answer behind for another module to inherit."""
    from department_eod import ph_teams

    ph_teams.all_teams.cache_clear()
    yield
    ph_teams.all_teams.cache_clear()


@pytest.fixture
def secret(monkeypatch):
    monkeypatch.setenv(cron.SECRET_ENV, GOOD)
    return GOOD


@pytest.fixture
def healthy_sources(monkeypatch):
    """Five configured teams whose workbooks all read fresh."""
    monkeypatch.setenv("DEPARTMENT_EOD_SOURCE", "live")
    monkeypatch.setattr(
        sheet_registry, "for_group",
        lambda key: sheet_registry.Entry(
            key, sheet_registry.CONFIGURED, "configured.",
            origin=sheet_registry.FROM_CONFIG, sheet_id=key.ljust(44, "z")))

    yesterday = source_health.previous_business_date(
        source_health.business_today())

    def read(*, sheet_id, tabs):
        rows = [["Employee Key", "Work Date"], ["k1", yesterday]]
        return ph_sheet.Reading(ph_sheet.FRESH, tabs={tabs[0]: rows},
                                read_at=1.0, title="Team workbook")

    monkeypatch.setattr(ph_sheet, "read_live", read)
    return read


def call(method="get", *, token=None, **extra):
    headers = dict(extra)
    if token is not None:
        headers["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    request = getattr(RF, method)(f"/{cron.PH_SOURCE_HEALTH_PATH}", **headers)
    return cron.ph_source_health(request)


def body_of(response) -> dict:
    return json.loads(response.content.decode("utf-8"))


# --------------------------------------------------------------------------
# 1. Authorisation
# --------------------------------------------------------------------------

def test_no_header_is_401(secret, healthy_sources):
    response = call()
    assert response.status_code == 401
    assert body_of(response) == {"error": "unauthorized"}


def test_a_wrong_token_is_401(secret, healthy_sources):
    assert call(token="y" * 32).status_code == 401


def test_a_token_that_is_a_prefix_of_the_real_one_is_401(secret,
                                                         healthy_sources):
    assert call(token=GOOD[:-1]).status_code == 401


def test_a_token_with_the_real_one_as_a_prefix_is_401(secret,
                                                      healthy_sources):
    assert call(token=GOOD + "z").status_code == 401


@pytest.mark.parametrize("raw", [
    "", "Bearer", "Bearer ", GOOD, f"Basic {GOOD}", f"Token {GOOD}",
    f"bearer{GOOD}",
])
def test_a_malformed_authorization_header_is_401(secret, healthy_sources,
                                                 raw):
    request = RF.get(f"/{cron.PH_SOURCE_HEALTH_PATH}",
                     HTTP_AUTHORIZATION=raw)
    assert cron.ph_source_health(request).status_code == 401


def test_the_scheme_is_matched_case_insensitively(secret, healthy_sources):
    request = RF.get(f"/{cron.PH_SOURCE_HEALTH_PATH}",
                     HTTP_AUTHORIZATION=f"bEaReR {GOOD}")
    assert cron.ph_source_health(request).status_code == 200


def test_the_right_token_is_200(secret, healthy_sources):
    response = call(token=GOOD)
    assert response.status_code == 200
    assert body_of(response)["check"] == "ph-source-health"


def test_an_unset_secret_is_503_and_never_200(healthy_sources, monkeypatch):
    """A missing variable must not read as 'authorised'."""
    monkeypatch.delenv(cron.SECRET_ENV, raising=False)
    for token in (None, "", GOOD, "anything"):
        response = call(token=token)
        assert response.status_code == 503, token
        assert "not configured" in body_of(response)["error"]


def test_a_blank_secret_is_also_503(healthy_sources, monkeypatch):
    monkeypatch.setenv(cron.SECRET_ENV, "   ")
    assert call(token="   ").status_code == 503


def test_a_short_secret_is_refused_rather_than_warned_about(healthy_sources,
                                                            monkeypatch):
    short = "a" * (cron.MIN_SECRET_LENGTH - 1)
    monkeypatch.setenv(cron.SECRET_ENV, short)
    response = call(token=short)
    assert response.status_code == 503
    assert str(cron.MIN_SECRET_LENGTH) in body_of(response)["detail"]


def test_a_secret_of_exactly_the_minimum_length_is_accepted(healthy_sources,
                                                            monkeypatch):
    ok = "a" * cron.MIN_SECRET_LENGTH
    monkeypatch.setenv(cron.SECRET_ENV, ok)
    assert call(token=ok).status_code == 200


def test_vercels_minimum_is_the_one_enforced():
    assert cron.MIN_SECRET_LENGTH == 16


def test_the_token_is_never_read_from_a_query_string(secret, healthy_sources):
    request = RF.get(f"/{cron.PH_SOURCE_HEALTH_PATH}?secret={GOOD}")
    assert cron.ph_source_health(request).status_code == 401


def test_the_comparison_is_constant_time(monkeypatch):
    """`hmac.compare_digest`, so timing carries no partial-match signal."""
    source = (ROOT / "vercel_app" / "cron.py").read_text(encoding="utf-8")
    assert "hmac.compare_digest" in source
    assert not re.search(r"presented\s*==\s*expected", source)
    assert not re.search(r"authorization\s*==", source, re.I)


def test_the_secret_never_appears_in_any_response(secret, healthy_sources):
    for response in (call(), call(token="wrong"), call(token=GOOD),
                     call("post", token=GOOD)):
        assert GOOD not in response.content.decode("utf-8")


def test_the_secret_is_never_logged(secret, healthy_sources, caplog):
    import logging

    caplog.set_level(logging.DEBUG)
    call()
    call(token="wrong-but-long-enough-value")
    call(token=GOOD)
    text = caplog.text
    assert GOOD not in text
    assert "wrong-but-long-enough-value" not in text
    # The evidence an operator does need: that it ran, and who called.
    assert "ph-source-health ran" in text


def test_the_user_agent_is_recorded_as_evidence_not_as_authorisation(
        secret, healthy_sources):
    # A spoofed vercel-cron agent with no token is still 401.
    request = RF.get(f"/{cron.PH_SOURCE_HEALTH_PATH}",
                     HTTP_USER_AGENT="vercel-cron/1.0")
    assert cron.ph_source_health(request).status_code == 401
    # With a token it is reported, so a real scheduled call is identifiable.
    request = RF.get(f"/{cron.PH_SOURCE_HEALTH_PATH}",
                     HTTP_AUTHORIZATION=f"Bearer {GOOD}",
                     HTTP_USER_AGENT="vercel-cron/1.0")
    body = body_of(cron.ph_source_health(request))
    assert body["invoked_by_agent"] == "vercel-cron/1.0"


def test_a_very_long_user_agent_is_truncated(secret, healthy_sources):
    request = RF.get(f"/{cron.PH_SOURCE_HEALTH_PATH}",
                     HTTP_AUTHORIZATION=f"Bearer {GOOD}",
                     HTTP_USER_AGENT="A" * 5000)
    assert len(body_of(cron.ph_source_health(request))["invoked_by_agent"]) \
        <= 80


# --------------------------------------------------------------------------
# 2. Read-only, and GET only
# --------------------------------------------------------------------------

@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_a_write_method_is_405_before_authorisation_is_considered(
        secret, healthy_sources, method):
    response = call(method, token=GOOD)
    assert response.status_code == 405
    assert response["Allow"] == "GET, HEAD"


def test_a_write_method_is_405_even_with_no_secret_configured(
        healthy_sources, monkeypatch):
    """405 before 503: a mistaken POST must not read as a secret problem."""
    monkeypatch.delenv(cron.SECRET_ENV, raising=False)
    assert call("post", token=GOOD).status_code == 405


def test_head_is_allowed(secret, healthy_sources):
    assert call("head", token=GOOD).status_code == 200


def code_without_prose(module_path: Path) -> str:
    """The module's code with every comment and docstring removed.

    Stripping comments by line is not enough: a docstring that *names* the
    thing a module must not touch - and this one names several, on purpose -
    would fail a plain substring search and teach whoever hit it to water
    the test down. `ast.unparse` keeps the statements and drops the prose.
    """
    import ast

    tree = ast.parse(module_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef,
                                 ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        body = getattr(node, "body", [])
        if (body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            node.body = body[1:] or [ast.Pass()]
    return ast.unparse(tree)


def test_the_endpoint_reaches_no_writer():
    code = code_without_prose(ROOT / "vercel_app" / "cron.py")
    for forbidden in ("sheet_writer", "task_delivery", "publish_api",
                      "task_form", "append_row", "batch_update",
                      "execute_sql", "fn_task_submit", "cursor(",
                      ".save()", ".create("):
        assert forbidden not in code, forbidden


def test_the_view_is_not_behind_the_pages_session_login():
    """It must authorise on the secret alone - a cron carries no session.

    And the converse: it must not be reachable by a signed-in browser
    session instead of the secret, which is what wrapping it in
    `signed_in` would have allowed.
    """
    code = code_without_prose(ROOT / "vercel_app" / "cron.py")
    assert "signed_in" not in code
    assert "login_required" not in code
    assert "request.user" not in code


def test_the_answer_is_uncacheable_and_unindexable(secret, healthy_sources):
    response = call(token=GOOD)
    assert response["Cache-Control"] == "no-store, max-age=0"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert "noindex" in response["X-Robots-Tag"]
    assert response["Referrer-Policy"] == "no-referrer"
    assert response["Content-Type"].startswith("application/json")


def test_every_refusal_is_also_uncacheable(secret, healthy_sources):
    for response in (call(), call("post", token=GOOD)):
        assert response["Cache-Control"] == "no-store, max-age=0"


# --------------------------------------------------------------------------
# 3. What the answer carries
# --------------------------------------------------------------------------

def test_all_five_teams_are_reported(secret, healthy_sources):
    body = body_of(call(token=GOOD))
    assert body["teams_checked"] == 5
    assert [t["team_id"] for t in body["teams"]] == [18, 19, 20, 22, 23]
    assert body["status"] == source_health.OK
    assert body["exit_code"] == 0


def test_a_200_carries_a_warning_that_it_is_not_a_health_claim(
        secret, healthy_sources):
    body = body_of(call(token=GOOD))
    assert "does NOT mean" in body["http_200_means"]


def test_an_unhealthy_source_still_answers_200_with_the_finding(
        secret, monkeypatch):
    """The HTTP status says the check ran; the body says what it found.

    Flattening the two would mean an operator could not tell "the check
    could not run" from "the check ran and a workbook is behind" - the
    same mistake the 2026-12-09 schedule monitor made with exit codes.
    """
    monkeypatch.setenv("DEPARTMENT_EOD_SOURCE", "live")
    monkeypatch.setattr(
        sheet_registry, "for_group",
        lambda key: sheet_registry.Entry(
            key, sheet_registry.CONFIGURED, "configured.",
            origin=sheet_registry.FROM_CONFIG, sheet_id=key.ljust(44, "z")))
    monkeypatch.setattr(
        ph_sheet, "read_live",
        lambda **k: ph_sheet.Reading(
            ph_sheet.UNAVAILABLE,
            error="APIError: [429]: Quota exceeded for quota metric"))
    response = call(token=GOOD)
    assert response.status_code == 200
    body = body_of(response)
    assert body["status"] == source_health.ATTENTION
    assert body["exit_code"] == source_health.EXIT_SOURCE_UNAVAILABLE
    assert all(t["reason_kind"] == source_health.QUOTA
               for t in body["teams"])


def test_the_build_it_is_running_is_named_and_never_guessed(secret,
                                                            healthy_sources):
    body = body_of(call(token=GOOD))
    assert "deployment_build" in body
    assert body["deployment_build"]["state"] in ("CLEAN", "DIRTY", "UNKNOWN")


def test_no_employee_name_and_no_full_workbook_id_in_the_answer(
        secret, healthy_sources):
    text = call(token=GOOD).content.decode("utf-8")
    # The fake ids are 44 characters; only their last four may travel.
    assert "team18zzz" not in text
    for entry in body_of(call(token=GOOD))["teams"]:
        assert len(entry["source_id_tail"]) <= 4


# --------------------------------------------------------------------------
# 4. The route, and vercel.json
# --------------------------------------------------------------------------

def vercel_config() -> dict:
    return json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))


def cron_entries() -> list:
    return vercel_config().get("crons") or []


def test_exactly_one_cron_is_registered():
    """A second one would need its own approval and its own endpoint."""
    assert len(cron_entries()) == 1


def test_the_registered_path_is_the_django_route():
    declared = cron_entries()[0]["path"]
    assert declared.startswith("/")
    assert declared.lstrip("/") == cron.PH_SOURCE_HEALTH_PATH


def test_the_declared_path_actually_resolves_to_this_view():
    patterns = [
        path(cron.PH_SOURCE_HEALTH_PATH, cron.ph_source_health,
             name="cron_ph_source_health"),
        path(cron.PH_SOURCE_HEALTH_PATH.rstrip("/"), cron.ph_source_health,
             name="cron_ph_source_health_noslash"),
    ]
    urlconf = type(sys)("test_cron_urlconf")
    urlconf.urlpatterns = patterns

    match = resolve(cron_entries()[0]["path"], urlconf=urlconf)
    assert match.func is cron.ph_source_health


def test_the_no_slash_spelling_resolves_too():
    """`APPEND_SLASH` would answer 301, and a redirect is not where to
    gamble an Authorization header."""
    patterns = [
        path(cron.PH_SOURCE_HEALTH_PATH, cron.ph_source_health),
        path(cron.PH_SOURCE_HEALTH_PATH.rstrip("/"), cron.ph_source_health),
    ]
    urlconf = type(sys)("test_cron_urlconf_2")
    urlconf.urlpatterns = patterns
    bare = "/" + cron.PH_SOURCE_HEALTH_PATH.rstrip("/")
    assert resolve(bare, urlconf=urlconf).func is cron.ph_source_health
    with pytest.raises(Resolver404):
        resolve("/api/cron/something-else/", urlconf=urlconf)


def test_the_root_urlconf_registers_both_spellings():
    """Read as text: importing it needs the whole host app and its settings.

    The resolve tests above prove the patterns work; this proves the file
    that ships actually declares them.
    """
    source = (ROOT / "vercel_app" / "urls.py").read_text(encoding="utf-8")
    assert "cron.ph_source_health" in source
    assert "PH_SOURCE_HEALTH_PATH" in source
    assert 'PH_SOURCE_HEALTH_PATH.rstrip("/")' in source
    # It must not shadow the dashboard's own catch-all by being declared
    # after it: the cron patterns come first in the list.
    assert source.index("PH_SOURCE_HEALTH_PATH,") < source.index(
        'include("dashboard.urls")')


# --------------------------------------------------------------------------
# 5. The Hobby plan's constraint, written down where it is relied on
# --------------------------------------------------------------------------

#: Verified against Vercel's documentation 2026-12-10: a Hobby account's
#: cron jobs may run **once per day**; a more frequent expression "will fail
#: during deployment", and scheduling precision is per-hour (±59 min). The
#: expression is always interpreted in **UTC**.
HOBBY_RUNS_PER_DAY = 1


def _runs_per_day(expression: str) -> int:
    """How many times a 5-field cron expression fires in one day.

    Deliberately simple: it only has to tell "once a day" from "more than
    once", which is the whole of the Hobby rule.
    """
    fields = expression.split()
    assert len(fields) == 5, expression
    minute, hour = fields[0], fields[1]

    def count(field: str, span: int) -> int:
        if field == "*":
            return span
        total = 0
        for part in field.split(","):
            if part.startswith("*/"):
                total += len(range(0, span, int(part[2:])))
            elif "-" in part:
                lo, hi = (int(x) for x in part.split("-"))
                total += hi - lo + 1
            else:
                total += 1
        return total

    return count(minute, 60) * count(hour, 24)


def test_the_schedule_fits_the_hobby_plans_one_run_per_day():
    assert _runs_per_day(cron_entries()[0]["schedule"]) == HOBBY_RUNS_PER_DAY


@pytest.mark.parametrize("expression,runs", [
    ("30 0 * * *", 1), ("0 * * * *", 24), ("*/30 * * * *", 48),
    ("0 0,12 * * *", 2), ("30 0 * * 1-5", 1),
])
def test_the_run_counter_itself_is_right(expression, runs):
    assert _runs_per_day(expression) == runs


def test_the_schedule_is_the_approved_0600_colombo_time():
    """`30 0 * * *` is 00:30 UTC, which is 06:00 Asia/Colombo (UTC+5:30).

    Cron expressions on Vercel are always UTC, and Asia/Colombo has no
    daylight saving, so this is one fixed local time all year.
    """
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo

    minute, hour = cron_entries()[0]["schedule"].split()[:2]
    utc = datetime(2026, 12, 10, int(hour), int(minute),
                   tzinfo=timezone.utc)
    local = utc.astimezone(ZoneInfo("Asia/Colombo"))
    assert (local.hour, local.minute) == (6, 0)
    # And in July, to prove the absence of a DST shift.
    july = datetime(2027, 7, 1, int(hour), int(minute), tzinfo=timezone.utc)
    assert july.astimezone(ZoneInfo("Asia/Colombo")).hour == 6


def test_the_run_fits_inside_the_functions_duration_limit():
    """Five sequential one-tab reads, against a 60 s ceiling.

    The limit is read from the file rather than assumed: the PH 09:00 run
    takes about 912 s and would not fit, which is exactly why this check
    probes one tab per team instead of doing that work.
    """
    limit = vercel_config()["functions"]["vercel_app/wsgi.py"]["maxDuration"]
    assert limit >= 60
    assert len(source_health.PROBE_TAB.split(",")) == 1


def test_adding_the_cron_changed_nothing_else_in_vercel_json():
    """The function block is the one production already runs on."""
    config = vercel_config()
    assert set(config) == {"$schema", "functions", "crons"}
    fn = config["functions"]["vercel_app/wsgi.py"]
    assert fn["maxDuration"] == 60
    for excluded in ("06_QA/**", "03_Data/**", "memory/**", ".git/**"):
        assert excluded in fn["excludeFiles"]
