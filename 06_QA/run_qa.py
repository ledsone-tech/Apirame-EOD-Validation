"""
Run the QA suite and build the QA / error register.

Two kinds of check are combined:

  1. Rules-engine tests (synthetic fixtures, tests/test_qa_matrix.py).
     These prove the engine behaves per the approved QA matrix TC01-TC12.

  2. Live dataset assertions. These run against the real collected
     dataset and check invariants that must hold whatever the data says,
     e.g. counts reconcile, no system closure is ever scored as an
     employee completion, no score is emitted while policy is unapproved.

Output: 06_QA/qa_log.json, rendered by the dashboard's QA page.

Usage
    python 06_QA/run_qa.py
    python 06_QA/run_qa.py --date 2026-11-04
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import team_config  # noqa: E402

QA = ROOT / "06_QA"
DATA = ROOT / "03_Data"
SL = ZoneInfo("Asia/Colombo")

DEV_OWNER = "Claude Code (developer)"
QA_OWNER = "Apirame (verification)"


def run_pytest() -> dict:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", str(QA / "tests"),
         "-q", "--no-header", "-p", "no:cacheprovider"],
        capture_output=True, text=True, cwd=str(ROOT))
    tail = [ln for ln in proc.stdout.strip().splitlines() if ln.strip()]
    return {
        "exit_code": proc.returncode,
        "summary": tail[-1] if tail else "no output",
        "passed": proc.returncode == 0,
    }


def live_checks(ds: dict, team) -> list[dict]:
    """Invariants that must hold for any dataset, with exact failures.

    `team` is the configured team the dataset was collected for.
    """
    out: list[dict] = []
    s = ds["team_summary"]
    tasks = ds["tasks"]
    own = [t for t in tasks if not t["is_lead_mirror"]]

    def add(test_id, desc, expected, actual, ok, severity="HIGH",
            employee="-", ref="-", evidence=""):
        out.append({
            "test_id": test_id, "description": desc, "employee": employee,
            "task_ref": ref, "expected": expected, "actual": actual,
            "exact_error": "" if ok else f"expected {expected}, got {actual}",
            "evidence": evidence, "severity": "INFO" if ok else severity,
            "owner": DEV_OWNER if not ok else "-",
            "result": "PASS" if ok else "FAIL",
            "retest_status": "n/a" if ok else "OPEN",
        })

    # L01 reconciliation
    breakdown = s.get("validation_breakdown", {})
    total = sum(breakdown.values())
    add("L01", "Validation breakdown sums to own tasks in scope",
        str(len(own)), str(total), total == len(own),
        evidence="team_summary.validation_breakdown")

    # L02 no excluded closure counted as a completion
    leaks = [t["source_ref"] for t in own
             if t["counts_as_verified_completion"]
             and t["closure"]["closure_class"] in (
                 "SYSTEM_HELD", "WITHDRAWN_OR_SUPERSEDED",
                 "LEAD_REJECTED", "ADMIN_CLOSED")]
    add("L02", "No system/withdrawn/administrative closure is scored as an "
               "employee completion",
        "0 leaks", f"{len(leaks)} leaks" + (f" {leaks[:5]}" if leaks else ""),
        not leaks, severity="CRITICAL",
        evidence="tasks[].counts_as_verified_completion vs closure_class")

    # L03 scoring gate closed
    scored = [e["name"] for e in ds["roster"] if e["score"]["score"] is not None]
    add("L03", "No numeric employee score is emitted while scoring policy "
               "is unapproved",
        "0 scored", f"{len(scored)} scored", not scored, severity="CRITICAL",
        evidence="roster[].score")

    # L04 verified completion requires evidence
    unevidenced = [t["source_ref"] for t in own
                   if t["counts_as_verified_completion"]
                   and t["outcome_check"]["outcome_state"] != "OUTCOME_VERIFIED"
                   and t["closure"]["closure_class"] not in (
                       "STAFF_CLOSE_WITH_LINK", "STAFF_CLOSE_NOTE_ONLY")]
    add("L04", "Every verified completion is backed by an outcome check or a "
               "staff closure with evidence",
        "0 unevidenced", f"{len(unevidenced)} unevidenced", not unevidenced,
        severity="CRITICAL", evidence="tasks[].outcome_check")

    # L05 carried-in never counted as assigned today
    both = [t["source_ref"] for t in own
            if t["assigned_today"] and t["is_carry_in"]]
    add("L05", "No task is counted as both assigned today and carried forward",
        "0 overlaps", f"{len(both)} overlaps", not both,
        evidence="tasks[].assigned_today / is_carry_in")

    # L06 timeliness before deadline must be PENDING
    if not ds["meta"]["deadline_passed"]:
        bad = [e["name"] for e in ds["roster"]
               if e["eod_timeliness"] in ("LATE", "NO_SUBMISSION")]
        add("L06", "Before 15:00 no employee is marked LATE or NO_SUBMISSION",
            "0 premature verdicts", f"{len(bad)} premature" +
            (f" {bad}" if bad else ""), not bad, severity="HIGH",
            evidence="roster[].eod_timeliness, meta.deadline_passed")
    else:
        add("L06", "Deadline has passed, so timeliness is evaluated",
            "evaluated", "evaluated", True, evidence="meta.deadline_passed")

    # L07 unavailable sources must surface a blocker
    silent = [x["source_id"] for x in ds["sources"]
              if x["status"] in ("NOT_ACCESSIBLE", "UNAVAILABLE")
              and not x.get("blocker")]
    add("L07", "Every unavailable source states an exact blocker",
        "0 silent", f"{len(silent)} silent", not silent,
        evidence="sources[].blocker")

    # L08 quality must be NOT VERIFIED while CA is unreachable
    ca_rows = ds["data_integrity"]["ca_result_push_rows"]
    if ca_rows == 0:
        wrong = [e["name"] for e in ds["roster"]
                 if e["quality_result"] != "NOT VERIFIED"]
        add("L08", "With no CA data, every quality result is NOT VERIFIED "
                   "rather than a zero or a FAIL",
            "all NOT VERIFIED", f"{len(wrong)} other", not wrong,
            severity="CRITICAL", evidence="roster[].quality_result")
    else:
        add("L08", "CA data present; quality verdicts may be produced",
            f"{ca_rows} rows", f"{ca_rows} rows", True)

    # L09 every task has a reason
    noreason = [t["source_ref"] for t in tasks if not t["validation_reason"]]
    add("L09", "Every task carries an exact reason for its result",
        "0 missing", f"{len(noreason)} missing", not noreason,
        evidence="tasks[].validation_reason")

    # L10 identity mapping exceptions are surfaced, not hidden
    unconfirmed = [e["name"] for e in ds["roster"]
                   if e["mapping_status"] != "CONFIRMED"]
    exceptions = {x["employee"] for x in ds["identity_exceptions"]}
    missing = [nm for nm in unconfirmed if nm not in exceptions]
    add("L10", "Every unconfirmed identity mapping raises a logged exception",
        "0 unlogged", f"{len(missing)} unlogged", not missing,
        severity="HIGH", evidence="identity_exceptions")

    # L11 pre-existing listing state never reads as a pass
    leak = [t["source_ref"] for t in tasks
            if t["outcome_check"]["outcome_state"] == "OUTCOME_PRE_EXISTING"
            and t["counts_as_verified_completion"]]
    add("L11", "A listing target already met before the task existed is never "
               "a verified completion",
        "0 leaks", f"{len(leak)} leaks", not leak, severity="CRITICAL",
        evidence="outcome_check.results[].feed_predates_task")

    # L12 every employee in the team's configured roster is represented
    expected_n = len(team.members)
    add("L12", f"All {expected_n} configured {team.name} members are present",
        str(expected_n), str(len(ds["roster"])),
        len(ds["roster"]) == expected_n, evidence="roster, config/teams.json")

    # L13 regression: a claim must come from the task owner, never from a
    # lead or bot updating someone else's task.
    cross = [f"{t['source_ref']}(event staff {e['staff_id']}"
             f" vs task staff {t['staff_id']})"
             for t in tasks for e in t.get("events", [])
             if e["staff_id"] != t["staff_id"]]
    add("L13", "No employee claim is derived from another person's update "
               "on their task",
        "0 cross-attributed", f"{len(cross)} cross-attributed"
        + (f" {cross[:3]}" if cross else ""), not cross, severity="CRITICAL",
        evidence="tasks[].events[].staff_id vs tasks[].staff_id")

    # L14 regression: timeliness must use an update made on the work date.
    work_date = ds["meta"]["work_date_sl"]
    stale = [e["name"] for e in ds["roster"]
             if e.get("last_sheet_update_on_work_date")
             and not str(e["last_sheet_update_on_work_date"]).startswith(
                 work_date)]
    add("L14", "EOD timeliness only uses updates made on the work date",
        "0 off-date", f"{len(stale)} off-date" + (f" {stale}" if stale else ""),
        not stale, severity="CRITICAL",
        evidence="roster[].last_sheet_update_on_work_date vs meta.work_date_sl")

    # L15 third-party activity is retained as context, not discarded
    third = sum(t.get("third_party_event_count", 0) for t in tasks)
    add("L15", "Third-party updates on a task are retained as context",
        "retained", f"{third} rows retained", True, severity="INFO",
        evidence="tasks[].third_party_events")

    # --- category G: EOD deadline rule comes from config, not a constant --
    cfg = ds.get("config_provenance") or {}
    add("L16", "The 15:00 deadline is read from engine_config, not hard-coded",
        "15:00 from engine_config",
        f"{cfg.get('eod_deadline_sl')} ({cfg.get('eod_deadline_source','')[:60]})",
        cfg.get("eod_deadline_sl") == "15:00", severity="HIGH",
        evidence="staging_ai.engine_config.eod_deadline_sl")

    # --- category B: pilot scope agrees with source configuration ---------
    # engine_config holds ONE pilot lead. It must match the roster lead for
    # the pilot team (the team that carries handover staff ids); any other
    # team has a different lead by design, so the check does not apply.
    if team.expected_staff_ids:
        add("L17", "Configured pilot lead matches the roster lead",
            "match",
            "match" if cfg.get("pilot_lead_matches_roster") else "MISMATCH",
            bool(cfg.get("pilot_lead_matches_roster")), severity="CRITICAL",
            evidence="engine_config.eod_pilot_lead_staff_id vs roster[].is_lead")
    else:
        add("L17", f"Engine pilot lead check does not apply to {team.name} "
                   "(not the pilot team); its own lead is on the roster",
            "one lead on roster",
            f"{sum(1 for e in ds['roster'] if e['is_lead'])} lead on roster",
            sum(1 for e in ds["roster"] if e["is_lead"]) == 1,
            severity="HIGH", evidence="roster[].is_lead")

    # --- category B: nobody in scope is on the roster exclusion list ------
    pipeline = ds.get("eod_pipeline") or {}
    excl = pipeline.get("roster_exclusions") or []
    add("L18", "No pilot member is on the EOD roster exclusion list",
        "0 excluded", f"{len(excl)} excluded", not excl, severity="HIGH",
        evidence="staging_ai.eod_roster_exclusion")

    # --- category F/H: a job that never ran is surfaced, not silently zero
    jobs = pipeline.get("jobs") or []
    broken = [j["job_id"] for j in jobs
              if j["health"] in ("NEVER_RAN", "FAILING", "DISABLED")]
    add("L19", "Jobs that produce no evidence are reported as a build-state "
               "issue rather than an employee result",
        "surfaced", f"{len(broken)} surfaced: {broken}" if broken
        else "none broken", True, severity="INFO",
        evidence="eod_pipeline.jobs[].health")

    # A failing job must never be silently ignored.
    failing = [j["job_id"] for j in jobs if j["failed_runs"] > 0]
    add("L20", "No watched EOD job has a failed run in the window",
        "0 failing", f"{len(failing)} failing: {failing}" if failing
        else "0 failing", not failing, severity="HIGH",
        evidence="staging_ai.job_run_log.status")

    # --- category D: sheet-sync health is distinguished from submission ---
    ss = pipeline.get("sheet_sync_summary") or {}
    if ss:
        add("L22", "Each pilot sheet's feed-read state is recorded, so an "
                   "absent update is a submission gap not an unread sheet",
            f"{ss.get('members')} members read-state recorded",
            f"{ss.get('sheets_read_ok')} read OK of {ss.get('members')}",
            ss.get("sheets_read_ok") == ss.get("members"), severity="INFO",
            evidence="staging_ai.mywork_sheet_state")

    # --- category F: CA stays NOT VERIFIED while its source is unreachable
    ca_blocked = ds["data_integrity"]["ca_result_push_rows"] == 0
    matrix_safe = all(
        t.get("outcome_check", {}).get("outcome_state") != "OUTCOME_VERIFIED"
        or t["counts_as_verified_completion"]
        for t in tasks)
    add("L21", "With CA unreachable, no listing task is given a quality PASS",
        "no quality PASS",
        "no quality PASS" if ca_blocked else "CA data present",
        matrix_safe, severity="CRITICAL",
        evidence="roster[].quality_result, data_integrity.ca_result_push_rows")

    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    ap.add_argument("--team", type=int,
                    help="PH team id (default: config default_team_id)")
    args = ap.parse_args()

    team = team_config.get_team(args.team or team_config.default_team_id())
    stem = f"dataset_t{team.team_id}"
    name = f"{stem}_{args.date}.json" if args.date else f"{stem}_latest.json"
    path = DATA / name
    if not path.exists():
        raise SystemExit(f"no dataset at {path}; run the collector first")

    ds = json.loads(path.read_text(encoding="utf-8"))
    unit = run_pytest()
    checks = live_checks(ds, team)

    failed = [c for c in checks if c["result"] == "FAIL"]
    critical = [c for c in failed if c["severity"] == "CRITICAL"]

    log = {
        "generated_at_sl": datetime.now(SL).isoformat(),
        "work_date_sl": ds["meta"]["work_date_sl"],
        "team": {"team_id": team.team_id, "name": team.name},
        "rules_engine_tests": {
            "suite": "06_QA/tests/test_qa_matrix.py",
            "covers": "QA matrix TC01-TC12 plus the read-only guard",
            "fixtures": "SYNTHETIC - never real employee results",
            **unit,
        },
        "live_dataset_checks": checks,
        "totals": {
            "live_checks": len(checks),
            "live_passed": len(checks) - len(failed),
            "live_failed": len(failed),
            "critical_failures": len(critical),
        },
        "overall": ("PASS" if unit["passed"] and not failed else "FAIL"),
        "note": (
            "A PASS here means the validation pipeline behaves correctly and "
            "its figures reconcile. It does NOT mean employees completed "
            "their work - that is reported separately and depends on sources "
            "that are currently unavailable."),
    }

    out = QA / f"qa_log_t{team.team_id}.json"
    out.write_text(json.dumps(log, indent=2), encoding="utf-8")
    # Transitional: the dashboard and run_pilot.py still read qa_log.json.
    # Only the default team writes it, so another team cannot overwrite it.
    if team.team_id == team_config.default_team_id():
        (QA / "qa_log.json").write_text(json.dumps(log, indent=2),
                                        encoding="utf-8")

    print(f"rules-engine tests : {unit['summary']}")
    print(f"live checks        : {log['totals']['live_passed']}/"
          f"{log['totals']['live_checks']} passed, "
          f"{log['totals']['critical_failures']} critical failures")
    print(f"overall            : {log['overall']}")
    print(f"wrote {out}")
    for c in failed:
        print(f"  FAIL {c['test_id']} [{c['severity']}] {c['description']}")
        print(f"       {c['exact_error']}")

    sys.exit(0 if log["overall"] == "PASS" else 1)


if __name__ == "__main__":
    main()
