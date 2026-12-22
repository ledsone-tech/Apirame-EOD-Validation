"""Read-only client for the eBay Dashboard API.

SAFETY BY CONSTRUCTION. Every request passes through `_request`, which refuses any
method/path pair that is not on ALLOWED. The only non-GET calls permitted are the
session login and logout. There is no code path in this module that can POST, PUT,
PATCH or DELETE dashboard task data.

Credentials are read from a JSON file outside the repository and are never logged,
never printed and never placed in a URL or a process argument.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Iterator

import requests

BASE = os.environ.get("EBD_API_BASE", "https://ebay-dashboard.severdigitweb.uk/api/v1")
CSRF_COOKIE = "ebd_csrftoken"
CSRF_HEADER = "X-CSRFToken"

#: (method, exact path) pairs this collector may ever call.
ALLOWED: set[tuple[str, str]] = {
    ("GET", "/auth/csrf"),
    ("POST", "/auth/login"),
    ("POST", "/auth/logout"),
    ("GET", "/auth/me"),
    ("GET", "/lod/admin/tasks"),
    ("GET", "/aila/update-logs"),
}

#: Paths with an id in them. Still GET-only, and deliberately anchored so that
#: /lod/tasks/<id>/transition, /skip, /reassign and /exception can never match.
ALLOWED_PATTERNS: list[tuple[str, "re.Pattern[str]"]] = [
    ("GET", re.compile(r"^/lod/tasks/\d+$")),
]


def _is_allowed(method: str, path: str) -> bool:
    if (method, path) in ALLOWED:
        return True
    return any(m == method and p.match(path) for m, p in ALLOWED_PATTERNS)

#: Deliberately NOT ".ebd_secrets": that is one letter from the existing ".eod_secrets"
#: folder used by the PH/Team-18 work, and the two would be confused on sight.
DEFAULT_CREDENTIALS = Path.home() / ".ebay_dashboard_secrets" / "dashboard.json"


class NotAllowed(RuntimeError):
    """A call this collector is not permitted to make."""


class ApiError(RuntimeError):
    def __init__(self, status: int, payload: Any, request_id: str | None):
        self.status = status
        self.payload = payload
        self.request_id = request_id
        super().__init__("HTTP %s%s" % (status, " request_id=%s" % request_id if request_id else ""))


#: Windows hides known extensions, so saving "dashboard.json" in Notepad really writes
#: "dashboard.json.txt". Accept both rather than making anyone fight Explorer.
CREDENTIAL_NAMES = ("dashboard.json", "dashboard.json.txt", "dashboard.txt")

#: Values that are obviously a stand-in, not a secret. Login is rate-throttled and every
#: failure is audited, so a placeholder must never reach the server.
PLACEHOLDERS = {"pw", "password", "pass", "<password>", "<supplied out of band>", "xxx", "test"}

_EMAIL_KEYS = ("email", "user", "username", "login")
_PASSWORD_KEYS = ("password", "pass", "pwd")

#: Words people use to LABEL a value, in either column. "someone@example.com - mail"
#: and "Email - someone@example.com" mean the same thing.
_LABELS = {
    "mail": "email", "email": "email", "emailaddress": "email",
    "user": "email", "username": "email", "login": "email", "account": "email",
    "pw": "password", "pwd": "password", "pass": "password", "password": "password",
}


#: A complete address: a local part, an @, and a domain with a dot.
_FULL_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


def _parse_key_value(text: str) -> dict:
    """Parse the two plain-text credential styles used on this machine.

    1. ``Key - value`` lines, as in ordermanagement.txt.
    2. ``someone@example.com - thepassword`` lines, one account per line.

    For style 2 the first line carrying a COMPLETE email address wins; lines whose
    address has no domain are treated as incomplete and skipped, because an
    unfinished placeholder must never be sent to a throttled, audited login.
    """
    out: dict[str, str] = {}
    for line in text.splitlines():
        m = re.match(r"^\s*(.+?)\s*[-:_=]\s*(.+?)\s*$", line)
        if not m:
            continue
        left, right = m.group(1).strip(), m.group(2).strip()
        right_label = _LABELS.get(right.lower().replace(" ", ""))
        left_label = _LABELS.get(left.lower().replace(" ", ""))

        # "value - label" first: "someone@example.com - mail" means the LEFT side is
        # the address and "mail" is only naming it. Checked before the email branch,
        # which would otherwise take "mail" for the password.
        if right_label and not left_label:
            out.setdefault(right_label, left)
        elif left_label:
            out.setdefault(left_label, right)
        elif _FULL_EMAIL.match(left):
            out.setdefault("email", left)
            out.setdefault("password", right)
    return out


def _candidate_paths(path) -> list[Path]:
    if path:
        return [Path(path)]
    env = os.environ.get("EBD_CREDENTIALS")
    if env:
        return [Path(env)]
    folder = DEFAULT_CREDENTIALS.parent
    return [folder / name for name in CREDENTIAL_NAMES]


def load_credentials(path: str | os.PathLike | None = None) -> dict:
    """Read the dashboard login from a file. Values are never echoed anywhere.

    Accepts either JSON ({"email": ..., "password": ...}) or the plain
    'Key - value' lines used by the other credential files here.
    """
    tried = _candidate_paths(path)
    found = next((p for p in tried if p.exists()), None)
    if found is None:
        raise FileNotFoundError(
            "No dashboard credential file. Looked for: %s. Supply one through the approved "
            "secure channel; do not paste credentials into a terminal or a chat."
            % ", ".join(str(p) for p in tried)
        )

    text = found.read_text(encoding="utf-8-sig")
    try:
        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            raise ValueError
    except ValueError:
        parsed = _parse_key_value(text)

    lowered = {str(k).strip().lower(): v for k, v in parsed.items() if not str(k).startswith("_")}
    email = next((lowered[k] for k in _EMAIL_KEYS if lowered.get(k)), None)
    password = next((lowered[k] for k in _PASSWORD_KEYS if lowered.get(k)), None)

    if not email or not password:
        raise ValueError(
            "%s does not contain a usable email and password. Found keys: %s. Use either "
            'JSON {"email": "...", "password": "..."} or lines like "Email - someone@example.com".'
            % (found, sorted(lowered) or "none")
        )

    password = str(password).strip()
    if password.lower() in PLACEHOLDERS or len(password) < 4:
        raise ValueError(
            "%s still holds a placeholder password (%d characters). Login is rate-throttled and "
            "every failed attempt is written to the dashboard audit log, so this was not sent. "
            "Put the real password in that file." % (found, len(password))
        )

    return {"email": str(email).strip(), "password": password, "_source": str(found)}


class DashboardClient:
    def __init__(self, base: str = BASE, timeout: int = 30):
        self.base = base.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers["Accept"] = "application/json"
        self.me: dict | None = None

    # -- the single gate every call goes through -------------------------------------------
    def _request(self, method: str, path: str, **kw) -> requests.Response:
        if not _is_allowed(method, path):
            raise NotAllowed(
                "%s %s is not on this collector's allow-list. It is read-only by design." % (method, path)
            )
        headers = dict(kw.pop("headers", {}))
        if method != "GET":
            token = self.session.cookies.get(CSRF_COOKIE)
            if not token:
                raise RuntimeError("no CSRF cookie; call start() first")
            headers[CSRF_HEADER] = token
            headers.setdefault("Referer", self.base)
        resp = self.session.request(method, self.base + path, headers=headers, timeout=self.timeout, **kw)
        if resp.status_code >= 400:
            try:
                payload = resp.json()
            except ValueError:
                payload = resp.text[:400]
            rid = None
            if isinstance(payload, dict):
                rid = payload.get("request_id")
            raise ApiError(resp.status_code, payload, rid)
        return resp

    # -- session ---------------------------------------------------------------------------
    def start(self) -> None:
        self._request("GET", "/auth/csrf")

    def login(self, credentials: dict) -> dict:
        """One attempt only. The server throttles this endpoint; never retry in a loop."""
        self.start()
        resp = self._request("POST", "/auth/login", json={
            "email": credentials["email"],
            "password": credentials["password"],
        })
        self.me = resp.json()
        return self.me

    def whoami(self) -> dict:
        return self._request("GET", "/auth/me").json()

    def logout(self) -> None:
        try:
            self._request("POST", "/auth/logout")
        except ApiError:
            pass

    # -- the two read endpoints ------------------------------------------------------------
    def all_tasks_page(self, **params) -> dict:
        return self._request("GET", "/lod/admin/tasks", params=params).json()

    def update_logs_page(self, **params) -> dict:
        return self._request("GET", "/aila/update-logs", params=params).json()

    def task_detail(self, task_id: int) -> dict:
        """What the All Tasks 'View' button shows: GET /lod/tasks/{id}.

        Returns task (detail serializer), diff (the before/after pair), checklist,
        observations, baseline, action_plan, listing, pre_work_change, verification
        and exceptions. Read-only; an admin may view any task.
        """
        return self._request("GET", "/lod/tasks/%d" % int(task_id)).json()

    # -- pagination ------------------------------------------------------------------------
    def iter_pages(self, fetch, page_size: int = 200, pause: float = 0.2, **params) -> Iterator[dict]:
        """Walk a DRF PageNumberPagination response. page_size hard max is 200."""
        page_size = min(int(page_size), 200)
        page = 1
        while True:
            payload = fetch(page=page, page_size=page_size, **params)
            yield payload
            if not payload.get("next"):
                return
            page += 1
            if page > 500:
                raise RuntimeError("refusing to page past 500 pages")
            time.sleep(pause)

    def collect(self, fetch, **params) -> tuple[list[dict], dict]:
        """Every row across all pages, plus the first page's envelope (count, summary...)."""
        rows: list[dict] = []
        envelope: dict = {}
        for i, payload in enumerate(self.iter_pages(fetch, **params)):
            if i == 0:
                envelope = {k: v for k, v in payload.items() if k != "results"}
            rows.extend(payload.get("results") or [])
        return rows, envelope
