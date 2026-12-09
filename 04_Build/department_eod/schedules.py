"""Scheduled-job state, read from a snapshot rather than guessed.

Where the data comes from, and why it is a snapshot
--------------------------------------------------
The 29 automations that publish tasks, validate EOD and recover publishing
gates are Windows Scheduled Tasks on one desktop. A Vercel function cannot
see that machine's scheduler, and there is no approved database table
carrying job state. So a monitor that claimed to read live job status from
the deployed application would be reading nothing.

Instead `export_schedule_snapshot.py` runs **on that desktop**, writes what
the scheduler actually reports, and the web page reads the snapshot. The
page therefore shows two separate facts: what the jobs were doing, and how
old that knowledge is. A stale snapshot is reported as stale, never as
current state.

The rule this module exists to enforce
--------------------------------------
**A registered task is not a running task.** The brief is explicit, and the
audit found why it matters: `PH_Auto_Publish_Gate_Recovery_team19` and
`..._team20` are both registered, both enabled, and both report a last-run
time of 30 November 1999 - the Windows sentinel for "never executed". Read
casually, two teams appear to have working gate recovery. They have none.

So state is derived from execution evidence, not from registration:

* `NEVER_RUN`   - registered, enabled, and no evidence it has ever executed.
* `DISABLED`    - registered and switched off. Not a failure, but not cover
                  either: a disabled job protects nothing.
* `FAILED`      - ran and reported a non-zero result.
* `RUNNING`     - the scheduler reports it executing right now.
* `OK`          - ran, last result was success.
* `UNKNOWN`     - the snapshot does not say. Never guessed as OK.

`UNKNOWN` is a real answer here. Treating absent information as healthy is
the failure this whole project is built to avoid.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

#: The Windows "task has never run" sentinel. Any timestamp at or before this
#: is absence of evidence, not a 1999 execution.
NEVER_RUN_BEFORE = datetime(2000, 1, 1, tzinfo=timezone.utc)

OK = "OK"
RUNNING = "RUNNING"
NEVER_RUN = "NEVER_RUN"
DISABLED = "DISABLED"
FAILED = "FAILED"
UNKNOWN = "UNKNOWN"
#: Ran, finished, and is telling somebody that work is owed. Not a fault.
ATTENTION = "ATTENTION"
#: A required source did not answer. The job behaved correctly; something
#: upstream did not.
SOURCE_DOWN = "SOURCE_DOWN"
#: Published its report and then failed, so a record is owed. CONTRACT §5.1.
PARTIAL = "PARTIAL"
#: Killed, rather than exited. See `KILLED_BY_CONSOLE`.
KILLED = "KILLED"

#: States a reader must not read as "this job is protecting us".
#: ATTENTION is absent on purpose: a job that ran and asked for a human did
#: its job. It appears in its own column instead.
NOT_COVERED = (NEVER_RUN, DISABLED, FAILED, UNKNOWN, SOURCE_DOWN, PARTIAL,
               KILLED)

#: The exit vocabulary these jobs actually use - CONTRACT.md §5.1, not
#: invented here. Flattening these into "FAILED" is what makes a monitor
#: useless: nine undifferentiated reds, of which several are the system
#: working as designed, and a reader who learns to ignore the colour.
EXIT_MEANING = {
    0: (OK, "last run completed successfully."),
    1: (FAILED, "last run failed (exit 1)."),
    2: (FAILED, "setup or approval error (exit 2): it could not legitimately "
                "start, so nothing it should have done was done."),
    3: (ATTENTION, "exit 3, 'nothing to do' or work owed: the job ran "
                   "correctly and is reporting that a row needs a human. "
                   "This is the system working, not a fault."),
    4: (SOURCE_DOWN, "exit 4: a required source was unavailable. The job "
                     "behaved correctly and refused to write a reading it "
                     "did not have."),
    5: (PARTIAL, "exit 5, partial write: it published its report and then "
                 "failed, so an archive row is owed. Replay it with "
                 "--recover-archive; do not re-run the whole checkpoint."),
}

#: 0xC000013A: the process was terminated by a console close or Ctrl-Break,
#: not by its own code. It says nothing about the script and everything
#: about how the job is hosted, so it must not read as a code failure.
KILLED_BY_CONSOLE = 3221225786

#: How old a snapshot may be before the page stops presenting it as current.
#: Deliberately short: the shortest cadence among these jobs is 15 minutes,
#: so an hour-old snapshot has already missed three runs.
SNAPSHOT_FRESH_FOR = timedelta(hours=1)

_PILL = {
    OK: "pill-ok",
    RUNNING: "pill-info",
    ATTENTION: "pill-info",
    NEVER_RUN: "pill-bad",
    FAILED: "pill-bad",
    KILLED: "pill-bad",
    SOURCE_DOWN: "pill-warn",
    PARTIAL: "pill-warn",
    DISABLED: "pill-muted",
    UNKNOWN: "pill-warn",
}


def snapshot_path() -> Path:
    override = os.environ.get("DEPARTMENT_EOD_SCHEDULE_SNAPSHOT")
    if override:
        return Path(override)
    return Path.home() / ".eod_cache" / "department_eod" / "schedules.json"


@dataclass(frozen=True)
class Job:
    name: str
    state: str
    reason: str
    last_run: str = ""
    next_run: str = ""
    last_result: object = None
    registered_state: str = ""
    group: str = ""

    @property
    def pill(self) -> str:
        return _PILL.get(self.state, "pill-warn")

    @property
    def is_covered(self) -> bool:
        return self.state not in NOT_COVERED


@dataclass(frozen=True)
class Snapshot:
    jobs: tuple = ()
    taken_at: str = ""
    host: str = ""
    error: str = ""
    age_seconds: object = None

    @property
    def ok(self) -> bool:
        return not self.error

    @property
    def is_fresh(self) -> bool:
        if self.age_seconds is None:
            return False
        return self.age_seconds <= SNAPSHOT_FRESH_FOR.total_seconds()

    @property
    def not_covered(self) -> tuple:
        return tuple(j for j in self.jobs if not j.is_covered)

    @property
    def needing_attention(self) -> tuple:
        """Ran correctly and is asking for a human. Not a fault."""
        return tuple(j for j in self.jobs if j.state == ATTENTION)

    def counts(self) -> dict:
        out = {s: 0 for s in (OK, RUNNING, ATTENTION, NEVER_RUN, DISABLED,
                              FAILED, KILLED, SOURCE_DOWN, PARTIAL, UNKNOWN)}
        for job in self.jobs:
            out[job.state] = out.get(job.state, 0) + 1
        out["total"] = len(self.jobs)
        return out


def _parse_when(value):
    """A timestamp, or None. Never raises on rubbish."""
    if not value or not isinstance(value, str):
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when


def classify(entry: dict) -> Job:
    """Decide one job's state from evidence, never from registration."""
    name = str(entry.get("name") or "").strip() or "(unnamed)"
    registered = str(entry.get("state") or "").strip()
    last_raw = entry.get("last_run") or ""
    last = _parse_when(last_raw)
    result = entry.get("last_result")

    never = last is None or last <= NEVER_RUN_BEFORE

    # Order matters. A disabled job that also never ran is reported DISABLED,
    # because switching it on is the action; "never run" would send someone
    # hunting for a failure that has not happened.
    if registered.lower() == "disabled":
        state, reason = DISABLED, (
            "registered but switched off. A disabled job protects nothing, "
            "whatever its schedule says.")
    elif registered.lower() == "running":
        state, reason = RUNNING, "the scheduler reports it executing now."
    elif never:
        state, reason = NEVER_RUN, (
            f"registered and enabled, but there is no evidence it has ever "
            f"executed (last run reported as {last_raw or 'absent'}). Its "
            f"schedule is not cover.")
    elif result == KILLED_BY_CONSOLE:
        state, reason = KILLED, (
            "terminated by a console close or Ctrl-Break (0xC000013A), not "
            "by its own code. Nothing can be concluded about the script: "
            "the job is being killed by how it is hosted.")
    elif isinstance(result, int) and result in EXIT_MEANING:
        state, reason = EXIT_MEANING[result]
    elif isinstance(result, int) and result != 0:
        state, reason = FAILED, (
            f"last run reported result {result}, which is not in the exit "
            f"vocabulary this project defines (CONTRACT.md §5.1).")
    elif result is None:
        state, reason = UNKNOWN, (
            "it has run, but the snapshot carries no result, so whether it "
            "succeeded is not known.")
    else:
        state, reason = OK, "last run completed successfully."

    return Job(name=name, state=state, reason=reason,
               last_run=last_raw if not never else "",
               next_run=str(entry.get("next_run") or ""),
               last_result=result, registered_state=registered,
               group=str(entry.get("group") or ""))


def load(path: Path | None = None, *, now=None) -> Snapshot:
    """Read the snapshot. A missing or broken one is a stated absence."""
    path = path or snapshot_path()
    try:
        if not path.is_file():
            return Snapshot(error=(
                "No schedule snapshot has been written. The scheduled jobs "
                "run on an operator workstation, which this application "
                "cannot query directly; run "
                "automation/export_schedule_snapshot.py on that machine to "
                "publish their state."))
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:                           # noqa: BLE001
        return Snapshot(error=f"snapshot unreadable: {type(exc).__name__}")

    if not isinstance(payload, dict):
        return Snapshot(error="snapshot is not an object")

    entries = payload.get("jobs")
    if not isinstance(entries, list):
        return Snapshot(error="snapshot carries no job list")

    jobs = tuple(classify(e) for e in entries if isinstance(e, dict))
    taken = payload.get("taken_at") or ""
    when = _parse_when(taken)
    age = None
    if when is not None:
        reference = now() if callable(now) else (
            now or datetime.now(timezone.utc))
        age = max(0.0, (reference - when).total_seconds())

    return Snapshot(jobs=jobs, taken_at=taken,
                    host=str(payload.get("host") or ""), age_seconds=age)
