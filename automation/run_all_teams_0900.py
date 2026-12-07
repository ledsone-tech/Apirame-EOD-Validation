"""The ONE 09:00 PH morning run, for every approved team.

    python automation/run_all_teams_0900.py            # dry run
    python automation/run_all_teams_0900.py --live
    python automation/run_all_teams_0900.py --status   # what it would do

Replaces four separate scheduled tasks with one trigger, on the
requester's instruction of 2026-11-30. The team list, the pacing and the
snapshot-first switch come from `config/ph_morning_run.json`; nothing
about which teams run is written in this file.

SNAPSHOT-FIRST, AND WHY
-----------------------
Each team's work is the existing B -> A -> A2 sequence, unchanged:

    B   today's assignment QA   -> 6 tabs  (TIME-CRITICAL: a snapshot)
    A   previous working day's EOD -> EOD Summary + 4 three-source tabs
    A2  that same EOD -> 15-00 EOD Validation   (skipped when A fails)

Run team-by-team end to end, the fourth team's snapshot lands ~4.5
minutes after 09:00. So phase 1 runs **every team's B**, then phase 2
runs every team's A and A2. A is a retrospective reading of a closed day
and loses nothing by waiting; B cannot be moved without changing what it
means. Measured 2026-11-30: B is 33-35s, A+A2 ~29s.

THE 09:00 CUTOFF CANNOT BE MET FOR ALL FOUR, AND THIS DOES NOT PRETEND IT
-------------------------------------------------------------------------
The Sheets quota is per minute per user (~60 reads) and one B makes ~50,
so the teams MUST be paced. Every team's real read time is stamped on its
own banner and in `Snapshot At`; a late reading labels itself "LATE
VERIFICATION: read N min AFTER the 09:00 cutoff". This runner additionally
records each team's start, end and elapsed time in the consolidated
summary and in the log. **Nothing here relabels a later read as 09:00.**

ISOLATION
---------
Each phase is a SEPARATE process with `--team <key>`, so a team gets its
own config, roster, PostgreSQL scope, My Work sheets, destination
workbook, run key, ledger, log banner and escalation ladder. A crash
cannot leak state between teams because there is no shared process.

ONE TEAM'S FAILURE DOES NOT STOP THE OTHERS
-------------------------------------------
Every phase result is captured. A non-zero exit is recorded against that
team and the run continues. The process exit code is the WORST outcome
seen, so the scheduler's Last Run Result is never a false 0 - but it is
also never a reason a later team was skipped.

Exit codes: 0 ok · 1 a team failed · 2 setup/approval error ·
3 nothing to do (not a working day) · 4 a required source was unavailable
· 5 partial write
"""

from __future__ import annotations

import argparse
import json
import contextlib
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import checkpoints                       # noqa: E402
from collector import eod_previous_day as epd           # noqa: E402
from collector import source_gate as sg                 # noqa: E402
from collector import team_profile as tp                # noqa: E402

CONFIG = ROOT / "config" / "ph_morning_run.json"

PASS, FAIL, REVIEW, BLOCKED, SKIPPED = "PASS", "FAIL", "REVIEW", "BLOCKED", "SKIPPED"

#: How long one phase may run before it is abandoned. A measured phase is
#: 10-35 seconds, so this is a generous ceiling and not a deadline: it
#: exists only so a phase that will NEVER answer cannot hold the run
#: forever. 2026-12-03 is why it must be enforced rather than trusted -
#: see the TimeoutExpired handler in `run_phase`.
PHASE_TIMEOUT_SECONDS = 1800

#: A phase that never returned has NO exit code of its own. This stands in
#: for one so the summary can name it, and it is deliberately negative:
#: every real exit code is >= 0, so it can never collide with one, and a
#: reader who sees it knows the number did not come from the phase.
RC_TIMEOUT = -1

#: Exit codes a phase may return, and what each means for the team's status.
RC_MEANING = {
    0: (PASS, "ok"),
    1: (FAIL, "failed"),
    2: (BLOCKED, "setup or approval error"),
    3: (REVIEW, "nothing to do"),
    4: (BLOCKED, "a required source was unavailable"),
    5: (REVIEW, "partial write"),
    RC_TIMEOUT: (FAIL, "timed out - the phase never returned"),
}
#: Only these are retried. A quota answer is transient; a rejected
#: password is not, and retrying it just burns the window.
RETRYABLE = re.compile(r"\b429\b|RESOURCE_EXHAUSTED|Quota exceeded|\b50[0234]\b",
                       re.I)

#: The one health line that an rc=4 phase prints for the database whose
#: absence is fatal. The rc=4 path prints "  <source>  <state>" and the
#: success path prints "  health <source>  <state>", so the prefix is
#: optional. Deliberately NOT applied to the whole of stdout: the run's own
#: ph_pgsql warning banner contains the word "role ", which
#: `source_gate.is_transient` reads as a permanent failure, so classifying
#: the full output would call every outage permanent.
PH_BLOCKER = re.compile(r"ph_dashboard +UNAVAILABLE: *(.+)")


#: `SetThreadExecutionState` flags. ES_CONTINUOUS makes the request stick
#: until it is cleared; ES_SYSTEM_REQUIRED is "do not let the system go to
#: sleep on idle". The display is deliberately NOT requested: this run has
#: nothing to show anybody and a lit screen all evening is its own problem.
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


@contextlib.contextmanager
def keep_system_awake(log):
    """Hold off idle sleep while a run is in progress, then let go.

    WHY THIS IS NOT OPTIONAL FOR AN EVENING RUN
    -------------------------------------------
    A background scheduled task does NOT reset Windows' idle timer. The
    timer counts from the last keyboard or mouse input, so a job that
    starts at 17:55 can be suspended by a sleep that was already counting
    down before it began.

    Measured on this machine, 2026-12-03, the first live 17:55 run:

        17:59:29  run starts
        18:00:41  team19 phase A starts
        18:01:11  Kernel-Power 42: "The system is entering sleep"
        05:59:33  Power-Troubleshooter 1: returned from a low power state

    The phase did not hang - the machine slept 30 seconds into it and the
    process was frozen for twelve hours, so the 1800-second phase timeout
    fired the moment it thawed. team19 was abandoned and team22, team23
    and team20 never ran. The idle timeout is 30 minutes on AC, which is
    why a 17:55 start is exposed: everybody has stopped touching the PC
    by then.

    This asks the OS not to sleep on idle while the run works, and clears
    the request afterwards so the machine behaves normally again. It does
    NOT override a sleep the user chooses, a lid close or a shutdown -
    those are the user's decision, and the morning 09:00 run remains the
    safety net for an evening the PC is off.

    A failure here never fails the run: a run that cannot hold off sleep
    is still worth attempting, and it says so in the log.
    """
    held = False
    try:
        import ctypes
        if ctypes.windll.kernel32.SetThreadExecutionState(
                ES_CONTINUOUS | ES_SYSTEM_REQUIRED):
            held = True
            log("power            idle sleep held off for this run "
                "(ES_SYSTEM_REQUIRED)")
        else:
            log("power            WARNING: the OS refused the no-sleep "
                "request; a sleep mid-run would abandon the remaining teams")
    except Exception as exc:                            # noqa: BLE001
        log("power            WARNING: no-sleep request unavailable (%s); "
            "a sleep mid-run would abandon the remaining teams" % exc)
    try:
        yield held
    finally:
        if held:
            try:
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
                log("power            no-sleep request released")
            except Exception as exc:                    # noqa: BLE001
                log("power            could not release the no-sleep "
                    "request (%s); it lapses when this process exits" % exc)


def exit_code_for(rc: int) -> int:
    """The code the SCHEDULER should see for a phase result.

    `RC_TIMEOUT` is negative so it can never be mistaken for a real exit
    code inside the run, but a negative process exit is useless to Task
    Scheduler - Windows would report 0xFFFFFFFF and nobody would know a
    phase hung. A timeout is a team failing, so it leaves as 1.
    """
    return 1 if rc == RC_TIMEOUT else rc


def worth_retrying(rc: int, out: str) -> bool:
    """Is this failure worth another attempt in a few seconds?

    Two failure classes, because they are reported in different words:

    * A Google answer - 429/RESOURCE_EXHAUSTED/5xx - appears only in the
      text, so `RETRYABLE` matches it there.
    * **rc=4 means a required source was unavailable**, and for phase A the
      only source that produces it is `ph_dashboard`
      (`run_three_source_checkpoint.collect`: no allocation rows, no
      identity, nothing attributable to a person). That text matches none
      of the Google patterns, so before this it was never retried: on
      2026-12-01 the database was unreachable from 09:04 to 09:08 and all
      four teams silently lost the previous day's EOD for the whole day,
      with the lead's `EOD Summary` left on the day before's block.

    The classifier for the second class is `source_gate.is_transient` - the
    SAME one the collector's own connect loop uses, so a rejected password
    or a missing role is still reported at once rather than retried three
    times into the cutoff. Only the blocker text is classified, never the
    whole output.
    """
    if RETRYABLE.search(out):
        return True
    if rc != 4:
        return False
    m = PH_BLOCKER.search(out)
    return bool(m) and sg.is_transient(m.group(1))


class SetupError(RuntimeError):
    pass


def load_config() -> dict:
    if not CONFIG.is_file():
        raise SetupError(
            f"no morning-run configuration at {CONFIG}. It carries the "
            f"approved team list and the pacing; without it this runner "
            f"would have to assume which teams to process, and assuming "
            f"that is how a team gets reported on without authorisation.")
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    by = str(cfg.get("approved_by") or "").strip()
    at = str(cfg.get("approved_at") or "").strip()
    if not (by and at):
        raise SetupError(
            f"{CONFIG.name} has approved_by={by!r} approved_at={at!r}; both "
            f"must name a person and a date. A multi-team scheduler is a "
            f"business decision, so this refuses rather than defaulting.")
    teams = [t for t in (cfg.get("teams") or []) if t.get("key")]
    if not teams:
        raise SetupError(f"{CONFIG.name} lists no teams.")
    for t in teams:
        tp.get_profile(t["key"])          # raises on an unknown/out-of-scope key
    cfg["teams"] = sorted(teams, key=lambda t: int(t.get("order") or 0))
    return cfg


def _phase_cmd(phase: str, team: str, live: bool,
               date: str | None = None) -> list[str]:
    """The command for one phase of one team.

    `date` names the EOD work date EXPLICITLY, and exists for the 17:55
    evening run (`run_all_teams_1755.py`), which validates TODAY's EOD
    once the 17:45 register cutoff has passed. Omitting it keeps the
    morning behaviour exactly as it was: phase A derives the previous
    working day itself through `--eod-previous-day`, and phase A2 derives
    the same date from the collection A just wrote.

    The two are deliberately mutually exclusive in
    `run_three_source_checkpoint.py` - `--eod-previous-day` with `--date`
    is refused there - so this builds one or the other, never both.
    """
    a = [sys.executable]
    if phase == "B":
        a += [str(ROOT / "automation" / "run_live_checkpoint.py"),
              "--checkpoint", "0900", "--team", team]
    elif phase == "A":
        a += [str(ROOT / "automation" / "run_three_source_checkpoint.py"),
              "--team", team]
        a += (["--checkpoint", "1745", "--date", date] if date
              else ["--eod-previous-day"])
    elif phase == "A2":
        a += [str(ROOT / "automation" / "write_eod_to_1500_tab.py"),
              "--team", team]
        if date:
            a += ["--date", date]
    else:
        raise ValueError(phase)
    if live:
        a.append("--live")
    return a


def run_phase(phase: str, team: str, *, live: bool, pacing: dict,
              log, date: str | None = None) -> dict:
    """One phase of one team, with bounded backoff on a transient error."""
    attempts = int(pacing.get("max_attempts_per_phase") or 3)
    base = int(pacing.get("backoff_base_seconds") or 20)
    cap = int(pacing.get("backoff_max_seconds") or 180)
    started = datetime.now()
    last = {}
    for attempt in range(1, attempts + 1):
        t0 = datetime.now()
        try:
            p = subprocess.run(_phase_cmd(phase, team, live, date),
                               cwd=str(ROOT), capture_output=True, text=True,
                               timeout=PHASE_TIMEOUT_SECONDS,
                               encoding="utf-8", errors="replace")
        except subprocess.TimeoutExpired as exc:
            # A HUNG phase must not take the run down with it.
            #
            # 2026-12-03 17:59, the first live 17:55 evening run: team19's
            # phase A did not return, the timeout fired, and because nothing
            # caught it the TimeoutExpired propagated out of main() as a
            # traceback. team19 was never recorded, and team22, team23 and
            # team20 - all of which were still to come - never ran at all.
            # The docstring's promise that "one team's failure does not stop
            # the others" was true for a non-zero exit and FALSE for a hang,
            # which is the failure mode a scheduled job actually meets: a
            # socket that never answers, or a PC that sleeps mid-phase.
            #
            # So a timeout is recorded as this phase's own failure, with
            # whatever it had already printed, and the run carries on with
            # the next team. It is NOT retried: the phase has already held
            # the run for its full timeout, and three attempts would spend
            # an hour and a half to learn the same thing.
            out = ((exc.stdout or "") if isinstance(exc.stdout, str)
                   else (exc.stdout or b"").decode("utf-8", "replace"))
            err = ((exc.stderr or "") if isinstance(exc.stderr, str)
                   else (exc.stderr or b"").decode("utf-8", "replace"))
            ended = datetime.now()
            log("    %s/%s attempt %d TIMED OUT after %.0fs - no exit code, "
                "so this phase is recorded as failed and the run continues "
                "with the next team"
                % (team, phase, attempt, (ended - t0).total_seconds()))
            return {"rc": RC_TIMEOUT, "out": out + err, "started": started,
                    "ended": ended, "attempt": attempt, "timed_out": True}
        out = (p.stdout or "") + (p.stderr or "")
        last = {"rc": p.returncode, "out": out,
                "started": t0, "ended": datetime.now(), "attempt": attempt}
        log("    %s/%s attempt %d rc=%s (%.1fs)"
            % (team, phase, attempt, p.returncode,
               (last["ended"] - t0).total_seconds()))
        if p.returncode == 0 or not worth_retrying(p.returncode, out):
            break
        if attempt >= attempts:
            log("    %s/%s transient error persisted after %d attempts"
                % (team, phase, attempts))
            break
        wait = min(base * (2 ** (attempt - 1)), cap)
        log("    %s/%s transient (quota/5xx/source outage) - backing off %ds"
            % (team, phase, wait))
        time.sleep(wait)
    last["started"] = started
    return last


def _tail(out: str, limit: int = 25) -> list[str]:
    """The last non-blank lines of a phase's own output, for the log.

    Blank lines are dropped before the limit is applied, so a run that ends
    on whitespace does not spend its allowance on nothing.
    """
    lines = [ln.rstrip() for ln in (out or "").splitlines() if ln.strip()]
    return lines[-limit:]


def _read_time_from(out: str, team: str, work_date: str) -> str | None:
    """The SOURCE READ time, taken from the system's own record.

    Not from this runner's clock and not from a log line: the authority is
    the team's run ledger, which is what `--status` prints and what the
    checkpoint itself stamped. Requirement 5 asks for the real read time
    per team, and a figure this runner invented would be the wrong one the
    moment a phase retried.
    """
    try:
        ledger = tp.get_profile(team).ledger_file
        if ledger.is_file():
            runs = (json.loads(ledger.read_text(encoding="utf-8"))
                    .get("runs") or {})
            for key, rec in runs.items():
                if key.startswith(work_date) and "ASSIGNMENT_0900" in key:
                    if isinstance(rec, dict):
                        for f in ("generated_at", "at", "time", "snapshot_at"):
                            if rec.get(f):
                                return str(rec[f])
                    elif rec:
                        return str(rec)
    except Exception:                                   # noqa: BLE001
        pass
    # A spent key reports the original reading, which is the right answer.
    m = re.search(r"already ran at "
                  r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+\-]\d{2}:\d{2})", out)
    if m:
        return m.group(1) + " (earlier run; key already spent)"
    m = re.search(r"read (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+\-]\d{2}:\d{2})",
                  out)
    return m.group(1) if m else None


def _late_note(out: str) -> str | None:
    m = re.search(r"LATE VERIFICATION: read (\d+) min AFTER", out)
    return ("snapshot read %s min after the 09:00 cutoff" % m.group(1)
            if m else None)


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
    ap.add_argument("--allow-weekend", action="store_true")
    args = ap.parse_args(argv)

    lines: list[str] = []

    def log(msg: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        line = "[%s] %s" % (stamp, msg)
        print(line, flush=True)
        lines.append(line)

    try:
        cfg = load_config()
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
    snapshot_first = bool(cfg.get("snapshot_first"))

    tz = checkpoints.settings(team="team18", reload=True).tz
    today = datetime.now(tz).date().isoformat()
    eod_date = epd.previous_business_date(today)

    log("PH morning run   %s  (trigger %s %s)"
        % (today, cfg.get("run_at"), cfg.get("timezone")))
    log("teams            %s" % ", ".join(teams))
    log("EOD work date    %s  (previous working day)" % eod_date)
    log("order            %s" % ("snapshot-first: all B, then all A+A2"
                                 if snapshot_first else "team by team"))
    log("pacing           %ds between phases, %s attempts, backoff %ds"
        % (gap, pacing.get("max_attempts_per_phase"),
           pacing.get("backoff_base_seconds")))
    log("mode             %s" % ("LIVE" if args.live else "DRY RUN"))

    if not epd.is_working_day(today) and not args.allow_weekend:
        log("%s is not a working day (Mon-Fri; no approved holiday "
            "calendar exists). Nothing run." % today)
        return 3

    if args.status:
        log("--status: nothing was run.")
        return 0

    results: dict[str, dict] = {k: {"phases": {}} for k in teams}

    def do(team: str, phase: str, first: bool) -> dict:
        if not first:
            log("  pacing %ds before %s/%s (Sheets quota is per minute "
                "per user)" % (gap, team, phase))
            time.sleep(gap)
        log("  %s %s starting" % (team, phase))
        r = run_phase(phase, team, live=args.live, pacing=pacing, log=log)
        status, why = RC_MEANING.get(r["rc"], (FAIL, "rc=%s" % r["rc"]))
        r["status"], r["why"] = status, why
        r["read_time"] = (_read_time_from(r["out"], team, today)
                          if phase == "B" else None)
        r["late"] = _late_note(r["out"])
        results[team]["phases"][phase] = r
        log("  %s %s -> %s (%s)%s"
            % (team, phase, status, why,
               ("  [%s]" % r["late"]) if r["late"] else ""))
        if status != PASS:
            # The phase's OWN account of why. It was captured all along and
            # then dropped, so the 2026-12-01 log said "a required source
            # was unavailable" four times and never once named the source or
            # the error - the cause had to be re-derived from the code a day
            # later. Tail only: the interesting lines of a failure are its
            # last ones, and a full checkpoint's output would bury them.
            for line in _tail(r["out"]):
                log("      | %s" % line)
        return r

    first = True
    if snapshot_first:
        log("\n--- PHASE 1: the 09:00 assignment snapshot, every team ---")
        for k in teams:
            do(k, "B", first); first = False
        log("\n--- PHASE 2: the previous working day's EOD, every team ---")
        for k in teams:
            a = do(k, "A", first); first = False
            if a["rc"] == 0:
                do(k, "A2", first)
            else:
                log("  %s A2 SKIPPED - A returned rc=%s; a block built from "
                    "a failed read would be a confident wrong row"
                    % (k, a["rc"]))
                results[k]["phases"]["A2"] = {
                    "rc": None, "status": SKIPPED,
                    "why": "A failed (rc=%s)" % a["rc"], "out": "",
                    "started": None, "ended": None, "read_time": None,
                    "late": None}
    else:
        for k in teams:
            for ph in ("B", "A", "A2"):
                if ph == "A2" and results[k]["phases"].get("A", {}).get("rc") != 0:
                    results[k]["phases"]["A2"] = {
                        "rc": None, "status": SKIPPED, "why": "A failed",
                        "out": "", "started": None, "ended": None,
                        "read_time": None, "late": None}
                    continue
                do(k, ph, first); first = False

    # ---- consolidated summary -------------------------------------
    log("\n" + "=" * 72)
    log("CONSOLIDATED SUMMARY   EOD work date %s" % eod_date)
    log("=" * 72)
    order = {PASS: 0, REVIEW: 1, SKIPPED: 1, BLOCKED: 2, FAIL: 3}
    worst_rc = 0
    log("%-8s %-7s %-7s %-7s %-9s %s"
        % ("team", "B", "A", "A2", "overall", "snapshot read at"))
    for k in teams:
        ph = results[k]["phases"]
        got = [ph.get(p, {}).get("status") or "-" for p in ("B", "A", "A2")]
        overall = max((s for s in got if s != "-"),
                      key=lambda s: order.get(s, 3), default=REVIEW)
        results[k]["overall"] = overall
        b = ph.get("B", {})
        when = b.get("read_time") or "-"
        log("%-8s %-7s %-7s %-7s %-9s %s%s"
            % (k, got[0], got[1], got[2], overall, when,
               ("  (%s)" % b["late"]) if b.get("late") else ""))
        for p in ("B", "A", "A2"):
            rc = ph.get(p, {}).get("rc")
            if isinstance(rc, int) and rc != 0:
                rc = exit_code_for(rc)
                worst_rc = rc if worst_rc == 0 else max(worst_rc, rc)
    log("")
    for k in teams:
        ph = results[k]["phases"]
        spans = [(p, ph[p]) for p in ("B", "A", "A2")
                 if ph.get(p, {}).get("started")]
        if spans:
            t0 = min(v["started"] for _, v in spans)
            t1 = max(v["ended"] for _, v in spans if v.get("ended"))
            log("%-8s started %s  ended %s  elapsed %.1fs"
                % (k, t0.strftime("%H:%M:%S"), t1.strftime("%H:%M:%S"),
                   (t1 - t0).total_seconds()))
    fails = [k for k in teams if results[k]["overall"] in (FAIL, BLOCKED)]
    log("\nteams PASS   : %s"
        % ([k for k in teams if results[k]["overall"] == PASS] or "none"))
    log("teams REVIEW : %s"
        % ([k for k in teams if results[k]["overall"] == REVIEW] or "none"))
    log("teams FAIL/BLOCKED : %s" % (fails or "none"))
    log("\nNOTE: a PASS here means the phase ran and its writes were read "
        "back. It is NOT a statement that a team's coverage is complete - "
        "unresolved identities stay NOT VERIFIED on the tabs.")

    # A SEPARATE file from the one run_all_teams_0900.cmd redirects into.
    # Writing the same path the wrapper already holds open raised
    # PermissionError on Windows and turned a run in which all four teams
    # PASSED into rc=1 - a false alarm that would page somebody.
    #
    # And the write is wrapped: a failure to journal a summary must never
    # change the outcome of the work. Everything here is already on stdout,
    # which the wrapper captures, so the file is a convenience and not the
    # record of truth.
    #
    # A TEST MUST NEVER APPEND TO THIS FILE. The suite calls main() with
    # run_phase mocked, so every pytest run used to append a block of
    # fabricated `PASS` rows with `elapsed 0.0s` to the production
    # evidence log - measured on 2026-12-04, where blocks timestamped
    # 16:47:29 and 17:15:42 claimed all five teams PASS while no run had
    # happened. A reader cannot tell those from a real run, which makes
    # the whole file untrustworthy. So: under pytest, nothing is written
    # unless a test names its own directory in PH_RUN_SUMMARY_DIR.
    _env = __import__("os").environ
    _dir = _env.get("PH_RUN_SUMMARY_DIR")
    _under_pytest = bool(_env.get("PYTEST_CURRENT_TEST")) and not _dir
    base = Path(_dir or _env.get("LOCALAPPDATA") or Path.home())
    logfile = base / "ph_all_teams_0900_summary.log"
    try:
        if _under_pytest:
            raise RuntimeError(
                "running under pytest; set PH_RUN_SUMMARY_DIR to capture it")
        with logfile.open("a", encoding="utf-8") as fh:
            fh.write("=" * 60 + "\n")
            fh.write("\n".join(lines) + "\n")
        print("\nsummary appended: %s" % logfile)
    except Exception as exc:                            # noqa: BLE001
        print("\nNOTE: could not append the summary to %s (%s: %s). The run "
              "itself is unaffected and the full summary is above."
              % (logfile, type(exc).__name__, exc))
    return worst_rc


if __name__ == "__main__":
    raise SystemExit(main())
