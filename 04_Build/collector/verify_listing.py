"""
Independent outcome verification for listing tasks.

The PH task text states its own acceptance test, e.g.

    HOW WE WILL KNOW IT WORKED: column K has the upload confirmation link,
    and tomorrow morning's stock scan no longer shows them as hiding stock.

So we do not invent a quality rule. We parse the listings the task itself
enumerates, read the live listing state from the ledsone warehouse, and
report whether the stated target was reached.

Two guards keep this honest:

  1. TEMPORAL GUARD - a listing whose feed row was last refreshed BEFORE
     the task was created cannot evidence work done for that task. It is
     reported as PRE_EXISTING, never as a pass.

  2. COVERAGE - PH task details often enumerate only the largest items
     ("showing the 8 biggest - 4 more listings are in the same state").
     We report verified_of_claimed so partial coverage is never read as
     full verification.
"""

from __future__ import annotations

import re

from .rules import (OUTCOME_NOT_MET, OUTCOME_PRE_EXISTING, OUTCOME_UNAVAILABLE,
                    OUTCOME_VERIFIED, SL)

# "3. Amazon | B0FZK7QKYM | ENC8104 | 20 in the warehouse | listing shows 10 | ..."
_ITEM_LINE = re.compile(
    r"^\s*\d+\.\s*"
    r"(?P<marketplace>[A-Za-z][A-Za-z ]*?)\s*\|\s*"
    r"(?P<ident>[^|]+?)\s*\|\s*"
    r"(?P<sku>[^|]+?)\s*\|"
    r"(?P<rest>.*)$",
    re.M)

_HELD = re.compile(r"(?P<n>\d+)\s+in the warehouse", re.I)
_SHOWN = re.compile(r"listing shows\s+(?P<n>\d+)", re.I)
_TRUNCATED = re.compile(
    r"showing the\s+(?P<shown>\d+)\s+biggest\s*[-–—]\s*"
    r"(?P<more>\d+)\s+more", re.I)
_HEADLINE_COUNT = re.compile(r"^\s*(?P<n>\d+)\s+(listing|Amazon listing)", re.I)


def parse_listing_task(text: str, detail: str | None) -> dict:
    """Extract the enumerated listings and the task's stated scope."""
    detail = detail or ""
    items = []
    for m in _ITEM_LINE.finditer(detail):
        rest = m.group("rest")
        held = _HELD.search(rest)
        shown = _SHOWN.search(rest)
        items.append({
            "marketplace": m.group("marketplace").strip(),
            "ident": m.group("ident").strip(),
            "sku": m.group("sku").strip(),
            "stock_held": int(held.group("n")) if held else None,
            "listing_shows": int(shown.group("n")) if shown else None,
        })

    claimed = None
    headline = _HEADLINE_COUNT.match(text or "")
    if headline:
        claimed = int(headline.group("n"))

    trunc = _TRUNCATED.search(detail)
    if trunc and claimed is None:
        claimed = int(trunc.group("shown")) + int(trunc.group("more"))

    quantity_task = any(
        i["stock_held"] is not None and i["listing_shows"] is not None
        for i in items)

    return {
        "items": items,
        "enumerated": len(items),
        "claimed_total": claimed if claimed is not None else len(items),
        "truncated": bool(trunc),
        "is_quantity_task": quantity_task,
    }


_LIVE_SQL = """
WITH want AS (
    SELECT * FROM unnest(
        %(marketplaces)s::text[], %(idents)s::text[], %(skus)s::text[]
    ) AS t(marketplace, ident, sku)
),
live AS (
    SELECT 'eBay'::text AS marketplace, item_id AS ident, sku,
           quantity, status, updated_at
      FROM listings.ebay_listings
     WHERE wrong_sku = 0 AND item_id = ANY(%(idents)s::text[])
    UNION ALL
    SELECT 'Amazon'::text, asin, sku, quantity, status, updated_at
      FROM listings.amazon_listings
     WHERE wrong_sku = 0 AND asin = ANY(%(idents)s::text[])
),
pick AS (
    SELECT DISTINCT ON (marketplace, ident, sku)
           marketplace, ident, sku, quantity, status, updated_at
      FROM live
     ORDER BY marketplace, ident, sku, updated_at DESC NULLS LAST
)
SELECT w.marketplace, w.ident, w.sku,
       p.quantity AS live_quantity, p.status AS live_status,
       p.updated_at AS feed_updated_at
  FROM want w
  LEFT JOIN pick p
    ON p.marketplace = w.marketplace AND p.ident = w.ident AND p.sku = w.sku
"""


def verify_quantity_task(source, parsed: dict, task_created_at) -> dict:
    """Check each enumerated listing's live quantity against stock held.

    `source` is a connected sources.Source for the ledsone warehouse.
    `task_created_at` is the task's created_at (tz-aware).
    """
    items = [i for i in parsed["items"]
             if i["stock_held"] is not None and i["listing_shows"] is not None]
    if not items:
        return {"outcome_state": OUTCOME_UNAVAILABLE,
                "reason": "task does not enumerate quantity targets",
                "checked": 0, "results": []}

    # eBay item numbers are all digits; ASINs are not. Normalise the
    # marketplace label so the SQL union matches.
    def mkt(item):
        label = item["marketplace"].lower()
        if "ebay" in label:
            return "eBay"
        if "amazon" in label:
            return "Amazon"
        return item["marketplace"]

    params = {
        "marketplaces": [mkt(i) for i in items],
        "idents": [i["ident"] for i in items],
        "skus": [i["sku"] for i in items],
    }
    try:
        rows = source.query(_LIVE_SQL, params)
    except Exception as exc:                          # noqa: BLE001
        return {"outcome_state": OUTCOME_UNAVAILABLE,
                "reason": f"ledsone lookup failed: {type(exc).__name__}",
                "checked": 0, "results": []}

    by_key = {(r["marketplace"], r["ident"], r["sku"]): r for r in rows}

    results = []
    for item in items:
        key = (mkt(item), item["ident"], item["sku"])
        row = by_key.get(key)
        live_qty = row["live_quantity"] if row else None
        feed_at = row["feed_updated_at"] if row else None

        if feed_at is not None and feed_at.tzinfo is None:
            feed_at = feed_at.replace(tzinfo=SL)

        stale = (feed_at is not None and task_created_at is not None
                 and feed_at < task_created_at)

        if live_qty is None:
            state = "NO_LISTING_ROW"
            note = ("no listing row with wrong_sku=0 for this "
                    "marketplace/ident/SKU - mapping needs review")
        elif live_qty >= item["stock_held"]:
            state = "PRE_EXISTING" if stale else "FIXED"
            note = (
                f"live quantity {live_qty} meets stock held "
                f"{item['stock_held']}"
                + (f", but the listing feed was last refreshed "
                   f"{feed_at:%Y-%m-%d %H:%M} which is BEFORE the task was "
                   f"created {task_created_at:%Y-%m-%d %H:%M} - this state "
                   "predates the task" if stale else ""))
        elif live_qty > item["listing_shows"]:
            state = "PARTIAL"
            note = (f"live quantity {live_qty} improved from "
                    f"{item['listing_shows']} but is still below stock held "
                    f"{item['stock_held']}")
        else:
            state = "STILL_HIDING"
            note = (f"live quantity {live_qty} still at or below the "
                    f"reported {item['listing_shows']}")

        results.append({**item, "marketplace": mkt(item),
                        "live_quantity": live_qty,
                        "live_status": row["live_status"] if row else None,
                        "feed_updated_at": feed_at.isoformat() if feed_at else None,
                        "feed_predates_task": stale,
                        "state": state, "note": note})

    fixed = [r for r in results if r["state"] == "FIXED"]
    pre = [r for r in results if r["state"] == "PRE_EXISTING"]

    if fixed and len(fixed) == len(results):
        outcome = OUTCOME_VERIFIED
        reason = (f"all {len(results)} enumerated listings now meet their "
                  "stock target, refreshed after the task was created")
    elif fixed:
        outcome = OUTCOME_NOT_MET
        reason = (f"only {len(fixed)} of {len(results)} enumerated listings "
                  "meet their stock target")
    elif pre:
        outcome = OUTCOME_PRE_EXISTING
        reason = (f"{len(pre)} of {len(results)} listings already met the "
                  "target before the task was created; no post-task change "
                  "is observable")
    else:
        outcome = OUTCOME_NOT_MET
        reason = (f"none of the {len(results)} enumerated listings meet "
                  "their stock target")

    return {
        "outcome_state": outcome,
        "reason": reason,
        "checked": len(results),
        "enumerated": parsed["enumerated"],
        "claimed_total": parsed["claimed_total"],
        "coverage_note": (
            f"verified {len(results)} of {parsed['claimed_total']} listings "
            "named by the task"
            + (" (the task detail lists only the largest items)"
               if parsed["truncated"] else "")),
        "results": results,
    }
