"""Live employee data and DEBUG must never be true together.

Found on 2026-12-09 while verifying the production configuration:
`DJANGO_DEBUG=True` was accepted alongside `DEPARTMENT_EOD_SOURCE=live`, and
it also turned `SESSION_COOKIE_SECURE` off.

Django's debug page prints local variables for every frame. An error raised
while rendering the dashboard would therefore print the employee rows that
`access.filter_rows` exists to narrow, to whoever triggered the error - the
exact disclosure the SELF scope prevents everywhere else.

These tests run the settings module in a subprocess, because importing Django
settings twice in one process does not re-evaluate them.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]

BOOT = (
    "import os, django;"
    "os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'vercel_app.settings');"
    "django.setup();"
    "from django.conf import settings;"
    "print('DEBUG=%s' % settings.DEBUG)"
)

SECRET = "t" * 50


def boot(**over):
    env = dict(os.environ)
    env.pop("DATABASE_URL", None)
    env.setdefault("DJANGO_SECRET_KEY", SECRET)
    env.update({k: v for k, v in over.items()})
    return subprocess.run([sys.executable, "-c", BOOT], cwd=str(REPO),
                          env=env, capture_output=True, text=True,
                          timeout=240)


# --- the refusal -------------------------------------------------------------

@pytest.mark.parametrize("live", ["live", "LIVE", "Live", " live "])
def test_live_with_debug_refuses_to_start(live):
    out = boot(DJANGO_DEBUG="True", DEPARTMENT_EOD_SOURCE=live)
    assert out.returncode != 0, "a live deployment started with DEBUG on"
    assert "DJANGO_DEBUG is true" in out.stderr


def test_the_refusal_explains_the_disclosure_risk():
    out = boot(DJANGO_DEBUG="True", DEPARTMENT_EOD_SOURCE="live")
    assert "real employee" in out.stderr
    assert "tracebacks" in out.stderr


def test_the_refusal_names_both_ways_out():
    out = boot(DJANGO_DEBUG="True", DEPARTMENT_EOD_SOURCE="live")
    assert "DJANGO_DEBUG=False" in out.stderr
    assert "synthetic" in out.stderr


# --- what must still work ----------------------------------------------------

def test_live_without_debug_starts():
    out = boot(DJANGO_DEBUG="False", DEPARTMENT_EOD_SOURCE="live")
    assert out.returncode == 0, out.stderr[-300:]
    assert "DEBUG=False" in out.stdout


def test_synthetic_with_debug_still_starts():
    """A rehearsal on synthetic data may keep DEBUG for development."""
    out = boot(DJANGO_DEBUG="True", DEPARTMENT_EOD_SOURCE="synthetic")
    assert out.returncode == 0, out.stderr[-300:]
    assert "DEBUG=True" in out.stdout


def test_the_default_source_is_synthetic_and_starts_either_way():
    out = boot(DJANGO_DEBUG="False")
    assert out.returncode == 0, out.stderr[-300:]


# --- the secret-key refusal still stands -------------------------------------

def test_no_secret_key_still_refuses():
    env_free = boot(DJANGO_SECRET_KEY="", DEPARTMENT_EOD_SOURCE="synthetic")
    assert env_free.returncode != 0
    assert "DJANGO_SECRET_KEY" in env_free.stderr
