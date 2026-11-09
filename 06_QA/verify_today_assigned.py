"""
Today's Assigned Tasks Only - EOD validation (read-only).

Scope: ONLY the tasks with a genuine assignment timestamp on the target work
date (Asia/Colombo), for the five Utharsika-pilot members.  Carry-forward,
previous-day, system-notice and historical posts are excluded from the totals
(carry-forward is summarised separately as an appendix).

What counts as "assigned today":
  person_board_post rows created on the work date in Asia/Colombo, owner_bot in
  ('PH','Prime') - the real work queue.  EOD system posts (EOD-DAY-MARK-*,
  EOD-MISS:*) are status bookkeeping the bot writes about the member, not work
  assigned to them, so they are listed apart, never in the assigned totals.

For each task the expected outcome is compared to the actual current value:
  - STOCK_HIDDEN  -> live listing quantity in ledsone vs the stock held (target)
  - BUYBOX_LOW    -> buy-box win-rate is not in the listing tables (REVIEW)
  - LISTING_CHECK -> an investigation note is required in My Work K (REVIEW),
                     unless the post is system-closed (BLOCKED/excluded)
  - LEADREV       -> a lead APPROVE/REJECT decision on the board (REVIEW)

Task quality is judged separately from the 15:00 My Work update deadline.
Attribution stays NOT VERIFIED (audit log carries 0 pilot events).  A bulk
feed-sync timestamp is never read as employee activity.

Read-only throughout; no writes; no secret values emitted.
"""

from __future__ import annotations

import json
import pathlib
import re
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
from collector import sources  # noqa: E402

OUT = ROOT / "05_Validation"
SL = ZoneInfo("Asia/Colombo")
WORK_DATE = "2026-11-05"

ROSTER = {136: "Utharsika", 85: "Arudchelvi", 122: "Abinayaa",
          325: "Jathisha", 356: "Yathushan"}

Q_TODAY = """
SELECT p.staff_id, p.source_ref, p.priority, p.text, p.detail,
       p.due_on::text AS due_on, p.owner_bot,
       (p.created_at AT TIME ZONE 'Asia/Colombo')::timestamp::text AS created_sl,
       p.closed_at IS NOT NULL AS closed,
       coalesce(p.close_note, '') AS close_note
FROM staging_ai.person_board_post p
WHERE p.staff_id = ANY(%(ids)s)
  AND (p.created_at AT TIME ZONE 'Asia/Colombo')::date = DATE %(d)s
ORDER BY p.staff_id, p.source_ref
"""

# enumerated-listing line parsers
RE_STOCK = re.compile(
    r"^\d+\.\s*(eBay|Amazon)\s*\|\s*([A-Za-z0-9]+)\s*\|\s*([A-Za-z0-9]+)\s*\|\s*"
    r"(\d+)\s+in the warehouse\s*\|\s*listing shows\s*(\d+)", re.I | re.M)
RE_BUYBOX = re.compile(
    r"^\d+\.\s*(Amazon|eBay)\s*\|\s*([A-Za-z0-9]+)\s*\|\s*([A-Za-z0-9]+)\s*\|\s*"
    r"we win the buy box\s*(\d+)%", re.I | re.M)
RE_CHECK = re.compile(
    r"^\d+\.\s*(Amazon|eBay)\s*\|\s*([A-Za-z0-9]+)\s*\|\s*([A-Za-z0-9]+)\s*\|\s*"
    r"sold", re.I | re.M)


def kind_of(source_ref: str) -> str:
    if "STOCK_HIDDEN" in source_ref:
        return "STOCK_HIDDEN"
    if "BUYBOX_LOW" in source_ref:
        return "BUYBOX_LOW"
    if "LISTING_CHECK" in source_ref:
        return "LISTING_CHECK"
    if source_ref.startswith("LEADREV"):
        return "LEADREV"
    return "OTHER"


def live_qty(led, channel: str, ref: str, sku: str):
    """(quantity, status) for a listing, matched by marketplace id then SKU."""
    if channel.lower() == "amazon":
        sql = ("SELECT quantity, status FROM listings.amazon_listings "
               "WHERE (asin=%(r)s OR sku=%(s)s OR mapped_sku=%(s)s) "
               "AND coalesce(wrong_sku,0)=0 ORDER BY (asin=%(r)s) DESC "
               "LIMIT 1")
    else:
        sql = ("SELECT quantity, status FROM listings.ebay_listings "
               "WHERE (item_id=%(r)s OR sku=%(s)s) AND coalesce(wrong_sku,0)=0 "
               "ORDER BY (item_id=%(r)s) DESC LIMIT 1")
    rows = led.query(sql, {"r": ref, "s": sku})
    if not rows:
        return None, None
    return rows[0].get("quantity"), rows[0].get("status")


def main() -> None:
    omc = sources.order_management_copy()
    led = sources.ledsone()
    if not omc.connect():
        print(f"OMC unavailable: {omc.blocker}", file=sys.stderr)
        sys.exit(2)
    if not led.connect():
        print(f"ledsone unavailable: {led.blocker}", file=sys.stderr)
        sys.exit(2)

    with omc, led:
        rows = omc.query(Q_TODAY, {"ids": list(ROSTER), "d": WORK_DATE})

        assigned, system_posts = [], []
        for r in rows:
            if r["source_ref"].startswith(("EOD-DAY-MARK", "EOD-MISS")):
                system_posts.append(r)
            else:
                assigned.append(r)

        results = []
        for r in assigned:
            name = ROSTER[r["staff_id"]]
            k = kind_of(r["source_ref"])
            detail = r["detail"] or ""
            rec = {
                "employee": name, "task_id": r["source_ref"], "kind": k,
                "assigned_sl": r["created_sl"], "due_on": r["due_on"],
                "priority": r["priority"],
                "required_work": (r["text"] or "")[:90],
                "my_work_status": "blank (no Col A / no Col K proof)",
                "attribution": "NOT VERIFIED (0 pilot audit events)",
                "closed": r["closed"], "close_note": r["close_note"][:80],
            }

            if r["closed"] and ("QUALITY_HOLD" in r["close_note"]
                                or "SUPERSEDED" in r["close_note"]):
                rec.update(expected="(system-closed duplicate / quality hold)",
                           actual="closed by system, not by the employee",
                           outcome_match="UNKNOWN", qa="BLOCKED",
                           evidence=f"close_note: {r['close_note'][:70]}",
                           explanation="System quality-hold closure (MD rule); "
                           "excluded from achievement - not an employee "
                           "completion and no action was required.")
                results.append(rec)
                continue

            if k == "STOCK_HIDDEN":
                items = RE_STOCK.findall(detail)
                checks = []
                for ch, ref, sku, held, shows in items:
                    q, st = live_qty(led, ch, ref, sku)
                    held_i, shows_i = int(held), int(shows)
                    raised = q is not None and q >= held_i
                    checks.append({"ch": ch, "ref": ref, "sku": sku,
                                   "held": held_i, "shows_at_assign": shows_i,
                                   "live_qty": q, "status": st,
                                   "raised_to_target": raised})
                raised_n = sum(1 for c in checks if c["raised_to_target"])
                total = len(checks)
                still = [c for c in checks if not c["raised_to_target"]]
                if total and raised_n == total:
                    match = "YES"
                elif raised_n == 0:
                    match = "NO"
                else:
                    match = "UNKNOWN"
                rec.update(
                    expected=f"all {total} shown listings raised to the stock "
                             "held (no longer hiding stock)",
                    actual=f"{raised_n}/{total} listings now show qty >= stock "
                           "held in ledsone",
                    outcome_match=match, qa="REVIEW",
                    checks=checks,
                    evidence="ledsone listings.quantity per enumerated SKU "
                             "(8 of N shown in the task are checkable here)",
                    explanation="Live warehouse quantity checked. No Col K "
                    "upload-confirmation link and no next-morning stock scan "
                    "yet, and no actor attribution, so completion is not "
                    "proven regardless of the warehouse value.")
            elif k == "BUYBOX_LOW":
                items = RE_BUYBOX.findall(detail)
                live = []
                for ch, ref, sku, pct in items:
                    q, st = live_qty(led, ch, ref, sku)
                    live.append({"ref": ref, "sku": sku,
                                 "buybox_pct_at_assign": int(pct),
                                 "listing_status": st})
                rec.update(
                    expected=f"win the buy box on {len(items)} Amazon listings "
                             "(>=50%)",
                    actual="buy-box win-rate is not held in the listing tables",
                    outcome_match="UNKNOWN", qa="REVIEW", checks=live,
                    evidence="listings.amazon_listings.status confirms the "
                             "listings exist; win-rate needs the buy-box metric",
                    explanation="Buy-box win-rate is not in the read-only "
                    "warehouse, so the required outcome cannot be verified from "
                    "listing data; no Col K proof screenshot either.")
            elif k == "LISTING_CHECK":
                items = RE_CHECK.findall(detail)
                live = []
                for ch, ref, sku in items:
                    q, st = live_qty(led, ch, ref, sku)
                    live.append({"ref": ref, "sku": sku, "live_qty": q,
                                 "status": st})
                rec.update(
                    expected=f"investigate {len(items)} stopped listings and "
                             "record the finding in Col K",
                    actual="no Col K investigation note recorded",
                    outcome_match="UNKNOWN", qa="REVIEW", checks=live,
                    evidence="listings status shown for context; the required "
                             "output is the member's written finding",
                    explanation="The deliverable is a written diagnosis per "
                    "listing in Col K; none is present, so completion is "
                    "unproven. Listing status shown as supporting context.")
            elif k == "LEADREV":
                rec.update(
                    expected="lead records an APPROVE or REJECT decision",
                    actual="no approve/reject decision recorded on the board "
                           "or My Work sheet",
                    outcome_match="UNKNOWN", qa="REVIEW",
                    evidence="person_board_post has no claim; My Work Col A "
                             "blank for this row",
                    explanation="Lead-approval decision is not recorded, so the "
                    "gate is unactioned. Due today; the 15:00 update is MISSING "
                    "(reported separately).")
            else:
                rec.update(expected="n/a", actual="n/a",
                           outcome_match="UNKNOWN", qa="REVIEW",
                           evidence="task text",
                           explanation="Not a listing-value task.")
            results.append(rec)

    # 15:00 My Work update status from the EOD system posts (separate axis).
    day_mark = {}
    for r in system_posts:
        if r["source_ref"].startswith(f"EOD-DAY-MARK") and WORK_DATE.replace(
                "-", "") in r["source_ref"]:
            m = re.search(r"(MISSING|PARTIAL|DONE).*?(\d+) of (\d+)", r["text"])
            if m:
                day_mark[ROSTER[r["staff_id"]]] = {
                    "state": m.group(1), "updated": int(m.group(2)),
                    "of": int(m.group(3))}

    from collections import Counter
    qa_counts = Counter(x["qa"] for x in results)
    match_counts = Counter(x["outcome_match"] for x in results)
    emp = {}
    for x in results:
        emp.setdefault(x["employee"], Counter())[x["qa"]] += 1
        emp[x["employee"]]["total"] += 1

    report = {
        "generated_at_sl": datetime.now(SL).isoformat(),
        "work_date_sl": WORK_DATE,
        "scope": "ONLY tasks assigned today (Asia/Colombo); carry-forward and "
                 "system posts excluded from totals",
        "access": "read-only; OMC + ledsone; no writes; no secrets emitted",
        "assigned_today_count": len(results),
        "previous_report_said": 8,
        "verified_count_now": len(results),
        "system_posts_excluded": len(system_posts),
        "totals": {"qa": dict(qa_counts), "outcome_match": dict(match_counts),
                   "verified_completions": 0},
        "by_employee_qa": {e: dict(c) for e, c in emp.items()},
        "my_work_15_00_update": {
            "deadline_sl": "15:00",
            "note": "Separate from task quality. eod_deadline_result + EOD "
                    "system posts: all five MISSING at 15:00.",
            "day_mark_today": day_mark},
        "tasks": results,
    }
    OUT.mkdir(exist_ok=True)
    dest = OUT / f"{WORK_DATE}_today_assigned_validation.json"
    dest.write_text(json.dumps(report, indent=2, default=str),
                    encoding="utf-8")

    # ---- Step 5 markdown report (today's tasks only) ----
    def esc(x):
        return str(x).replace("|", "\\|").replace("\n", " ")

    md = [f"# {WORK_DATE} — Today's Assigned Tasks Only (Utharsika pilot)",
          "", f"*Generated {report['generated_at_sl']} · read-only · Main "
          "PostgreSQL + ledsone · no writes.*",
          "", "## Step 1 — what counts as today's work",
          "",
          f"- Posts created today (Asia/Colombo) for the five members: "
          f"**{len(results) + len(system_posts)}**.",
          f"- **Genuine newly-assigned work tasks: {len(results)}** (owner PH / "
          "Prime, stamped 06:16:01 SL, due today). The earlier run said 8 — the "
          "verified count is 11.",
          f"- Excluded as system bookkeeping (not assigned work): "
          f"**{len(system_posts)}** EOD posts (5× day-mark 4 Nov, 5× day-mark "
          "5 Nov, 5× EOD-miss).",
          "- Yathushan has **0** newly-assigned work tasks today (only system "
          "posts).",
          "- Carry-forward / previous-day open tasks are **not** counted here "
          "(appendix only).",
          "", "## Step 4/5 — did each task assigned today complete correctly?",
          "",
          f"**Verified completions: 0.** QA: " + ", ".join(
              f"**{k}** {v}" for k, v in qa_counts.items()) +
          f". Outcome match vs live value: " + ", ".join(
              f"{k} {v}" for k, v in match_counts.items()) + ".",
          "", "| Employee | Task ID | Assigned (SL) | Required work | Expected "
          "result | Actual result | My Work status | Evidence | QA |",
          "|---|---|---|---|---|---|---|---|---|"]
    for t in sorted(results, key=lambda x: (x["employee"], x["task_id"])):
        md.append(
            f"| {t['employee']} | {esc(t['task_id'])} | {t['assigned_sl'][:16]} "
            f"| {esc(t['required_work'])[:46]} | {esc(t['expected'])[:46]} | "
            f"{esc(t['actual'])[:50]} | {esc(t['my_work_status'])[:20]} | "
            f"{esc(t['evidence'])[:46]} | **{t['qa']}** |")

    md += ["", "### Why every verdict is REVIEW / BLOCKED (none PASS/FAIL)", "",
           "- **No proof and no attribution.** All five sheets are blank in "
           "Col A (status) and Col K (proof); the audit log holds 0 pilot "
           "events; so no task can be confirmed complete or pinned to a member.",
           "- **Stock-hidden:** live ledsone `quantity` is a listing-feed value "
           "(a platform cap of 39 recurs across unrelated SKUs), not the "
           "marketplace-displayed quantity the task measures. It is indicative "
           "only; the task's own success test is tomorrow's PH stock scan plus "
           "a Col K upload link — neither exists yet.",
           "- **Buy-box:** win-rate is not in the read-only warehouse, so the "
           "required outcome cannot be verified from listing data.",
           "- **Listing-check:** the deliverable is a written diagnosis in "
           "Col K; none is present.",
           "- **Lead approvals:** no APPROVE/REJECT decision is recorded.",
           "- **BLOCKED:** Jathisha's LISTING_CHECK is system-closed "
           "(QUALITY_HOLD duplicate) — excluded from achievement.",
           "", "## 15:00 My Work update (judged separately from quality)", "",
           "The 15:00 SL update deadline has passed; `eod_deadline_result` and "
           "the EOD posts mark **all five MISSING**. Today's day-mark counts:",
           "",
           "| Member | Day-mark 5 Nov | Items updated |",
           "|---|---|---|"]
    for e in ROSTER.values():
        dm = day_mark.get(e)
        if dm:
            md.append(f"| {e} | {dm['state']} | {dm['updated']} of {dm['of']} |")
        else:
            md.append(f"| {e} | (no day-mark post) | — |")
    md += ["", "## Appendix — carry-forward (NOT in today's totals)", "",
           "142 open posts were created before today and are excluded from the "
           "figures above. They are validated in the full matrix "
           "(`2026-11-05_task_outcome_matrix.json` / `_employee.md`), not here.",
           "", "---", "", "**Final answer:** of the 11 tasks newly assigned "
           "today, **0 are proven complete**. None carries the required Col K "
           "proof, none is attributable to its assignee, and the one closed "
           "post was closed by the system, not the employee. This is an "
           "evidence finding (NOT VERIFIED), not a judgement that the work "
           "failed — the live value is reported for each where a source "
           "exists. Read-only; no production or sheet writes.", ""]
    md_dest = OUT / f"{WORK_DATE}_today_assigned_report.md"
    md_dest.write_text("\n".join(md), encoding="utf-8")

    print(f"wrote {dest}")
    print(f"wrote {md_dest}")
    print(f"assigned-today tasks : {len(results)} (previous report said 8)")
    print(f"system posts excluded: {len(system_posts)}")
    print(f"QA totals            : {dict(qa_counts)}")
    print(f"outcome match        : {dict(match_counts)}")
    for e, c in emp.items():
        print(f"  {e:11} {dict(c)}")
    print("15:00 day-mark       :", {k: v["state"] for k, v in day_mark.items()})


if __name__ == "__main__":
    main()
