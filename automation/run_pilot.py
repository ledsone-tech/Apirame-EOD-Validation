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
    python automation/run_pilot.py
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


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--date", help="work date YYYY-MM-DD (Asia/Colombo)")
    ap.add_argument("--allow-stale-slice", action="store_true")
    args = ap.parse_args()

    started = datetime.now(SL)
    work_date = args.date or started.date().isoformat()
    print(f"Yarl PH EOD Validation - pilot run for {work_date} "
          f"(Asia/Colombo), started {started:%Y-%m-%d %H:%M:%S}")

    stale = check_slice_age(args.allow_stale_slice)
    if stale:
        sys.exit(f"\nABORTED: {stale}")

    collect_args = [sys.executable, "-m", "collector.extract"]
    if args.date:
        collect_args += ["--date", args.date]
    ok_collect, _ = step("1/3 collect and validate", collect_args, BUILD)
    if not ok_collect:
        sys.exit("ABORTED: collection failed; no dataset was written")

    qa_args = [sys.executable, str(QA / "run_qa.py")]
    if args.date:
        qa_args += ["--date", args.date]
    ok_qa, qa_out = step("2/3 QA suite", qa_args, ROOT)

    # 3. reconciliation record
    print("\n=== 3/3 reconciliation record ===")
    ds = json.loads((DATA / f"dataset_{work_date}.json").read_text(
        encoding="utf-8"))
    qa_log = json.loads((QA / "qa_log.json").read_text(encoding="utf-8"))
    s = ds["team_summary"]

    lines = [
        f"# Reconciliation record - {work_date}",
        "",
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
    out = VALIDATION / f"{work_date}_reconciliation.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {out}")

    print(f"\nRun finished. QA: {qa_log['overall']}. "
          f"Verified completions: {s['verified_completed']}.")
    if not ok_qa:
        sys.exit("QA reported failures - see 06_QA/qa_log.json")


if __name__ == "__main__":
    main()
