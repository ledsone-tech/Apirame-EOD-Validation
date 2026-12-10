"""The build may import the settings; a request may not be served by them.

On 2026-12-10 **every** commit of this project became unbuildable, the one
already serving production included. Vercel's Python builder imports the
Django settings module during the build to find the WSGI application and
run `collectstatic`, and a **Sensitive** Vercel variable is not exposed to
the build step - only at runtime. `DJANGO_SECRET_KEY` is Sensitive, so the
builder's import hit `raise RuntimeError("DJANGO_SECRET_KEY is not set")`
and the deployment failed before anything of ours ran.

The guard's intent was never "refuse to import". It was "never serve with
an invented key". These tests pin that distinction in both directions.
"""
from __future__ import annotations

import importlib
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SETTINGS = ROOT / "10_Deployment" / "render_standalone" / "ph_host" / "settings.py"
WSGI = ROOT / "vercel_app" / "wsgi.py"


def _import_settings(env):
    """Import ph_host.settings in a clean subprocess under `env`."""
    code = (
        "import sys\n"
        f"sys.path[:0] = [r'{ROOT / '04_Build'}', "
        f"r'{ROOT / '10_Deployment' / 'render_standalone'}', r'{ROOT}']\n"
        "try:\n"
        "    from ph_host import settings as s\n"
        "    print('OK', getattr(s, 'SECRET_KEY_IS_THROWAWAY', 'missing'))\n"
        "except Exception as e:\n"
        "    print('RAISED', type(e).__name__, str(e)[:60])\n"
    )
    done = subprocess.run([sys.executable, "-I", "-c", code],
                          capture_output=True, text=True, env=env, cwd=ROOT)
    return done.stdout.strip()


def _base_env(**extra):
    import os
    env = {k: v for k, v in os.environ.items()
           if k in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP",
                    "PYTHONPATH", "HOME", "USERPROFILE")}
    env.update(extra)
    return env


def test_without_a_key_and_without_a_build_it_still_refuses():
    """The original guarantee, unchanged."""
    out = _import_settings(_base_env())
    assert out.startswith("RAISED RuntimeError"), out
    assert "DJANGO_SECRET_KEY" in out


def test_a_build_may_import_it_but_the_key_is_marked_throwaway():
    """What unblocks the deployment."""
    out = _import_settings(_base_env(CI="1"))
    assert out == "OK True", out


def test_a_real_key_is_never_replaced_and_never_marked():
    out = _import_settings(_base_env(CI="1", DJANGO_SECRET_KEY="a-real-key"))
    assert out == "OK False", out


def test_the_entrypoint_refuses_to_serve_on_the_throwaway():
    """The mark has to be fatal somewhere, and this is where."""
    text = WSGI.read_text(encoding="utf-8")
    assert "SECRET_KEY_IS_THROWAWAY" in text, (
        "vercel_app/wsgi.py no longer checks for the throwaway key, so a "
        "build-time key could reach a request")
    check = text.index("SECRET_KEY_IS_THROWAWAY")
    assert "raise RuntimeError" in text[check:check + 400], (
        "the throwaway key is noticed but not refused")
    # ... and it is checked in the serving process, not at import of settings.
    assert text.index("get_wsgi_application()") < check


def test_the_refusal_is_not_swallowed_by_the_bootstrap_try_block():
    """`bootstrap` failures are deliberately non-fatal. This must not be."""
    text = WSGI.read_text(encoding="utf-8")
    check = text.index("SECRET_KEY_IS_THROWAWAY")
    try_at = text.index("try:")
    assert check < try_at, (
        "the throwaway check sits inside the try/except that logs and "
        "continues, so it would not stop the site from serving")


def test_only_a_build_signal_opens_the_door():
    """A request-time environment must not be able to claim to be a build."""
    text = SETTINGS.read_text(encoding="utf-8")
    assert "def _in_a_build()" in text
    body = text[text.index("def _in_a_build()"):]
    body = body[:body.index("if not SECRET_KEY:")]
    # Whatever it reads, it must not be something a request can set.
    for forbidden in ("HTTP_", "REQUEST_", "QUERY_STRING"):
        assert forbidden not in body, forbidden


@pytest.mark.parametrize("flag", ["CI", "BUILDING"])
def test_each_accepted_build_signal_works_on_its_own(flag):
    out = _import_settings(_base_env(**{flag: "1"}))
    assert out == "OK True", (flag, out)
