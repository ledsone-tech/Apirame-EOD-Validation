"""Settings for the standalone PH / Utharsika EOD host.

This is a second, independently hosted deployment. It does not touch the
management production site, its database, or its server.

Everything configurable comes from the environment, because Render Free has
no persistent filesystem: a file uploaded to the instance is gone at the next
restart, and a deployment whose access rules vanish on restart fails closed
with nothing in the logs explaining why.

The module itself is NOT copied here. `04_Build` goes on the path and
`department_eod` is imported from the one place it lives, so the Render host
and the in-house host run the same code and cannot drift.
"""

import json
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BASE_DIR.parent.parent

# The single copy of the module, imported rather than duplicated.
MODULE_ROOT = REPO_ROOT / "04_Build"
if str(MODULE_ROOT) not in sys.path:
    sys.path.insert(0, str(MODULE_ROOT))


def _flag(name, default=False):
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


# --- security ---------------------------------------------------------------

# No fallback. A deployment that invents its own signing key silently
# invalidates every session on each restart, and a hard-coded default is a
# published key. Absent in DEBUG only, where it cannot protect anything real.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")
DEBUG = _flag("DJANGO_DEBUG", False)

#: True when no real key was found and a throwaway one is standing in. The
#: WSGI entrypoint refuses to serve when this is set - see the note below.
SECRET_KEY_IS_THROWAWAY = False


def _in_a_build() -> bool:
    """Is this import part of a build, rather than a request being served?

    Vercel's Python builder imports the settings module during the build to
    discover the WSGI application and run `collectstatic`. A **Sensitive**
    environment variable is not exposed to that step - only at runtime - so
    `DJANGO_SECRET_KEY` is legitimately absent there, and this file used to
    refuse the import and fail the whole deployment. On 2026-12-10 that made
    **every** commit of this project unbuildable, the one already serving
    production included.

    The guard's point is that nothing may ever be *served* with an invented
    key. A build serves nothing, so the import is allowed to proceed with a
    throwaway and `vercel_app/wsgi.py` refuses at the moment it would matter.
    That is a stricter arrangement than before, not a looser one: the old
    check could be satisfied by any non-empty value present at import time,
    while the new one is made at the entrypoint that actually answers
    requests.

    `CI` is set during a Vercel build and not inside a running function.
    """
    return bool(os.environ.get("CI") or os.environ.get("BUILDING"))


if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "insecure-debug-key-never-for-a-deployed-site"
    elif _in_a_build():
        # Enough to import with, useless for signing anything, and fatal if
        # it ever reaches a request.
        SECRET_KEY = "throwaway-build-key-not-for-serving"
        SECRET_KEY_IS_THROWAWAY = True
    else:
        raise RuntimeError(
            "DJANGO_SECRET_KEY is not set. Refusing to start: a generated or "
            "default key would log every user out on each restart and would "
            "not be secret.")

ALLOWED_HOSTS = [h.strip() for h in os.environ.get(
    "DJANGO_ALLOWED_HOSTS", ".onrender.com,127.0.0.1,localhost").split(",")
    if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get(
    "DJANGO_CSRF_TRUSTED_ORIGINS", "https://*.onrender.com").split(",")
    if o.strip()]

# Render terminates TLS at its proxy, so Django needs telling that a request
# arriving over HTTP inside the network was HTTPS outside it. Without this,
# SECURE_SSL_REDIRECT loops.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

if not DEBUG:
    SECURE_SSL_REDIRECT = _flag("DJANGO_SECURE_SSL_REDIRECT", True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "3600"))
    # Both deliberately off, and `check --deploy` will warn about both.
    # This service lives on a *.onrender.com subdomain, which is shared with
    # every other Render customer. INCLUDE_SUBDOMAINS and PRELOAD assert a
    # policy over a domain that is not ours, so turning them on here would
    # be making a promise on someone else's behalf. Set them only once the
    # host moves to a domain this estate controls.
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    SECURE_HSTS_PRELOAD = False
    X_FRAME_OPTIONS = "DENY"
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "same-origin"

# This site shows people's EOD records. Nothing on it is public, and nothing
# about it should be indexed or cached by an intermediary.
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_AGE = int(os.environ.get("DJANGO_SESSION_AGE", "28800"))

# --- apps -------------------------------------------------------------------

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "dashboard",
    # Imported from 04_Build, not copied. Declares no model, so it adds no
    # migration and `migrate` has nothing to do for it.
    "department_eod",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "ph_host.urls"
WSGI_APPLICATION = "ph_host.wsgi.application"

TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
        # The sidebar is built from the same scope that authorises the
        # pages, so a link cannot offer what a view would refuse.
        "dashboard.nav.sidebar",
    ]},
}]

# --- database ---------------------------------------------------------------
#
# The module declares no model, so the database holds only Django's own auth
# and session tables. SQLite on Render Free's ephemeral disk is therefore
# survivable - losing it loses sessions, not records - and the accounts are
# recreated from the environment at every boot (see ph_host/bootstrap.py).
# Set DATABASE_URL to a managed Postgres to keep sessions across restarts.

DATABASES = {"default": {
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": os.environ.get("SQLITE_PATH", str(BASE_DIR / "ph_host.sqlite3")),
}}

_database_url = os.environ.get("DATABASE_URL")
if _database_url:
    try:
        import dj_database_url
        DATABASES["default"] = dj_database_url.parse(
            _database_url, conn_max_age=600, ssl_require=True)
    except ImportError:                            # pragma: no cover
        raise RuntimeError(
            "DATABASE_URL is set but dj-database-url is not installed; "
            "add it to requirements.txt or unset DATABASE_URL.")

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation."
             "UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
     "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation."
             "CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation."
             "NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-gb"
# The host clock is UTC; the business timezone lives in
# department_eod.service.BUSINESS_TZ and is never inherited from here.
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND":
                    "whitenoise.storage.CompressedStaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "dashboard:login"
LOGIN_REDIRECT_URL = "department_eod:index"
LOGOUT_REDIRECT_URL = "dashboard:login"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"],
             "level": os.environ.get("DJANGO_LOG_LEVEL", "INFO")},
}

# --- the dashboard's own configuration --------------------------------------
#
# DEPARTMENT_EOD_SOURCE decides whether this host reads the approved Google
# Sheet or invented rows. render.yaml sets `synthetic`, because putting real
# submission records on third-party hosting is a disclosure and has not been
# authorised. Switching it to `live` is a deliberate act that also needs the
# Google credentials below.

if not os.environ.get("DEPARTMENT_EOD_SOURCE"):
    os.environ["DEPARTMENT_EOD_SOURCE"] = "synthetic"

# The cache lives on the ephemeral disk on purpose: it is a cache, it
# rehydrates from the source when cold, and it must not outlive the instance.
os.environ.setdefault(
    "DEPARTMENT_EOD_CACHE_DIR", str(BASE_DIR / ".cache" / "department_eod"))

# A Google credential arrives as a secret file path or as inline JSON. Inline
# is written to a file under /tmp at boot because the Google libraries want a
# path; /tmp is ephemeral, which is correct for a credential.
GOOGLE_CREDENTIAL_JSON = os.environ.get("EOD_GSHEETS_CRED_JSON")
GOOGLE_TOKEN_JSON = os.environ.get("EOD_GSHEETS_TOKEN_JSON")

# Who may see what. Inline JSON, because an uploaded file does not survive a
# restart and losing it locks everybody out.
DEPARTMENT_EOD_ACCESS_JSON = os.environ.get("DEPARTMENT_EOD_ACCESS_JSON")


def access_config_is_usable():
    """True when the access rules parse and name at least one person."""
    raw = os.environ.get("DEPARTMENT_EOD_ACCESS_JSON")
    if not raw:
        return False
    try:
        return bool((json.loads(raw) or {}).get("users"))
    except Exception:                              # noqa: BLE001
        return False
