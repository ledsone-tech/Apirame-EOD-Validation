"""
BP-63089 - Sheet day-mark / score path validation (Utharsika pilot).

Corrected acceptance scope (BP-63089 detail, BP-72419 / BP-89467 notices,
Mani t698u, 6 Nov 2026):

    "PASS if sheet day-mark path live. Proof 5 Nov: BP-72630..72634 +
     person_eod_daily SHEET-*. Today's marks: after 15:15 SL source_ref
     EOD-DAY-MARK-*-20261106. Discord DM CLOSED by Mani = NOT a FAIL."

So this script proves the SHEET path only. The Discord day-mark sender
(EOD_DAY_MARK_1510 / eod_day_mark_send_log) is reported for completeness but
can never drive the verdict.

Read-only on Main PG (order_management_copy). No writes. A check whose time
window has not arrived is PENDING, never FAIL.

Output: 05_Validation/<date>_daymark_path_validation.json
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

PILOTS = {136: "Utharsika", 122: "Abinayaa", 85: "Arudchelvi",
          325: "Jathisha", 356: "SATHIYASIVAM YATHUSHAN"}

#: Sheet ids exactly as issued in the BP-75540 notice, matched against
#: staging_ai.mywork_sheet_state.sheet_id rather than assumed. They are read
#: from .secrets/pilot_sheets.json, which is outside version control: these
#: sheets use link-based sharing, so a full id is an access token in practice.
#: Absent file -> that one check is NOT_VERIFIED, never a silent pass.
SECRETS = ROOT / ".secrets" / "pilot_sheets.json"


def issued_sheet_ids() -> dict:
    if not SECRETS.exists():
        return {}
    raw = json.loads(SECRETS.read_text(encoding="utf-8"))
    return {int(k): v for k, v in raw.get("issued_sheet_ids", {}).items()}


ISSUED_SHEET_IDS = issued_sheet_ids()

PROOF_DAY = "2026-11-05"   # the day the task names as its proof
IDS = ",".join(str(i) for i in PILOTS)


def main() -> None:
    now = datetime.now(SL)
    today = now.date().isoformat()
    omc = sources.order_management_copy()
    if not omc.connect():
        raise SystemExit(f"Main PG unavailable: {omc.blocker}")
    q = omc.query

    identity = q("SELECT current_user AS role, current_database() AS db")[0]

    # --- 1. sheet identity: the registered sheet must be the issued sheet ----
    state = {r["staff_id"]: r for r in q(
        "SELECT staff_id, sheet_id, read_state, last_read_status, last_read_at, "
        "last_ok_at, key_ok FROM staging_ai.mywork_sheet_state "
        f"WHERE staff_id IN ({IDS})")}

    # --- 2. sheet readability per day --------------------------------------
    sday = {(r["day_sl"].isoformat(), r["staff_id"]): r for r in q(
        "SELECT day_sl, staff_id, had_ok_read, was_broken, last_state, evidence "
        f"FROM staging_ai.mywork_sheet_day WHERE staff_id IN ({IDS}) "
        f"AND day_sl IN ('{PROOF_DAY}','{today}')")}

    # --- 3. the day-mark record itself -------------------------------------
    daily = {(r["day_sl"].isoformat(), r["staff_id"]): r for r in q(
        "SELECT day_sl, staff_id, name, items, updated, done_with_proof, "
        f"blocked, score, sent_code FROM staging_ai.person_eod_daily "
        f"WHERE staff_id IN ({IDS}) AND day_sl IN ('{PROOF_DAY}','{today}')")}

    # --- 4. the one-page-per-person view (must agree, it copies nothing) ----
    view = {(r["day_sl"].isoformat(), r["staff_id"]): r for r in q(
        "SELECT day_sl, staff_id, name, board_items, board_updated, "
        "board_done_with_proof, board_day_score, eod_status "
        f"FROM staff_record.v_person_eod_day WHERE staff_id IN ({IDS}) "
        f"AND day_sl IN ('{PROOF_DAY}','{today}')")}

    # --- 5. the NOTICE rows pushed onto each member's sheet -----------------
    marks = {r["source_ref"]: r for r in q(
        "SELECT post_id, staff_id, source_ref, created_at, text "
        "FROM staging_ai.person_board_post WHERE source_ref LIKE 'EOD-DAY-MARK%'")}

    # --- 6. the 15:05 deadline job's own result ----------------------------
    ddl = {r["staff_id"]: r for r in q(
        "SELECT staff_id, name, items, updated, done_with_proof, status, lead_told_at "
        f"FROM staging_ai.eod_deadline_result WHERE day_sl='{PROOF_DAY}' "
        f"AND staff_id IN ({IDS})")}

    # --- per-employee reconciliation ---------------------------------------
    recon = []
    for sid, name in PILOTS.items():
        st = state.get(sid)
        d = daily.get((PROOF_DAY, sid))
        v = view.get((PROOF_DAY, sid))
        sd = sday.get((PROOF_DAY, sid))
        dl = ddl.get(sid)
        mk = marks.get(f"EOD-DAY-MARK-{sid}-{PROOF_DAY.replace('-','')}")

        checks, fails = {}, []
        issued = ISSUED_SHEET_IDS.get(sid)
        checks["sheet_id_matches_issued"] = (
            None if issued is None else bool(st and st["sheet_id"] == issued))
        checks["sheet_readable"] = bool(st and st["read_state"] == "OK" and st["key_ok"])
        checks["sheet_had_ok_read_on_proof_day"] = bool(sd and sd["had_ok_read"]
                                                        and not sd["was_broken"])
        checks["day_mark_record_present"] = d is not None
        checks["day_mark_sent_code_is_sheet"] = bool(
            d and (d["sent_code"] or "").startswith("SHEET-"))
        checks["notice_row_on_member_sheet"] = mk is not None
        checks["sent_code_points_at_notice"] = bool(
            d and mk and d["sent_code"] == f"SHEET-{mk['post_id']}")
        checks["view_agrees_with_table"] = bool(
            d and v and v["board_items"] == d["items"]
            and v["board_updated"] == d["updated"]
            and str(v["board_day_score"]) == str(d["score"]))
        checks["notice_text_matches_counts"] = bool(
            d and mk and f"{d['updated']} of {d['items']} items updated" in mk["text"])
        checks["deadline_job_result_agrees"] = bool(
            d and dl and dl["items"] == d["items"] and dl["updated"] == d["updated"])

        for k, ok in checks.items():
            if ok is False:
                fails.append(k)

        recon.append({
            "staff_id": sid,
            "name_expected": name,
            "name_in_db": (d or {}).get("name"),
            "sheet_id_fingerprint": (
                f"{st['sheet_id'][:7]}…{st['sheet_id'][-3:]}"
                if st and st.get("sheet_id") else None),
            "work_date": PROOF_DAY,
            "sheet_displayed_result": (mk or {}).get("text"),
            "db_items": (d or {}).get("items"),
            "db_updated": (d or {}).get("updated"),
            "db_done_with_proof": (d or {}).get("done_with_proof"),
            "db_score": str((d or {}).get("score")),
            "db_sent_code": (d or {}).get("sent_code"),
            "view_items": (v or {}).get("board_items"),
            "view_score": str((v or {}).get("board_day_score")),
            "deadline_status": (dl or {}).get("status"),
            "day_mark_post": (mk or {}).get("post_id"),
            "checks": checks,
            "verdict": "MATCH" if not fails else "MISMATCH",
            "failed_checks": fails,
        })

    # --- today's marks are time-gated at 15:15 SL --------------------------
    due_today = now.time() >= time(15, 15)
    today_marks = [k for k in marks
                   if k.endswith(today.replace("-", ""))]
    today_rows = [daily[(today, s)] for s in PILOTS if (today, s) in daily]
    today_scored = [r for r in today_rows if r["sent_code"]]
    if today_marks and len(today_marks) == len(PILOTS):
        today_verdict, today_reason = "PASS", (
            f"{len(today_marks)} day-mark rows written for {today}")
    elif not due_today:
        today_verdict, today_reason = "PENDING", (
            f"window not reached (now {now:%H:%M} SL < 15:15); "
            f"{len(today_rows)} person_eod_daily rows already staged for {today}, "
            f"{len(today_scored)} scored - absence is not a failure yet")
    else:
        today_verdict, today_reason = "FAIL", (
            f"after 15:15 SL but only {len(today_marks)} of {len(PILOTS)} "
            f"EOD-DAY-MARK-*-{today.replace('-','')} rows exist")

    # --- Discord sender: reported, never decisive --------------------------
    dm_job = q("SELECT job_id, enabled, last_run_at, last_status "
               "FROM staging_ai.job_registry WHERE job_id='EOD_DAY_MARK_1510'")
    dm_sent = q("SELECT count(*) AS n FROM staging_ai.eod_day_mark_send_log")[0]["n"]

    # --- the sheet jobs that actually carry the path -----------------------
    sheet_jobs = q(
        "SELECT job_id, enabled, window_from_sl, window_to_sl, last_run_at, "
        "last_status, next_run_at FROM staging_ai.job_registry WHERE job_id IN "
        "('PERSON_EOD_SHEET','EOD_SHEET_DEADLINE_1505','MYWORK_SHEET_STATE_SYNC',"
        "'MYWORK_SCORE_1605','EOD_SCORE_1540','EOD_SCORE_CHECK_1610')")

    matched = [r for r in recon if r["verdict"] == "MATCH"]
    path_live = len(matched) == len(PILOTS)

    verdict = "PASS" if path_live else "FAIL"
    reason = (
        f"sheet day-mark path proven live for {len(matched)}/{len(PILOTS)} pilots "
        f"on {PROOF_DAY}: eod_deadline_result -> person_eod_daily (sent_code "
        f"SHEET-*) -> day-mark NOTICE on the member's My Work sheet, all counts "
        f"and scores agreeing, and staff_record.v_person_eod_day agreeing. "
        f"Today's {today} marks: {today_verdict} ({today_reason}). "
        f"Discord sender excluded from the verdict by the corrected scope."
        if path_live else
        "one or more pilots failed sheet day-mark reconciliation: " +
        "; ".join(f"{r['staff_id']}={r['failed_checks']}" for r in recon
                  if r["verdict"] != "MATCH"))

    pack = {
        "task": "BP-63089",
        "title": "EOD day mark - sheet day-mark/score path (Utharsika pilot)",
        "generated_at_sl": now.isoformat(),
        "read_only": True,
        "db_role_used": identity["role"],
        "db": identity["db"],
        "acceptance_scope": (
            "Sheet day-mark/score path only. Discord DM send_permit CLOSED is "
            "explicitly NOT a failure (BP-63089 detail; BP-72419; BP-89467)."),
        "verdict": verdict,
        "reason": reason,
        "proof_day": PROOF_DAY,
        "employee_reconciliation": recon,
        "today_marks": {"date": today, "verdict": today_verdict,
                        "reason": today_reason,
                        "day_mark_refs_found": sorted(today_marks),
                        "rows_staged": len(today_rows),
                        "rows_scored": len(today_scored),
                        "window_reached": due_today},
        "sheet_path_jobs": [dict(r) for r in sheet_jobs],
        "discord_sender_informational_only": {
            "job": [dict(r) for r in dm_job],
            "eod_day_mark_send_log_rows": dm_sent,
            "note": "outside the corrected acceptance scope; cannot cause FAIL"},
    }

    OUT.mkdir(exist_ok=True)
    path = OUT / f"{today}_daymark_path_validation.json"
    path.write_text(json.dumps(pack, indent=2, default=str), encoding="utf-8")
    print(f"wrote {path}")
    print(f"\nBP-63089 VERDICT: {verdict}")
    print(f"  {reason}\n")
    for r in recon:
        print(f"  [{r['verdict']:8s}] {r['staff_id']:3d} {r['name_in_db']:24s} "
              f"items={r['db_items']} updated={r['db_updated']} "
              f"score={r['db_score']} sent_code={r['db_sent_code']} "
              f"post={r['day_mark_post']}")
        if r["failed_checks"]:
            print(f"             failed: {r['failed_checks']}")
    print(f"\n  today ({today}): {today_verdict} - {today_reason}")
    print(f"  discord sender (informational): send_log rows={dm_sent}, "
          f"job={[ (d['job_id'], d['enabled'], str(d['last_run_at']), d['last_status']) for d in dm_job ]}")


if __name__ == "__main__":
    main()
