"""The checkpoint times and reporting windows, read from one file.

Why this module exists
----------------------
The 09:00 cutoff, the 15:00 EOD deadline, the Asia/Colombo zone and the
30-day task-history window were literals in eight places: `rules.py`,
`assignment_facts.py`, `feed_health.py`, `capture_snapshot.py`,
`run_live_checkpoint.py`, `run_checkpoint.py`, `task_grain_queries.sql` and
the two Apps Script checkpoints. Eight copies of a business rule drift, and
they drift quietly, because each copy keeps working.

So they all come from here, and this reads exactly one file:
`config/team18_pilot.json`, which already carried `timezone`,
`assignment_checkpoint` and `eod_checkpoint` and had nothing reading them.
Nothing in this project may hold a second opinion about what time the
checkpoint is.

What is NOT configurable, deliberately
--------------------------------------
* **The run-key labels** `ASSIGNMENT_0900` and `EOD_1500`. They are in the
  `Daily Archive Index` of every day already published; a run key is an
  identifier, not a setting. Move the cutoff to 09:30 and the key still
  reads `ASSIGNMENT_0900`, because that is the row a reader has to find.
* **The approved column headings** - `New By 09:00`, `Updates Verified by
  09:00`, `Minutes After 09:00`. Those fifteen columns are the approved
  shape of the tab and a historical report must keep reading the way it
  read on the day. The *computation* behind them is configurable; their
  names are a published contract.

Fail safely means refuse, not guess
-----------------------------------
Every value is validated on load and a bad one raises
`CheckpointConfigError`. There is no silent fallback to 09:00, because a
run that quietly used 09:00 when the file said `"9am"` would publish a
snapshot nobody could reproduce - and the one thing this project does not
do is state a figure it cannot evidence.

    python -m collector.checkpoints            # show the effective settings
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

#: collector/ lives at <project>/04_Build/collector, so the project root is
#: two levels up. Same convention as `team_config.py`.
ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "config" / "team18_pilot.json"

#: `HH:MM`, 24-hour, no seconds. A checkpoint is a wall-clock minute; a
#: cutoff with seconds in it would be a different kind of claim.
_HHMM = re.compile(r"^([01][0-9]|2[0-3]):([0-5][0-9])$")

#: A lookback of 0 days is not a window, and ten years of history is not a
#: window either. Both ends are refused rather than clamped.
MIN_LOOKBACK_DAYS = 1
MAX_LOOKBACK_DAYS = 3650


class CheckpointConfigError(ValueError):
    """The checkpoint configuration is missing, malformed or contradictory.

    The message names the file and the key, because the person reading it
    is looking at a failed 09:00 run and needs to know what to edit.
    """


def _parse_hhmm(raw: object, *, key: str, source: Path) -> time:
    if not isinstance(raw, str) or not _HHMM.match(raw.strip()):
        raise CheckpointConfigError(
            f"{source}: {key} must be a 24-hour HH:MM time, "
            f"got {raw!r}")
    hh, mm = (int(part) for part in raw.strip().split(":"))
    return time(hh, mm)


def _parse_days(raw: object, *, key: str, source: Path) -> int:
    # bool is an int in Python and `True` days is not a window.
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise CheckpointConfigError(
            f"{source}: {key} must be a whole number of days, got {raw!r}")
    if not MIN_LOOKBACK_DAYS <= raw <= MAX_LOOKBACK_DAYS:
        raise CheckpointConfigError(
            f"{source}: {key} must be between {MIN_LOOKBACK_DAYS} and "
            f"{MAX_LOOKBACK_DAYS} days, got {raw}")
    return raw


def _parse_zone(raw: object, *, source: Path) -> ZoneInfo:
    if not isinstance(raw, str) or not raw.strip():
        raise CheckpointConfigError(
            f"{source}: timezone must be an IANA zone name, got {raw!r}")
    try:
        return ZoneInfo(raw.strip())
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise CheckpointConfigError(
            f"{source}: timezone {raw!r} is not a zone this machine "
            f"knows ({exc!r})") from exc


@dataclass(frozen=True)
class CheckpointConfig:
    """The effective checkpoint settings for a run."""

    #: The IANA name, as written in the file. Kept beside `tz` because the
    #: Apps Script and the SQL need the string, not the object.
    timezone_name: str
    tz: ZoneInfo
    #: 09:00 by default: the moment the assignment snapshot is pinned to.
    assignment_cutoff: time
    #: 15:00 by default: the EOD deadline an update is measured against.
    eod_deadline: time
    #: Before this hour an automatic work date means the previous working
    #: day; from it, today. 12:00 by default.
    work_date_morning_cutoff: time
    #: How far back the task-grain event window reaches. 30 days.
    task_history_lookback_days: int
    #: How much already-existing engine output is shown for
    #: reconciliation. 7 days.
    recent_engine_output_lookback_days: int
    #: The file these values came from, for error messages and evidence.
    source: Path
    #: 17:50 as approved: the assigned-task vs PH-register reconciliation.
    #: `None` when the config carries no `reconciliation_checkpoint` block.
    reconciliation_cutoff: time | None = None
    #: True only when that block records BOTH `approved_by` and
    #: `approved_at`. A time with no approval is not a business rule, so
    #: `cutoff_for('1745')` refuses while this is False.
    reconciliation_approved: bool = False
    #: Who approved it and when, or why it is still refused - for the run's
    #: own evidence line.
    reconciliation_detail: str = "no reconciliation_checkpoint configured"
    #: 17:55 as approved: the DM Dashboard EOD sweep. Digital Marketing
    #: people file their EOD in the DM Dashboard in the EVENING - 17:47 and
    #: 17:49 SL on consecutive measured days - so a 15:00 run can never see
    #: it. This is the minute the sweep reads it at. `None` when the config
    #: carries no `dashboard_eod_checkpoint` block.
    dashboard_eod_cutoff: time | None = None
    #: True only when that block records BOTH `approved_by` and
    #: `approved_at`, so `cutoff_for('1755')` refuses while it is False.
    dashboard_eod_approved: bool = False
    dashboard_eod_detail: str = "no dashboard_eod_checkpoint configured"
    #: When the SCHEDULER fires, which is not the cutoff. 17:55 while the
    #: cutoff is 17:45, so the job does not share a minute with
    #: Team18_Central_Queue_Publisher_1745 - both read Google Sheets, whose
    #: quota counts requests per minute per user. The run still pins its
    #: snapshot to `reconciliation_cutoff` and reports Snapshot Basis as
    #: retrospective, which is the honest description of a 17:55 reading of
    #: a 17:45 cutoff. `None` falls back to the cutoff.
    reconciliation_run_at: time | None = None

    # -- the shapes other layers need -------------------------------------

    @property
    def assignment_cutoff_hhmm(self) -> str:
        """`09:00`, for SQL and for the Apps Script."""
        return self.assignment_cutoff.strftime("%H:%M")

    @property
    def eod_deadline_hhmm(self) -> str:
        return self.eod_deadline.strftime("%H:%M")

    def cutoff_for(self, checkpoint: str) -> time:
        """The cutoff of `0900` / `1500` / `1745`, by the runners' key.

        The key is the *checkpoint's name*, not its time: `0900` keeps
        meaning "the morning assignment checkpoint" after its cutoff moves,
        exactly as its run key does. So `1745` keeps its name if the
        approved minute moves again.

        It is named `1745` and not `1745` because 17:50 is the minute the
        account owner approved on 2026-11-25, and because `1745` already
        names a different job on this machine - the Central Queue
        publisher. No archive row carries either label yet, so fixing the
        name now costs nothing and prevents a permanent confusion.

        `1745` refuses until the time is approved. A management-controlled
        time with no recorded approval is not a business rule, and guessing
        one would be exactly the D7 breach the config block exists to
        prevent.
        """
        if checkpoint == "1745":
            if self.reconciliation_cutoff is None:
                raise CheckpointConfigError(
                    f"{self.source}: checkpoint 1745 has no "
                    f"`reconciliation_checkpoint` block, so there is no "
                    f"approved time to run it at")
            if not self.reconciliation_approved:
                raise CheckpointConfigError(
                    f"{self.source}: checkpoint 1745 is not approved - "
                    f"{self.reconciliation_detail}. Set approved_by and "
                    f"approved_at in `reconciliation_checkpoint` once "
                    f"management has signed the time off; this refuses "
                    f"rather than assume "
                    f"{self.reconciliation_cutoff.strftime('%H:%M')}.")
            return self.reconciliation_cutoff
        if checkpoint == "1755":
            if self.dashboard_eod_cutoff is None:
                raise CheckpointConfigError(
                    f"{self.source}: checkpoint 1755 has no "
                    f"`dashboard_eod_checkpoint` block, so there is no "
                    f"approved time to run it at")
            if not self.dashboard_eod_approved:
                raise CheckpointConfigError(
                    f"{self.source}: checkpoint 1755 is not approved - "
                    f"{self.dashboard_eod_detail}. Set approved_by and "
                    f"approved_at in `dashboard_eod_checkpoint` once "
                    f"management has signed the time off; this refuses "
                    f"rather than assume "
                    f"{self.dashboard_eod_cutoff.strftime('%H:%M')}.")
            return self.dashboard_eod_cutoff
        try:
            return {"0900": self.assignment_cutoff,
                    "1500": self.eod_deadline}[checkpoint]
        except KeyError:
            raise CheckpointConfigError(
                f"unknown checkpoint {checkpoint!r}; "
                f"configured: 0900, 1500, 1745") from None

    def at(self, work_date: date, at: time) -> datetime:
        """A wall-clock time on the work date, in the configured zone."""
        return datetime.combine(work_date, at, tzinfo=self.tz)

    def assignment_cutoff_at(self, work_date: date) -> datetime:
        return self.at(work_date, self.assignment_cutoff)

    def eod_deadline_at(self, work_date: date) -> datetime:
        return self.at(work_date, self.eod_deadline)

    def as_dict(self) -> dict:
        """The settings as plain values, for logs and for the generator."""
        return {
            "timezone": self.timezone_name,
            "assignment_checkpoint": self.assignment_cutoff_hhmm,
            "eod_checkpoint": self.eod_deadline_hhmm,
            "work_date_morning_cutoff":
                self.work_date_morning_cutoff.strftime("%H:%M"),
            "task_history_lookback_days": self.task_history_lookback_days,
            "recent_engine_output_lookback_days":
                self.recent_engine_output_lookback_days,
            "reconciliation_checkpoint": (
                self.reconciliation_cutoff.strftime("%H:%M")
                if self.reconciliation_cutoff else None),
            "reconciliation_approved": self.reconciliation_approved,
            "reconciliation_detail": self.reconciliation_detail,
            "reconciliation_run_at": (
                self.reconciliation_run_at.strftime("%H:%M")
                if self.reconciliation_run_at else None),
        }


def load(path: Path | None = None) -> CheckpointConfig:
    """Read and validate the checkpoint settings.

    Raises `CheckpointConfigError` for a missing file, unreadable JSON, a
    missing key, an unparseable value, an unknown zone, or an assignment
    cutoff that is not before the EOD deadline. It never returns a
    partially valid object.
    """
    source = Path(path) if path else CONFIG_PATH
    if not source.is_file():
        raise CheckpointConfigError(
            f"checkpoint configuration not found: {source}")
    try:
        raw = json.loads(source.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise CheckpointConfigError(
            f"unreadable checkpoint configuration {source}: {exc!r}") from exc
    if not isinstance(raw, dict):
        raise CheckpointConfigError(
            f"{source}: the configuration must be a JSON object")

    windows = raw.get("windows")
    if not isinstance(windows, dict):
        raise CheckpointConfigError(
            f"{source}: the `windows` block is missing. It holds "
            f"work_date_morning_cutoff, task_history_lookback_days and "
            f"recent_engine_output_lookback_days.")

    for key in ("timezone", "assignment_checkpoint", "eod_checkpoint"):
        if key not in raw:
            raise CheckpointConfigError(f"{source}: `{key}` is missing")
    for key in ("work_date_morning_cutoff", "task_history_lookback_days",
                "recent_engine_output_lookback_days"):
        if key not in windows:
            raise CheckpointConfigError(f"{source}: `windows.{key}` is missing")

    tz = _parse_zone(raw["timezone"], source=source)
    assignment = _parse_hhmm(raw["assignment_checkpoint"],
                             key="assignment_checkpoint", source=source)
    eod = _parse_hhmm(raw["eod_checkpoint"], key="eod_checkpoint",
                      source=source)
    morning = _parse_hhmm(windows["work_date_morning_cutoff"],
                          key="windows.work_date_morning_cutoff",
                          source=source)

    # The assignment checkpoint reads what was given out at the start of the
    # day and the EOD checkpoint judges what came of it. Equal or reversed
    # is not a configuration, it is a mistake, and it would make
    # `late_arrivals` and the EOD deadline disagree about the same task.
    if assignment >= eod:
        raise CheckpointConfigError(
            f"{source}: assignment_checkpoint "
            f"({assignment.strftime('%H:%M')}) must be before "
            f"eod_checkpoint ({eod.strftime('%H:%M')})")

    # The reconciliation checkpoint is OPTIONAL: every existing caller and
    # every historical config predates it, so its absence is not an error.
    # What is an error is treating an unapproved time as a rule, and
    # `cutoff_for` is where that is refused.
    recon_at: time | None = None
    recon_run: time | None = None
    recon_ok = False
    recon_detail = "no reconciliation_checkpoint configured"
    recon = raw.get("reconciliation_checkpoint")
    if recon is not None:
        if not isinstance(recon, dict):
            raise CheckpointConfigError(
                f"{source}: `reconciliation_checkpoint` must be a JSON "
                f"object carrying time, approved_by and approved_at")
        if "time" not in recon:
            raise CheckpointConfigError(
                f"{source}: `reconciliation_checkpoint.time` is missing")
        recon_at = _parse_hhmm(recon["time"],
                               key="reconciliation_checkpoint.time",
                               source=source)
        if recon.get("run_at"):
            recon_run = _parse_hhmm(
                recon["run_at"], key="reconciliation_checkpoint.run_at",
                source=source)
            # The trigger may be later than the cutoff - that is the whole
            # point of having both - but never earlier, which would pin a
            # snapshot to a moment the run had not reached.
            if recon_run < recon_at:
                raise CheckpointConfigError(
                    f"{source}: reconciliation_checkpoint.run_at "
                    f"({recon_run.strftime('%H:%M')}) is before its cutoff "
                    f"({recon_at.strftime('%H:%M')}); a run cannot pin a "
                    f"snapshot to a time it has not reached")
        by = (recon.get("approved_by") or "")
        at = (recon.get("approved_at") or "")
        by = by.strip() if isinstance(by, str) else ""
        at = at.strip() if isinstance(at, str) else ""
        recon_ok = bool(by and at)
        if recon_ok:
            recon_detail = f"approved by {by} on {at}"
        else:
            missing = " and ".join(
                n for n, v in (("approved_by", by), ("approved_at", at))
                if not v)
            recon_detail = (
                f"{missing} not recorded in reconciliation_checkpoint")
        # It judges the whole day's assignments against what was reported,
        # so it cannot precede the EOD deadline it reconciles.
        if recon_at <= eod:
            raise CheckpointConfigError(
                f"{source}: reconciliation_checkpoint.time "
                f"({recon_at.strftime('%H:%M')}) must be after "
                f"eod_checkpoint ({eod.strftime('%H:%M')}) - it reconciles "
                f"what the EOD checkpoint has already measured")

    # The DM Dashboard EOD sweep. Same approval shape, same refusal.
    dash_at: time | None = None
    dash_ok = False
    dash_detail = "no dashboard_eod_checkpoint configured"
    dash = raw.get("dashboard_eod_checkpoint")
    if dash is not None:
        if not isinstance(dash, dict):
            raise CheckpointConfigError(
                f"{source}: `dashboard_eod_checkpoint` must be a JSON "
                f"object carrying time, approved_by and approved_at")
        if "time" not in dash:
            raise CheckpointConfigError(
                f"{source}: `dashboard_eod_checkpoint.time` is missing")
        dash_at = _parse_hhmm(dash["time"],
                              key="dashboard_eod_checkpoint.time",
                              source=source)
        dby = dash.get("approved_by") or ""
        dat = dash.get("approved_at") or ""
        dby = dby.strip() if isinstance(dby, str) else ""
        dat = dat.strip() if isinstance(dat, str) else ""
        dash_ok = bool(dby and dat)
        if dash_ok:
            dash_detail = f"approved by {dby} on {dat}"
        else:
            missing = " and ".join(
                n for n, v in (("approved_by", dby), ("approved_at", dat))
                if not v)
            dash_detail = (
                f"{missing} not recorded in dashboard_eod_checkpoint")
        # It reads an EOD that is filed AFTER the deadline it is measured
        # against, so it must come later than that deadline. A sweep at or
        # before 15:00 would report every evening submission as missing.
        if dash_at <= eod:
            raise CheckpointConfigError(
                f"{source}: dashboard_eod_checkpoint "
                f"{dash_at.strftime('%H:%M')} is at or before the EOD "
                f"deadline {eod.strftime('%H:%M')}. It reads reports filed "
                f"after that deadline, so an earlier sweep would report "
                f"every evening submission as missing.")

    return CheckpointConfig(
        reconciliation_cutoff=recon_at,
        reconciliation_run_at=recon_run,
        reconciliation_approved=recon_ok,
        reconciliation_detail=recon_detail,
        dashboard_eod_cutoff=dash_at,
        dashboard_eod_approved=dash_ok,
        dashboard_eod_detail=dash_detail,
        timezone_name=str(raw["timezone"]).strip(),
        tz=tz,
        assignment_cutoff=assignment,
        eod_deadline=eod,
        work_date_morning_cutoff=morning,
        task_history_lookback_days=_parse_days(
            windows["task_history_lookback_days"],
            key="windows.task_history_lookback_days", source=source),
        recent_engine_output_lookback_days=_parse_days(
            windows["recent_engine_output_lookback_days"],
            key="windows.recent_engine_output_lookback_days", source=source),
        source=source,
    )


_CACHE: dict[str, CheckpointConfig] = {}


def settings(*, reload: bool = False,
             team: str | None = None) -> CheckpointConfig:
    """The shipped settings for a team, read once per process.

    Cached because `rules.py`, `feed_health.py` and the runners all read it
    at import time and the file does not change under a running
    checkpoint. `reload=True` is for the tests.

    `team` is a `collector.team_profile` key. Omitted, it is the default
    team, which is Team 18 - so every call site written before a second
    team existed keeps reading exactly the file it always read. The cache
    is keyed by team, because two teams have two different 09:00.
    """
    key = (team or "").strip().lower() or _default_team_key()
    if reload or key not in _CACHE:
        _CACHE[key] = load(_config_path_for(key))
    return _CACHE[key]


def _default_team_key() -> str:
    # Imported lazily: `team_profile` is a leaf module, but importing it at
    # module scope would make `checkpoints` unimportable if a profile were
    # ever malformed, and `checkpoints` is what reports that kind of fault.
    from . import team_profile
    return team_profile.DEFAULT_TEAM_KEY


def _config_path_for(key: str) -> Path:
    from . import team_profile
    profile = team_profile.get_profile(key)
    # The default team's path stays CONFIG_PATH so that a test which
    # monkeypatches `checkpoints.CONFIG_PATH` keeps working.
    if key == team_profile.DEFAULT_TEAM_KEY:
        return CONFIG_PATH
    return profile.config_file


# ---------------------------------------------------------------------------
# SQL windows: validated substitution, never an f-string over user input
# ---------------------------------------------------------------------------

#: The placeholders a query file may carry for the configured windows. They
#: are filled by `fill_windows` after validation, which is the same shape
#: `capture_snapshot.fill` already uses for <WORK_DATE> and <STAFF_USER_IDS>.
PLACEHOLDERS = ("<CUTOFF>", "<EOD_CUTOFF>", "<TZ>", "<LOOKBACK_DAYS>")


def fill_windows(sql: str, cfg: CheckpointConfig | None = None, *,
                 cutoff: time | None = None) -> str:
    """Substitute the window placeholders with validated literals.

    Only values this module produced and re-validated reach the SQL: a
    `HH:MM` that matches `_HHMM`, an integer inside the lookback bounds, and
    a zone name this machine resolved through `ZoneInfo`. Nothing here ever
    interpolates a caller's string, so there is no injection path - and the
    bound stays a literal in the text rather than a bind parameter because
    these files are also pasted into a psql/MCP session by hand.

    `cutoff` overrides which checkpoint `<CUTOFF>` means; it defaults to the
    assignment cutoff.
    """
    cfg = cfg or settings()
    chosen = cutoff if cutoff is not None else cfg.assignment_cutoff
    hhmm = chosen.strftime("%H:%M")
    if not _HHMM.match(hhmm):
        raise CheckpointConfigError(f"refusing to build SQL with {hhmm!r}")
    days = _parse_days(cfg.task_history_lookback_days,
                       key="windows.task_history_lookback_days",
                       source=cfg.source)
    zone = cfg.timezone_name
    if ZoneInfo(zone).key != zone or "'" in zone:
        raise CheckpointConfigError(f"refusing to build SQL with {zone!r}")
    return (sql.replace("<CUTOFF>", hhmm)
               .replace("<EOD_CUTOFF>", cfg.eod_deadline_hhmm)
               .replace("<TZ>", zone)
               .replace("<LOOKBACK_DAYS>", str(days)))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", type=Path, default=None,
                    help="read a different configuration file")
    args = ap.parse_args()
    cfg = load(args.config)
    print(f"source {cfg.source}")
    for key, value in cfg.as_dict().items():
        print(f"  {key:<36} {value}")


if __name__ == "__main__":
    main()
