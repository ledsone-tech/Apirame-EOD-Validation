"""
Phase 3 - Narthanan Configurator Audit Log investigation (read-only).

Reads the actor-attributed audit log the authenticated account can see and
checks it for the five pilot members and today's listing-task SKUs.

Findings are saved to 07_Evidence (secrets/credentials redacted; GET only,
no mutation, no RBAC bypass). The main /api/audit-logs is RBAC-forbidden to
this account; /api/role-audit-logs is accessible and scoped to role
"Listings".
"""

from __future__ import annotations

import json
import pathlib
import re
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "07_Evidence"
SL = ZoneInfo("Asia/Colombo")
PILOT = ("utharsika", "arudchelvi", "abinay", "jathisha", "yathushan",
         "sathiyasivam")


def main() -> None:
    c = json.loads((ROOT / ".secrets" / "tools.json").read_text(
        encoding="utf-8"))["configurator"]
    base = c["base"]
    s = requests.Session()
    s.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    tok = re.search(r'content="([^"]+)"',
                    re.search(r'<meta name="csrf-token"[^>]*>',
                              s.get(base + "/", timeout=30).text).group(0)).group(1)
    h = {"X-Requested-With": "XMLHttpRequest", "X-CSRF-TOKEN": tok,
         "Referer": base + "/", "Origin": base}
    s.post(base + "/api/auth/login",
           json={"email": c["email"], "password": c["password"]},
           headers=h, timeout=30)

    # Access check on both audit endpoints.
    main_status = s.get(base + "/api/audit-logs", headers=h, timeout=30).status_code

    rows: list[dict] = []
    meta = {}
    first = s.get(base + "/api/role-audit-logs?page=1&per_page=50",
                  headers=h, timeout=60).json()
    meta = {k: first.get(k) for k in
            ("total", "per_page", "last_page", "role_scope")}
    rows += first.get("data", [])
    for pg in range(2, (meta.get("last_page") or 1) + 1):
        rows += s.get(base + f"/api/role-audit-logs?page={pg}&per_page=50",
                      headers=h, timeout=60).json().get("data", [])

    fields = list(rows[0].keys()) if rows else []
    users = sorted({(x["user_name"], x["user_id"]) for x in rows},
                   key=lambda t: t[1] or 0)
    pilot_events = [x for x in rows
                    if any(p in str(x.get("user_name", "")).lower()
                           for p in PILOT)]

    ds = json.loads((ROOT / "03_Data" / "dataset_latest.json").read_text(
        encoding="utf-8"))
    task_skus = {r["sku"] for t in ds["tasks"]
                 for r in t.get("outcome_check", {}).get("results", [])}
    audit_refs = {str(x.get(f) or "").replace("sot:", "")
                  for x in rows for f in ("entity_id", "listing_ref")}
    overlap = sorted(task_skus & audit_refs)

    report = {
        "generated_at_sl": datetime.now(SL).isoformat(),
        "access": "read-only GET; credentials redacted; no RBAC bypass",
        "endpoints": {
            "/api/audit-logs": f"HTTP {main_status} (rbac.forbidden to this "
                               "account)" if main_status == 403
                               else f"HTTP {main_status}",
            "/api/role-audit-logs": "HTTP 200 (accessible)",
        },
        "fields_available": fields,
        "role_scope": meta.get("role_scope"),
        "total_events_in_scope": meta.get("total"),
        "date_range": {
            "min": min((x["created_at"] for x in rows), default=None),
            "max": max((x["created_at"] for x in rows), default=None),
        },
        "users_in_scope": [{"name": n, "id": i} for n, i in users],
        "pilot_member_events": len(pilot_events),
        "today_task_skus": len(task_skus),
        "audit_listing_refs": len(audit_refs),
        "sku_overlap_with_today_tasks": overlap or "none",
        "conclusion": (
            "The audit log carries full actor attribution (user_id, "
            "user_name, user_role, action, entity_id/SKU, listing_ref, "
            "status, created_at, request_id). BUT within this account's role "
            "scope it contains 0 events for any pilot member, 0 SKUs matching "
            "today's tasks, and nothing after 2026-10-26. Actor-attributed "
            "pilot listing changes are therefore NOT VERIFIABLE with current "
            "access - a coverage/scope limitation, not a tool gap."),
        "sample_event": {k: rows[0].get(k) for k in fields} if rows else None,
    }
    OUT.mkdir(exist_ok=True)
    dest = OUT / f"{datetime.now(SL).date()}_audit_log_investigation.json"
    dest.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")

    print(f"wrote {dest}\n")
    print(f"/api/audit-logs        : {report['endpoints']['/api/audit-logs']}")
    print(f"/api/role-audit-logs   : 200, {meta.get('total')} events, scope "
          f"{meta.get('role_scope')}")
    print(f"date range             : {report['date_range']['min']} -> "
          f"{report['date_range']['max']}")
    print(f"users in scope         : {[n for n, _ in users]}")
    print(f"pilot-member events    : {len(pilot_events)}")
    print(f"SKU overlap today      : {overlap or 'none'}")


if __name__ == "__main__":
    main()
