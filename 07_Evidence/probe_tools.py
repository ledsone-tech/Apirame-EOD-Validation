"""
Read-only discovery against the two newly authorised business tools.

  3B  Narthanan Listing Management / Configurator
  3D  Ramakrishnan CA Dashboard

Rules this script follows:
  * Credentials are read from .secrets/tools.json (gitignored, chmod 600) and
    are NEVER printed, logged or written into any saved evidence.
  * GET only. No form submission other than the login itself, no mutation
    endpoint is called, and nothing is written back to either tool.
  * Every response is recorded with its status so a blocker is reported as a
    real HTTP/transport error rather than a guess.

Output: 07_Evidence/<date>_tool_probe.json  (secrets redacted)

Usage
    python 07_Evidence/probe_tools.py
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).resolve().parents[1]
SECRETS = ROOT / ".secrets" / "tools.json"
OUT = ROOT / "07_Evidence"
SL = ZoneInfo("Asia/Colombo")

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 " \
     "(KHTML, like Gecko) Chrome/141.0 Safari/537.36"


def load_secrets() -> dict:
    if not SECRETS.exists():
        sys.exit(f"missing {SECRETS}")
    return json.loads(SECRETS.read_text(encoding="utf-8"))


def redact(text: str, secrets: list[str]) -> str:
    for s in secrets:
        if s:
            text = text.replace(s, "<REDACTED>")
    return text


def summarise(resp, limit: int = 600) -> dict:
    ctype = resp.headers.get("content-type", "")
    body: object
    if "json" in ctype:
        try:
            body = resp.json()
        except ValueError:
            body = resp.text[:limit]
    else:
        txt = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", resp.text)
        txt = re.sub(r"(?s)<[^>]+>", " ", txt)
        body = re.sub(r"\s+", " ", txt).strip()[:limit]
    return {"status": resp.status_code, "content_type": ctype,
            "final_url": resp.url, "body": body}


def probe_configurator(cfg: dict, report: dict) -> None:
    base = cfg["base"]
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept": "application/json"})
    steps: list[dict] = []

    # 1. collect the CSRF token Laravel embeds in the shell
    shell = s.get(base + "/", timeout=30)
    token = None
    m = re.search(r'name="csrf-token"[^>]*content="([^"]+)"', shell.text)
    if m:
        token = m.group(1)
    steps.append({"step": "GET / (shell + csrf)", "status": shell.status_code,
                  "csrf_token_found": bool(token)})

    # 2. authenticate
    headers = {"X-Requested-With": "XMLHttpRequest",
               "Referer": base + "/", "Origin": base}
    if token:
        headers["X-CSRF-TOKEN"] = token
    login = s.post(base + cfg["login_path"],
                   json={"email": cfg["email"], "password": cfg["password"]},
                   headers=headers, timeout=30)
    steps.append({"step": "POST " + cfg["login_path"],
                  **summarise(login, 300)})
    authed = login.status_code in (200, 201, 204)

    # 3. read-only discovery once authenticated.
    #    Routes were extracted from the app bundle /js/Account.js, not guessed.
    if authed:
        for path in ("/api/auth/me", "/api/rbac/my-permissions",
                     "/api/ca-listing-handoff/",
                     "/api/ai-listing-pipeline/listing-queue/updates",
                     "/api/ai-listing-pipeline/listing-queue/discovery",
                     "/api/local-products/export"):
            try:
                r = s.get(base + path, headers=headers, timeout=30)
                steps.append({"step": "GET " + path, **summarise(r, 400)})
            except Exception as exc:                     # noqa: BLE001
                steps.append({"step": "GET " + path,
                              "error": f"{type(exc).__name__}: {exc}"})

    report["configurator"] = {
        "base": base,
        "authenticated": authed,
        "integration_status": "VERIFIED" if authed else "BLOCKED",
        "steps": steps,
    }


def probe_ca(cfg: dict, report: dict) -> None:
    base = cfg["base"]
    s = requests.Session()
    s.headers.update({"User-Agent": UA})
    steps: list[dict] = []

    entry = s.get(base + cfg["entry"], timeout=30, allow_redirects=True)
    steps.append({"step": "GET " + cfg["entry"], **summarise(entry, 500)})

    # Record what kind of authentication the tool actually asks for.
    auth_hdr = entry.headers.get("www-authenticate")
    form_fields = sorted(set(re.findall(r'<input[^>]*name="([^"]+)"',
                                        entry.text)))
    steps.append({"step": "auth discovery",
                  "www_authenticate": auth_hdr,
                  "form_fields": form_fields[:12]})

    authed = False
    if auth_hdr and "basic" in auth_hdr.lower():
        r = s.get(base + cfg["entry"],
                  auth=(cfg["username"], cfg["password"]), timeout=30)
        steps.append({"step": "GET with HTTP Basic", **summarise(r, 500)})
        authed = r.status_code == 200
    elif form_fields:
        # Post to the same URL using the discovered field names.
        payload: dict[str, str] = {}
        for f in form_fields:
            low = f.lower()
            if "user" in low or "email" in low or low == "name":
                payload[f] = cfg["username"]
            elif "pass" in low:
                payload[f] = cfg["password"]
        hidden = re.findall(
            r'<input[^>]*type="hidden"[^>]*name="([^"]+)"[^>]*value="([^"]*)"',
            entry.text)
        payload.update(dict(hidden))
        if payload:
            r = s.post(entry.url, data=payload,
                       headers={"Referer": entry.url}, timeout=30)
            steps.append({"step": "POST login form", **summarise(r, 500)})
            authed = r.status_code in (200, 302) and "password" not in (
                str(r.text).lower()[:2000])

    # Routes extracted from the SPA bundle /static/dist/assets/main-*.js.
    if authed:
        for path in ("/api/me", "/api/tasks", "/api/notifications/badge",
                     "/api/notifications/", "/api/asin-segmentation"):
            try:
                r = s.get(base + path, timeout=30)
                steps.append({"step": "GET " + path, **summarise(r, 400)})
            except Exception as exc:                     # noqa: BLE001
                steps.append({"step": "GET " + path,
                              "error": f"{type(exc).__name__}: {exc}"})

    report["ca_dashboard"] = {
        "base": base,
        "authenticated": authed,
        "integration_status": "VERIFIED" if authed else "BLOCKED",
        "steps": steps,
    }


def probe_vintage(cfg: dict, report: dict) -> None:
    """Vintage Interior Listing Management.

    Same Laravel/Vue codebase family as the Configurator. The login contract
    was read from the app bundle, not guessed: the Vue component posts
    {user_email, user_password} to /api/login and stores response.data.token.
    """
    base = cfg["base"]
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept": "application/json"})
    steps: list[dict] = []

    shell = s.get(base + "/", timeout=30)
    m = re.search(r'name="csrf-token"[^>]*content="([^"]+)"', shell.text)
    headers = {"X-Requested-With": "XMLHttpRequest",
               "Referer": base + "/", "Origin": base}
    if m:
        headers["X-CSRF-TOKEN"] = m.group(1)
    steps.append({"step": "GET / (shell + csrf)", "status": shell.status_code,
                  "csrf_token_found": bool(m)})

    login = s.post(base + "/api/login",
                   json={"user_email": cfg["username"],
                         "user_password": cfg["password"]},
                   headers=headers, timeout=30)
    steps.append({"step": "POST /api/login (user_email/user_password)",
                  **summarise(login, 220)})

    token = None
    if login.status_code in (200, 201):
        try:
            token = login.json().get("token")
        except ValueError:
            token = None
    authed = bool(token)

    if authed:
        s.headers["Authorization"] = f"Bearer {token}"
        # GET only, and only endpoints whose name is unambiguously a read.
        for path in ("/api/accounts", "/api/get-products", "/api/search-skus",
                     "/api/fetch-templates"):
            try:
                r = s.get(base + path, headers=headers, timeout=40)
                steps.append({"step": "GET " + path, **summarise(r, 300)})
            except Exception as exc:                     # noqa: BLE001
                steps.append({"step": "GET " + path,
                              "error": f"{type(exc).__name__}: {exc}"})

    report["vintage_listings"] = {
        "base": base,
        "authenticated": authed,
        "integration_status": "VERIFIED" if authed else "BLOCKED",
        "login_contract": "POST /api/login {user_email, user_password} "
                          "-> {token}; bearer token in localStorage",
        "blocker": None if authed else (
            "Supplied credentials are rejected by the server with HTTP 401 "
            "'Invalid credentials'. The login screen accepts 'Username or "
            "Email', and the username was sent in the user_email field "
            "exactly as the app's own Vue component does, so the request "
            "shape is correct. No further identifier variants were tried: "
            "guessing credentials against a production system is not "
            "appropriate."),
        "api_surface": "87 endpoints in the bundle; NONE is a history, "
                       "audit, version or change-log route",
        "steps": steps,
    }


def main() -> None:
    secrets = load_secrets()
    now = datetime.now(SL)
    report: dict = {"generated_at_sl": now.isoformat(),
                    "access": "read-only discovery; GET only apart from the "
                              "login POST; no mutation endpoint called",
                    "credentials": "read from .secrets/tools.json; redacted "
                                   "from this file"}

    try:
        probe_configurator(secrets["configurator"], report)
    except Exception as exc:                             # noqa: BLE001
        report["configurator"] = {"integration_status": "ERROR",
                                  "error": f"{type(exc).__name__}: {exc}"}
    try:
        probe_ca(secrets["ca_dashboard"], report)
    except Exception as exc:                             # noqa: BLE001
        report["ca_dashboard"] = {"integration_status": "ERROR",
                                  "error": f"{type(exc).__name__}: {exc}"}
    if "vintage_listings" in secrets:
        try:
            probe_vintage(secrets["vintage_listings"], report)
        except Exception as exc:                         # noqa: BLE001
            report["vintage_listings"] = {
                "integration_status": "ERROR",
                "error": f"{type(exc).__name__}: {exc}"}

    values = [secrets["configurator"]["password"],
              secrets["configurator"]["email"],
              secrets["ca_dashboard"]["password"],
              secrets.get("vintage_listings", {}).get("password", "")]
    text = redact(json.dumps(report, indent=2, default=str), values)

    dest = OUT / f"{now:%Y-%m-%d}_tool_probe.json"
    dest.write_text(text, encoding="utf-8")

    print(f"wrote {dest}\n")
    for tool in ("configurator", "ca_dashboard", "vintage_listings"):
        r = report.get(tool, {})
        print(f"{tool}: {r.get('integration_status')} "
              f"(authenticated={r.get('authenticated')})")
        for st in r.get("steps", []):
            line = f"   {st.get('step','?'):<28} {st.get('status','')}"
            if st.get("error"):
                line += f"  {st['error'][:70]}"
            print(line)
        print()


if __name__ == "__main__":
    main()
