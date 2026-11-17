"""
Daily pilot run: collect -> validate -> QA -> write a reconciliation record.

Read-only against every source. Safe to re-run: it rebuilds the dataset for
the given work date from source records.

NOT YET REGISTERED as a scheduled task. See 11_Closure/HANDOVER.md for why:
the PH Dashboard slice (03_Data/ph_dashboard_slice.json) cannot be refreshed
automatically until a read-only ph_dashboard DSN exists (blocker B-03), so an
unattended daily run would serve a stale roster and stale listing-change
figures without anyone noticing. This script therefore fails loudly when the
slice is older than SLICE_MAX_AGE_DAYS.

Usage
    python automation/run_pilot.py                    # default team
    python automation/run_pilot.py --team 19          # one configured team
    python automation/run_pilot.py --all-teams        # every team in config
    python automation/run_pilot.py --date 2026-11-04
    python automation/run_pilot.py --allow-stale-slice
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "04_Build"
DATA = ROOT / "03_Data"
QA = ROOT / "06_QA"
VALIDATION = ROOT / "05_Validation"
SL = ZoneInfo("Asia/Colombo")

sys.path.insert(0, str(BUILD))
from collector import team_config  # noqa: E402

SLICE_MAX_AGE_DAYS = 3


def step(name: str, args: list[str], cwd: Path) -> tuple[bool, str]:
    print(f"\n=== {name} ===")
    proc = subprocess.run(args, cwd=str(cwd), capture_output=True, text=True)
    output = (proc.stdout or "") + (proc.stderr or "")
    print(output.rstrip())
    return proc.returncode == 0, output


def check_slice_age(allow_stale: bool) -> str | None:
    path = DATA / "ph_dashboard_slice.json"
    if not path.exists():
        return f"missing {path}"
    captured = json.loads(path.read_text(encoding="utf-8"))["_provenance"][
        "captured_at_sl"]
    age = datetime.now(SL) - datetime.fromisoformat(captured)
    print(f"PH Dashboard slice captured {captured} "
          f"({age.days}d {age.seconds // 3600}h ago)")
    if age > timedelta(days=SLICE_MAX_AGE_DAYS):
        msg = (f"PH Dashboard slice is {age.days} days old, older than the "
               f"{SLICE_MAX_AGE_DAYS}-day limit. Re-capture it via the "
               "read-only MCP route, or pass --allow-stale-slice to proceed "
               "with a stale roster knowingly (blocker B-03).")
        if allow_stale:
            print(f"WARNING: {msg}")
            return None
        return msg
    return None


def select_teams(team_id: int | None, all_teams: bool) -> list:
    """The configured teams this run covers."""
    if all_teams:
        return list(team_config.load_teams().values())
    return [team_config.get_team(team_id or team_config.default_team_id())]


def run_team(team, date_arg: str | None, work_date: str,
             started: datetime) -> bool:
    """Collect, QA and write the reconciliation record for one team."""
    tid = team.team_id
    print(f"\n##### {team.name} (team {tid}) #####")

    collect_args = [sys.executable, "-m", "collector.extract",
                    "--team", str(tid)]
    if date_arg:
        collect_args += ["--date", date_arg]
    ok_collect, _ = step(f"1/3 collect and validate ({team.name})",
                         collect_args, BUILD)
    if not ok_collect:
        print(f"ABORTED {team.name}: collection failed; no dataset written")
        return False

    qa_args = [sys.executable, str(QA / "run_qa.py"), "--team", str(tid)]
    if date_arg:
        qa_args += ["--date", date_arg]
    ok_qa, _ = step(f"2/3 QA suite ({team.name})", qa_args, ROOT)

    # 3. reconciliation record
    print(f"\n=== 3/3 reconciliation record ({team.name}) ===")
    ds = json.loads((DATA / f"dataset_t{tid}_{work_date}.json").read_text(
        encoding="utf-8"))
    qa_log = json.loads((QA / f"qa_log_t{tid}.json").read_text(
        encoding="utf-8"))
    s = ds["team_summary"]

    lines = [
        f"# Reconciliation record - {team.name} - {work_date}",
        "",
        f"- Team: {team.name} (id {tid})",
        f"- Run started: {started.isoformat()}",
        f"- Collected at: {ds['meta']['collected_at_sl']}",
        f"- Deadline {ds['meta']['eod_deadline_sl']} "
        f"(passed: {ds['meta']['deadline_passed']})",
        f"- QA overall: **{qa_log['overall']}** "
        f"({qa_log['totals']['live_passed']}/"
        f"{qa_log['totals']['live_checks']} live checks, "
        f"{qa_log['rules_engine_tests']['summary']})",
        "",
        "## Source status",
        "",
        "| Source | Status |",
        "|---|---|",
    ]
    for src in ds["sources"]:
        lines.append(f"| `{src['source_id']}` {src['name']} "
                     f"| {src['status']} |")

    lines += [
        "",
        "## Team totals",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| Tasks in scope | {s['tasks_in_scope']} |",
        f"| Lead-mirror excluded | {s['lead_mirror_tasks_excluded']} |",
        f"| Assigned today | {s['assigned_today']} |",
        f"| Carried forward open | {s['carried_forward_open']} |",
        f"| Closed today | {s['closed_today']} |",
        f"| Claimed completed | {s['claimed_completed']} |",
        f"| **Verified completed** | **{s['verified_completed']}** |",
        f"| System-closed (excluded) | {s['system_closed_excluded']} |",
        f"| Breakdown reconciles | {s['reconciles']} |",
        "",
        "## Employee results",
        "",
        "| Employee | Assigned | Carried | Claimed | Verified | EOD | Score |",
        "|---|---|---|---|---|---|---|",
    ]
    for e in ds["roster"]:
        c = e["counts"]
        lines.append(
            f"| {e['name']} | {c['assigned_today']} | "
            f"{c['carried_forward_open']} | {c['claimed_completed']} | "
            f"{c['verified_completed']} | {e['eod_timeliness']} | "
            f"{e['score']['display']} |")

    lines += ["", "## Validation breakdown", "",
              "| Result | Tasks |", "|---|---|"]
    for key, value in sorted(s["validation_breakdown"].items(),
                             key=lambda kv: -kv[1]):
        lines.append(f"| {key} | {value} |")

    VALIDATION.mkdir(exist_ok=True)
    out = VALIDATION / f"{work_date}_t{tid}_reconciliation.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {out}")

    print(f"\n{team.name}: QA {qa_log['overall']}. "
          f"Verified completions: {s['verified_completed']}.")
    return ok_qa


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--date", help="work date YYYY-MM-DD (Asia/Colombo)")
    ap.add_argument("--team", type=int,
                    help="PH team id from config/teams.json")
    ap.add_argument("--all-teams", action="store_true",
                    help="run every team in config/teams.json")
    ap.add_argument("--allow-stale-slice", action="store_true")
    args = ap.parse_args()

    if args.team and args.all_teams:
        sys.exit("use either --team or --all-teams, not both")
    teams = select_teams(args.team, args.all_teams)

    started = datetime.now(SL)
    work_date = args.date or started.date().isoformat()
    print(f"Yarl PH EOD Validation - run for {work_date} (Asia/Colombo), "
          f"started {started:%Y-%m-%d %H:%M:%S}; "
          f"teams: {', '.join(t.name for t in teams)}")

    stale = check_slice_age(args.allow_stale_slice)
    if stale:
        sys.exit(f"\nABORTED: {stale}")

    results = {t.team_id: run_team(t, args.date, work_date, started)
               for t in teams}

    print("\nRun finished: " + ", ".join(
        f"{t.name} {'PASS' if results[t.team_id] else 'FAIL'}" for t in teams))
    if not all(results.values()):
        sys.exit("one or more teams reported failures - see 06_QA/qa_log_t*.json")


if __name__ == "__main__":
    main()
