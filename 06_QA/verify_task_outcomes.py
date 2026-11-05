"""
Verify Actual Employee Work Against Live Listing Values (read-only).

For EVERY assigned/open task of the five Utharsika-pilot members, compare the
task's EXPECTED OUTCOME against the ACTUAL CURRENT LISTING VALUE in the ledsone
warehouse - independent of the method or tool the employee may have used.

Two conclusions are kept strictly separate, per the brief:
  1. TASK OUTCOME  - does the current live listing match the requested result?
  2. ATTRIBUTION   - is there evidence THIS employee produced the change after
                     assignment?  (Audit log carries 0 pilot-member events in
                     accessible scope -> ACTOR_NOT_VERIFIED for every task.)

Where a value matches but attribution is missing we record OUTCOME_MATCH with
ACTOR_NOT_VERIFIED, never a verified completion.  Task types with no single
machine-checkable listing value (workflow "step N of 9", admin / message
tasks, Facebook - no ledsone table) are REVIEW/UNKNOWN with the reason stated.
We never report zero completion merely because the audit log is silent: the
current listing value is checked first.

Read-only throughout (sources.Source forces readonly+autocommit; the SQL guard
rejects any non-SELECT).  No secret values are printed or written.

Output:
  05_Validation/<date>_task_outcome_matrix.json       (task-by-task matrix)
  05_Validation/<date>_task_outcome_employee.md       (employee-wise report)
"""

from __future__ import annotations

import json
import pathlib
import re
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
from collector import sources  # noqa: E402  (read-only data access)

DATA = ROOT / "03_Data"
OUT = ROOT / "05_Validation"
EVID = ROOT / "07_Evidence"
SL = ZoneInfo("Asia/Colombo")

# Channel in the task title -> (ledsone table, set of "live" status values).
# status=None means the table carries no status column -> presence = listed.
CHANNELS = {
    "shopify organic": ("shopify_listings", {"active"}),
    "shopify": ("shopify_listings", {"active"}),
    "ebay": ("ebay_listings", {"Active"}),
    "amazon": ("amazon_listings", {"Active", "BUYABLE", "DISCOVERABLE"}),
    "b&q": ("bandq_listings", None),
}
# Channels with no read-only ledsone source of truth.
NO_SOURCE_CHANNELS = ("facebook",)

# Non-English (German / Italian / French) signals for the UK-English title
# check (BP-124). The task said "German", but a title in any non-English
# market language fails "rewrite to UK English" just the same.
FOREIGN = re.compile(
    r"[äöüßàèéìíòóùúâêîôûçñ]"                       # romance/germanic diacritics
    r"|\ber[- ]pack\b|kuppelf|f[öo]rmig|lampenschirm|packung|\bmit\b|\bund\b"
    r"|\bf[üu]r\b|gl[üu]hbirne"                     # German words
    r"|paralume|lampad|illuminazione|cucina|soggiorno|ricambio|sospensione"
    r"|\bper\b|\bstile\b|\bmoderno\b|\bretr"        # Italian words
    r"|abat[- ]?jour|\bpour\b|\bavec\b|\bampoule\b|luminaire",  # French words
    re.IGNORECASE,
)

# Explicit "not live" status values per channel.  eBay's status is blank for
# the large majority of live rows, so a blank/empty eBay status is NOT treated
# as inactive; only the values below are unambiguous "not live".
INACTIVE = {
    "amazon_listings": {"Inactive", "Incomplete"},
    "shopify_listings": {"draft", "archived", "unlisted"},
    "ebay_listings": set(),      # blank is normal; never fail on status alone
    "bandq_listings": set(),
}

# ledsone updated_at is a bulk feed-sync timestamp (same value across many
# unrelated SKUs), never a per-field edit time, so it is reported as such and
# never used as evidence that an employee edited the listing.
FEED_STAMP = "N/A (warehouse feed stamp, not an edit time)"


def classify(title: str) -> str:
    s = (title or "").lower()
    if s.startswith("publish ready content"):
        return "PUBLISH"
    if "buy box" in s or "buybox" in s:
        return "BUYBOX"
    if "title" in s and "amazon" in s:
        return "TITLE"
    if "quantity" in s or "stock" in s or re.search(r"\bqty\b", s):
        return "QUANTITY"
    if re.search(r"step \d+ of \d+", s):
        return "CONTENT_STEP"
    if "price" in s:
        return "PRICE"
    return "OTHER"


def parse_publish(title: str) -> tuple[str, str] | None:
    m = re.search(r"ready content:\s*([A-Z0-9][A-Z0-9\-]+)\s+on\s+(.+)$", title)
    if not m:
        return None
    return m.group(1), m.group(2).strip()


def to_dt(v) -> datetime | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


def after_assignment(updated, created_at) -> str:
    u, c = to_dt(updated), to_dt(created_at)
    if u is None or c is None:
        return "UNKNOWN"
    if u.tzinfo is None:
        u = u.replace(tzinfo=timezone.utc)
    if c.tzinfo is None:
        c = c.replace(tzinfo=timezone.utc)
    return "YES" if u > c else "NO"


def fetch_channel(led, table: str, skus: set[str]) -> dict[str, list[dict]]:
    """Live rows for a SKU set on one channel, keyed by the matched SKU.

    Matches sku OR mapped_sku (bundle key) and excludes wrong_sku!=0 rows,
    per the warehouse integrity rules.
    """
    if not skus:
        return {}
    has_mapped = table in ("shopify_listings", "amazon_listings",
                            "bandq_listings")
    key_cols = "sku, mapped_sku" if has_mapped else "sku, NULL AS mapped_sku"
    where_sku = ("(sku = ANY(%(s)s) OR mapped_sku = ANY(%(s)s))"
                 if has_mapped else "sku = ANY(%(s)s)")
    sql = (
        f"SELECT {key_cols}, title, status, updated_at "
        f"FROM listings.{table} "
        f"WHERE {where_sku} AND coalesce(wrong_sku, 0) = 0"
    )
    out: dict[str, list[dict]] = {}
    for r in led.query(sql, {"s": list(skus)}):
        for k in (r.get("sku"), r.get("mapped_sku")):
            if k in skus:
                out.setdefault(k, []).append(r)
    return out


def best_row(rows: list[dict], live_values) -> dict | None:
    """Prefer a live row; else the most recently updated row."""
    if not rows:
        return None
    if live_values is not None:
        live = [r for r in rows if r.get("status") in live_values]
        if live:
            rows = live
    # Prefer a row that actually carries a title, then the most recent.
    return sorted(rows, key=lambda r: (bool(r.get("title")),
                                       str(r.get("updated_at") or "")),
                  reverse=True)[0]


def main() -> None:
    ds = json.loads((DATA / "dataset_latest.json").read_text(encoding="utf-8"))
    tasks = ds["tasks"]
    work_date = ds["meta"]["work_date_sl"]

    # --- collect the SKUs we must look up, per channel table ---
    pub, title_tasks = [], []
    amazon_skus: set[str] = set()
    per_table: dict[str, set[str]] = {}
    for t in tasks:
        kind = classify(t.get("title", ""))
        if kind == "PUBLISH":
            pc = parse_publish(t["title"])
            if pc:
                sku, ch = pc
                chl = ch.lower()
                if any(n in chl for n in NO_SOURCE_CHANNELS):
                    pub.append((t, sku, ch, None, None))
                    continue
                table = next((tbl for key, (tbl, _) in CHANNELS.items()
                              if chl.startswith(key)), None)
                live = next((lv for key, (_, lv) in CHANNELS.items()
                             if chl.startswith(key)), None)
                if table:
                    per_table.setdefault(table, set()).add(sku)
                pub.append((t, sku, ch, table, live))
        elif kind == "TITLE":
            sk = re.findall(r"SKU\s+([A-Z0-9]{5,})", t["title"])
            if sk:
                amazon_skus.update(sk)
                title_tasks.append((t, sk))

    per_table.setdefault("amazon_listings", set()).update(amazon_skus)

    # --- one read-only query per channel table ---
    src = sources.ledsone()
    if not src.connect():
        print(f"ledsone UNAVAILABLE: {src.blocker}", file=sys.stderr)
        sys.exit(2)
    channel_rows: dict[str, dict[str, list[dict]]] = {}
    with src:
        for table, skus in per_table.items():
            channel_rows[table] = fetch_channel(src, table, skus)

    matrix: list[dict] = []

    def add(t, action, expected, actual, match, change, qa, why):
        matrix.append({
            "employee": t.get("employee"),
            "task_id": t.get("source_ref"),
            "type": classify(t.get("title", "")),
            "assigned_action": action,
            "expected_result": expected,
            "actual_result": actual,
            "my_work_status": "blank (no Col A status / Col K proof)",
            "outcome_match": match,          # YES / NO / UNKNOWN
            "change_after_assignment": change,
            "attribution": "ACTOR_NOT_VERIFIED",  # audit log: 0 pilot events
            "evidence": why["evidence"],
            "qa_decision": qa,               # PASS / FAIL / REVIEW
            "explanation": why["explanation"],
        })

    done = set()

    # ---- PUBLISH ----
    for t, sku, ch, table, live in pub:
        done.add(t["source_ref"])
        action = f"Publish ready content for {sku} on {ch}"
        expected = f"{sku} live on {ch} with the approved ready content"
        if table is None:  # Facebook etc.
            add(t, action, expected, "no ledsone source for this channel",
                "UNKNOWN", "UNKNOWN", "REVIEW",
                {"evidence": f"{ch} has no read-only listings table",
                 "explanation": "Channel not in the warehouse; outcome cannot "
                 "be checked against live data. Needs the channel's own tool."})
            continue
        rows = channel_rows.get(table, {}).get(sku, [])
        row = best_row(rows, live)
        if row is None:
            add(t, action, expected,
                f"no {table.split('_')[0]} listing row for {sku}",
                "NO", "UNKNOWN", "FAIL",
                {"evidence": f"listings.{table}: 0 rows for sku/mapped_sku "
                 f"{sku} (wrong_sku=0)",
                 "explanation": "No live listing exists for this SKU on the "
                 "channel, so the ready content is not published there."})
            continue
        status = row.get("status")
        inactive = status in INACTIVE.get(table, set())
        # ledsone updated_at is a bulk morning feed-sync stamp (uniform across
        # unrelated SKUs at ~08:01/09:01), NOT a per-field edit time, so it
        # cannot evidence an employee edit.  Do not derive activity from it.
        change = FEED_STAMP
        actual = (f"status={status!r}; title={str(row.get('title'))[:80]!r}; "
                  f"updated_at={row.get('updated_at')}")
        if inactive:
            # Unambiguous "not live" -> the ready content is not published live.
            add(t, action, expected, actual, "NO", change, "FAIL",
                {"evidence": f"listings.{table} row for {sku}",
                 "explanation": f"Listing status is {status!r} (not live), so "
                 "the approved content is not published live on this channel."})
            continue
        # Row present and not explicitly inactive: the listing is live/listed,
        # but whether the specific approved content (content_id) is the
        # published version cannot be confirmed from listing tables alone
        # (the ready-content draft is not exposed read-only) -> honest UNKNOWN.
        add(t, action, expected, actual, "UNKNOWN", change, "REVIEW",
            {"evidence": f"listings.{table} row for {sku}",
             "explanation": "Listing is live/listed on the channel, but "
             "whether the approved content_id is the version now published "
             "cannot be confirmed from listing tables alone; the warehouse "
             "updated_at is a bulk feed-sync stamp, not an edit time."})

    # ---- TITLE (Amazon) ----
    arows = channel_rows.get("amazon_listings", {})
    for t, skus in title_tasks:
        done.add(t["source_ref"])
        ref = t["source_ref"]
        for sku in skus:
            row = best_row(arows.get(sku, []), CHANNELS["amazon"][1])
            action = f"Fix Amazon title for {sku}"
            if row is None:
                add(t, action, "corrected UK-English / complete title",
                    f"no amazon listing row for {sku}", "UNKNOWN", "UNKNOWN",
                    "REVIEW", {"evidence": f"amazon_listings: 0 rows {sku}",
                               "explanation": "SKU not found; cannot check."})
                continue
            live_title = str(row.get("title") or "")
            change = FEED_STAMP
            ev = f"amazon_listings.title for {sku} = {live_title[:90]!r}"
            if ref == "BP-124":  # must no longer be German
                foreign = bool(FOREIGN.search(live_title))
                match = "NO" if foreign else "YES"
                qa = "FAIL" if foreign else "PASS"
                expl = ("Title is still in a non-English market language (German/"
                        "Italian/French signals) -> not rewritten to UK "
                        "English." if foreign else "Title shows no non-English "
                        "signals -> reads as UK English (outcome met; actor "
                        "still unverified).")
                add(t, "Rewrite Amazon title to UK English", "UK-English title",
                    live_title[:120], match, change, qa,
                    {"evidence": ev, "explanation": expl})
            elif ref == "BP-125":  # must be complete (carry dimensions)
                has_dim = bool(re.search(r"\d+\s*cm|\d+\s*mm|\d{2,}", live_title))
                match = "YES" if has_dim else "NO"
                qa = "PASS" if has_dim else "FAIL"
                expl = ("Title carries dimensions -> reads as complete." if
                        has_dim else "Title still lacks dimensions -> "
                        "incomplete.")
                add(t, "Complete Amazon title with dimensions",
                    "complete title with dimensions", live_title[:120],
                    match, change, qa, {"evidence": ev, "explanation": expl})

    # ---- QUANTITY: reuse the collector's outcome_check (already computed) ----
    for t in tasks:
        if t["source_ref"] in done:
            continue
        kind = classify(t.get("title", ""))
        oc = t.get("outcome_check") or {}
        if kind == "QUANTITY" and oc.get("results"):
            res = oc["results"]
            met = [r for r in res if r.get("state") in ("MET", "TARGET_MET")]
            pre = [r for r in res if "PRE" in str(r.get("state", ""))]
            total = len(res)
            if met and not pre:
                match, qa = "YES", "PASS"
            elif pre:
                match, qa = "UNKNOWN", "REVIEW"
            else:
                match, qa = "NO", "FAIL"
            add(t, "Raise listing quantity to the stock target",
                f"{total} enumerated listings at/above stock target",
                f"{len(met)}/{total} met; {len(pre)} pre-dated the task "
                f"(outcome_state={oc.get('outcome_state')})",
                match, "UNKNOWN", qa,
                {"evidence": "ledsone live quantity vs task target "
                 "(2026-11-05_listing_multisource_matrix.json)",
                 "explanation": "Quantity checked against live warehouse "
                 "value. Pre-dated feeds are not new work."})
            done.add(t["source_ref"])

    # ---- Everything else: no single checkable listing value ----
    REASONS = {
        "CONTENT_STEP": "Workflow checkpoint ('step N of 9'); no single live "
                        "listing value represents done.",
        "BUYBOX": "Expected outcome is buy-box win-rate >=50%, held in buy-box "
                  "metrics, not the listing tables.",
        "PRICE": "Price-band workflow step; target price band is not a single "
                 "stored listing value.",
        "PUBLISH": "Publish task without a parseable SKU/channel.",
        "OTHER": "Administrative / message / self-record task; no listing "
                 "outcome to verify.",
    }
    for t in tasks:
        if t["source_ref"] in done:
            continue
        kind = classify(t.get("title", ""))
        add(t, t.get("title", "")[:80], "n/a (not a single-value listing task)",
            "not checked against listing tables", "UNKNOWN", "UNKNOWN",
            "REVIEW", {"evidence": "task text",
                       "explanation": REASONS.get(kind, REASONS["OTHER"])})

    # --- summarise ---
    from collections import Counter
    by_match = Counter(m["outcome_match"] for m in matrix)
    by_qa = Counter(m["qa_decision"] for m in matrix)
    emp = {}
    for m in matrix:
        e = emp.setdefault(m["employee"], Counter())
        e[f"match_{m['outcome_match']}"] += 1
        e[f"qa_{m['qa_decision']}"] += 1
        e["total"] += 1

    report = {
        "generated_at_sl": datetime.now(SL).isoformat(),
        "work_date_sl": work_date,
        "access": "read-only; ledsone listings via sources.ledsone(); no "
                  "writes; no secret values emitted",
        "method": "Expected task outcome compared to actual current listing "
                  "value in ledsone (status/title/quantity/updated_at). "
                  "Outcome kept separate from attribution.",
        "attribution_note": "Narthanan audit log carries 0 pilot-member events "
                            "in accessible role-scope, so every task is "
                            "ACTOR_NOT_VERIFIED regardless of outcome.",
        "totals": {
            "tasks": len(matrix),
            "outcome_match": dict(by_match),
            "qa_decision": dict(by_qa),
            "verified_employee_completions": 0,
        },
        "by_employee": {e: dict(c) for e, c in emp.items()},
        "matrix": matrix,
    }
    OUT.mkdir(exist_ok=True)
    dest = OUT / f"{work_date}_task_outcome_matrix.json"
    dest.write_text(json.dumps(report, indent=2, default=str),
                    encoding="utf-8")

    # --- employee-wise markdown report (task-by-task matrix + per person) ---
    def esc(x):
        return str(x).replace("|", "\\|").replace("\n", " ")

    md = [f"# {work_date} — Actual Work vs Live Listing Values (Utharsika pilot)",
          "", f"*Generated {report['generated_at_sl']} · read-only · no writes.*",
          "", "**Method.** Every open task of the five members is compared "
          "against the actual current listing value in the ledsone warehouse "
          "(status / title / quantity / updated_at). Two conclusions are kept "
          "separate: the **task outcome** (does the live listing match the "
          "requested result?) and the **attribution** (did this employee "
          "produce it after assignment?).",
          "", "> **Attribution for every task is ACTOR_NOT_VERIFIED.** The "
          "Narthanan audit log carries 0 pilot-member events in the accessible "
          "role-scope, so no change can be tied to a pilot member — this is a "
          "coverage limit, not a verdict that nothing was done. Outcomes below "
          "are judged on the live listing value first, exactly as required.",
          "", "## Totals", "",
          f"- Tasks examined: **{len(matrix)}**",
          f"- Outcome match: " + ", ".join(f"**{k}** {v}"
                                            for k, v in by_match.items()),
          f"- QA decision: " + ", ".join(f"**{k}** {v}"
                                          for k, v in by_qa.items()),
          f"- Verified employee completions: **0** "
          "(no task both matched its target *and* carried actor evidence)",
          "", "## By employee", "",
          "| Employee | Tasks | Outcome YES | Outcome NO | UNKNOWN | FAIL | REVIEW | PASS |",
          "|---|--:|--:|--:|--:|--:|--:|--:|"]
    for e, c in sorted(emp.items(), key=lambda x: -x[1]["total"]):
        md.append(f"| {e} | {c['total']} | {c['match_YES']} | {c['match_NO']} "
                  f"| {c['match_UNKNOWN']} | {c['qa_FAIL']} | {c['qa_REVIEW']} "
                  f"| {c['qa_PASS']} |")

    md += ["", "## Decisive outcomes (listing value does not match the task)",
           "", "These are the only tasks where the live listing value "
           "contradicts the requested result. Everything else is UNKNOWN "
           "(listing live but content-match needs the ready-content draft "
           "source) or not a single-value listing task.", "",
           "| Task | Employee | Type | Expected | Actual live value | Why |",
           "|---|---|---|---|---|---|"]
    for m in matrix:
        if m["qa_decision"] == "FAIL":
            md.append(f"| {m['task_id']} | {m['employee']} | {m['type']} | "
                      f"{esc(m['expected_result'])[:60]} | "
                      f"{esc(m['actual_result'])[:70]} | "
                      f"{esc(m['explanation'])[:90]} |")

    md += ["", "## Full task-by-task matrix", "",
           "| Employee | Task | SKU/Type | Assigned action | Expected | "
           "Actual live value | My Work | Outcome | Change after assign | "
           "Attribution | QA | Explanation |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for m in sorted(matrix, key=lambda x: (x["employee"] or "", x["task_id"])):
        md.append(
            f"| {m['employee']} | {m['task_id']} | {m['type']} | "
            f"{esc(m['assigned_action'])[:48]} | {esc(m['expected_result'])[:40]} "
            f"| {esc(m['actual_result'])[:60]} | {esc(m['my_work_status'])[:18]} "
            f"| {m['outcome_match']} | {m['change_after_assignment']} | "
            f"{m['attribution']} | {m['qa_decision']} | "
            f"{esc(m['explanation'])[:80]} |")
    md += ["", "---", "", "**Read-only confirmation.** No production listing "
           "data was modified, no PostgreSQL writes were issued, no employee "
           "sheet was edited, and no secret value was printed. Facebook publish "
           "tasks have no ledsone source and are reported UNKNOWN, not failed.",
           ""]
    md_dest = OUT / f"{work_date}_task_outcome_employee.md"
    md_dest.write_text("\n".join(md), encoding="utf-8")

    print(f"wrote {dest}")
    print(f"wrote {md_dest}")
    print(f"tasks in matrix : {len(matrix)}")
    print(f"outcome_match   : {dict(by_match)}")
    print(f"qa_decision     : {dict(by_qa)}")
    for e, c in emp.items():
        print(f"  {e:12} total {c['total']:3}  "
              f"match YES={c['match_YES']} NO={c['match_NO']} "
              f"UNKNOWN={c['match_UNKNOWN']}")


if __name__ == "__main__":
    main()
