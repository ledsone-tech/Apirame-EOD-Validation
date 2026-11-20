"""
Run the 09:00 assignment check over the five My Work sheets.

    python automation/run_0900_mywork.py --from-dir <dir of CSV exports>
    python automation/run_0900_mywork.py --from-dir <dir> --json out.json

This is the reference implementation. It reads CSV exports of the five
employee sheets and produces the exact rows the `09-00 Assignment QA` tab
should hold. The Apps Script in `09_Documentation/team18_0900_checkpoint.gs`
performs the same logic inside the spreadsheet, where it can both read the
sources live and write the tab in place; this version exists so the logic
can be proven against real data, and re-proven whenever it changes.

It reads only. It writes no Google Sheet, touches no database, and never
modifies an employee's My Work sheet.

Getting the CSV exports: open each sheet and File -> Download -> CSV, or
let the Apps Script do it. The five source ids are in
`config/team18_mywork_sources.json`.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "config" / "team18_mywork_sources.json"

sys.path.insert(0, str(ROOT / "04_Build"))
from collector import checkpoints                 # noqa: E402
from collector import checks_0900_mywork as chk   # noqa: E402
from collector import mywork_sheet as mw          # noqa: E402

#: The configured zone, from `config/team18_pilot.json` via
#: `collector.checkpoints` - the one place it is written down.
SL = checkpoints.settings().tz


def load_sources(path: Path = SOURCES) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["sources"]


def find_export(directory: Path, source: dict) -> Path | None:
    """Match an export file to a source, by title then by sheet id.

    Never by position in the directory listing.
    """
    needle = source["sheet_title"].lower()
    best = None
    for p in sorted(directory.glob("*.csv")):
        try:
            head = p.read_text(encoding="utf-8", errors="replace")[:4000]
        except OSError:
            continue
        low = head.lower()
        if source["sheet_id"] in head:
            return p
        if needle in low:
            best = best or p
    return best


def read_all(directory: Path, sources: list[dict]) -> list[mw.MyWorkSheet]:
    out = []
    for s in sources:
        path = find_export(directory, s)
        if path is None:
            out.append(mw.MyWorkSheet(
                staff_id=s["staff_id"], employee=s["employee"],
                source_sheet_id=s["sheet_id"], read_state=mw.READ_EMPTY,
                detail="no export of this sheet was supplied, so it could "
                       "not be read"))
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        out.append(mw.parse_csv(text, staff_id=s["staff_id"],
                                employee=s["employee"],
                                source_sheet_id=s["sheet_id"]))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from-dir", type=Path, required=True,
                    help="directory holding the five CSV exports")
    ap.add_argument("--date", help="work date YYYY-MM-DD (Asia/Colombo)")
    ap.add_argument("--json", type=Path, help="write the snapshot as JSON")
    ap.add_argument("--xlsx", type=Path,
                    help="write the two tabs the Apps Script produces, so "
                         "its output can be compared against this one")
    args = ap.parse_args(argv)

    if not args.from_dir.is_dir():
        print(f"not a directory: {args.from_dir}")
        return 2

    now = datetime.now(SL)
    work_date = args.date or now.date().isoformat()
    # The logical cutoff, not the moment the job happened to run.
    cutoff = checkpoints.settings().assignment_cutoff_at(
        datetime.fromisoformat(work_date).date())

    sources = load_sources()
    sheets = read_all(args.from_dir, sources)
    snap = chk.run(sheets, work_date=work_date, snapshot_at=cutoff)

    print(f"run key   {snap.run_key}")
    print(f"work date {snap.work_date}   cutoff {snap.snapshot_at}")
    print(f"read at   {now.isoformat(timespec='seconds')} "
          f"(actual execution time, kept separate from the cutoff)")
    print()
    head = (f"{'Employee':<12} {'Staff':>5} {'Tasks':>6} {'Overdue':>8} "
            f"{'Unstr':>6} {'Hi':>4} {'Work first':<12} {'Feed':<9} Result")
    print(head)
    print("-" * len(head))
    for r in snap.results:
        print(f"{r.employee:<12} {r.staff_id:>5} {r.tasks_in_scope:>6} "
              f"{r.overdue:>8} {r.unstructured:>6} "
              f"{(r.highest_priority or '-'):>4} "
              f"{(r.work_first_ref or '-'):<12} {r.feed_health:<9} "
              f"{r.result}")
    print()
    print(f"counts  {snap.counts()}")
    print(f"totals  {snap.totals()}")
    print()
    print("Update timestamps: the My Work sheet has no per-task event time "
          f"(column B is the feed refresh), so every task reports "
          f"{chk.AS_OF_NOT_VERIFIABLE} and nothing is counted as verified "
          "before the cutoff.")

    if args.json:
        payload = {
            "run_key": snap.run_key, "work_date": snap.work_date,
            "snapshot_at": snap.snapshot_at,
            "executed_at": now.isoformat(timespec="seconds"),
            "summary_rows": snap.rows(), "task_rows": snap.task_rows(),
            "findings": snap.findings(), "totals": snap.totals(),
        }
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(payload, indent=2, default=str),
                             encoding="utf-8")
        print(f"\nwrote {args.json}")

    if args.xlsx:
        write_xlsx(args.xlsx, snap, executed_at=now)
        print(f"\nwrote {args.xlsx}")

    print("\nRead-only: no Google Sheet, database or scheduler was touched.")
    return 0


def write_xlsx(out: Path, snap, *, executed_at: datetime) -> Path:
    """The two tabs the Apps Script writes, as a comparable workbook."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    banner_fill = PatternFill("solid", fgColor="1F3864")
    head_fill = PatternFill("solid", fgColor="2F5496")
    wb = Workbook()
    wb.remove(wb.active)

    note = ("NOT VERIFIED. Read from the employees' My Work sheets. A source "
            "failure is never a finding about an employee. The feed carries "
            "no per-task update time, so no update is counted as made "
            "before 09:00. No score, PASS or FAIL is issued.")

    for title, rows in (("09-00 Assignment QA", snap.rows()),
                        ("09-00 Task Trace", snap.task_rows())):
        ws = wb.create_sheet(title)
        headers = list(rows[0]) if rows else ["(no rows)"]
        width = len(headers)
        ws.cell(1, 1, f"Yarl PH - Team 18 | {title} | work date "
                      f"{snap.work_date} | cutoff {snap.snapshot_at} | "
                      f"read {executed_at.isoformat(timespec='seconds')}")
        ws.cell(1, 1).font = Font(bold=True, size=12, color="FFFFFF")
        ws.cell(1, 1).fill = banner_fill
        ws.merge_cells(start_row=1, start_column=1, end_row=1,
                       end_column=width)
        ws.cell(2, 1, note).font = Font(italic=True, size=9,
                                        color="595959")
        ws.merge_cells(start_row=2, start_column=1, end_row=2,
                       end_column=width)
        for j, h in enumerate(headers, start=1):
            c = ws.cell(4, j, h)
            c.font = Font(bold=True, size=10, color="FFFFFF")
            c.fill = head_fill
            c.alignment = Alignment(wrap_text=True, vertical="center")
            ws.column_dimensions[get_column_letter(j)].width = min(
                44, max(11, len(str(h)) + 3))
        for i, r in enumerate(rows, start=5):
            for j, h in enumerate(headers, start=1):
                ws.cell(i, j, r.get(h, ""))
        ws.freeze_panes = ws.cell(5, 1)
        if rows:
            ws.auto_filter.ref = f"A4:{get_column_letter(width)}4"

    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out


if __name__ == "__main__":
    raise SystemExit(main())
