"""The ONE PH evening EOD validation, for every approved team.

The minute is CONFIGURATION, never this file's name: it is each team's own
`reconciliation_checkpoint.run_at` - 17:55 from 2026-12-03, **17:15** from
2026-12-04. The filename and the Windows task keep `1755` because in this
repo such a label is a NAME and not a time (`Settings.cutoff_for` says
exactly that of `0900` and `1745`), and because renaming a registered task
would discard its run history to buy nothing.

    python automation/run_all_teams_1755.py            # dry run
    python automation/run_all_teams_1755.py --live
    python automation/run_all_teams_1755.py --status    # what it would do

WHY THIS EXISTS
---------------
Requested 2026-12-03: *"ph odathu all team members odathum eod validate
panrathu 17.55 ku run aagaanum"* - every team's EOD validated the same
evening, not the next morning. Re-requested 2026-12-04: *"ph oda all team
sheet um eod vanthu 17.15 ku eod script run aaganum"* - the same run, 40
minutes earlier.

Until now the only PH EOD validation on this machine was phases A and A2
of `run_all_teams_0900.py`, which read the **previous** working day:

    09:00  B   today's assignment QA          -> 6 tabs
    09:00  A   PREVIOUS working day's EOD     -> EOD Summary + 4 tabs
    09:00  A2  that same EOD                  -> 15-00 EOD Validation

So Wednesday's EOD was first validated on Thursday morning. A lead who
looked on Wednesday evening saw Tuesday's figures. This run does A and A2
for **today**, so the day is validated on the day.

WHERE THE MINUTE COMES FROM, AND WHY THE CUTOFF MOVED WITH IT
-------------------------------------------------------------
This is still the already-approved `1745` checkpoint - the assigned-task
vs PH-register reconciliation - run at the minute its own config names:

  * the **cutoff** is each team's `reconciliation_cutoff`, **17:15** since
    2026-12-04 on the requesting user's written instruction (17:45 before
    that, approved by Apirame: team18 2026-11-25, team19/22/23 2026-11-30,
    team20 2026-12-02). `cutoff_for('1745')` REFUSES on a team whose
    config records no `approved_by`/`approved_at`, so this run can never
    invent a cutoff for a team that has not approved one;
  * the **scheduler** fires at `run_at`, also **17:15**.

The cutoff was NOT moved for tidiness. Two guards made it unavoidable:
`checkpoints.load` refuses a `run_at` earlier than its cutoff ("a run
cannot pin a snapshot to a time it has not reached"), and
`run_three_source_checkpoint.py` refuses a 1500 or 1745 checkpoint before
its cutoff unless `--force`. So a 17:15 trigger against a 17:45 cutoff
could only have been bought with `--force`, which would read the day
early and silently call it a 17:45 reading. Moving both, and recording who
asked, is the honest form of the same request. Both guards stay armed.

WHAT THE EARLIER CUTOFF COSTS
-----------------------------
An EOD filed between 17:15 and 17:45 is no longer in that evening's
reconciliation. It is not lost: the next working day's 09:00 run reads the
same work date as its phase A and `history_block.merge` REPLACES that
date's block, so the late filing lands the following morning. The 15:00
`eod_deadline` is untouched, so no timeliness verdict moved.

The quota risk is real but did NOT materialise, and the measurement is
what says so: `Team18_Central_Queue_Publisher_1745` and
`DM_Dashboard_EOD_1755` each carry a SECOND trigger at 17:25, and the
first 17:15 run went 17:15:01 -> 17:21:38 - **6m37s** for five teams,
58-65s each, all ten phases PASS on attempt 1, no 429. So it finishes
about three minutes clear of 17:25. (An estimate of ~13 minutes made
before the run was wrong; it extrapolated from the 09:00 run, which also
carries phase B.) The margin is thin: one more team, or one phase that
retries, puts the tail into 17:25. The bounded backoff in
`config/ph_morning_run.json` (20s, 40s, then skip that phase and carry on)
is what absorbs a 429 if it does. If the overlap starts costing phases,
the fix is a different trigger minute for one of the three jobs - an
approval decision, not a quieter report.

WHAT IT RUNS, PER TEAM
----------------------
    A   run_three_source_checkpoint.py --checkpoint 1745 --date <today>
    A2  write_eod_to_1500_tab.py --date <today>

The same two commands the 09:00 run uses, with the work date stated
explicitly instead of derived as "the previous working day". Phase **B is
not run**: B is the 09:00 assignment snapshot, and re-reading it at 17:55
would either relabel an evening reading as 09:00 or add a second snapshot
nobody approved. The morning run keeps B.

A2 IS SKIPPED WHEN A FAILS, for the same reason as in the morning: a
`15-00 EOD Validation` block built from a failed read is a confident wrong
row, which is worse than no row.

WHAT IT DOES NOT CHANGE
-----------------------
* **The 09:00 run is untouched.** It still does B, A and A2 for the
  previous working day. That is deliberate: it is the safety net if this
  evening run fails or the PC is off at 17:55, and it is idempotent -
  `history_block.merge` replaces the block for the date being written and
  leaves every other date alone, and a run key already spent is not
  re-spent. Two readings of the same closed day agree or the second one
  reports why.
* The team list, order and pacing come from `config/ph_morning_run.json`,
  read through `run_all_teams_0900.load_config`. Nothing about which teams
  run is written in this file.
* Each phase is a separate process with `--team <key>`, so no team's
  config, roster, DSN, workbook or ledger can leak into another's.
* One team's failure does not stop the others; the exit code is the worst
  outcome seen.

Exit codes: 0 ok . 1 a team failed . 2 setup/approval error .
3 nothing to do (not a working day) . 4 a required source was unavailable
. 5 partial write
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import checkpoints                        # noqa: E402
from collector import eod_previous_day as epd            # noqa: E402

# The 09:00 runner owns the team list, the pacing, the bounded backoff and
# the rc vocabulary. Importing them keeps ONE definition of each: a second
# copy of `RC_MEANING` is how two runs of the same phase start disagreeing
# about what rc=4 means.
import run_all_teams_0900 as morning                     # noqa: E402

PHASES = ("A", "A2")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--live", action="store_true",
                    help="write to Google. Each team's own "
                         "three_source_enabled still governs its writes.")
    ap.add_argument("--status", action="store_true",
                    help="what this would do, and nothing else")
    ap.add_argument("--only-team", action="append", default=None,
                    help="limit to these team keys (repeatable), for a "
                         "controlled test")
    ap.add_argument("--date", default=None,
                    help="the EOD work date, YYYY-MM-DD. Defaults to "
                         "today in Asia/Colombo - the point of this run")
    ap.add_argument("--allow-weekend", action="store_true")
    args = ap.parse_args(argv)

    lines: list[str] = []

    def log(msg: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        line = "[%s] %s" % (stamp, msg)
        print(line, flush=True)
        lines.append(line)

    try:
        cfg = morning.load_config()
    except Exception as exc:                            # noqa: BLE001
        print("blocked: %s" % exc)
        return 2

    teams = [t["key"] for t in cfg["teams"]]
    if args.only_team:
        want = {t.strip().lower() for t in args.only_team}
        teams = [k for k in teams if k in want]
        if not teams:
            print("blocked: --only-team matched none of %s" % cfg["teams"])
            return 2
    pacing = cfg.get("pacing") or {}
    gap = int(pacing.get("min_seconds_between_team_phases") or 22)

    s18 = checkpoints.settings(team="team18", reload=True)
    tz = s18.tz
    today = datetime.now(tz).date().isoformat()
    eod_date = args.date or today

    #: The trigger minute is READ, never printed from a literal. It was
    #: 17:55 until 2026-12-04 and is 17:15 from it, and a log line that
    #: still said 17:55 would be the only wrong statement in an otherwise
    #: honest report. `run_at` falls back to the cutoff by design.
    _trig = s18.reconciliation_run_at or s18.reconciliation_cutoff
    trigger_hhmm = _trig.strftime("%H:%M") if _trig else "UNCONFIGURED"

    log("PH evening EOD run   %s  (trigger %s %s)"
        % (eod_date, trigger_hhmm, cfg.get("timezone")))
    log("teams                %s" % ", ".join(teams))
    log("EOD work date        %s%s"
        % (eod_date, "  (TODAY)" if eod_date == today else "  (--date)"))
    log("phases               A then A2, per team. B is the 09:00 "
        "snapshot and is NOT run here.")
    log("pacing               %ds between phases, %s attempts, backoff %ds"
        % (gap, pacing.get("max_attempts_per_phase"),
           pacing.get("backoff_base_seconds")))
    log("mode                 %s" % ("LIVE" if args.live else "DRY RUN"))

    # The cutoff each team approved, named per team. A team that has not
    # approved one is reported and skipped rather than run against a
    # borrowed time: `cutoff_for` raises, and that refusal is the point.
    runnable: list[str] = []
    for k in teams:
        try:
            cut = checkpoints.settings(team=k, reload=True).cutoff_for("1745")
        except Exception as exc:                        # noqa: BLE001
            log("  %s SKIPPED - no approved 1745 cutoff: %s"
                % (k, str(exc).splitlines()[0]))
            continue
        log("  %s cutoff %s" % (k, cut.strftime("%H:%M")))
        runnable.append(k)
    if not runnable:
        log("No team has an approved 1745 cutoff. Nothing run.")
        return 2
    teams = runnable

    if not epd.is_working_day(today) and not args.allow_weekend:
        log("%s is not a working day (Mon-Fri; no approved holiday "
            "calendar exists). Nothing run." % today)
        return 3

    if args.status:
        log("--status: nothing was run.")
        return 0

    results: dict[str, dict] = {k: {"phases": {}} for k in teams}
    first = True

    def do(team: str, phase: str) -> dict:
        nonlocal first
        if not first:
            log("  pacing %ds before %s/%s (Sheets quota is per minute "
                "per user)" % (gap, team, phase))
            time.sleep(gap)
        first = False
        log("  %s %s starting" % (team, phase))
        r = morning.run_phase(phase, team, live=args.live, pacing=pacing,
                              log=log, date=eod_date)
        status, why = morning.RC_MEANING.get(
            r["rc"], (morning.FAIL, "rc=%s" % r["rc"]))
        r["status"], r["why"] = status, why
        results[team]["phases"][phase] = r
        log("  %s %s -> %s (%s)" % (team, phase, status, why))
        if status != morning.PASS:
            for line in morning._tail(r["out"]):
                log("      | %s" % line)
        return r

    # The whole run is held awake, not each phase: the gap BETWEEN two
    # phases is 22 seconds of doing nothing, which is exactly when an idle
    # timer that is already counting down will fire.
    with morning.keep_system_awake(log):
        log("\n--- today's EOD, every team: A then A2 ---")
        for k in teams:
            a = do(k, "A")
            if a["rc"] == 0:
                do(k, "A2")
            else:
                log("  %s A2 SKIPPED - A returned rc=%s; a block built from "
                    "a failed read would be a confident wrong row"
                    % (k, a["rc"]))
                results[k]["phases"]["A2"] = {
                    "rc": None, "status": morning.SKIPPED,
                    "why": "A failed (rc=%s)" % a["rc"], "out": "",
                    "started": None, "ended": None}

    # ---- consolidated summary -------------------------------------
    log("\n" + "=" * 72)
    log("CONSOLIDATED SUMMARY   EOD work date %s" % eod_date)
    log("=" * 72)
    order = {morning.PASS: 0, morning.REVIEW: 1, morning.SKIPPED: 1,
             morning.BLOCKED: 2, morning.FAIL: 3}
    worst_rc = 0
    log("%-8s %-7s %-7s %-9s" % ("team", "A", "A2", "overall"))
    for k in teams:
        ph = results[k]["phases"]
        got = [ph.get(p, {}).get("status") or "-" for p in PHASES]
        overall = max((s for s in got if s != "-"),
                      key=lambda s: order.get(s, 3), default=morning.REVIEW)
        results[k]["overall"] = overall
        log("%-8s %-7s %-7s %-9s" % (k, got[0], got[1], overall))
        for p in PHASES:
            rc = ph.get(p, {}).get("rc")
            if isinstance(rc, int) and rc != 0:
                rc = morning.exit_code_for(rc)
                worst_rc = rc if worst_rc == 0 else max(worst_rc, rc)
    log("")
    for k in teams:
        ph = results[k]["phases"]
        spans = [(p, ph[p]) for p in PHASES if ph.get(p, {}).get("started")]
        if spans:
            t0 = min(v["started"] for _, v in spans)
            t1 = max(v["ended"] for _, v in spans if v.get("ended"))
            log("%-8s started %s  ended %s  elapsed %.1fs"
                % (k, t0.strftime("%H:%M:%S"), t1.strftime("%H:%M:%S"),
                   (t1 - t0).total_seconds()))
    fails = [k for k in teams if results[k]["overall"]
             in (morning.FAIL, morning.BLOCKED)]
    log("\nteams PASS   : %s"
        % ([k for k in teams if results[k]["overall"] == morning.PASS]
           or "none"))
    log("teams REVIEW : %s"
        % ([k for k in teams if results[k]["overall"] == morning.REVIEW]
           or "none"))
    log("teams FAIL/BLOCKED : %s" % (fails or "none"))
    log("\nNOTE: a PASS here means the phase ran and its writes were read "
        "back. It is NOT a statement that a team's coverage is complete - "
        "unresolved identities stay NOT VERIFIED on the tabs.")
    log("NOTE: tomorrow's 09:00 run reads this same work date again as its "
        "phase A. That is the safety net, and it is idempotent - the block "
        "for this date is replaced, every other date is kept.")

    # A SEPARATE file from the one the .cmd wrapper redirects into: writing
    # the path the wrapper holds open raised PermissionError on Windows and
    # turned an all-PASS morning run into rc=1. Same trap, same remedy.
    #
    # A TEST MUST NEVER APPEND TO THIS FILE. This suite calls main() nine
    # times with `run_phase` mocked, so every pytest run used to append a
    # block of fabricated `PASS` rows with `elapsed 0.0s` to the
    # production evidence log. Measured 2026-12-04: blocks stamped
    # 16:47:29 and 17:15:42 each claimed all five teams PASS for today
    # while no run had happened - and 17:15:42 landed in the middle of a
    # real run, so a reader comparing the two files would have believed
    # the evening finished in 0 seconds. Nothing is written under pytest
    # unless a test names its own directory in PH_RUN_SUMMARY_DIR.
    _env = __import__("os").environ
    _dir = _env.get("PH_RUN_SUMMARY_DIR")
    _under_pytest = bool(_env.get("PYTEST_CURRENT_TEST")) and not _dir
    base = Path(_dir or _env.get("LOCALAPPDATA") or Path.home())
    logfile = base / "ph_all_teams_1755_summary.log"
    try:
        if _under_pytest:
            raise RuntimeError(
                "running under pytest; set PH_RUN_SUMMARY_DIR to capture it")
        with logfile.open("a", encoding="utf-8") as fh:
            fh.write("=" * 60 + "\n")
            fh.write("\n".join(lines) + "\n")
        print("\nsummary appended: %s" % logfile)
    except Exception as exc:                            # noqa: BLE001
        print("\n(summary file not written: %s)" % exc)

    if not args.live:
        print("\nDRY RUN: nothing was written to Google. Add --live once "
              "the dry run reads correctly.")
    return worst_rc


if __name__ == "__main__":                              # pragma: no cover
    raise SystemExit(main())
