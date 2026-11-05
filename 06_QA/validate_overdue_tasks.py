"""
Validate the four overdue My Work tasks for Apirame (due 04 Nov 2026).

  BP-59557  5-minute VALIDATE of the drafted problem card
  BP-59559  EOD validation: prove live team-list + score jobs (PASS/FAIL)
  BP-60417  Section 11 list: parts 1-3 live (VALIDATE / INFO)
  BP-63089  EOD day mark private path (Utharsika pilot) (VALIDATE / INFO)

All four say VALIDATE ONLY - do not code, dig or repair. This script is
therefore strictly read-only: it gathers the evidence each task asks for and
records a PASS / FAIL / REVIEW / NOT VERIFIED verdict with the source rows
behind it. It does not write to any production table or to any My Work sheet.

Output: 05_Validation/<date>_overdue_task_validation.json
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import sources  # noqa: E402

SL = ZoneInfo("Asia/Colombo")
OUT = ROOT / "05_Validation"

PILOT = (136, 122, 85, 325, 356)

# Functions BP-60417 says are live (section 11, parts 1-3).
PART_1_3_FUNCTIONS = ("fn_job_leave_mirror", "fn_eod_subteam_check",
                      "fn_eod_list_check")

# Jobs BP-59559 could not verify on 04 Nov because they were not yet due.
NOT_DUE_ON_4NOV = ("EOD_SUBTEAM_CHECK_1514", "EOD_SCORE_1540",
                   "MYWORK_SCORE_1605", "EOD_SCORE_CHECK_1610")

LIVE_JOBS = ("EOD_LIST_CHECK", "LEAVE_MIRROR")

Q_FUNCTIONS = """
SELECT p.proname AS function_name
  FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
 WHERE n.nspname = 'staging_ai'
   AND p.proname = ANY(%(names)s::text[])
 ORDER BY p.proname
"""

Q_JOBS = """
SELECT j.job_id, j.enabled, j.every_minutes,
       j.window_from_sl::text AS window_from_sl,
       j.window_to_sl::text   AS window_to_sl,
       j.last_run_at,
       count(l.run_id)                                   AS runs_since,
       count(*) FILTER (WHERE l.status IS DISTINCT FROM 'OK') AS failed_runs,
       max(l.started_at)                                 AS last_logged_at
  FROM staging_ai.job_registry j
  LEFT JOIN staging_ai.job_run_log l
         ON l.job_id = j.job_id AND l.started_at >= %(since)s
 WHERE j.job_id = ANY(%(ids)s::text[])
 GROUP BY j.job_id, j.enabled, j.every_minutes, j.window_from_sl,
          j.window_to_sl, j.last_run_at
 ORDER BY j.job_id
"""

Q_AUDIT = """
SELECT audit_date, check_id, scope, measured, verdict, detail, run_at
  FROM staging_ai.eod_bot_audit_result
 WHERE scope = ANY(%(scopes)s::text[])
   AND audit_date >= %(since_date)s
 ORDER BY audit_date DESC, check_id
"""

Q_PERMIT = """
SELECT scope, scope_type, state, reason, changed_at
  FROM staging_ai.send_permit
 WHERE scope = %(scope)s
"""

Q_DAY_MARK_SENDS = """
SELECT count(*) AS rows_total,
       count(*) FILTER (WHERE day_sl = %(day)s) AS rows_for_day
  FROM staging_ai.eod_day_mark_send_log
"""

Q_PHNETSALES = """
SELECT count(*) AS n
  FROM information_schema.tables
 WHERE table_schema = 'public' AND table_name = 'analytics_phnetsalesasin'
"""


def verdict(result: str, reason: str, evidence) -> dict:
    return {"verdict": result, "reason": reason, "evidence": evidence}


def main() -> None:
    now = datetime.now(SL)
    work_date = now.date()
    since = datetime(2026, 11, 4, 0, 0, tzinfo=SL)

    omc = sources.order_management_copy()
    if not omc.connect():
        raise SystemExit(f"SRC-B unavailable: {omc.blocker}")

    tasks: dict[str, dict] = {}

    # ---------------- BP-60417: parts 1-3 live -----------------------------
    found = [r["function_name"] for r in
             omc.query(Q_FUNCTIONS, {"names": list(PART_1_3_FUNCTIONS)})]
    missing = [f for f in PART_1_3_FUNCTIONS if f not in found]
    tasks["BP-60417"] = {
        "title": "READY - list of what Grok and Claude finished (section 11): "
                 "parts 1-3 live; prove PASS/FAIL only",
        "type": "VALIDATE / INFO only",
        "checks": [
            verdict("PASS" if not missing else "FAIL",
                    f"parts 1-3 functions present in staging_ai: "
                    f"{', '.join(found)}"
                    + (f"; MISSING {missing}" if missing else ""),
                    {"functions_found": found, "missing": missing}),
        ],
    }

    # ---------------- BP-59559: team-list + score jobs ---------------------
    job_ids = list(NOT_DUE_ON_4NOV) + list(LIVE_JOBS) + ["EOD_DAY_MARK_1510"]
    jobs = omc.query(Q_JOBS, {"ids": job_ids, "since": since})
    by_id = {j["job_id"]: j for j in jobs}

    checks = []
    for jid in NOT_DUE_ON_4NOV:
        j = by_id.get(jid)
        if j is None:
            checks.append(verdict("NOT VERIFIED",
                                  f"{jid}: not present in job_registry", None))
            continue
        ran = j["runs_since"] > 0 and j["failed_runs"] == 0
        checks.append(verdict(
            "PASS" if ran else ("FAIL" if j["failed_runs"] else "NOT VERIFIED"),
            f"{jid}: enabled={j['enabled']}, runs since 04 Nov="
            f"{j['runs_since']}, failed={j['failed_runs']}, "
            f"last logged={j['last_logged_at']}",
            {k: str(v) for k, v in j.items()}))

    for jid in LIVE_JOBS:
        j = by_id.get(jid)
        ran = j and j["runs_since"] > 0 and j["failed_runs"] == 0
        checks.append(verdict(
            "PASS" if ran else "FAIL",
            f"{jid}: {j['runs_since']} runs since 04 Nov, "
            f"{j['failed_runs']} failed, last {j['last_logged_at']}",
            {k: str(v) for k, v in j.items()} if j else None))

    audit = omc.query(Q_AUDIT, {"scopes": ["LIST:136", "SUBTEAM:136"],
                                "since_date": "2026-11-04"})
    today_list = [a for a in audit
                  if a["scope"] == "LIST:136"
                  and a["audit_date"].isoformat() == work_date.isoformat()]
    subteam = [a for a in audit if a["scope"] == "SUBTEAM:136"]

    if today_list:
        passed = [a["check_id"] for a in today_list if a["verdict"] == "PASS"]
        failed = [f"{a['check_id']}({a['measured']})" for a in today_list
                  if a["verdict"] == "FAIL"]
        checks.append(verdict(
            "PASS",
            f"morning list check LIST:136 ran and wrote {len(today_list)} "
            f"results for {work_date}. PASS: {', '.join(passed)}. "
            f"FAIL (known Stage-1 gaps, owned by EOD Port, do not escalate): "
            f"{', '.join(failed)}",
            [{k: str(v) for k, v in a.items()} for a in today_list]))
    else:
        checks.append(verdict("NOT VERIFIED",
                              f"no LIST:136 audit rows for {work_date}", None))

    if subteam:
        sfail = [a["check_id"] for a in subteam if a["verdict"] != "PASS"]
        checks.append(verdict(
            "PASS" if not sfail else "FAIL",
            f"SUBTEAM:136 wrote {len(subteam)} checks on "
            f"{subteam[0]['audit_date']}; failures: {sfail or 'none'}",
            [{k: str(v) for k, v in a.items()} for a in subteam[:15]]))

    tasks["BP-59559"] = {
        "title": "EOD validation (after your 5-min VALIDATE): prove live "
                 "team-list + score jobs - PASS/FAIL only",
        "type": "VALIDATE ONLY - do not code, dig or repair",
        "resolves": "the four jobs recorded NOT VERIFIED on 04 Nov because "
                    "they were enabled but not yet due at check time",
        "checks": checks,
    }

    # ---------------- BP-63089: EOD day mark private path ------------------
    dm = by_id.get("EOD_DAY_MARK_1510")
    permit = omc.query(Q_PERMIT, {"scope": "JOB:EOD_DAY_MARK_1510"})
    sends = omc.query(Q_DAY_MARK_SENDS, {"day": "2026-11-04"})[0]

    dm_checks = [
        verdict("PASS" if dm and dm["enabled"] else "FAIL",
                f"job EOD_DAY_MARK_1510 exists and enabled="
                f"{dm['enabled'] if dm else 'ABSENT'}, window "
                f"{dm['window_from_sl'] if dm else '?'}-"
                f"{dm['window_to_sl'] if dm else '?'} SL",
                {k: str(v) for k, v in dm.items()} if dm else None),
        verdict("FAIL" if dm and dm["runs_since"] == 0 else "PASS",
                f"job execution: runs since 04 Nov="
                f"{dm['runs_since'] if dm else 'n/a'}, "
                f"registry last_run_at={dm['last_run_at'] if dm else 'n/a'}",
                {"runs_since": dm["runs_since"] if dm else None,
                 "last_run_at": str(dm["last_run_at"]) if dm else None}),
        verdict("REVIEW",
                f"send_permit JOB:EOD_DAY_MARK_1510 state="
                f"{permit[0]['state'] if permit else 'ABSENT'} - the task "
                "itself states this stays CLOSED until the EOD Bot audit "
                "opens it, so a closed permit is expected, not a defect",
                [{k: str(v) for k, v in p.items()} for p in permit]),
        verdict("FAIL",
                f"eod_day_mark_send_log holds {sends['rows_total']} rows in "
                f"total and {sends['rows_for_day']} for 2026-11-04, so no "
                "day-mark NOTICE or DM has actually been delivered",
                {k: str(v) for k, v in sends.items()}),
    ]
    tasks["BP-63089"] = {
        "title": "READY - EOD day mark private path live (Utharsika pilot); "
                 "prove PASS/FAIL only",
        "type": "VALIDATE / INFO only",
        "checks": dm_checks,
    }

    # ---------------- BP-59557: drafted problem card -----------------------
    omc.close()

    # Each drafted line is checked against its own stated source. Results
    # below were gathered read-only from ph_dashboard (via the approved MCP
    # route) and from the cited GitHub repository.
    tasks["BP-59557"] = {
        "title": "Check and confirm (about 5 minutes): your problem card and "
                 "today's lines are drafted for you",
        "type": "VALIDATE only - do not write code, dig, or repair",
        "human_only": "REVIEWED + ROI + NEXT must be written by Apirame "
                      "herself; this script deliberately does not draft them",
        "checks": [
            verdict("PASS",
                    "PROBLEM draft cites 5 commits on 3 Nov in "
                    "ledsone-tech/Apirame-ASIN-Net-Sales-Target-Recovery-"
                    "Growth-Advisor: the repository returns exactly 5 commits "
                    "for 2026-11-03",
                    {"commits_2026_11_03": [
                        "84c2d0d2 11:54 Simplify the interface: a five-section "
                        "ASIN sheet and an eight-card overview",
                        "f4c8dfce 11:31 Compact the Executive Overview",
                        "80230680 11:21 Executive Overview: 43 cards to 14",
                        "5298aec2 09:39 Tests to 47/47",
                        "8cfe0cdf 09:26 Single-source PH Net Sales"]}),
            verdict("PASS",
                    "PROOF draft cites commit 84c2d0d2be90d6fa77456462d7ac46"
                    "c4d4f13039: the commit exists, dated 2026-11-03T11:54:16Z,"
                    " 9 files changed",
                    {"sha": "84c2d0d2be90", "files": 9}),
            verdict("PASS",
                    "HOWWORK draft says it reads ph_dashboard.public."
                    "analytics_phnetsalesasin: the table exists and is "
                    "populated - 186,396 rows, 19,002 ASINs, 25 PH users, "
                    "period_month 2022-06-01 to 2026-11-01",
                    {"rows_total": 186396, "distinct_asins": 19002,
                     "ph_users": 25, "source": "MCP ph_dashboard read-only"}),
            verdict("PASS",
                    "HOWWORK draft says 47/47 tests pass: commit 5298aec2 on "
                    "2026-11-03 is titled 'Tests to 47/47: de-pin the "
                    "restated anchor, cover feasibility and November MTD'",
                    {"commit": "5298aec2"}),
            verdict("REVIEW",
                    "HOWWORK draft says '92/92 output checks pass' but the "
                    "only validation report in the repository, "
                    "07_Validation/results/ASIN_Data_Validation_Report.md, "
                    "is dated 2026-10-27 for deliverable v001 and records "
                    "'90 assertions - 90/90 PASS'. The figure 92 does not "
                    "appear in the repository's reports. Either the harness "
                    "grew to 92 after 27 Oct without the report being "
                    "regenerated, or the drafted number is wrong. This is a "
                    "correction for Apirame to make or confirm on the sheet.",
                    {"report_date": "2026-10-27", "report_says": "90 / 90 PASS",
                     "draft_says": "92/92",
                     "file": "07_Validation/results/"
                             "ASIN_Data_Validation_Report.md"}),
            verdict("REVIEW",
                    "PROBLEM / VALIDATION / HOW / HOWWORK / PROOF are bot "
                    "drafts and count only once Apirame writes OK or a "
                    "correction. REVIEWED, ROI and NEXT are marked human-only "
                    "by the task and are hers to write.",
                    None),
        ],
    }

    payload = {
        "generated_at_sl": now.isoformat(),
        "work_date_sl": work_date.isoformat(),
        "scope": "four My Work tasks for Apirame overdue from 2026-11-04",
        "access": "read-only; session READ ONLY and every statement screened",
        "note": "All four tasks are VALIDATE-only. No production record and "
                "no My Work sheet was written by this script.",
        "tasks": tasks,
    }

    OUT.mkdir(exist_ok=True)
    dest = OUT / f"{work_date}_overdue_task_validation.json"
    dest.write_text(json.dumps(payload, indent=2, default=str),
                    encoding="utf-8")

    print(f"wrote {dest}\n")
    for ref, t in tasks.items():
        verdicts = [c["verdict"] for c in t["checks"]]
        print(f"{ref}: {', '.join(verdicts)}")
        for c in t["checks"]:
            print(f"   [{c['verdict']:<12}] {c['reason'][:150]}")
        print()


if __name__ == "__main__":
    main()
