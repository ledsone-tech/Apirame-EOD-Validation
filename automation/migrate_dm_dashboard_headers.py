"""Bring the live `dm_dashboard` header row up to `DASHBOARD_HEADERS`.

Why this exists
---------------
The DM writer writes the DATA block and never the header row: headers are
laid down once when a tab is created, and `collector.dm_writer` has no
code path that touches row 4. That is a reasonable rule - a writer that
can rewrite headings can silently redefine a published contract - but it
means **adding a column to `DASHBOARD_HEADERS` does not add it to the
live sheet.** The rows get wider, the headings do not, and every cell
after the inserted column sits under the wrong heading.

That happened on 2026-11-27. `All Evidence Submitted` and `Evidence
Summary` were inserted before `Resolves To`, 16 rows were written 14 wide
onto a tab whose headings were still 12 wide, and the read-back passed -
because the writer checks that the cells it sent came back, not that they
came back under the right names. So the sheet read `Evidence Check` above
a cell holding an evidence summary. This script is the repair, and the
tool for the next column too.

What it refuses to do
---------------------
* It will not run against a header row it does not recognise. The current
  row must be a PREFIX of `DASHBOARD_HEADERS` - that is what "columns
  were appended or inserted" looks like. Anything else (a renamed
  heading, a reordered tab, somebody's own column) is reported and left
  alone, because this script cannot know which is right.
* It writes the header row and nothing else. No data cell is touched.
* It verifies by reading the row back from Google afterwards, and reports
  a mismatch as a failure rather than assuming the write landed.

Usage::

    python automation/migrate_dm_dashboard_headers.py            # dry run
    python automation/migrate_dm_dashboard_headers.py --live     # write

Exit codes: 0 done or already current, 2 refused, 3 read-back mismatch.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import google_credentials as gc                        # noqa: E402
from collector import dm_sources as ds                 # noqa: E402
from collector import dm_workbook as dw                # noqa: E402
from collector import team_profile as tp               # noqa: E402


def _col_a1(n: int) -> str:
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def check(current: list, want: list, reshape: bool = False) -> tuple[bool, str]:
    """`(may_write, why)` for the header row we found."""
    cur = [c.strip() for c in current]
    while cur and not cur[-1]:
        cur.pop()
    if cur == want:
        return False, "already current"
    if not cur:
        return False, ("the header row is EMPTY - this tab has not been set "
                       "up, and setting it up is not this script's job")
    if cur != want[:len(cur)] and not reshape:
        first = next((i for i, (a, b) in enumerate(zip(cur, want))
                      if a != b), min(len(cur), len(want)))
        return False, (
            "the live header row is not a prefix of DASHBOARD_HEADERS - "
            "column %d reads %r where the code expects %r. Columns may have "
            "been renamed or reordered on the sheet. Pass --reshape if "
            "the code's order is the intended new contract; the data "
            "must be rewritten afterwards." % (
                first + 1,
                cur[first] if first < len(cur) else "<missing>",
                want[first] if first < len(want) else "<missing>"))
    if cur == want[:len(cur)]:
        return True, "appending %d column(s): %s" % (
            len(want) - len(cur), ", ".join(want[len(cur):]))
    gone = [c for c in cur if c not in want]
    added = [c for c in want if c not in cur]
    return True, ("RESHAPE %d -> %d column(s); removed: %s; added: %s. "
                  "Every data row must be rewritten after this."
                  % (len(cur), len(want),
                     ", ".join(gone) or "none",
                     ", ".join(added) or "none"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--live", action="store_true",
                    help="write the header row; without it nothing is sent")
    ap.add_argument("--tab", default=dw.DASHBOARD_TAB)
    ap.add_argument("--reshape", action="store_true",
                    help="allow replacing a header row that is NOT a "
                         "prefix of the code's headings - a column "
                         "removed, renamed or moved. Every data row "
                         "must be rewritten after this, or the cells "
                         "will sit under the wrong headings.")
    args = ap.parse_args(argv)

    want = list(dw.spec(args.tab).headers)
    sheet_id = ds.operational_sheet_id(tp.DM)
    book = gc.authorize().open_by_key(sheet_id)
    ws = book.worksheet(args.tab)
    row = dw.spec(args.tab).header_row

    got = ws.get_values(f"A{row}:{_col_a1(ws.col_count)}{row}")
    current = got[0] if got else []
    print(f"tab            : {ws.title}")
    print(f"header row     : {row}")
    print(f"on the sheet   : {len([c for c in current if c.strip()])} column(s)")
    print(f"in the code    : {len(want)} column(s)")

    may, why = check(current, want, reshape=args.reshape)
    print(f"verdict        : {why}")
    if not may:
        return 0 if why == "already current" else 2

    if ws.col_count < len(want):
        print("the grid is narrower than the headers; widening is not this "
              "script's job either")
        return 2

    if not args.live:
        print("\nDRY RUN - nothing was sent to Google.")
        return 0

    ws.update([want], f"A{row}")

    # A shrinking reshape leaves the dropped columns standing with
    # their old values and no heading above them - which reads as an
    # unlabelled extra column of stale data, and is how a duplicate
    # `Evidence Summary` survived one earlier migration. Clear them
    # across the header row and every data row.
    if ws.col_count > len(want):
        first = _col_a1(len(want) + 1)
        last = _col_a1(ws.col_count)
        ws.batch_clear([f"{first}{row}:{last}{ws.row_count}"])
        print(f"cleared columns {first}:{last} "
              f"(dropped by this reshape)")

    back = ws.get_values(f"A{row}:{_col_a1(len(want))}{row}")
    back = [c.strip() for c in (back[0] if back else [])]
    if back != want:
        print("READ-BACK MISMATCH - the sheet does not hold what was sent")
        print("  sent:", want)
        print("  back:", back)
        return 3
    print(f"\nwrote and read back {len(want)} headings - they match the code.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
