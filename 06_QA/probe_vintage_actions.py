"""
Vintage Interior Listing Management - user-action / audit probe (read-only).

Logs in with the authorized account and looks for an activity / audit / history
feed that records WHO changed a listing and WHEN, so pilot-member listing
actions today can be attributed.  GET-only except the login POST; no RBAC
bypass; credentials read from .secrets and never printed.
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

import requests

ROOT = pathlib.Path(__file__).resolve().parents[1]


def main() -> None:
    c = json.loads((ROOT / ".secrets" / "tools.json").read_text(
        encoding="utf-8"))["vintage_listings"]
    base = c["base"].rstrip("/")
    s = requests.Session()
    s.headers.update({"User-Agent": "Mozilla/5.0",
                      "Accept": "text/html,application/json"})

    # 1) GET login page; harvest CSRF meta and scan the SPA for API routes.
    r = s.get(base + "/login", timeout=30, allow_redirects=True)
    html = r.text
    m = re.search(r'name="csrf-token"\s+content="([^"]+)"', html)
    tok = m.group(1) if m else None
    # Pull JS bundle URLs and scan them for /api/ route literals.
    bundles = re.findall(r'src="([^"]+\.js[^"]*)"', html)[:6]
    api_routes = set(re.findall(r'["\'`](/api/[A-Za-z0-9/_-]+)', html))
    for b in bundles:
        burl = b if b.startswith("http") else base + "/" + b.lstrip("/")
        try:
            js = s.get(burl, timeout=25).text
            api_routes |= set(re.findall(r'["\'`](/api/[A-Za-z0-9/_-]+)', js))
        except Exception:                               # noqa: BLE001
            pass
    api_routes = sorted(r for r in api_routes if len(r) < 60)

    login_report = {"login_page_status": r.status_code,
                    "csrf_found": bool(tok),
                    "api_routes_in_spa": api_routes[:60]}

    # 2) Sanctum SPA login: GET csrf-cookie, then POST with X-XSRF-TOKEN.
    s.get(base + "/sanctum/csrf-cookie", timeout=25)
    import urllib.parse
    xsrf = s.cookies.get("XSRF-TOKEN")
    h = {"Referer": base + "/login", "Origin": base,
         "Accept": "application/json", "Content-Type": "application/json",
         "X-Requested-With": "XMLHttpRequest"}
    if xsrf:
        h["X-XSRF-TOKEN"] = urllib.parse.unquote(xsrf)
    if tok:
        h["X-CSRF-TOKEN"] = tok
    body = {"user_email": c["username"], "user_password": c["password"]}
    lr = s.post(base + "/api/login", json=body, headers=h, timeout=30,
                allow_redirects=False)
    login_report["POST /api/login"] = lr.status_code
    if lr.status_code == 200:
        login_report["auth_endpoint"] = "/api/login"
        # Carry any returned bearer token for subsequent API calls.
        try:
            jt = lr.json()
            tkn = jt.get("token") or jt.get("access_token") or (
                jt.get("data") or {}).get("token")
            if tkn:
                s.headers["Authorization"] = f"Bearer {tkn}"
                login_report["bearer_token"] = True
        except ValueError:
            pass
    who = s.get(base + "/api/user", headers={"Accept": "application/json"},
                timeout=20)
    login_report["api_user_status"] = who.status_code
    login_report["authenticated"] = who.status_code == 200

    # 3) Probe candidate audit/activity endpoints.
    candidates = [
        "/audit-logs", "/api/audit-logs", "/api/role-audit-logs",
        "/activity", "/activity-log", "/activity-logs",
        "/api/activity", "/api/activity-log", "/api/activity-logs",
        "/logs", "/api/logs", "/history", "/api/history",
        "/api/user-actions", "/api/actions", "/api/audit",
        "/api/listings/activity", "/api/listing-logs", "/api/changes",
        "/api/user/activity", "/api/me", "/api/user",
    ]
    aj = {"X-Requested-With": "XMLHttpRequest", "Accept": "application/json"}
    if tok:
        aj["X-CSRF-TOKEN"] = tok
    probes = []
    for path in candidates:
        try:
            pr = s.get(base + path, headers=aj, timeout=25,
                       allow_redirects=False)
        except Exception as exc:                       # noqa: BLE001
            probes.append({"path": path, "status": f"ERR {type(exc).__name__}"})
            continue
        ct = pr.headers.get("content-type", "")
        is_json = "application/json" in ct
        body_keys, actor_fields, nrows = None, None, None
        if is_json:
            try:
                data = pr.json()
                if isinstance(data, dict):
                    body_keys = list(data.keys())[:12]
                    rows = data.get("data") or data.get("rows") or []
                    if isinstance(rows, list):
                        nrows = len(rows)
                        if rows and isinstance(rows[0], dict):
                            fields = list(rows[0].keys())
                            actor_fields = [f for f in fields if re.search(
                                r"user|actor|staff|by|name|email|who", f, re.I)]
                elif isinstance(data, list):
                    nrows = len(data)
                    if data and isinstance(data[0], dict):
                        body_keys = list(data[0].keys())[:12]
            except ValueError:
                is_json = False
        probes.append({"path": path, "status": pr.status_code,
                       "json": is_json,
                       "loc": pr.headers.get("location", "")[:40]
                       if pr.status_code in (301, 302) else "",
                       "rows": nrows, "keys": body_keys,
                       "actor_fields": actor_fields})

    out = {"base": base, "login": login_report, "probes": probes}
    dest = ROOT / "07_Evidence" / "2026-11-05_vintage_actions_probe.json"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(out, indent=2), encoding="utf-8")

    print("LOGIN:", json.dumps(login_report))
    print("\nENDPOINT PROBES (status | json | rows | actor_fields):")
    for p in probes:
        tag = ""
        if p.get("actor_fields"):
            tag = f"  <-- ACTOR FIELDS: {p['actor_fields']}"
        elif p.get("json") and p.get("rows") is not None:
            tag = f"  (json, {p['rows']} rows, keys={p.get('keys')})"
        print(f"  {p['status']!s:>6}  {p['path']:<26} "
              f"json={p.get('json')} rows={p.get('rows')}{tag}")
    print(f"\nwrote {dest}")


if __name__ == "__main__":
    main()
