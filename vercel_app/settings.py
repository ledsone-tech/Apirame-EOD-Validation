"""Vercel settings: the Render host's settings, plus the Vercel delta.

There is one settings module in this repository that knows how to run the
dashboard safely - `ph_host.settings` - and this file does not rewrite it.
It imports it and changes only what Vercel does differently, so a security
decision made once (refuse to start without a signing key, secure cookies,
HSTS without a promise over a shared domain) cannot drift between the two
deployments by being written down twice.

What Vercel does differently
----------------------------
1. **The filesystem is not writable.** Only the system temp directory is,
   and nothing written there is guaranteed to outlive the invocation. The
   Sheet cache therefore goes to temp, where failing to write it is
   survivable: `ph_sheet` serves the reading it has either way.
2. **Static files are served by the CDN, not by the process.** Vercel runs
   `collectstatic` during the build when `STATIC_ROOT` is set and serves the
   result itself, so WhiteNoise is kept only for `vercel dev`.
3. **The host name is different**, so `ALLOWED_HOSTS` and the CSRF trusted
   origins change, and `SECURE_SSL_REDIRECT` is left to the platform, which
   already redirects to HTTPS at the edge.

What is deliberately NOT different: the module itself, the access rules, the
roster, and the source mode. One copy of the code, two places it can run.
"""

import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# Reuse, do not duplicate: the dashboard module lives in 04_Build and the
# host shim (`dashboard`: the templates, the CSS, `signed_in`, `page_context`)
# lives with the Render host. Both go on the path and are imported from the
# one place each already exists.
for _path in (REPO_ROOT / "04_Build",
              REPO_ROOT / "10_Deployment" / "render_standalone"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

# Synthetic unless someone deliberately says otherwise. Set before importing
# the shared settings, because that module reads it on the way through, and
# because the safe value must not depend on the dashboard's env being set.
if not os.environ.get("DEPARTMENT_EOD_SOURCE"):
    os.environ["DEPARTMENT_EOD_SOURCE"] = "synthetic"

# The cache belongs somewhere writable. On Vercel that is the temp directory
# and nowhere else; `ph_sheet.save_cache` already tolerates the write failing.
import tempfile  # noqa: E402

os.environ.setdefault(
    "DEPARTMENT_EOD_CACHE_DIR",
    str(Path(tempfile.gettempdir()) / "department_eod_cache"))

# Config lives at the repository root, which is also the bundle root here.
os.environ.setdefault("DEPARTMENT_EOD_CONFIG_DIR", str(REPO_ROOT / "config"))

from ph_host.settings import *  # noqa: F401,F403,E402

# --- live data and DEBUG must never be true together -------------------------
#
# Verified 2026-12-09: with DEPARTMENT_EOD_SOURCE=live, DJANGO_DEBUG=True was
# accepted, and it also turned SESSION_COOKIE_SECURE off. That combination
# serves real employee records with Django's traceback page enabled, over a
# cookie that may travel in clear - a traceback carries local variables, so
# an error while rendering the dashboard would print the very rows the access
# rules exist to narrow, to whoever triggered it.
#
# Refusing to start is the only safe answer. A warning would be read later,
# by someone looking at logs they only open when something else has already
# gone wrong; a dashboard that does not come up is noticed immediately, and
# the fix is one environment variable. This mirrors the SECRET_KEY refusal in
# `ph_host.settings`, for the same reason.
if DEBUG and os.environ.get("DEPARTMENT_EOD_SOURCE", "").strip().lower() == "live":
    raise RuntimeError(
        "DJANGO_DEBUG is true while DEPARTMENT_EOD_SOURCE is 'live'. "
        "Refusing to start: Django's debug page would expose real employee "
        "records in tracebacks, and DEBUG also disables the secure-cookie "
        "flag. Set DJANGO_DEBUG=False for live data, or run synthetic.")

# --- the Vercel delta --------------------------------------------------------

BASE_DIR = REPO_ROOT

ALLOWED_HOSTS = [h.strip() for h in os.environ.get(
    "DJANGO_ALLOWED_HOSTS", ".vercel.app,127.0.0.1,localhost").split(",")
    if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get(
    "DJANGO_CSRF_TRUSTED_ORIGINS", "https://*.vercel.app").split(",")
    if o.strip()]

ROOT_URLCONF = "vercel_app.urls"
WSGI_APPLICATION = "vercel_app.wsgi.application"

# Vercel terminates TLS at the edge and already redirects to HTTPS, so a
# second redirect inside the function buys nothing and risks a loop. The
# proxy header set by the shared settings still applies.
SECURE_SSL_REDIRECT = False

# Collected at build time, served from the CDN. WhiteNoise stays in the
# middleware because `vercel dev` serves static through it locally.
STATIC_ROOT = REPO_ROOT / "staticfiles"
STATIC_URL = "/static/"

# --- database and sessions on a read-only filesystem -------------------------
#
# The deployed function cannot write to its own directory. The first preview
# proved it: `sqlite3.OperationalError: unable to open database file`, and the
# accounts bootstrap reported "could not be restored" for every user. Only the
# temp directory is writable, so that is where the database goes.
#
# That database is rebuilt on every cold start (see vercel_app/db.py), which
# is sound only because this deployment stores no records of its own: the
# dashboard is read-only and `department_eod` declares no model. The database
# holds Django's own auth table and nothing else.

if not os.environ.get("DATABASE_URL"):
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.environ.get(
            "SQLITE_PATH",
            str(Path(tempfile.gettempdir()) / "ph_host.sqlite3")),
    }}

    # Sessions must NOT live in that database. Each instance has its own copy,
    # so a session row written by one is invisible to the next, and a signed-in
    # user would be bounced back to the login page at random - the kind of
    # fault that looks like a password problem and is not. A signed cookie is
    # verified with SECRET_KEY, which every instance shares, so the session
    # survives the instance that created it.
    #
    # The cookie is signed, not encrypted: anyone holding it can read its
    # contents. That is acceptable here precisely because the session carries
    # an authenticated user id and nothing else - no EOD record, no employee
    # row, no verdict ever enters it. Revisit this if that stops being true.
    SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"
    SESSION_COOKIE_HTTPONLY = True
