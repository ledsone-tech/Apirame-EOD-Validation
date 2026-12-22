"""The frozen 11:30 baseline: the task IDs the evening is allowed to judge.

WHY THIS EXISTS. Nothing in the source records when within a day a task arrived,
so "what was on the board at 11:30" has exactly one honest answer: what the 11:30
run saw. This module writes that down once and never rewrites it. Everything the
evening reports is measured against this file, not against the evening's own view
of the board.

THREE RULES, each guarding a specific way the record could be falsified:

1. WRITE ONCE. `freeze` refuses to overwrite an existing baseline. A second
   11:30 run on the same workday leaves the first file exactly as it was, so a
   rerun can never move a task into or out of the morning's list.

2. NEVER INVENTED. `load` raises `MissingBaseline`. A 17:45 run that cannot find
   a morning file must stop and say so; it must not build one from the evening's
   board, which would silently present late arrivals as 11:30 assignments.

3. SCHEDULER FAILURE IS NOT EMPLOYEE FAILURE. A missing baseline means the PC was
   off or the job did not fire. It says nothing about anybody's work, and the
   error text says so, because that line ends up in front of a manager.

4. NEVER FROZEN EARLY, added 2026-12-08. Both scheduled jobs carry
   `StartWhenAvailable: True`, so a trigger missed while the PC is off fires
   when it next comes up. On 2026-12-07 the morning job therefore ran at
   **08:34**, froze the "11:30" baseline from a board holding 39 carried-over
   tasks and nothing assigned yet, and refused - correctly, by rule 1 - to let
   the real 11:30 run replace it. The evening then reported 29 tasks as LATE
   ADDED against a board that had not been assembled when the baseline was
   taken, and nine of those were on the board by 11:30.

   So `freeze` now REFUSES a capture taken more than `EARLY_GRACE_MINUTES`
   before the approved morning checkpoint, which is what `--no-freeze` did by
   hand: the early run keeps its snapshot, writes no baseline, and the real
   11:30 trigger - which still fires the same day - owns it. A capture taken
   LATE is still frozen, because no later run is coming, but it is marked
   `off_checkpoint` and the report then names the instant tasks are late
   against rather than implying 11:30.

   Nothing already written is touched. `drift_minutes` computes the same fact
   for a baseline frozen before this rule existed, so the 2026-12-07 file is
   read honestly without being rewritten.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import workday as wd

COLOMBO = ZoneInfo("Asia/Colombo")
NAME = "baseline_1130.json"

#: How far from the approved morning checkpoint a capture may be and still
#: count as that checkpoint's reading. A trigger a few minutes out is the same
#: run; three hours out is a different board.
EARLY_GRACE_MINUTES = 15


class MissingBaseline(RuntimeError):
    """No 11:30 baseline exists for this workday, so the evening cannot run."""


class TooEarly(RuntimeError):
    """The capture predates the checkpoint, so the real run still owns it."""


def checkpoint_time(path=None):
    """The approved morning checkpoint, or 11:30 if the config cannot say.

    A missing or unapproved config value must not stop a collection: the
    snapshot is the irreplaceable part. It falls back and the caller says so.
    """
    from . import settings                                  # noqa: PLC0415
    try:
        return settings.morning_checkpoint_time(path)
    except Exception:                                       # noqa: BLE001
        from datetime import time as _time                  # noqa: PLC0415
        return _time(11, 30)


def drift_minutes(record_or_snapshot: dict, *, path=None) -> float | None:
    """Signed minutes between the capture instant and its checkpoint.

    Negative is early. `None` when the capture instant cannot be read, because
    a guess here would decide whether a baseline gets frozen.
    """
    raw = record_or_snapshot.get("captured_at_colombo")
    day = record_or_snapshot.get("workday")
    if not raw or not day:
        return None
    try:
        captured = datetime.fromisoformat(str(raw))
        date = datetime.strptime(str(day), "%Y-%m-%d").date()
    except ValueError:
        return None
    if captured.tzinfo is None:
        captured = captured.replace(tzinfo=COLOMBO)
    mark = checkpoint_time(path)
    due = datetime(date.year, date.month, date.day, mark.hour, mark.minute,
                   tzinfo=COLOMBO)
    return round((captured - due).total_seconds() / 60.0, 1)


def is_off_checkpoint(record: dict, *, grace: float = EARLY_GRACE_MINUTES,
                      path=None) -> bool:
    """True when this baseline does not describe the board at its checkpoint.

    Computed, not stored, so a baseline frozen before 2026-12-08 answers too.
    A record that already carries `off_checkpoint` is believed as written.
    """
    if "off_checkpoint" in record:
        return bool(record["off_checkpoint"])
    drift = drift_minutes(record, path=path)
    return drift is not None and abs(drift) > grace


def checkpoint_note(record: dict, *, grace: float = EARLY_GRACE_MINUTES,
                    path=None) -> str:
    """One sentence for the sheet when the baseline is not its checkpoint's."""
    if not is_off_checkpoint(record, grace=grace, path=path):
        return ""
    drift = drift_minutes(record, path=path)
    mark = checkpoint_time(path).strftime("%H:%M")
    captured = str(record.get("captured_at_colombo", ""))[11:16]
    return ("BASELINE TAKEN AT %s, NOT %s (%s by %d minutes): tasks absent "
            "from it were assigned after %s, which is not the same as being "
            "late for %s" % (captured, mark,
                             "early" if (drift or 0) < 0 else "late",
                             abs(int(drift or 0)), captured, mark))


def path(folder: Path | str) -> Path:
    return Path(folder) / NAME


def corrected_paths(folder: Path | str) -> list[Path]:
    """Corrected baselines for this folder, oldest first."""
    return sorted(Path(folder).glob("baseline_1130.corrected-*.json"),
                  key=lambda f: int(f.stem.rsplit("-", 1)[1]))


def active_path(folder: Path | str) -> Path:
    """The baseline a run should use: the newest correction, else the original."""
    corrected = corrected_paths(folder)
    return corrected[-1] if corrected else path(folder)


def rebuild(folder: Path | str, snapshot: dict, reason: str) -> dict:
    """Re-derive the morning baseline from the SAME immutable 11:30 snapshot.

    This exists because the first baseline for 2026-12-03 was built with a scope
    that was too narrow - only newly created tasks - and pinned 9 of 38 ids. The
    fix needs the morning board re-read under the corrected scope.

    No morning data is invented and none is destroyed. The original
    baseline_1130.json is never touched; the correction is written beside it as
    baseline_1130.corrected-<n>.json, carries the reason it was made, and names
    the file it supersedes. The classification still comes from the 11:30
    capture, so what the morning board held is still what the morning run saw.
    """
    original = path(folder)
    if not original.exists():
        raise MissingBaseline(
            "cannot correct a baseline that was never frozen: no %s in %s"
            % (NAME, Path(folder)))

    n = len(corrected_paths(folder)) + 1
    record = _build(snapshot)
    record["corrects"] = original.name
    record["correction_number"] = n
    record["correction_reason"] = reason
    record["corrected_at_colombo"] = datetime.now(COLOMBO).isoformat()
    previous = json.loads(original.read_text(encoding="utf-8"))
    record["superseded_task_ids"] = previous["task_ids"]
    record["frozen_at_colombo"] = previous["frozen_at_colombo"]

    target = Path(folder) / ("baseline_1130.corrected-%d.json" % n)
    target.write_text(json.dumps(record, indent=2, default=str), encoding="utf-8")
    return record


def _build(snapshot: dict, *, config_path=None,
           grace: float = EARLY_GRACE_MINUTES) -> dict:
    """The baseline record for a morning snapshot. Writes nothing."""
    day = snapshot["workday"]
    groups = wd.split(snapshot["tasks"], day)

    # THE BASELINE IS THE WHOLE WORKDAY BOARD, classified - not a filtered
    # subset of it. An earlier version froze only groups[NEW_TODAY] and so
    # pinned 9 of 38 tasks, which made every carried-over task invisible to the
    # evening pass and to the sheet. Carried-over work is still today's work.
    # The NEW_TODAY / CARRIED / UNKNOWN distinction is carried in
    # `classification` and reported in its own column.
    chosen = [t["id"] for t in snapshot["tasks"]]
    classification = {str(t["id"]): wd.assignment_state(t, day)[0]
                      for t in snapshot["tasks"]}

    return {
        "workday": day,
        "checkpoint": "1130",
        "frozen_at_colombo": datetime.now(COLOMBO).isoformat(),
        #: The time the MORNING CAPTURE was taken, which is the instant this
        #: baseline actually describes. It is not necessarily 11:30: a late or
        #: manual run records its real time here and the report shows it.
        "captured_at_colombo": snapshot["captured_at_colombo"],
        #: The checkpoint this baseline claims to be, and how far the capture
        #: actually was from it (negative is early). Written down so no reader
        #: has to infer from a filename what time the board was read at.
        "checkpoint_time": checkpoint_time(config_path).strftime("%H:%M"),
        "captured_minutes_from_checkpoint": drift_minutes(
            snapshot, path=config_path),
        "off_checkpoint": (
            lambda d: d is not None and abs(d) > grace)(
                drift_minutes(snapshot, path=config_path)),
        "task_ids": chosen,
        #: How each frozen id got into today's scope.
        "classification": classification,
        #: Kept for reporting, NOT for exclusion: every id above is in scope.
        "groups": {
            "new_today": groups[wd.NEW_TODAY],
            "carried": groups[wd.CARRIED],
            "unknown": groups[wd.UNKNOWN],
        },
        #: No task is excluded from the baseline any more. The key stays so an
        #: older baseline file still loads, and is empty for new ones.
        "excluded": {"carried": [], "unknown": []},
        "assignment_reasons": groups["reasons"],
        "morning_state": {
            str(t["id"]): {
                "state": t.get("state"),
                "due_at": t.get("due_at"),
                "assignee": t.get("assignee"),
                "assignee_name": t.get("assignee_name"),
                "assignment_source": t.get("assignment_source"),
                "work_submitted_at": t.get("work_submitted_at"),
                "completed_at": t.get("completed_at"),
            }
            for t in snapshot["tasks"] if t["id"] in set(chosen)
        },
        "_note": (
            "Frozen. This is today's whole workday board as the 11:30 run saw "
            "it, carried-over work included, each id labelled in "
            "`classification`. Tasks on the evening board that are absent here "
            "arrived after 11:30: they are reported as LATE ADDED and are never "
            "merged into this list."
        ),
    }


def freeze(folder: Path | str, snapshot: dict, *, config_path=None,
           grace: float = EARLY_GRACE_MINUTES) -> dict:
    """Write the morning baseline for this workday. Refuses to overwrite.

    `snapshot` is the morning capture as collect.py wrote it. The baseline keeps
    the per-task morning state, because the evening has to report what each task
    moved FROM, and re-reading that from the morning snapshot would couple the
    two files together for no gain.

    Raises `TooEarly` for a capture taken well before the approved checkpoint:
    see rule 4 in this module's docstring.
    """
    target = path(folder)
    if target.exists():
        existing = json.loads(target.read_text(encoding="utf-8"))
        raise FileExistsError(
            "a baseline for %s already exists (frozen at %s, %d tasks). It is "
            "never overwritten: delete it by hand if it is genuinely wrong."
            % (existing["workday"], existing["frozen_at_colombo"],
               len(existing["task_ids"])))

    # RULE 4. An early capture is kept; an early BASELINE is refused, because
    # it is written once and would then stand in for a board that does not
    # exist yet. The real checkpoint run fires later the same day and owns it.
    drift = drift_minutes(snapshot, path=config_path)
    if drift is not None and drift < -grace:
        raise TooEarly(
            "this capture was taken at %s, %d minutes BEFORE the approved %s "
            "checkpoint, so it is not the %s board: freezing it would make the "
            "%s run a no-op and every task assigned between now and then would "
            "read as a late addition. The snapshot is saved; the %s run owns "
            "the baseline."
            % (str(snapshot.get("captured_at_colombo", ""))[11:19], abs(int(drift)),
               checkpoint_time(config_path).strftime("%H:%M"),
               checkpoint_time(config_path).strftime("%H:%M"),
               checkpoint_time(config_path).strftime("%H:%M"),
               checkpoint_time(config_path).strftime("%H:%M")))

    record = _build(snapshot, config_path=config_path, grace=grace)
    target.write_text(json.dumps(record, indent=2, default=str), encoding="utf-8")
    return record


def load(folder: Path | str) -> dict:
    target = active_path(folder)
    if not target.exists():
        raise MissingBaseline(
            "no %s in %s. The 17:45 run cannot proceed: without the morning file "
            "there is no way to tell which tasks existed at 11:30, and building "
            "one from the evening board would report late arrivals as morning "
            "assignments. This is a SCHEDULER gap (the 11:30 job did not run or "
            "the PC was off) and is not evidence about any employee's work."
            % (NAME, target.parent))
    return json.loads(target.read_text(encoding="utf-8"))
