"""
The scheduled run: capture today's data from the database, then update every
team's Google Sheet. No Claude involved.

    python automation/run_scheduled.py              # what the scheduled task runs
    python automation/run_scheduled.py --dry-run    # capture + local previews, no Google write
    python automation/run_scheduled.py --date 2026-11-10 --force

Monday to Friday only (a weekend run does nothing unless --force). Before 12:00
Sri Lanka time it shows the previous working day's closing picture; from 12:00 it
shows today. If the capture fails, every sheet's top banner turns red with a plain
reason and the last good rows stay (that is the publisher's failure path).

Each run appends one summary to a log file (default
%LOCALAPPDATA%\\yarl_eod_publish.log). The log holds team ids, counts and plain
reasons only: no names, hosts or passwords. Exit codes follow publish_to_sheets:
0 ok, 1 failed (banner written / a team skipped), 2 setup error.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import os
import sys
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import capture_snapshot as cap  # noqa: E402
import publish_to_sheets as pub  # noqa: E402

ROOT = cap.ROOT
SL = cap.SL


def default_log() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "yarl_eod_publish.log"


def _log(path: Path, text: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(text.rstrip() + "\n")
    except OSError:
        pass                          # a log that cannot be written never stops a run


def run(argv=None, *, now=None, capture=None, publisher=None,
        client_factory=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--date", help="work date YYYY-MM-DD (default: automatic)")
    ap.add_argument("--dry-run", action="store_true",
                    help="capture and build previews but do not write to Google")
    ap.add_argument("--force", action="store_true", help="run even on a weekend")
    ap.add_argument("--log", type=Path, default=None)
    args = ap.parse_args(argv)

    now = (now or datetime.now(SL)).astimezone(SL)
    log = args.log or default_log()
    stamp = f"{now:%Y-%m-%d %H:%M}"

    if not cap.is_workday(now.date()) and not args.force:
        _log(log, f"{stamp}  skipped: not a working day")
        print("not a working day; nothing to do")
        return 0
    try:
        wd = date.fromisoformat(args.date) if args.date else cap.auto_work_date(now)
    except ValueError:
        print("--date must look like 2026-11-10")
        return 2
    work_date = f"{wd:%Y-%m-%d}"
    snap_path = ROOT / "03_Data" / f"mcp_snapshot_{work_date}.json"

    capture = capture or cap.capture
    publisher = publisher or pub.run

    def capture_step(_args):
        """Plays the part of the engine step: None when fine, else a plain reason."""
        try:
            capture(work_date, now=now)
        except cap.CaptureError as exc:
            return str(exc)
        return None

    pub_args = ["--all-teams", "--run-engine", "--snapshot", str(snap_path),
                "--date", work_date]
    if not args.dry_run:
        pub_args.append("--live")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = publisher(pub_args, now=now, engine_runner=capture_step,
                         client_factory=client_factory)
    out = buf.getvalue().strip()
    print(out)
    summary = " | ".join(line.strip() for line in out.splitlines() if line.strip())
    _log(log, f"{stamp}  work_date={work_date}  exit={code}  {summary}")
    return code


def main() -> int:
    try:
        return run()
    except Exception as exc:                              # noqa: BLE001
        # Only the error's type is logged: messages can carry hosts or paths.
        _log(default_log(), f"{datetime.now(SL):%Y-%m-%d %H:%M}  "
                            f"unexpected error: {type(exc).__name__}")
        print(f"unexpected error: {type(exc).__name__}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
