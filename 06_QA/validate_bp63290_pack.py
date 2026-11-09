"""
BP-63290 - today's EOD validation pack for Apirame.

Runs the FOUR read-only queries specified verbatim in the BP-63290 Details &
data page (confirmed by the corrected Section 11 handover PDF, 5 Nov 2026).
Read-only Postgres on Main PG (order_management_copy). No writes.

The task rule: by 15:00 SL, checks 1 and 2 -> PASS/FAIL into BP-59559 with the
query result as proof. After 15:05 run check 3; after 15:20 run check 4.
Known Stage-1 gaps L02/L04/L05 on LIST:136 are owned by EOD Port and must NOT
be escalated. A time-gated check whose window has not arrived is PENDING, not
FAIL.

Output: 05_Validation/<date>_bp63290_validation_pack.json
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
from collector import sources  # noqa: E402

SL = ZoneInfo("Asia/Colombo")
OUT = ROOT / "05_Validation"

Q1 = ("SELECT to_regproc('staging_ai.fn_job_leave_mirror') AS part1, "
      "to_regproc('staging_ai.fn_eod_subteam_check') AS part2, "
      "to_regproc('staging_ai.fn_eod_list_check') AS part3")

Q2 = ("SELECT job_id, started_at, finished_at, status, error "
      "FROM staging_ai.job_run_log "
      "WHERE job_id LIKE 'EOD%' "
      "AND started_at >= (now() AT TIME ZONE 'Asia/Colombo')::date "
      "ORDER BY started_at DESC")

Q3 = ("SELECT name, items, updated, done_with_proof, status, lead_told_at "
      "FROM staging_ai.eod_deadline_result "
      "WHERE day_sl = (now() AT TIME ZONE 'Asia/Colombo')::date "
      "AND staff_id IN (136,122,85,325,356) ORDER BY name")

Q4 = ("SELECT audit_date, scope, check_id, verdict, measured, detail "
      "FROM staging_ai.eod_bot_audit_result "
      "WHERE audit_date = (now() AT TIME ZONE 'Asia/Colombo')::date "
      "AND scope IN ('SUBTEAM:136','LIST:136') ORDER BY scope, check_id")

KNOWN_GAPS = {"EOD-L02", "EOD-L04", "EOD-L05"}


def main() -> None:
    now = datetime.now(SL)
    t = now.time()
    omc = sources.order_management_copy()
    if not omc.connect():
        raise SystemExit(f"Main PG unavailable: {omc.blocker}")

    checks = []

    # Check 1 - are the fixes live?
    r1 = omc.query(Q1)[0]
    live = all(r1[k] is not None for k in ("part1", "part2", "part3"))
    checks.append({
        "id": "check1_fixes_live", "question": "Are the fixes live?",
        "verdict": "PASS" if live else "FAIL",
        "proof": {k: r1[k] for k in ("part1", "part2", "part3")},
        "reason": ("all three functions resolve" if live
                   else "one or more functions is NULL (not installed)")})

    # Check 2 - did the EOD jobs run without failure today?
    r2 = omc.query(Q2)
    failed = [row for row in r2 if (row["status"] or "") != "OK"]
    checks.append({
        "id": "check2_jobs_no_failure",
        "question": "Did the EOD jobs run without failure today?",
        "verdict": "PASS" if not failed else "FAIL",
        "proof": {"runs_today": len(r2), "failed_runs": len(failed),
                  "distinct_jobs": sorted({row["job_id"] for row in r2})},
        "reason": (f"{len(r2)} EOD job runs today, all status=OK, 0 errors"
                   if not failed else
                   f"{len(failed)} run(s) not OK: "
                   f"{[(x['job_id'], x['status'], x['error']) for x in failed[:5]]}")})

    # Check 3 - team results today (after 15:05)
    due3 = t >= time(15, 5)
    r3 = omc.query(Q3)
    if not due3 and not r3:
        v3 = "PENDING"
        reason3 = (f"window not reached (now {t:%H:%M} SL < 15:05); "
                   "eod_deadline_result empty - not a failure")
    elif r3:
        v3 = "AVAILABLE"
        reason3 = f"{len(r3)} team deadline rows"
    else:
        v3 = "PENDING"
        reason3 = "no deadline rows yet"
    checks.append({
        "id": "check3_team_results", "question": "Team results today (15:05+)",
        "verdict": v3, "proof": {"rows": r3}, "reason": reason3,
        "window_reached": due3})

    # Check 4 - team checks (after 15:20): SUBTEAM:136 + LIST:136
    due4 = t >= time(15, 20)
    r4 = omc.query(Q4)
    list_rows = [x for x in r4 if x["scope"] == "LIST:136"]
    subteam_rows = [x for x in r4 if x["scope"] == "SUBTEAM:136"]
    list_fails = [x["check_id"] for x in list_rows if x["verdict"] != "PASS"]
    unexpected = [c for c in list_fails if c not in KNOWN_GAPS]
    if unexpected:
        v4 = "FAIL"
        reason4 = f"LIST:136 has UNEXPECTED fails (escalate): {unexpected}"
    elif list_rows and not subteam_rows and not due4:
        v4 = "PARTIAL_PENDING"
        reason4 = (f"LIST:136 written ({len(list_rows)} checks; known gaps "
                   f"{sorted(set(list_fails))} NOT escalated); SUBTEAM:136 "
                   f"pending (now {t:%H:%M} SL < 15:20)")
    elif list_rows and subteam_rows:
        sub_fails = [x["check_id"] for x in subteam_rows if x["verdict"] != "PASS"]
        v4 = "PASS" if not sub_fails else "REVIEW"
        reason4 = (f"LIST:136 known gaps {sorted(set(list_fails))} not escalated; "
                   f"SUBTEAM:136 fails: {sub_fails or 'none'}")
    else:
        v4 = "PENDING"
        reason4 = "no LIST/SUBTEAM audit rows yet"
    checks.append({
        "id": "check4_team_checks", "question": "Team checks (15:20+)",
        "verdict": v4,
        "proof": {"list_136": list_rows, "subteam_136": subteam_rows},
        "reason": reason4, "window_reached": due4,
        "known_gaps_not_escalated": sorted(KNOWN_GAPS)})

    omc.close()

    by_1500 = [c for c in checks if c["id"] in
               ("check1_fixes_live", "check2_jobs_no_failure")]
    overall_1500 = ("PASS" if all(c["verdict"] == "PASS" for c in by_1500)
                    else "FAIL")

    payload = {
        "task": "BP-63290 - today's EOD validation pack",
        "generated_at_sl": now.isoformat(),
        "access": "read-only Main PG (order_management_copy); no writes",
        "authority": "Section 11 (CORRECTED) handover, Mani via EOD Port, "
                     "5 Nov 2026 - replaces the 404 Claude artifact",
        "by_1500_verdict": overall_1500,
        "by_1500_note": "Checks 1 and 2 are the by-15:00 deliverable for "
                        "BP-59559. Checks 3 and 4 run after 15:05 / 15:20.",
        "checks": checks,
        "queries": {"check1": Q1, "check2": Q2, "check3": Q3, "check4": Q4},
    }
    OUT.mkdir(exist_ok=True)
    dest = OUT / f"{now.date()}_bp63290_validation_pack.json"
    dest.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")

    print(f"wrote {dest}\n")
    print(f"BY-15:00 VERDICT (-> BP-59559): {overall_1500}\n")
    for c in checks:
        print(f"  [{c['verdict']:<16}] {c['id']}: {c['reason']}")


if __name__ == "__main__":
    main()
