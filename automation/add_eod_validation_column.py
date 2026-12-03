"""Add the ONE new header cell to each team's assigned-task report.

    python automation/add_eod_validation_column.py              # dry run
    python automation/add_eod_validation_column.py --live       # write it

Writes exactly one cell per team: the `Assigned Task vs EOD Validation`
header, at column 21 of `Three-Source Task Detail`. No data row, no other
column, no other tab, and nothing in an employee-owned area.

WHY THIS IS NEEDED SEPARATELY, AND WHY IT IS URGENT ONCE THE CODE IS IN
----------------------------------------------------------------------
`three_source_writer.validate_headers` "names what differs, never adapts
to it": if the live header row does not equal the spec exactly, the tab
is REFUSED with `REFUSED_HEADER_MISMATCH` and **not written at all**.
That is the right behaviour - it is why a column cannot be silently
shifted under a lead's saved filters - but it means that the moment
`DETAIL_HEADERS` gained a 21st name, every team's live Task Detail tab
stopped matching and the next checkpoint would refuse it.

So this script closes a window rather than opening one. Until it runs,
the Task Detail tab is frozen on all five teams.

It is idempotent: a tab that already carries the header is reported
`already` and not written again. It refuses outright if the twenty
existing headers are not intact and in order, because that would mean
the tab is not the one this column belongs to.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import google_credentials as gc                          # noqa: E402
from collector import team_profile as tp                 # noqa: E402
from collector import three_source_report as tsr         # noqa: E402

TEAMS = ("team18", "team19", "team20", "team22", "team23")

NEW = "Assigned Task vs EOD Validation"

#: The twenty that must already be there, in this order. Written out
#: rather than sliced from the spec so that a future reordering of the
#: spec cannot make this check vacuous.
EXPECTED_20 = (
    "Task Key", "Work Date", "Employee", "Staff ID",
    "Source", "Source Type",
    "BP Ref", "Queue Task ID", "PH Register Row ID",
    "Task Description", "Assigned/Registered At", "Priority", "Deadline",
    "Task Status", "Proof State", "Verification Outcome",
    "Reconciliation", "Related Keys", "Source Health", "Note",
)


def a1_column(index_1_based: int) -> str:
    """1 -> A, 21 -> U."""
    out, n = "", index_1_based
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(ord("A") + rem) + out
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--live", action="store_true",
                    help="write the header cell; otherwise report only")
    ap.add_argument("--team", action="append", default=None)
    args = ap.parse_args(argv)

    #: Guard against this script and the spec drifting apart.
    if tsr.DETAIL_HEADERS[-1] != NEW:
        print(f"REFUSED: the spec's last column is "
              f"{tsr.DETAIL_HEADERS[-1]!r}, not {NEW!r}.")
        return 2
    if tuple(tsr.DETAIL_HEADERS[:20]) != EXPECTED_20:
        print("REFUSED: the spec's first twenty columns are not the "
              "twenty this script expects.")
        return 2

    col = len(tsr.DETAIL_HEADERS)                 # 21
    cell = f"{a1_column(col)}{tsr.R_HEADER}"      # U1
    teams = args.team or list(TEAMS)

    print(f"tab    {tsr.DETAIL.title}")
    print(f"cell   {cell}  (column {col})")
    print(f"value  {NEW!r}")
    print(f"mode   {'LIVE' if args.live else 'DRY RUN'}\n")

    client = gc.authorize()
    rc = 0
    for team in teams:
        try:
            path = tp.get_profile(team).delivery_file
            sid = json.loads(path.read_text(encoding="utf-8"))[
                "spreadsheet_id"]
            ws = client.open_by_key(sid).worksheet(tsr.DETAIL.title)
            live = [str(c).strip() for c in ws.row_values(tsr.R_HEADER)]
            while live and live[-1] == "":
                live.pop()

            if tuple(live[:20]) != EXPECTED_20:
                print(f"  {team:8} REFUSED  the twenty existing headers "
                      f"are not intact/in order (found {len(live)})")
                rc = max(rc, 1)
                continue

            if len(live) >= col and live[col - 1] == NEW:
                print(f"  {team:8} already  {cell} = {NEW!r}")
                continue
            if len(live) > 20:
                print(f"  {team:8} REFUSED  column {col} already holds "
                      f"{live[col - 1]!r}")
                rc = max(rc, 1)
                continue

            #: These tabs were created exactly 20 columns wide, so column
            #: 21 is outside the grid and writing it fails with "exceeds
            #: grid limits". Widen by one first. This adds an empty
            #: column; it moves nothing and clears nothing.
            narrow = ws.col_count < col
            if not args.live:
                print(f"  {team:8} would {'widen to '
                      f'{col} cols then ' if narrow else ''}write {cell}"
                      f"  (grid is {ws.col_count} cols)")
                continue

            if narrow:
                ws.add_cols(col - ws.col_count)

            ws.update_acell(cell, NEW)
            back = str(ws.acell(cell).value or "").strip()
            if back == NEW:
                print(f"  {team:8} WROTE    {cell}, read back {back!r}")
            else:
                print(f"  {team:8} FAILED   read back {back!r}")
                rc = max(rc, 1)

        except Exception as exc:                         # noqa: BLE001
            print(f"  {team:8} ERROR    {type(exc).__name__}: "
                  f"{str(exc)[:90]}")
            rc = max(rc, 1)

    print(f"\n{'done' if rc == 0 else 'finished with problems'}")
    if not args.live:
        print("DRY RUN: nothing was sent to Google.")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
