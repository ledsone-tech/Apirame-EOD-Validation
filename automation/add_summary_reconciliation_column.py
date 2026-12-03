"""Add the ONE new header cell to each team's `EOD Summary` tab.

    python automation/add_summary_reconciliation_column.py          # dry
    python automation/add_summary_reconciliation_column.py --live    # write

Writes exactly one cell per team: the `Assigned Task Reconciliation`
header at column 25 of `EOD Summary`. No data row, no other column, no
other tab, nothing in an employee-owned area.

Same shape as `add_eod_validation_column.py`, and needed for the same
reason: `three_source_writer.validate_headers` "names what differs,
never adapts to it", so from the moment `EOD_SUMMARY_EMPLOYEE_HEADERS`
gained a 25th name, every team's live `EOD Summary` stopped matching and
the next checkpoint would REFUSE that tab. Writing the header closes
that window rather than opening one.

Unlike the Task Detail column this needs no `add_cols`: the live grids
were created 27 columns wide with 24 in use, so column 25 already
exists. The script still checks, and widens only if it has to.

Idempotent: a tab already carrying the header reports `already`. It
refuses outright if the twenty-four existing headers are not intact and
in order, because that would mean the tab is not the one this column
belongs to.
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

NEW = "Assigned Task Reconciliation"

#: The twenty-four that must already be there, in this order. Written out
#: rather than sliced from the spec so a future reordering of the spec
#: cannot make this check vacuous.
EXPECTED_24 = (
    "Employee Key", "Work Date", "Employee Name", "Canonical Staff ID",
    "EOD Submission Status", "Submitted At (Asia/Colombo)", "Timeliness",
    "Assigned Task Count", "EOD Work Card Count",
    "Claimed Done", "In Progress", "Blocked", "System Closed / Excluded",
    "Work Categories", "Accounts / Marketplaces", "Total Reported Hours",
    "Task IDs / SKU / Listing References", "Work Summary",
    "Proof Provided Count", "Missing Proof Count", "Evidence Verification",
    "Validation Result", "Exact Validation Reason", "Details Link",
)


def a1_column(index_1_based: int) -> str:
    """1 -> A, 25 -> Y."""
    out, n = "", index_1_based
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(ord("A") + rem) + out
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--team", action="append", default=None)
    args = ap.parse_args(argv)

    if tsr.EOD_SUMMARY_EMPLOYEE_HEADERS[-1] != NEW:
        print(f"REFUSED: the spec's last column is "
              f"{tsr.EOD_SUMMARY_EMPLOYEE_HEADERS[-1]!r}, not {NEW!r}.")
        return 2
    if tuple(tsr.EOD_SUMMARY_EMPLOYEE_HEADERS[:24]) != EXPECTED_24:
        print("REFUSED: the spec's first twenty-four columns are not the "
              "twenty-four this script expects.")
        return 2

    col = len(tsr.EOD_SUMMARY_EMPLOYEE_HEADERS)       # 25
    cell = f"{a1_column(col)}{tsr.R_HEADER}"          # Y1
    teams = args.team or list(TEAMS)

    print(f"tab    {tsr.EOD_SUMMARY.title}")
    print(f"cell   {cell}  (column {col})")
    print(f"value  {NEW!r}")
    print(f"mode   {'LIVE' if args.live else 'DRY RUN'}\n")

    client = gc.authorize()
    rc = 0
    for team in teams:
        try:
            sid = json.loads(
                tp.get_profile(team).delivery_file.read_text(
                    encoding="utf-8"))["spreadsheet_id"]
            ws = client.open_by_key(sid).worksheet(tsr.EOD_SUMMARY.title)
            live = [str(c).strip() for c in ws.row_values(tsr.R_HEADER)]
            while live and live[-1] == "":
                live.pop()

            if tuple(live[:24]) != EXPECTED_24:
                print(f"  {team:8} REFUSED  the twenty-four existing "
                      f"headers are not intact/in order "
                      f"(found {len(live)})")
                rc = max(rc, 1)
                continue

            if len(live) >= col and live[col - 1] == NEW:
                print(f"  {team:8} already  {cell} = {NEW!r}")
                continue
            if len(live) > 24:
                print(f"  {team:8} REFUSED  column {col} already holds "
                      f"{live[col - 1]!r}")
                rc = max(rc, 1)
                continue

            narrow = ws.col_count < col
            if not args.live:
                print(f"  {team:8} would "
                      f"{f'widen to {col} cols then ' if narrow else ''}"
                      f"write {cell}  (grid is {ws.col_count} cols)")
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
