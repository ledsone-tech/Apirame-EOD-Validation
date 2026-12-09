"""The DSN reaches a serverless deployment through the environment.

A Vercel function has no durable filesystem, so the credential file the
workstation and the in-house host use cannot exist there. `load_dsn` reads
`DEPARTMENT_EOD_DSN` first for that reason.

What these tests mostly guard is that adding a second source did not create
a way for a credential to appear in output, and did not change the existing
file route that the in-house host depends on.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "04_Build"))

from department_eod import source  # noqa: E402

DSN = "postgresql://someone:pw@host:5435/db?sslmode=require"


@pytest.fixture(autouse=True)
def _clear(monkeypatch):
    monkeypatch.delenv("DEPARTMENT_EOD_DSN", raising=False)
    monkeypatch.delenv("DEPARTMENT_EOD_DSN_FILE", raising=False)


def test_the_env_var_supplies_the_dsn(monkeypatch):
    monkeypatch.setenv("DEPARTMENT_EOD_DSN", DSN)
    assert source.load_dsn() == DSN


def test_the_env_var_wins_over_a_file(monkeypatch, tmp_path):
    f = tmp_path / "dsn.json"
    f.write_text(json.dumps({"dsn": "postgresql://file/one"}), encoding="utf-8")
    monkeypatch.setenv("DEPARTMENT_EOD_DSN", DSN)
    monkeypatch.setenv("DEPARTMENT_EOD_DSN_FILE", str(f))
    assert source.load_dsn() == DSN, "a deployment's own config must win"


def test_the_file_route_still_works(monkeypatch, tmp_path):
    """The in-house host depends on this; it must not have changed."""
    f = tmp_path / "dsn.json"
    f.write_text(json.dumps({"dsn": DSN}), encoding="utf-8")
    monkeypatch.setenv("DEPARTMENT_EOD_DSN_FILE", str(f))
    assert source.load_dsn() == DSN


@pytest.mark.parametrize("value", ["", "   ", "\t\n"])
def test_a_blank_env_var_is_not_a_dsn(monkeypatch, value):
    """Unset and empty must behave alike, or an empty variable in a
    deployment would be passed to psycopg2 as a connection string."""
    monkeypatch.setenv("DEPARTMENT_EOD_DSN", value)
    assert source.load_dsn() is None


def test_nothing_configured_is_none_not_an_error():
    assert source.load_dsn() is None


def test_a_surrounding_newline_is_stripped(monkeypatch):
    """`vercel env add` keeps a trailing newline from a piped value."""
    monkeypatch.setenv("DEPARTMENT_EOD_DSN", DSN + "\n")
    assert source.load_dsn() == DSN


# --- the credential must not appear in any output ---------------------------

def test_an_unconfigured_read_names_the_variable_not_a_value():
    out = source.read("SELECT 1", {})
    assert out.state == source.DB_UNAVAILABLE
    assert "DEPARTMENT_EOD_DSN_FILE" in out.error


def test_a_failing_connection_does_not_echo_the_dsn(monkeypatch):
    monkeypatch.setenv("DEPARTMENT_EOD_DSN", DSN)

    def boom(dsn, **kw):
        raise RuntimeError("could not connect")

    out = source.read("SELECT 1", {}, connect=boom)
    assert not out.ok
    assert "pw" not in out.error.split()
    assert DSN not in out.error
    assert DSN not in repr(out)


def test_an_injected_connect_never_picks_up_a_configured_dsn(monkeypatch):
    """`read` resolves the DSN only when it opens the connection itself.

    This looks like an omission and is a deliberate boundary: if an injected
    `connect` received whatever `load_dsn` found, the whole suite would
    behave differently on a machine that happens to have a credential file
    or `DEPARTMENT_EOD_DSN` exported - passing locally, failing in CI, or
    worse, quietly reaching a real database from a unit test. A test that
    injects `connect` supplies the DSN too, or gets None.
    """
    monkeypatch.setenv("DEPARTMENT_EOD_DSN", DSN)
    seen = {}

    def connect(dsn, **kw):
        seen["dsn"] = dsn
        raise RuntimeError("stop here")

    source.read("SELECT 1", {}, connect=connect)
    assert seen["dsn"] is None, "an injected connect reached a real DSN"


def test_an_injected_connect_uses_the_dsn_it_is_given(monkeypatch):
    monkeypatch.setenv("DEPARTMENT_EOD_DSN", "postgresql://env/one")
    seen = {}

    def connect(dsn, **kw):
        seen["dsn"] = dsn
        raise RuntimeError("stop here")

    source.read("SELECT 1", {}, dsn=DSN, connect=connect)
    assert seen["dsn"] == DSN


def test_read_only_options_still_accompany_an_env_dsn(monkeypatch):
    monkeypatch.setenv("DEPARTMENT_EOD_DSN", DSN)
    seen = {}

    def connect(dsn, **kw):
        seen.update(kw)
        raise RuntimeError("stop here")

    source.read("SELECT 1", {}, dsn=DSN, connect=connect)
    assert seen["options"] == source.READ_ONLY_OPTIONS
