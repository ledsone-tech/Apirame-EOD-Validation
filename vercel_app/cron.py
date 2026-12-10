"""The scheduled endpoints Vercel calls. One of them, and it reads.

What this is
------------
`GET /api/cron/ph-source-health/` - a daily, read-only check that each of
the five PH teams' approved workbooks is configured, reachable with this
deployment's credential, and carries EOD rows for the last working day.
The work is `department_eod.source_health`; this file is transport and
authorisation only. If you find yourself adding a rule here, it belongs in
that module, where the tests and any future caller will also see it.

It creates no task, writes no Sheet cell, writes no database row and does
not touch the page cache. There is no code path from this module to
`sheet_writer`, `task_delivery` or any publisher, and
`06_QA/tests/test_cron_ph_source_health.py` asserts that rather than
trusting this sentence.

Why the endpoint lives in Django and not in `api/`
--------------------------------------------------
Vercel routes every request for this project to the Django WSGI app -
verified on production 2026-12-10: `/api/cron/ph-source-health/` returned
Django's own 404 page, not a platform 404, before this route existed. So a
URL pattern is the whole integration. Adding a second Python function
would have meant a second entry point with its own copy of the settings,
the path setup and the credential bootstrap, to serve one GET.

Authorisation
-------------
Vercel sends `Authorization: Bearer <CRON_SECRET>` on every scheduled
invocation, taking the value from the deployment's own copy captured at
build time. So:

* **No secret configured is a 503, never a 200.** An endpoint that reads
  five real workbooks must not be open because a variable is missing, and
  a missing variable must never read as "authorised". This mirrors
  `api/index.py`, which answers 503 when no publish token is configured
  for exactly the same reason.
* **A secret shorter than `MIN_SECRET_LENGTH` is also a 503.** Vercel's
  own guidance is at least 16 random characters. The URL is public and
  guessable; the data behind it is five teams' operational workbooks. A
  weak secret here is not a smaller version of a strong one, so it is
  refused rather than warned about.
* **The comparison is constant-time.** `hmac.compare_digest`, so the
  response time carries no information about how much of the token was
  right.
* **Nothing about the secret is ever logged or returned.** Not its value,
  not its length, not how far a presented token matched. The log line
  records the outcome and the user agent, which is the evidence an
  operator actually needs when asking "did Vercel call this?".
* **The token is read from the header only.** Never from a query string:
  query strings are recorded in access logs and in browser history, and a
  secret that travels there has stopped being one.

`CRON_SECRET` is set in the Vercel project, not in this repository, and
nothing here writes it anywhere.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
import sys
from pathlib import Path

from django.http import HttpResponse

log = logging.getLogger("vercel_app.cron")

# `04_Build` is already on the path by the time Django imports a view, but
# this module is also imported directly by its tests, which configure
# settings themselves and do not run `vercel_app.settings`.
_BUILD = Path(__file__).resolve().parent.parent / "04_Build"
if _BUILD.is_dir() and str(_BUILD) not in sys.path:
    sys.path.insert(0, str(_BUILD))

#: The one scheduled path, as Django spells a pattern: no leading slash,
#: trailing slash. `vercel.json`'s `crons[].path` is the same fact with a
#: leading slash, and `06_QA/tests/test_cron_ph_source_health.py` fails if
#: the two drift. It lives here rather than in `urls.py` so a test can
#: import it without needing the whole host app and its settings.
PH_SOURCE_HEALTH_PATH = "api/cron/ph-source-health/"

#: The environment variable Vercel populates the Authorization header from.
SECRET_ENV = "CRON_SECRET"

#: Vercel's own recommendation for the value. Below this the endpoint
#: refuses to run at all - see the module docstring.
MIN_SECRET_LENGTH = 16

#: The scheme Vercel uses. Checked case-insensitively on the scheme only;
#: the token itself is compared byte for byte.
_SCHEME = "bearer"

#: Only reads. A scheduled invocation is a GET; anything else is refused
#: before authorisation is even considered, so a mistaken POST cannot be
#: answered with "unauthorized" and look like a credential problem.
ALLOWED_METHODS = ("GET", "HEAD")


def _json(payload: dict, status: int) -> HttpResponse:
    """A JSON answer that no cache, proxy or crawler should keep."""
    response = HttpResponse(
        json.dumps(payload, ensure_ascii=False, sort_keys=False, indent=2),
        content_type="application/json; charset=utf-8", status=status)
    response["Cache-Control"] = "no-store, max-age=0"
    response["X-Content-Type-Options"] = "nosniff"
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Referrer-Policy"] = "no-referrer"
    return response


def presented_token(request) -> str:
    """The bearer token on the request, or an empty string.

    Header only. An empty string means "none presented" and is never
    compared against the configured secret, so an unset secret and an
    absent header cannot cancel out into a match.
    """
    raw = request.META.get("HTTP_AUTHORIZATION", "") or ""
    parts = raw.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != _SCHEME:
        return ""
    return parts[1].strip()


def secret_problem() -> str:
    """Why this deployment cannot authorise a scheduled call. '' when it can."""
    secret = os.environ.get(SECRET_ENV) or ""
    if not secret.strip():
        return (f"{SECRET_ENV} is not configured in this deployment, so no "
                f"scheduled call can be authorised. The endpoint refuses "
                f"rather than running unauthenticated.")
    if len(secret.strip()) < MIN_SECRET_LENGTH:
        return (f"{SECRET_ENV} is shorter than {MIN_SECRET_LENGTH} "
                f"characters. Vercel's guidance is at least that many "
                f"random characters, the URL is public, and the data behind "
                f"it is five teams' operational workbooks, so a short "
                f"secret is refused rather than accepted with a warning.")
    return ""


def is_authorised(request) -> bool:
    """Constant-time bearer check. False whenever anything is missing."""
    presented = presented_token(request)
    if not presented:
        return False
    expected = (os.environ.get(SECRET_ENV) or "").strip()
    if not expected:
        return False
    return hmac.compare_digest(presented.encode("utf-8"),
                               expected.encode("utf-8"))


def _agent(request) -> str:
    """The caller's user agent, trimmed. Evidence, never authorisation.

    A scheduled Vercel invocation identifies itself as `vercel-cron/1.0`.
    That is worth recording - it is how an operator tells a real scheduled
    run from a manual smoke test - and it is trivially spoofable, so it
    decides nothing.
    """
    return str(request.META.get("HTTP_USER_AGENT", "") or "")[:80]


def ph_source_health(request):
    """Daily read-only health check of the five PH teams' EOD sources."""
    if request.method not in ALLOWED_METHODS:
        response = _json({"error": "method not allowed",
                          "allowed": list(ALLOWED_METHODS)}, 405)
        response["Allow"] = ", ".join(ALLOWED_METHODS)
        return response

    problem = secret_problem()
    if problem:
        log.error("ph-source-health refused: the cron secret is not usable.")
        return _json({"error": "cron authorisation is not configured",
                      "detail": problem}, 503)

    if not is_authorised(request):
        # Deliberately uninformative. Whether the header was absent,
        # malformed or simply wrong is not the caller's business, and
        # saying which would help someone work through the possibilities.
        log.warning("ph-source-health rejected an unauthorised request "
                    "(agent=%r).", _agent(request))
        return _json({"error": "unauthorized"}, 401)

    from department_eod import source_health

    report = source_health.check()
    body = source_health.as_dict(report)
    body["invoked_by_agent"] = _agent(request)
    body["deployment"] = os.environ.get("VERCEL_URL", "")
    body["deployment_build"] = _build()

    log.info("ph-source-health ran: status=%s exit_code=%s counts=%s "
             "agent=%r", report.status, report.exit_code, report.counts,
             _agent(request))
    return _json(body, 200)


def _build() -> dict:
    """What this deployment was built from, when that is recorded.

    A CLI deploy carries no commit, which is why `build_stamp.json` exists
    and why it is read rather than guessed. `UNKNOWN` is UNKNOWN: it never
    falls back to a local HEAD, which would name a commit this function is
    not running. `state` is the build_stamp module's own word, so a
    deployment made from an uncommitted tree says so here too - the
    smoke-test evidence for this endpoint has to name what was actually
    running, and "dd26333" is not that if the tree was dirty.
    """
    try:
        from department_eod import build_stamp

        s = build_stamp.load()
        return {"state": s.state, "commit": s.short, "branch": s.branch,
                "stamped_at": s.stamped_at,
                "uncommitted_files": s.uncommitted_files}
    except Exception as exc:                               # noqa: BLE001
        return {"state": "UNKNOWN",
                "note": f"build stamp unreadable: {type(exc).__name__}"}
