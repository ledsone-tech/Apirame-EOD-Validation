"""Make `EOD Summary` employee-wise, keeping every card row it already has.

The tab carried one row per PH Dashboard work card. An employee who filed
four cards occupied four rows, so on 2026-12-01 Jasmini Team's six people
produced sixteen rows and the manager's question - "did each of my people
file?" - needed scrolling and mental arithmetic. The requirement is
exactly one row per employee per work date: six employees, six rows.

This is a migration, not a column edit. The two shapes cannot share a
tab - the old is one row per work card in 19 columns, the new is one row
per employee in 24 - so the card rows MOVE before the live tab is reset.

How nothing is lost
-------------------
Two copies are taken, both by `duplicate_sheet`, which copies the
worksheet whole: values, formats, widths, frozen panes, conditional
rules, the lot. Not by reading cells and writing them somewhere else,
because a read-write round trip is exactly where a value gets
reformatted, re-typed or truncated.

1. `EOD Card Detail` - the LIVE per-card tab from here on. The writer
   keeps filling it every run, so the lead still has the card view they
   have been reading, one tab over.
2. `EOD Summary archive <date>` - a dated, frozen record. Kept as well as
   the live copy, so that even if somebody later edits `EOD Card Detail`
   the original rows are still exactly as they stood today.

BOTH copies are verified cell for cell against what was read, and
**nothing is cleared unless both verify**. The live tab is the last thing
touched.

What it refuses
---------------
* A tab whose headers are neither the old 19 nor the new 24 - something
  else has been done to it, and guessing would destroy evidence.
* A tab already carrying the 24 employee headers: ALREADY MIGRATED,
  exit 3. Running this twice must not archive an empty tab over a good
  archive.
* An existing `EOD Card Detail` or dated archive tab. A second copy over
  a good one is how history gets lost quietly.
* Any failure of either verification.

It changes no database and writes no row of EOD data: the writer fills
the new layout on the next run. Dry run unless `--apply`.

    python automation/migrate_eod_summary_to_employee_wise.py --team team23
    python automation/migrate_eod_summary_to_employee_wise.py --all-teams
    python automation/migrate_eod_summary_to_employee_wise.py --all-teams --apply
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import google_credentials as gc                         # noqa: E402
from collector import team_profile as tp                # noqa: E402
from collector import three_source_report as tsr        # noqa: E402
from collector import three_source_writer as tsw        # noqa: E402

TAB = tsr.EOD_SUMMARY.title
CARD_TAB = tsr.EOD_CARD_DETAIL.title
KPI_TAB = tsr.EOD_KPI.title

NEW = list(tsr.EOD_SUMMARY_EMPLOYEE_HEADERS)
OLD = list(tsr.EOD_SUMMARY_CARD_HEADERS)
KPI = list(tsr.EOD_KPI_HEADERS)

#: Widest column letter either layout reaches, so the live tab's header
#: row and data are cleared in FULL. A stale old header sitting to the
#: right of the new ones would be read as part of the layout.
END = tsw._col(max(len(OLD), len(NEW), len(KPI)))

#: Deep enough for every row either tab can hold today. The live tabs
#: carry a few hundred rows; 5000 is the depth the card migration used
#: and it is read once, not per row.
DEPTH = 5000


def workbook_id(team_key: str) -> str:
    return json.loads(
        tp.get_profile(team_key).delivery_file
        .read_text(encoding="utf-8"))["spreadsheet_id"]


def archive_name(today: str) -> str:
    return f"{TAB} archive {today}"


def _rows(ws) -> list:
    """Every non-blank data row, trailing blanks trimmed."""
    out = ws.get_values(f"A{tsr.R_DATA}:{END}{DEPTH}")
    while out and not any(str(c).strip() for c in out[-1]):
        out.pop()
    return out


def _header(ws) -> list:
    got = ws.get_values(f"A{tsr.R_HEADER}:{END}{tsr.R_HEADER}")
    return [c for c in [h.strip() for h in (got[0] if got else [])] if c]


def _verify(copy_ws, want_header: list, want_rows: list, label: str) -> bool:
    back_head = _header(copy_ws)
    back = _rows(copy_ws)
    if back_head != want_header or back != want_rows:
        print(f"  {label} VERIFY FAILED: {len(back)} row(s) and "
              f"{len(back_head)} header(s) read back against "
              f"{len(want_rows)} row(s) and {len(want_header)} header(s). "
              f"The live tab has NOT been touched.")
        return False
    print(f"  {label} verified: {len(back)} row(s) match cell for cell")
    return True


def migrate(team_key: str, *, apply: bool, today: str) -> int:
    book = gc.authorize().open_by_key(workbook_id(team_key))
    titles = [w.title for w in book.worksheets()]
    if TAB not in titles:
        print(f"  REFUSED: this workbook has no {TAB!r} tab.")
        return 1
    ws = book.worksheet(TAB)
    live = _header(ws)

    if live[:len(NEW)] == NEW:
        print(f"  ALREADY MIGRATED: {TAB} carries the {len(NEW)} "
              f"employee-wise headers. Nothing copied, nothing cleared.")
        return 3
    if live != OLD:
        print(f"  REFUSED: {TAB} headers are neither the old {len(OLD)} "
              f"card columns nor the new {len(NEW)} employee columns "
              f"({len(live)} found). Something else has been done to this "
              f"tab; guessing would destroy evidence.")
        return 1

    rows = _rows(ws)
    dates = sorted({r[1] for r in rows if len(r) > 1 and str(r[1]).strip()})
    print(f"  live tab: {len(rows)} card row(s), {len(dates)} work date(s)"
          + (f" {dates[0]}..{dates[-1]}" if dates else ""))

    name = archive_name(today)
    #: A copy that ALREADY matches the live card rows is this migration's
    #: own work, interrupted. The Sheets read quota is ~60 requests per
    #: minute per user and one team's migration makes about fifteen, so a
    #: 429 between "copied" and "verified" is a real outcome - it happened
    #: to team18 on 2026-12-02. Refusing outright then leaves the tab
    #: stuck: the copies exist, so every retry refuses, and the only way
    #: on is deleting tabs by hand.
    #:
    #: So an existing copy is VERIFIED and reused, and refused only when
    #: its contents differ from the live rows - which is the case the
    #: refusal was ever about.
    resume = []
    for clash in (CARD_TAB, name):
        if clash not in titles:
            continue
        existing = book.worksheet(clash)
        if _header(existing) == OLD and _rows(existing) == rows:
            print(f"  {clash!r} already holds these {len(rows)} card "
                  f"row(s) - an interrupted run of this migration. "
                  f"Reusing it.")
            resume.append(clash)
            continue
        print(f"  REFUSED: a tab named {clash!r} already exists and does "
              f"NOT match the {len(rows)} live card row(s). Refusing to "
              f"write a second copy over it; inspect it by hand.")
        return 1

    if not apply:
        print(f"  DRY RUN: would duplicate {TAB} -> {CARD_TAB!r} (live "
              f"per-card tab) and -> {name!r} (dated record), verify both "
              f"cell for cell, then clear the live tab and write the "
              f"{len(NEW)} employee headers"
              + (f", and add {KPI_TAB!r} with {len(KPI)} headers"
                 if KPI_TAB not in titles else
                 f" ({KPI_TAB!r} already exists)")
              + ". Nothing sent.")
        return 0

    # 1. the two copies, whole-worksheet so formatting survives
    if CARD_TAB in resume:
        card = book.worksheet(CARD_TAB)
    else:
        card = book.duplicate_sheet(source_sheet_id=ws.id,
                                    new_sheet_name=CARD_TAB)
        print(f"  copied -> {CARD_TAB!r} (sheet id {card.id}) - live "
              f"per-card tab")
    if name in resume:
        arch = book.worksheet(name)
    else:
        arch = book.duplicate_sheet(source_sheet_id=ws.id,
                                    new_sheet_name=name)
        print(f"  copied -> {name!r} (sheet id {arch.id}) - dated record")

    # 2. verify BOTH before anything is cleared. A reused copy was
    #    compared on the way in, so it is not read a second time: the
    #    quota is what interrupted the run that made it.
    if CARD_TAB not in resume and not _verify(card, OLD, rows, CARD_TAB):
        return 1
    if name not in resume and not _verify(arch, OLD, rows, name):
        return 1

    # 3. only now: clear the live tab and lay out the new header
    ws.batch_clear([f"A{tsr.R_HEADER}:{END}{DEPTH}"])
    ws.update([NEW], f"A{tsr.R_HEADER}:{tsw._col(len(NEW))}{tsr.R_HEADER}")
    if _header(ws) != NEW:
        print(f"  HEADER WRITE FAILED: read back "
              f"{len(_header(ws))} header(s). Every card row is safe in "
              f"{CARD_TAB!r} and {name!r}.")
        return 1
    print(f"  live tab reset: {len(NEW)} employee headers written and "
          f"read back; 0 data rows (the next run fills them)")

    # 4. the KPI tab, created empty with its headers
    if KPI_TAB in titles:
        print(f"  {KPI_TAB!r} already exists, left alone")
    else:
        kpi = book.add_worksheet(title=KPI_TAB, rows=500, cols=len(KPI))
        kpi.update([KPI],
                   f"A{tsr.R_HEADER}:{tsw._col(len(KPI))}{tsr.R_HEADER}")
        if _header(kpi) != KPI:
            print(f"  KPI HEADER WRITE FAILED. {TAB} is already migrated; "
                  f"re-run to finish this tab only.")
            return 1
        print(f"  added -> {KPI_TAB!r} (sheet id {kpi.id}), "
              f"{len(KPI)} headers written and read back")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--team", default=None)
    ap.add_argument("--all-teams", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"),
                    help="archive tab date suffix (default: today)")
    args = ap.parse_args(argv)

    if args.all_teams and args.team:
        print("--team and --all-teams are mutually exclusive.")
        return 2
    #: `dm` is excluded: Digital Marketing is a department with its own
    #: workbook and its own writer, and it has no `EOD Summary` tab.
    teams = ([k for k in tp.load_profiles() if k != "dm"]
             if args.all_teams else [args.team or "team18"])

    worst = 0
    for key in teams:
        print(f"{key}  workbook {workbook_id(key)[:8]}...")
        try:
            rc = migrate(key, apply=args.apply, today=args.date)
        except Exception as exc:                            # noqa: BLE001
            print(f"  FAILED: {type(exc).__name__}: "
                  f"{str(exc).strip()[:160]}")
            rc = 1
        worst = max(worst, 1 if rc == 1 else 0)
    return worst


if __name__ == "__main__":
    raise SystemExit(main())
