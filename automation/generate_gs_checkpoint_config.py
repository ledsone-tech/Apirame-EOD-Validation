"""Generate the Apps Script copy of the checkpoint configuration.

Apps Script cannot read `config/team18_pilot.json`: it runs inside the
spreadsheet, with no access to this repository. So the values have to be
carried across - and the way to carry a value across a language boundary
without creating a second source of truth is to GENERATE one side from the
other and let a test fail when they differ.

    python automation/generate_gs_checkpoint_config.py --check    # CI / tests
    python automation/generate_gs_checkpoint_config.py --write    # regenerate

The generated file declares ONE function, `TEAM18_CHECKPOINT_CONFIG_()`.
A function, not a `var`, on purpose: Apps Script hoists every function
declaration in the project before it runs any file's top-level statements,
so `team18_0900_checkpoint.gs` can initialise `var TZ =
TEAM18_CHECKPOINT_CONFIG_().tz` whatever order the editor lists the files
in. A `var CFG_TZ` would be `undefined` on the days the order went the
other way, and the failure would be a report pinned to `1970-01-01`.

Never edit `09_Documentation/team18_checkpoint_config.gs` by hand. Change
`config/team18_pilot.json` and run this.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import checkpoints  # noqa: E402
from collector import task_id_namespace as tin  # noqa: E402
from collector import task_queue as tq  # noqa: E402

TARGET = ROOT / "09_Documentation" / "team18_checkpoint_config.gs"

_HEADER = """/**
 * Team 18 checkpoint configuration - GENERATED FILE, DO NOT EDIT.
 *
 * Written by automation/generate_gs_checkpoint_config.py from
 * config/team18_pilot.json, which is the one place these values are
 * decided. 06_QA/tests/test_gs_checkpoint_config.py fails if this file and
 * that JSON disagree, so editing this by hand breaks the build instead of
 * quietly giving the spreadsheet a different 09:00 from the one Python
 * uses.
 *
 * To change a checkpoint time, a zone or the history window:
 *   1. edit config/team18_pilot.json
 *   2. python automation/generate_gs_checkpoint_config.py --write
 *   3. python -m pytest 06_QA/tests -q
 *   4. paste this file into the Apps Script project (one human act, see
 *      09_Documentation/TEAM18_CHECKPOINT_CONFIG.md)
 *
 * This is a FUNCTION and not a set of `var`s because Apps Script hoists
 * function declarations across every file in a project before it runs any
 * top-level statement, while the order the `var`s run in depends on the
 * file order in the editor. `var TZ = TEAM18_CHECKPOINT_CONFIG_().tz` is
 * therefore safe; `var TZ = CFG_TZ` would not be.
 */

/** The approved checkpoint settings. */
function TEAM18_CHECKPOINT_CONFIG_() {
  return {
"""

_FOOTER = """  };
}
"""


def render(cfg: checkpoints.CheckpointConfig, team_id: int,
           namespace=None) -> str:
    """The exact text of the generated .gs file."""
    assignment_h, assignment_m = cfg.assignment_cutoff.hour, \
        cfg.assignment_cutoff.minute
    eod_h, eod_m = cfg.eod_deadline.hour, cfg.eod_deadline.minute
    ns = namespace if namespace is not None else tin.namespace("team18")
    fields = [
        ("teamId", str(team_id),
         "PH team this workbook belongs to"),
        # The Task ID namespace, from config/team18_pilot.json ->
        # task_id_prefix. The validator reads it to tell a nearly-right id
        # and another team's id from a usable one; it has no fallback,
        # because the only prefix available to guess is another team's.
        ("taskIdPrefix", json.dumps(ns.prefix),
         "the Task ID namespace; CONTRACT.md 1.7"),
        ("taskIdIssuing", json.dumps(ns.issuing),
         "AUTOMATIC: issue_task_ids.py fills an empty Task ID cell"),
        ("tz", json.dumps(cfg.timezone_name),
         "IANA zone; team18_sheet_setup.gs sets the spreadsheet to it"),
        ("cutoffHour", str(assignment_h),
         "the assignment checkpoint, " + cfg.assignment_cutoff_hhmm),
        ("cutoffMin", str(assignment_m), None),
        ("eodHour", str(eod_h),
         "the EOD deadline, " + cfg.eod_deadline_hhmm),
        ("eodMin", str(eod_m), None),
        ("taskHistoryLookbackDays", str(cfg.task_history_lookback_days),
         "how far back a task-history read reaches"),
    ]
    lines = []
    for name, value, comment in fields:
        if comment:
            lines.append(f"    // {comment}")
        lines.append(f"    {name}: {value},")
    # Trailing comma on the last entry is legal in Apps Script object
    # literals, but leaving it off keeps the file readable as a diff.
    lines[-1] = lines[-1].rstrip(",")
    return _HEADER + "\n".join(lines) + "\n" + _FOOTER


def expected() -> str:
    return render(checkpoints.settings(reload=True),
                  tq.load_pilot_config().team_id,
                  tin.namespace("team18", reload=True))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true",
                      help="regenerate the .gs file")
    mode.add_argument("--check", action="store_true",
                      help="exit 1 if the .gs file is out of date")
    args = ap.parse_args()

    want = expected()
    have = (TARGET.read_text(encoding="utf-8")
            if TARGET.is_file() else None)

    if args.write:
        if have == want:
            print(f"up to date: {TARGET.relative_to(ROOT)}")
            return 0
        TARGET.write_text(want, encoding="utf-8")
        print(f"written: {TARGET.relative_to(ROOT)}")
        return 0

    # --check, and the default, both only report.
    if have is None:
        print(f"MISSING: {TARGET.relative_to(ROOT)} - run with --write")
        return 1
    if have != want:
        print(f"OUT OF DATE: {TARGET.relative_to(ROOT)} does not match "
              f"config/team18_pilot.json - run with --write")
        return 1
    print(f"up to date: {TARGET.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
