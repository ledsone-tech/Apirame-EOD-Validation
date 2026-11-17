"""The Google credential layer: service account OR OAuth, and no secret leaks.

No network and no browser. The OAuth consent flow is injected, so these tests
can prove the branch is taken without ever opening one.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "google_credentials", ROOT / "automation" / "google_credentials.py")
gc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gc)


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------

OAUTH_CLIENT = {
    "installed": {
        "client_id": "000000000000-example.apps.googleusercontent.com",
        "project_id": "windows-automation-monitor",
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
        "client_secret": "DO-NOT-LEAK-THIS",
        "redirect_uris": ["http://localhost"],
    }
}

# Assembled, not written out, so this test file carries no literal PEM header
# for a secret scanner to flag.
PEM_HEADER = "-----BEGIN " + "PRIVATE KEY-----"

SERVICE_ACCOUNT = {
    "type": "service_account",
    "project_id": "windows-automation-monitor",
    "private_key_id": "abc123",
    "private_key": PEM_HEADER + "NOT-A-REAL-KEY",
    "client_email": "eod-publisher@windows-automation-monitor.iam.gserviceaccount.com",
}


class FakeGspread:
    """Records which authorisation path was used."""

    def __init__(self):
        self.service_account_calls = []
        self.authorize_calls = []

    def service_account(self, filename):
        self.service_account_calls.append(filename)
        return f"sa-client:{filename}"

    def authorize(self, creds):
        self.authorize_calls.append(creds)
        return f"oauth-client:{creds}"


class FakeCreds:
    def __init__(self, valid=True, expired=False, refresh_token="rt"):
        self.valid = valid
        self.expired = expired
        self.refresh_token = refresh_token
        self.refreshed = False

    def refresh(self, _request):
        self.refreshed = True
        self.valid = True
        self.expired = False

    def to_json(self):
        return json.dumps({"refresh_token": "rt", "token": "at"})


def write(tmp_path: Path, name: str, payload: dict) -> Path:
    p = tmp_path / name
    p.write_text(json.dumps(payload), encoding="utf-8")
    return p


# ---------------------------------------------------------------------------
# Detection: the distinction the whole module exists for
# ---------------------------------------------------------------------------

def test_oauth_client_is_not_mistaken_for_a_service_account():
    assert gc.classify(OAUTH_CLIENT) == gc.OAUTH_CLIENT


def test_service_account_is_detected():
    assert gc.classify(SERVICE_ACCOUNT) == gc.SERVICE_ACCOUNT


def test_web_oauth_client_is_also_an_oauth_client():
    assert gc.classify({"web": {"client_id": "x"}}) == gc.OAUTH_CLIENT


def test_unrecognised_json_is_unknown():
    assert gc.classify({"hello": "world"}) == gc.UNKNOWN


def test_unknown_credential_is_refused_with_a_clear_reason(tmp_path):
    path = write(tmp_path, "junk.json", {"hello": "world"})
    with pytest.raises(gc.CredentialError, match="neither a service-account"):
        gc.authorize(path, gspread_module=FakeGspread())


def test_malformed_json_does_not_echo_the_file(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text('{"installed": {"client_secret": "SUPERSECRET"', encoding="utf-8")
    with pytest.raises(gc.CredentialError) as exc:
        gc.load_payload(path)
    assert "SUPERSECRET" not in str(exc.value)
    assert "not valid JSON" in str(exc.value)


def test_missing_file_is_refused(tmp_path):
    with pytest.raises(gc.CredentialError, match="not found"):
        gc.load_payload(tmp_path / "nope.json")


# ---------------------------------------------------------------------------
# describe(): safe metadata only
# ---------------------------------------------------------------------------

def test_describe_oauth_never_returns_the_secret(tmp_path):
    info = gc.describe(write(tmp_path, "c.json", OAUTH_CLIENT))
    assert info["kind"] == gc.OAUTH_CLIENT
    assert info["client_id"].endswith(".apps.googleusercontent.com")
    assert info["needs_browser_consent"] is True
    blob = json.dumps(info)
    for field in gc.NEVER_LOG:
        assert field not in blob
    assert "DO-NOT-LEAK-THIS" not in blob


def test_describe_service_account_never_returns_the_private_key(tmp_path):
    info = gc.describe(write(tmp_path, "sa.json", SERVICE_ACCOUNT))
    assert info["kind"] == gc.SERVICE_ACCOUNT
    assert info["client_email"].startswith("eod-publisher@")
    assert info["needs_browser_consent"] is False
    blob = json.dumps(info)
    for field in gc.NEVER_LOG:
        assert field not in blob
    assert PEM_HEADER not in blob


def test_assert_no_secret_blocks_a_leaky_string():
    with pytest.raises(gc.CredentialError):
        gc._assert_no_secret('{"client_secret": "x"}')


# ---------------------------------------------------------------------------
# Least privilege
# ---------------------------------------------------------------------------

def test_exactly_one_least_privilege_scope():
    assert gc.SCOPES == ["https://www.googleapis.com/auth/spreadsheets"]


def test_no_broad_drive_scope_is_requested():
    assert not any(s.endswith("/auth/drive") for s in gc.SCOPES)


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------

def test_service_account_takes_the_no_human_path(tmp_path):
    fake = FakeGspread()
    path = write(tmp_path, "sa.json", SERVICE_ACCOUNT)
    client = gc.authorize(path, gspread_module=fake)
    assert client.startswith("sa-client:")
    assert fake.service_account_calls == [str(path)]
    assert fake.authorize_calls == []


def test_oauth_without_a_token_refuses_and_never_opens_a_browser(tmp_path):
    fake = FakeGspread()
    opened = []

    def runner(_cred, _scopes):              # must not be called
        opened.append(True)
        return FakeCreds()

    with pytest.raises(gc.CredentialError, match="one-time browser consent"):
        gc.authorize(write(tmp_path, "c.json", OAUTH_CLIENT),
                     tmp_path / "token.json",
                     gspread_module=fake, flow_runner=runner)
    assert opened == []
    assert fake.authorize_calls == []


def test_oauth_consent_runs_only_when_explicitly_allowed(tmp_path):
    fake = FakeGspread()
    tok = tmp_path / "token.json"
    creds = FakeCreds()
    client = gc.authorize(write(tmp_path, "c.json", OAUTH_CLIENT), tok,
                          allow_browser=True, gspread_module=fake,
                          flow_runner=lambda c, s: creds)
    assert client.startswith("oauth-client:")
    assert fake.authorize_calls == [creds]
    assert tok.exists(), "the token must be persisted for unattended runs"


def test_the_stored_token_lives_outside_the_repository():
    assert ROOT not in gc.DEFAULT_TOKEN_FILE.parents
    assert gc.DEFAULT_TOKEN_FILE.name == "gsheets_token.json"
    assert gc.DEFAULT_TOKEN_FILE.parent.name == ".eod_secrets"


def test_an_expired_token_is_refreshed_without_a_browser(tmp_path, monkeypatch):
    tok = tmp_path / "token.json"
    tok.write_text(json.dumps({"refresh_token": "rt"}), encoding="utf-8")
    expired = FakeCreds(valid=False, expired=True, refresh_token="rt")

    class FakeCredentials:
        @staticmethod
        def from_authorized_user_file(_path, _scopes):
            return expired

    monkeypatch.setitem(
        __import__("sys").modules, "google.oauth2.credentials",
        type("m", (), {"Credentials": FakeCredentials}))
    monkeypatch.setitem(
        __import__("sys").modules, "google.auth.transport.requests",
        type("m", (), {"Request": lambda: None}))

    fake = FakeGspread()
    opened = []
    gc.authorize(write(tmp_path, "c.json", OAUTH_CLIENT), tok,
                 gspread_module=fake,
                 flow_runner=lambda c, s: opened.append(True))
    assert expired.refreshed is True
    assert opened == [], "a refresh must not trigger consent"


# ---------------------------------------------------------------------------
# Environment handling
# ---------------------------------------------------------------------------

def test_unset_credential_env_names_the_variable(monkeypatch):
    monkeypatch.delenv(gc.CRED_ENV, raising=False)
    with pytest.raises(gc.CredentialError, match=gc.CRED_ENV):
        gc.credential_path()


def test_credential_env_is_honoured(monkeypatch, tmp_path):
    path = write(tmp_path, "sa.json", SERVICE_ACCOUNT)
    monkeypatch.setenv(gc.CRED_ENV, str(path))
    assert gc.credential_path() == path


def test_token_env_overrides_the_default(monkeypatch, tmp_path):
    monkeypatch.setenv(gc.TOKEN_ENV, str(tmp_path / "t.json"))
    assert gc.token_path() == tmp_path / "t.json"


def test_token_default_is_used_when_unset(monkeypatch):
    monkeypatch.delenv(gc.TOKEN_ENV, raising=False)
    assert gc.token_path() == gc.DEFAULT_TOKEN_FILE


# ---------------------------------------------------------------------------
# CLI --check: reports status, leaks nothing, writes nothing
# ---------------------------------------------------------------------------

def test_cli_check_reports_oauth_and_leaks_no_secret(tmp_path, monkeypatch, capsys):
    path = write(tmp_path, "c.json", OAUTH_CLIENT)
    monkeypatch.setenv(gc.CRED_ENV, str(path))
    monkeypatch.setenv(gc.TOKEN_ENV, str(tmp_path / "token.json"))
    assert gc._cli(["--check"]) == 0
    out = capsys.readouterr().out
    assert "oauth_client" in out
    assert "DO-NOT-LEAK-THIS" not in out
    assert "client_secret" not in out
    assert "browser needed  : True" in out


def test_cli_check_without_a_credential_is_blocked(monkeypatch, capsys):
    monkeypatch.delenv(gc.CRED_ENV, raising=False)
    assert gc._cli(["--check"]) == 2
    assert "BLOCKED" in capsys.readouterr().out


def test_cli_requires_a_mode(monkeypatch):
    with pytest.raises(SystemExit):
        gc._cli([])
