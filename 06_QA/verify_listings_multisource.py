"""
Phase D + E: multi-source listing verification for the pilot's listing tasks.

For each SKU a listing task enumerates, this compares three read-only sources:

  * ledsone warehouse     (live quantity/status, already in the dataset)
  * Narthanan Configurator /api/local-products/export  (SKU, qty, status, Updated At)
  * Vintage Interior       /api/search-skus            (does the SKU exist there)

It then classifies, per the Phase D decision model, whether a change can be
PROVEN, whether the current state merely MATCHES the request, and whether an
actor can be identified (it cannot — no source carries one).

Strictly read-only: GET only, no mutation, nothing written back. Credentials
come from .secrets/tools.json and are never printed or saved.

Output: 05_Validation/<date>_listing_multisource_matrix.json  (+ console)
"""

from __future__ import annotations

import csv
import io
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "03_Data"
OUT = ROOT / "05_Validation"
SECRETS = ROOT / ".secrets" / "tools.json"
SL = ZoneInfo("Asia/Colombo")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"


def configurator_products(cfg: dict) -> dict:
    """SKU -> {price, quantity, status, updated_at} from the export."""
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept": "application/json"})
    tok = re.search(r'name="csrf-token"[^>]*content="([^"]+)"',
                    s.get(cfg["base"] + "/", timeout=30).text)
    h = {"X-Requested-With": "XMLHttpRequest", "Referer": cfg["base"] + "/",
         "Origin": cfg["base"]}
    if tok:
        h["X-CSRF-TOKEN"] = tok.group(1)
    s.post(cfg["base"] + cfg["login_path"],
           json={"email": cfg["email"], "password": cfg["password"]},
           headers=h, timeout=30)
    r = s.get(cfg["base"] + "/api/local-products/export", headers=h, timeout=90)
    r.encoding = "utf-8-sig"
    out: dict[str, dict] = {}
    reader = csv.DictReader(io.StringIO(r.text))
    for row in reader:
        sku = (row.get("SKU") or "").strip()
        if sku:
            out[sku] = {"price": row.get("Price"), "quantity": row.get("Quantity"),
                        "status": row.get("Status"),
                        "updated_at": row.get("Updated At")}
    return out


def vintage_skus(cfg: dict, wanted: set[str]) -> set[str]:
    """Which of the wanted SKUs the Vintage Interior account can see."""
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept": "application/json"})
    tok = re.search(r'name="csrf-token"[^>]*content="([^"]+)"',
                    s.get(cfg["base"] + "/", timeout=30).text)
    h = {"X-Requested-With": "XMLHttpRequest", "Referer": cfg["base"] + "/",
         "Origin": cfg["base"]}
    if tok:
        h["X-CSRF-TOKEN"] = tok.group(1)
    token = s.post(cfg["base"] + "/api/login",
                   json={"user_email": cfg["username"],
                         "user_password": cfg["password"]},
                   headers=h, timeout=30).json().get("token")
    s.headers["Authorization"] = f"Bearer {token}"
    prods = s.get(cfg["base"] + "/api/get-products", headers=h, timeout=60).json()
    have = {p.get("sku") for p in prods if isinstance(p, dict)}
    return wanted & have


def main() -> None:
    secrets = json.loads(SECRETS.read_text(encoding="utf-8"))
    ds = json.loads((DATA / "dataset_latest.json").read_text(encoding="utf-8"))
    work_date = ds["meta"]["work_date_sl"]

    rows = []
    for t in ds["tasks"]:
        for r in t.get("outcome_check", {}).get("results", []):
            rows.append({"task_ref": t["source_ref"], "employee": t["employee"],
                         "marketplace": r["marketplace"], "ident": r["ident"],
                         "sku": r["sku"], "stock_held": r["stock_held"],
                         "listing_shows": r["listing_shows"],
                         "ledsone_live_qty": r["live_quantity"],
                         "ledsone_state": r["state"],
                         "feed_predates_task": r["feed_predates_task"]})
    wanted = {r["sku"] for r in rows}

    cfg_prod, vi_have, errors = {}, set(), {}
    try:
        cfg_prod = configurator_products(secrets["configurator"])
    except Exception as exc:                              # noqa: BLE001
        errors["configurator"] = f"{type(exc).__name__}: {exc}"
    try:
        vi_have = vintage_skus(secrets["vintage_listings"], wanted)
    except Exception as exc:                              # noqa: BLE001
        errors["vintage_listings"] = f"{type(exc).__name__}: {exc}"

    matrix = []
    for r in rows:
        sku = r["sku"]
        cfg = cfg_prod.get(sku)
        in_vi = sku in vi_have

        # Phase D decision model.
        held, shown = r["stock_held"], r["listing_shows"]
        led = r["ledsone_live_qty"]
        if led is None:
            change = "NO_LISTING_ROW"
        elif r["ledsone_state"] == "PRE_EXISTING":
            change = "CURRENT_STATE_MATCHES_BUT_PREDATES_TASK"
        elif led >= (held or 0):
            change = "CURRENT_STATE_MATCHES_REQUEST"
        else:
            change = "CHANGE_NOT_PROVEN"

        # Source agreement on quantity (ledsone vs configurator).
        agree = None
        if cfg and cfg.get("quantity") not in (None, "") and led is not None:
            try:
                agree = int(float(cfg["quantity"])) == led
            except ValueError:
                agree = None

        matrix.append({
            **r,
            "configurator_qty": cfg.get("quantity") if cfg else None,
            "configurator_status": cfg.get("status") if cfg else None,
            "configurator_updated_at": cfg.get("updated_at") if cfg else None,
            "in_configurator_export": cfg is not None,
            "in_vintage_interior": in_vi,
            "sources_agree_on_qty": agree,
            "change_determination": change,
            "actor_determination": "ACTOR_NOT_VERIFIED",
            "qa_verdict": ("REVIEW" if change in (
                "CURRENT_STATE_MATCHES_REQUEST",
                "CURRENT_STATE_MATCHES_BUT_PREDATES_TASK") else "NOT VERIFIED"),
        })

    proven = sum(1 for m in matrix if m["change_determination"].startswith(
        "CHANGE_PROVEN"))
    matches = sum(1 for m in matrix
                  if m["change_determination"] == "CURRENT_STATE_MATCHES_REQUEST")
    predates = sum(1 for m in matrix if "PREDATES" in m["change_determination"])

    payload = {
        "generated_at_sl": datetime.now(SL).isoformat(),
        "work_date_sl": work_date,
        "access": "read-only; GET only; no source carries an editor/actor field",
        "sources": {
            "ledsone": "live listing quantity/status",
            "configurator_export_skus": len(cfg_prod),
            "vintage_interior_matched_skus": len(vi_have),
            "errors": errors,
        },
        "totals": {
            "listing_rows_checked": len(matrix),
            "distinct_skus": len(wanted),
            "change_proven": proven,
            "current_state_matches_no_proof": matches,
            "matches_but_predates_task": predates,
            "actor_attributed_changes_proven": 0,
            "in_configurator": sum(1 for m in matrix if m["in_configurator_export"]),
            "in_vintage_interior": sum(1 for m in matrix if m["in_vintage_interior"]),
        },
        "matrix": matrix,
    }

    OUT.mkdir(exist_ok=True)
    dest = OUT / f"{work_date}_listing_multisource_matrix.json"
    dest.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")

    t = payload["totals"]
    print(f"wrote {dest}\n")
    print(f"listing rows checked            {t['listing_rows_checked']}")
    print(f"distinct SKUs                   {t['distinct_skus']}")
    print(f"in Configurator export          {t['in_configurator']}")
    print(f"in Vintage Interior (20-scope)  {t['in_vintage_interior']}")
    print(f"CHANGE PROVEN                   {t['change_proven']}")
    print(f"current-state matches, no proof {t['current_state_matches_no_proof']}")
    print(f"matches but predates task       {t['matches_but_predates_task']}")
    print(f"actor-attributed changes proven {t['actor_attributed_changes_proven']}")
    if errors:
        print("source errors:", errors)


if __name__ == "__main__":
    main()
