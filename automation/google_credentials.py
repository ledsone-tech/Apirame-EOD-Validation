"""
One place that turns a Google credential file into an authorised gspread client.

Why this exists
---------------
`publish_to_sheets.py` and `sync_queue_to_board.py` both called
`gspread.service_account(filename=...)`, which only accepts a **service
account** key. The credential this PC actually has is an **OAuth 2.0
installed-app client** (`client_secret_*.apps.googleusercontent.com.json`,
project `windows-automation-monitor`). Those are not interchangeable: a
service-account key carries its own private key and needs no human, while an
OAuth client only identifies the *application* and needs a one-time browser
consent from a real Google account.

So this module detects which kind of file it has been given and authorises
accordingly:

* **service account** - unchanged behaviour, no human involved.
* **OAuth installed app** - uses the stored refresh token if there is one;
  refreshes it silently when it has expired; and runs the browser consent
  flow **only** when explicitly asked with ``allow_browser=True``.

Nothing here ever prints or logs ``client_secret``, ``private_key``,
``refresh_token`` or ``access_token``.

Least privilege
---------------
One scope only: ``.../auth/spreadsheets``. That is enough to read and write
spreadsheets this account can already open, and it is strictly narrower than
``drive``. It grants no access to any other file in Drive.

(``drive.file`` would be narrower still, but it only ever sees files the app
itself created, so it cannot open the pre-existing operational workbook or an
employee's My Work sheet.)

Where the token lives
---------------------
Outside the repository, next to the database credential:

    ~/.eod_secrets/gsheets_token.json        (override: EOD_GSHEETS_TOKEN_FILE)

Authorise once, interactively::

    python automation/google_credentials.py --authorize

Inspect what is configured, without touching a secret::

    python automation/google_credentials.py --check
"""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
from pathlib import Path
from typing import Any, Callable

CRED_ENV = "EOD_GSHEETS_CRED_FILE"
TOKEN_ENV = "EOD_GSHEETS_TOKEN_FILE"

#: Least-privilege scope: read and write spreadsheets we can already open.
#:
#: **Do not widen this list.** It is what the stored production token was
#: granted, and `_oauth_credentials` refuses to open a browser on an
#: automated run - so a token that no longer covers these scopes makes the
#: 09:00 and 15:00 scheduled jobs fail with `CredentialError` until a human
#: re-consents. Apps Script access is additive and lives below, in its own
#: scope list with its own token file, so the two cannot interfere.
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

#: READ-ONLY Apps Script scopes, for inspecting a script project.
#:
#: Added 2026-11-30, after the account owner turned on the Google Apps
#: Script API, to lift the access blocker recorded in
#: `09_Documentation/APPS_SCRIPT_AUDIT_2026-11-30.md`.
#:
#: Every one is read-only. There is deliberately no `script.projects`
#: (write) scope: this path reads a project and must not be able to change
#: one, install a trigger or create a deployment.
#:
#: * `script.projects.readonly`    - the project's files and their source
#: * `script.processes`            - EXECUTION HISTORY. The point of the
#:   exercise: whether a function has ever actually run, and whether it ran
#:   from a trigger, a menu or the editor. There is no read-only variant of
#:   this scope; it grants listing processes, not starting one.
#: * `script.deployments.readonly` - any web app or API executable
APPS_SCRIPT_SCOPES = [
    "https://www.googleapis.com/auth/script.projects.readonly",
    "https://www.googleapis.com/auth/script.processes",
    "https://www.googleapis.com/auth/script.deployments.readonly",
]

#: The inspection credential: the spreadsheet scope PLUS the three above.
#:
#: The spreadsheet scope is kept so this one token can also resolve a
#: workbook while auditing. The production `SCOPES` list is **not** changed
#: and the production token file is **not** touched, which is what keeps the
#: scheduled jobs working through the re-consent.
AUDIT_SCOPES = SCOPES + APPS_SCRIPT_SCOPES

#: The WRITE scope, for creating a bound project and putting files in it.
#:
#: Kept apart from `AUDIT_SCOPES` and in its own token because it is the
#: only credential in this repository that can change an Apps Script
#: project - including Team 18's. `install_team_apps_script.py` is the
#: only intended caller, and it refuses `team18` outright and checks a
#: project's `parentId` against the team's own workbook before writing.
#:
#: `script.projects` supersedes `script.projects.readonly` (it grants
#: read as well), so the readonly entry is dropped rather than listed
#: twice. `script.deployments` is NOT here: installation creates no
#: deployment, and nothing installed is reachable over HTTP.
INSTALL_SCOPES = SCOPES + [
    "https://www.googleapis.com/auth/script.projects",
    "https://www.googleapis.com/auth/script.processes",
]

SECRETS_DIR = Path.home() / ".eod_secrets"
DEFAULT_TOKEN_FILE = SECRETS_DIR / "gsheets_token.json"

#: A SEPARATE token for the wider scopes. Two files, so authorising the
#: audit path can never invalidate the token the 09:00 job authorises with.
DEFAULT_AUDIT_TOKEN_FILE = SECRETS_DIR / "apps_script_audit_token.json"
AUDIT_TOKEN_ENV = "EOD_APPS_SCRIPT_TOKEN_FILE"

#: A THIRD token, for the write scope. Three files, so neither reading a
#: project nor installing one can invalidate the token the 09:00 job uses.
DEFAULT_INSTALL_TOKEN_FILE = SECRETS_DIR / "apps_script_install_token.json"
INSTALL_TOKEN_ENV = "EOD_APPS_SCRIPT_INSTALL_TOKEN_FILE"

SERVICE_ACCOUNT = "service_account"
OAUTH_CLIENT = "oauth_client"
UNKNOWN = "unknown"

#: Field names that must never reach stdout, a log or an exception message.
NEVER_LOG = ("client_secret", "private_key", "refresh_token", "access_token",
             "private_key_id")


class CredentialError(RuntimeError):
    """A credential is missing, unreadable or of a kind we cannot use."""


# ---------------------------------------------------------------------------
# Detection and safe description
# ---------------------------------------------------------------------------

def classify(payload: dict) -> str:
    """Return SERVICE_ACCOUNT, OAUTH_CLIENT or UNKNOWN for a parsed JSON file.

    A service-account key is a flat object with ``type == "service_account"``.
    An OAuth client config nests everything under ``installed`` or ``web``.
    """
    if payload.get("type") == SERVICE_ACCOUNT:
        return SERVICE_ACCOUNT
    if "installed" in payload or "web" in payload:
        return OAUTH_CLIENT
    return UNKNOWN


def load_payload(cred_file: Path) -> dict:
    try:
        with open(cred_file, encoding="utf-8") as fh:
            payload = json.load(fh)
    except FileNotFoundError:
        raise CredentialError(f"credential file not found: {cred_file}")
    except json.JSONDecodeError as exc:
        # Deliberately does not echo the file contents.
        raise CredentialError(
            f"credential file is not valid JSON: {cred_file} (line {exc.lineno})")
    if not isinstance(payload, dict):
        raise CredentialError(f"credential file is not a JSON object: {cred_file}")
    return payload


def describe(cred_file: Path) -> dict:
    """Safe metadata about a credential file. Never includes a secret."""
    payload = load_payload(cred_file)
    kind = classify(payload)
    out: dict[str, Any] = {"path": str(cred_file), "kind": kind}
    if kind == SERVICE_ACCOUNT:
        out["client_email"] = payload.get("client_email")
        out["project_id"] = payload.get("project_id")
        out["needs_browser_consent"] = False
    elif kind == OAUTH_CLIENT:
        block = payload.get("installed") or payload.get("web") or {}
        out["app_type"] = "installed" if "installed" in payload else "web"
        out["client_id"] = block.get("client_id")
        out["project_id"] = block.get("project_id")
        out["redirect_uris"] = block.get("redirect_uris")
        out["needs_browser_consent"] = True
    out["scopes"] = list(SCOPES)
    return out


def _assert_no_secret(text: str) -> None:
    """Guard: refuse to emit a string that carries a secret field name."""
    for field in NEVER_LOG:
        if field in text:
            raise CredentialError(
                f"refusing to print text containing {field!r}")


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

def credential_path(explicit: str | Path | None = None) -> Path:
    raw = explicit or os.environ.get(CRED_ENV)
    if not raw:
        raise CredentialError(
            f"{CRED_ENV} is not set. Point it at the Google credential file "
            f"(a service-account key, or an OAuth client_secret_*.json). "
            f"The file must live outside this repository.")
    return Path(raw).expanduser()


def token_path(explicit: str | Path | None = None) -> Path:
    raw = explicit or os.environ.get(TOKEN_ENV)
    return Path(raw).expanduser() if raw else DEFAULT_TOKEN_FILE


def audit_token_path(explicit: str | Path | None = None) -> Path:
    """Where the wider Apps Script token lives - never the production one."""
    raw = explicit or os.environ.get(AUDIT_TOKEN_ENV)
    return Path(raw).expanduser() if raw else DEFAULT_AUDIT_TOKEN_FILE


def apps_script_credentials(cred_file: str | Path | None = None,
                            token_file: str | Path | None = None,
                            *,
                            allow_browser: bool = False,
                            flow_runner: Callable[
                                [Path, list[str]], Any] | None = None):
    """RAW credentials carrying `AUDIT_SCOPES`, for the Apps Script API.

    Raw, not a gspread client: the Apps Script API is not a spreadsheet
    API, and the caller drives it with an `AuthorizedSession`.

    A SERVICE ACCOUNT cannot be used here and is refused rather than
    silently failing later. A bound script project belongs to the person
    who owns the spreadsheet; a service account is a different principal
    with no access to it, and `script.projects.getContent` would answer
    404 - which reads exactly like "no such project" and is the one wrong
    conclusion this whole exercise exists to avoid.
    """
    path = credential_path(cred_file)
    kind = classify(load_payload(path))

    if kind == SERVICE_ACCOUNT:
        raise CredentialError(
            f"{path} is a service-account key. The Apps Script API cannot "
            f"read a container-bound project with one: the project belongs "
            f"to the spreadsheet's owner, and a service account is a "
            f"different principal that would get 404 (indistinguishable "
            f"from 'no project'). Point "
            f"{CRED_ENV} at the OAuth client_secret_*.json instead.")

    if kind != OAUTH_CLIENT:
        raise CredentialError(
            f"{path} is not an OAuth client config; expected an "
            f"\"installed\"/\"web\" block.")

    return _oauth_credentials(path, audit_token_path(token_file),
                              allow_browser, flow_runner,
                              scopes=AUDIT_SCOPES)


def install_token_path(explicit: str | Path | None = None) -> Path:
    """Where the WRITE-scoped Apps Script token lives."""
    raw = explicit or os.environ.get(INSTALL_TOKEN_ENV)
    return Path(raw).expanduser() if raw else DEFAULT_INSTALL_TOKEN_FILE


def apps_script_install_credentials(
        cred_file: str | Path | None = None,
        token_file: str | Path | None = None,
        *,
        allow_browser: bool = False,
        flow_runner: Callable[[Path, list[str]], Any] | None = None):
    """RAW credentials carrying `INSTALL_SCOPES` - these can WRITE.

    The only credential here that can change an Apps Script project. Its
    caller is responsible for deciding WHICH project, and
    `install_team_apps_script.py` refuses Team 18 and verifies a
    project's `parentId` before writing to it.

    A service account is refused for the same reason as in
    `apps_script_credentials`: a bound project belongs to the
    spreadsheet's owner, and a service account would get 404.
    """
    path = credential_path(cred_file)
    kind = classify(load_payload(path))

    if kind == SERVICE_ACCOUNT:
        raise CredentialError(
            f"{path} is a service-account key. A container-bound Apps "
            f"Script project belongs to the spreadsheet's owner, so a "
            f"service account cannot create or write one. Point "
            f"{CRED_ENV} at the OAuth client_secret_*.json instead.")

    if kind != OAUTH_CLIENT:
        raise CredentialError(
            f"{path} is not an OAuth client config; expected an "
            f"\"installed\"/\"web\" block.")

    return _oauth_credentials(path, install_token_path(token_file),
                              allow_browser, flow_runner,
                              scopes=INSTALL_SCOPES)


def _store_token(creds: Any, dest: Path) -> None:
    """Write the refresh token outside the repo, readable only by this user."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(creds.to_json(), encoding="utf-8")
    try:                                    # best effort; no-op on some filesystems
        os.chmod(dest, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Authorisation
# ---------------------------------------------------------------------------

def _oauth_credentials(cred_file: Path, tok_file: Path, allow_browser: bool,
                       flow_runner: Callable[[Path, list[str]], Any] | None,
                       scopes: list[str] | None = None):
    """Stored token -> refresh -> (only if allowed) browser consent.

    `scopes` defaults to `SCOPES`, so every existing caller behaves exactly
    as it did before the Apps Script scopes were added.
    """
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    want = scopes if scopes is not None else SCOPES

    creds = None
    if tok_file.exists():
        try:
            creds = Credentials.from_authorized_user_file(str(tok_file), want)
        except ValueError:
            creds = None                    # malformed or wrong scopes: re-consent

    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        _store_token(creds, tok_file)
        return creds

    if not allow_browser:
        raise CredentialError(
            f"no usable Google token at {tok_file}. This credential is an OAuth "
            f"client, so it needs a one-time browser consent. Run:\n"
            f"    python automation/google_credentials.py --authorize\n"
            f"Automated runs never open a browser.")

    runner = flow_runner or _run_installed_app_flow
    creds = runner(cred_file, want)
    _store_token(creds, tok_file)
    return creds


def _run_installed_app_flow(cred_file: Path, scopes: list[str]):
    from google_auth_oauthlib.flow import InstalledAppFlow
    flow = InstalledAppFlow.from_client_secrets_file(str(cred_file), scopes)
    # Loopback redirect, matching the client's http://localhost entry.
    return flow.run_local_server(port=0, prompt="consent")


def authorize(cred_file: str | Path | None = None,
              token_file: str | Path | None = None,
              *,
              allow_browser: bool = False,
              gspread_module: Any = None,
              flow_runner: Callable[[Path, list[str]], Any] | None = None):
    """Return an authorised gspread client for either credential kind."""
    path = credential_path(cred_file)
    kind = classify(load_payload(path))

    if gspread_module is None:
        import gspread as gspread_module      # lazy: only --live needs it

    if kind == SERVICE_ACCOUNT:
        return gspread_module.service_account(filename=str(path))

    if kind == OAUTH_CLIENT:
        creds = _oauth_credentials(path, token_path(token_file),
                                   allow_browser, flow_runner)
        return gspread_module.authorize(creds)

    raise CredentialError(
        f"{path} is neither a service-account key nor an OAuth client config. "
        f"Expected either a top-level \"type\": \"service_account\", or an "
        f"\"installed\"/\"web\" block.")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _cli(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--check", action="store_true",
                    help="report what is configured; touches no secret")
    ap.add_argument("--authorize", action="store_true",
                    help="run the one-time browser consent and store the token")
    ap.add_argument("--cred-file", default=None)
    ap.add_argument("--token-file", default=None)
    args = ap.parse_args(argv)

    if not (args.check or args.authorize):
        ap.error("choose --check or --authorize")

    try:
        path = credential_path(args.cred_file)
        info = describe(path)
    except CredentialError as exc:
        print(f"BLOCKED: {exc}")
        return 2

    tok = token_path(args.token_file)
    print(f"credential file : {info['path']}")
    print(f"kind            : {info['kind']}")
    if info["kind"] == OAUTH_CLIENT:
        print(f"app type        : {info['app_type']}")
        print(f"client id       : {info['client_id']}")
    else:
        print(f"client email    : {info.get('client_email')}")
    print(f"project         : {info.get('project_id')}")
    print(f"scopes          : {', '.join(info['scopes'])}")
    print(f"token file      : {tok}  (exists: {tok.exists()})")
    print(f"browser needed  : {info['needs_browser_consent'] and not tok.exists()}")

    if args.check:
        return 0

    if info["kind"] == SERVICE_ACCOUNT:
        print("\nA service-account key needs no consent. Nothing to do.")
        return 0

    print("\nOpening the Google consent screen. Sign in as the account that "
          "can edit the Team 18 workbook.")
    try:
        authorize(path, tok, allow_browser=True)
    except CredentialError as exc:
        print(f"BLOCKED: {exc}")
        return 2
    print(f"Authorised. Token stored at {tok} (not in the repository).")
    return 0


if __name__ == "__main__":
    sys.exit(_cli())
