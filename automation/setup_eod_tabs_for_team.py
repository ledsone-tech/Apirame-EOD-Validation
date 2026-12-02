"""Give a newly configured team the three EOD tabs, without losing a row.

A team joining the system has a workbook copied from an existing team's,
so its `EOD Summary` carries whatever layout the master had on the day it
was copied - which for Renuha Team (created 2026-11-30) is a THIRD layout,
neither the 19-column card one nor the 24-column employee one. The writer
validates headers exactly and refuses anything else, so the tab has to be
set to the employee layout before the team's first run.

WHY THIS IS NOT `migrate_eod_summary_to_employee_wise.py`
---------------------------------------------------------
That script exists to PRESERVE card rows: it copies them twice, verifies
both copies cell for cell, and only then clears the live tab. A brand-new
team's tab has no rows to preserve, and feeding a third layout to a
migration written for two would be asking it to guess.

So this script does the one thing that is safe on an EMPTY tab and refuses
the moment it is not empty:

* it counts the data rows under the header. **One single non-blank data
  row and it REFUSES**, naming the row, and tells you to use the migration
  instead. It never clears a data row, so it cannot lose one.
* it takes a census of every tab's row count before and after and fails
  loudly if any pre-existing count changed.
* `EOD Card Detail` and `EOD Dashboard KPIs` are ADD-ONLY: a tab of that
  name that already exists is verified, never rewritten.

Dry run by default.

    python automation/setup_eod_tabs_for_team.py --team team20
    python automation/setup_eod_tabs_for_team.py --team team20 --live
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
from collector import three_source_writer as tsw         # noqa: E402

#: The tabs a team needs, and how each may be treated. `set_header` marks
#: the one tab that may have its header row REPLACED, and only when it
#: holds no data; the other is create-or-verify.
#:
#: `EOD_CARD_DETAIL` was created here until 2026-12-02, when the requester
#: had it deleted from every workbook and per-card rows retired. Creating
#: it for a new team would put back exactly what was removed, so it is
#: taken from this list and `tsr.TABS` no longer holds it either.
TABS = (
    (tsr.EOD_SUMMARY, True),
    (tsr.EOD_KPI, False),
)


def workbook_id(team_key: str) -> str:
    delivery = tp.get_profile(team_key).delivery_file
    if not delivery.exists():
        raise SystemExit(f"no delivery file at {delivery}: this team has no "
                         f"workbook pointer yet.")
    book_id = json.loads(
        delivery.read_text(encoding="utf-8")).get("spreadsheet_id")
    if not book_id:
        raise SystemExit(f"{delivery.name} carries no spreadsheet_id.")
    return book_id


def census(book) -> dict:
    """Every tab's row count, so preservation is proved and not hoped."""
    return {ws.title: ws.row_count for ws in book.worksheets()}


def data_rows(ws, width: int) -> list:
    """The non-blank rows UNDER the header. The refusal is built on this."""
    end = tsw._col(width)
    values = ws.get_values(f"A{tsr.R_DATA}:{end}5000")
    return [(n, r) for n, r in enumerate(values, start=tsr.R_DATA)
            if any(str(c).strip() for c in r)]


def handle(book, spec, *, may_set_header: bool, live: bool) -> int:
    headers = list(spec.headers)
    titles = [ws.title for ws in book.worksheets()]
    print(f"  {spec.title!r}")

    if spec.title not in titles:
        print(f"    absent - would be created with {len(headers)} column(s)")
        if live:
            ws = book.add_worksheet(title=spec.title, rows=1000,
                                    cols=max(len(headers), 26))
            ws.update([headers], f"A{tsr.R_HEADER}")
            print(f"    CREATED with its {len(headers)} header(s)")
        return 0

    ws = book.worksheet(spec.title)
    #: Read the header across the tab's WHOLE width, not just as wide as
    #: the new one. The Renuha workbook's copied `EOD Summary` carried 27
    #: legacy headers; reading only the first 24 would have reported "24
    #: columns", and clearing only 24 would have left `Y1:AA1` holding
    #: three orphaned headers beside the new layout - a tab that looks
    #: migrated and is not.
    width = max(len(headers), ws.col_count)
    found = [c.strip() for c in
             (ws.get_values(f"A{tsr.R_HEADER}:{tsw._col(width)}"
                            f"{tsr.R_HEADER}") or [[]])[0]]
    if [c for c in found if c] == headers:
        print(f"    already carries the correct {len(headers)} header(s)")
        return 0

    if not may_set_header:
        print(f"    REFUSED: it exists with a different header and this tab "
              f"is add-only. Nothing was changed.")
        return 1

    #: The whole safety of this script. A tab with data is the migration's
    #: job, not this one's.
    rows = data_rows(ws, width)
    if rows:
        first = rows[0]
        print(f"    REFUSED: it holds {len(rows)} data row(s) - the first at "
              f"row {first[0]}. This script only sets the header of an EMPTY "
              f"tab; use automation/migrate_eod_summary_to_employee_wise.py, "
              f"which preserves rows before changing anything.")
        return 1

    print(f"    holds 0 data row(s); header is a different layout "
          f"({len([c for c in found if c])} column(s))")
    if not live:
        print(f"    would set the {len(headers)} employee header(s)")
        return 0

    #: Clear the header row across the FULL width read above, so no
    #: legacy header survives to the right of the new one, then write. No
    #: data row is in range, which the check above has just proved.
    ws.batch_clear([f"A{tsr.R_HEADER}:{tsw._col(width)}{tsr.R_HEADER}"])
    ws.update([headers], f"A{tsr.R_HEADER}")
    print(f"    HEADER SET to the {len(headers)} employee column(s)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--team", required=True)
    ap.add_argument("--live", action="store_true")
    args = ap.parse_args(argv)

    profile = tp.get_profile(args.team)
    book = gc.authorize().open_by_key(workbook_id(args.team))
    print(f"{profile.display_name} ({args.team})")
    print(f"  workbook   {book.title!r}")

    before = census(book)
    print(f"  tabs before {len(before)}")

    worst = 0
    for spec, may_set in TABS:
        worst = max(worst, handle(book, spec, may_set_header=may_set,
                                  live=args.live))

    after = census(book)
    changed = {t: (before[t], after[t]) for t in before
               if t in after and before[t] != after[t]}
    lost = sorted(set(before) - set(after))
    if changed or lost:
        print(f"  FAIL a pre-existing tab changed: changed={changed} "
              f"lost={lost}")
        worst = max(worst, 1)
    else:
        print(f"  tabs after  {len(after)} - every pre-existing tab intact")

    print(f"  {'DONE' if not worst else 'REFUSED'}"
          f"{'' if args.live else ' (dry run: nothing sent to Google)'}")
    return worst


if __name__ == "__main__":
    raise SystemExit(main())
