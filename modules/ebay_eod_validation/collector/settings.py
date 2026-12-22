"""The approved business values, read from config/ebay_pilot.json.

WHY THIS MODULE EXISTS. D7 allows zero new hard-coded business values in code.
A 17:50 reporting cutoff was briefly written straight into `reconcile.py`, which
broke that rule and also put an unapproved number in the path of a PASS/LATE
judgement. The value now lives in one approved file carrying its own
`approved_by` / `approved_at`, and this module is the only reader.

THIS LOADER REFUSES RATHER THAN GUESSES. There is no default cutoff and no
fallback. A missing file, a missing key, an unparseable time or a value whose
`approved_by` is null raises `ConfigError`, so the job stops with a named reason
instead of silently judging people's work against a number nobody approved.

WHAT IS NOT HERE.
  * The TASK deadline. It is each task's own `due_at` and travels with the task
    (requirement 3 of the 2026-12-04 approval). Nothing here overrides it.
  * The 15:00 EOD submission deadline. It is a company rule held in
    `staging_ai.engine_config.eod_deadline_sl`; this project does not judge
    against it and must not restate it as its own.
"""
from __future__ import annotations

import json
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "ebay_pilot.json"
COLOMBO = ZoneInfo("Asia/Colombo")


class ConfigError(RuntimeError):
    """The approved configuration is missing, malformed or unapproved."""


def _load(path: Path | None = None) -> dict:
    path = path or CONFIG_PATH
    if not path.is_file():
        raise ConfigError(
            "no approved configuration at %s. The business times live there, "
            "not in code; this job will not guess them." % path)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError("%s is not valid JSON: %s" % (path, exc)) from exc


def _approved_time(cfg: dict, key: str, path: Path, field: str = "value") -> time:
    """One approved HH:MM value, or a refusal naming what is wrong.

    `field` names the key holding the time inside the approved block: most
    blocks keep it in `value`, and the `checkpoints` block holds two.
    """
    entry = cfg.get(key)
    if not isinstance(entry, dict):
        raise ConfigError("%s has no '%s' block" % (path, key))
    if not entry.get("approved_by") or not entry.get("approved_at"):
        raise ConfigError(
            "'%s' in %s is not approved (approved_by=%r, approved_at=%r). "
            "An unapproved business value must not decide whether a task was "
            "on time." % (key, path, entry.get("approved_by"),
                          entry.get("approved_at")))
    raw = entry.get(field)
    try:
        hh, mm = str(raw).split(":")
        return time(int(hh), int(mm))
    except (AttributeError, ValueError) as exc:
        raise ConfigError(
            "'%s.%s' in %s is %r, which is not HH:MM" % (key, field, path, raw)
        ) from exc


def morning_checkpoint_time(path: Path | None = None) -> time:
    """The checkpoint the immutable baseline belongs to (11:30 as of 2026-12-04).

    This is a SNAPSHOT time, not a business rule: it decides nothing about
    anybody's work, only which run owns the baseline. It is read here because
    a run that freezes the baseline hours away from it mislabels every task
    assigned in between - on 2026-12-07 a missed trigger fired at 08:34, froze
    the "11:30" baseline from an 08:34 reading of 39 carried-over tasks, and
    the evening then reported 29 tasks as LATE ADDED against a board that had
    not yet been assembled. See collector/baseline.py.
    """
    p = path or CONFIG_PATH
    cfg = _load(p)
    return _approved_time(cfg, "checkpoints", p, field="morning_baseline")


def reporting_cutoff_time(path: Path | None = None) -> time:
    """The approved EOD reporting cutoff as a wall time (17:55 as of 2026-12-04)."""
    p = path or CONFIG_PATH
    cfg = _load(p)
    return _approved_time(cfg, "eod_reporting_cutoff", p)


def reporting_cutoff_at(workday: str, path: Path | None = None) -> datetime:
    """The reporting cutoff on a given workday, as an aware Colombo datetime.

    The cutoff is a wall time, so it is anchored to the workday being reported
    rather than to 'now'. That is what makes a rerun of an old workday give the
    same answer as the original run.
    """
    t = reporting_cutoff_time(path)
    day = datetime.strptime(workday, "%Y-%m-%d").date()
    return datetime(day.year, day.month, day.day, t.hour, t.minute,
                    tzinfo=COLOMBO)


def describe(path: Path | None = None) -> dict:
    """What the sheet and the logs should say about where these values came from."""
    p = path or CONFIG_PATH
    cfg = _load(p)
    cutoff = cfg["eod_reporting_cutoff"]
    submission = cfg.get("eod_submission_deadline") or {}
    return {
        "reporting_cutoff": cutoff.get("value"),
        "approved_by": cutoff.get("approved_by"),
        "approved_at": cutoff.get("approved_at"),
        "effective_from": cutoff.get("effective_from"),
        "task_deadline_source": "each task's own due_at",
        "eod_submission_deadline": submission.get("value"),
        "eod_submission_authority": submission.get("authority"),
        "config_path": str(p),
    }
