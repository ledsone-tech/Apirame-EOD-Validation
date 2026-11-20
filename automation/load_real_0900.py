"""
Load the real 09:00 report into the operational workbook.

    python automation/load_real_0900.py --from-dir <my work csv dir> \
        --out 03_Data/team18_operational_real.xlsx [--date 2026-11-16]

Takes the clean operational workbook, keeps every tab, dropdown, formula and
format, and replaces the `09-00 Assignment QA` tab with the real report
computed from the five employees' My Work sheets - plus a `09-00 Task Trace`
tab holding every real task keyed on its BP id.

Those two tabs are written as **values**, exactly as
`09_Documentation/team18_0900_checkpoint.gs` writes them. So the sheet this
produces is the same shape the Apps Script would leave behind, which means
the real data is usable before the script is installed, and the script
simply refreshes it afterwards.

What this does NOT do:

* it does not put the real tasks into the Central Task Queue. Those 93 tasks
  already live in `person_board_post` and already appear on the employees'
  own sheets. Copying them into the queue would create the second
  uncoordinated queue the requirements forbid. The queue stays empty and
  ready for newly published work.
* it writes nothing to Google, nothing to the database, and nothing to an
  employee's sheet. It produces a local .xlsx for upload.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import build_team18_workbook as bw               # noqa: E402
import run_0900_mywork as runner                 # noqa: E402
from collector import assignment_facts as af     # noqa: E402
from collector import checkpoints                # noqa: E402
from collector import checks_0900_mywork as chk  # noqa: E402

#: The configured zone, from `config/team18_pilot.json` via
#: `collector.checkpoints` - the one place it is written down.
SL = checkpoints.settings().tz

TAB_QA = "09-00 Assignment QA"

#: Work Date, Snapshot At, Employee, Staff ID stay in view while the reader
#: scrolls right. Mirrors QA_FROZEN_COLS in team18_0900_checkpoint.gs.
QA_FROZEN_COLS = 4
TAB_DETAIL = "09-00 Detail"
TAB_TRACE = "09-00 Task Trace"

HEAD_FILL = PatternFill("solid", fgColor="2F5496")
BAND = PatternFill("solid", fgColor="F2F5FA")
WARN = PatternFill("solid", fgColor="FFF2CC")
BAD = PatternFill("solid", fgColor="FCE4E4")
GOOD = PatternFill("solid", fgColor="E6F4EA")

RESULT_COLOUR = {
    chk.ASSIGNED: GOOD,
    chk.UNSTRUCTURED: WARN,
    chk.NO_ACTIONABLE_WORK: WARN,
    chk.SOURCE_UNAVAILABLE: BAD,
    # the short tab's verdict
    "YES": GOOD,
    "NO": WARN,
    "NOT CHECKED": BAD,
}


def write_values_tab(ws, headers, rows, *, work_date, snapshot_at,
                     executed_at, title, colour_col=None, frozen_cols=0):
    """Replace a tab's contents with written values, keeping the sheet."""
    width = len(headers)
    ws.delete_rows(1, max(ws.max_row, 1))

    ws.cell(1, 1, f"Yarl PH - Team 18 | {title} | work date {work_date} "
                  f"| cutoff {snapshot_at} | read "
                  f"{executed_at.isoformat(timespec='seconds')}")
    ws.cell(1, 1).font = Font(bold=True, size=12, color="FFFFFF")
    ws.cell(1, 1).fill = PatternFill("solid", fgColor="1F3864")
    # A merge that crosses the frozen-column line is rejected by Google
    # ("you can't freeze columns which contain only part of a merged cell"),
    # so on a tab with frozen columns the banner is left unmerged. The text
    # still reads across, because every cell to its right is empty.
    if not frozen_cols:
        ws.merge_cells(start_row=1, start_column=1, end_row=1,
                       end_column=width)

    ws.cell(2, 1,
            "REAL DATA, read from the employees' own My Work sheets. "
            "NOT VERIFIED: a source failure is never a finding about an "
            "employee, the feed carries no per-task update time so no "
            "update is counted as made before 09:00, and no score, PASS or "
            "FAIL is issued.")
    ws.cell(2, 1).font = Font(italic=True, size=9, color="595959")
    if not frozen_cols:
        ws.merge_cells(start_row=2, start_column=1, end_row=2,
                       end_column=width)

    for j, h in enumerate(headers, start=1):
        c = ws.cell(bw.R_HEAD, j, h)
        c.font = Font(bold=True, size=10, color="FFFFFF")
        c.fill = HEAD_FILL
        c.alignment = Alignment(wrap_text=True, vertical="center")
        ws.column_dimensions[get_column_letter(j)].width = min(
            46, max(11, len(str(h)) + 3))
    ws.row_dimensions[bw.R_HEAD].height = 30

    for i, row in enumerate(rows, start=bw.R_DATA):
        for j, h in enumerate(headers, start=1):
            cell = ws.cell(i, j, row.get(h, ""))
            cell.font = Font(size=10)
            if i % 2 == 0:
                cell.fill = BAND
        if colour_col and row.get(colour_col) in RESULT_COLOUR:
            idx = headers.index(colour_col) + 1
            ws.cell(i, idx).fill = RESULT_COLOUR[row[colour_col]]

    # Freezing at (first data row, frozen_cols + 1) keeps both the header
    # rows and the identifying columns on screen.
    ws.freeze_panes = ws.cell(bw.R_DATA, frozen_cols + 1)
    if rows:
        ws.auto_filter.ref = f"A{bw.R_HEAD}:{get_column_letter(width)}" \
                             f"{bw.R_HEAD}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--date")
    ap.add_argument("--facts", type=Path,
                    help="saved result of "
                         "ASSIGNMENT_COUNTS_SQL as JSON")
    args = ap.parse_args(argv)

    if not args.from_dir.is_dir():
        print(f"not a directory: {args.from_dir}")
        return 2

    now = datetime.now(SL)
    work_date = args.date or now.date().isoformat()
    cutoff = checkpoints.settings().assignment_cutoff_at(
        datetime.fromisoformat(work_date).date())

    sheets = runner.read_all(args.from_dir, runner.load_sources())
    facts = af.load(args.facts)
    # `now` is when the feeds were actually read. It becomes the `Snapshot At`
    # column, so a report rebuilt at 10:46 says 10:46 rather than wearing the
    # 09:00 cutoff and passing for a 09:00 observation.
    snap = chk.run(sheets, work_date=work_date, snapshot_at=cutoff,
                   assignment_facts=facts, read_at=now)

    # Start from the clean operational layout: empty queue, all formats.
    base = ROOT / "03_Data" / "_base_clean.xlsx"
    bw.build(base, sample=False)
    wb = load_workbook(base)

    summary = snap.rows()
    qa_headers = list(summary[0]) if summary else []
    write_values_tab(wb[TAB_QA], qa_headers, summary,
                     work_date=work_date, snapshot_at=snap.snapshot_at,
                     executed_at=now, title=TAB_QA,
                     colour_col="Assignment QA Result",
                     frozen_cols=QA_FROZEN_COLS)

    detail = snap.detail_rows()
    d_headers = list(detail[0]) if detail else []
    ws_d = wb.create_sheet(TAB_DETAIL, wb.sheetnames.index(TAB_QA) + 1)
    write_values_tab(ws_d, d_headers, detail,
                     work_date=work_date, snapshot_at=snap.snapshot_at,
                     executed_at=now, title=TAB_DETAIL,
                     colour_col="Task Given By 9am?")

    trace = snap.task_rows()
    tr_headers = list(trace[0]) if trace else []
    ws = wb.create_sheet(TAB_TRACE,
                         wb.sheetnames.index(TAB_DETAIL) + 1)
    write_values_tab(ws, tr_headers, trace,
                     work_date=work_date, snapshot_at=snap.snapshot_at,
                     executed_at=now, title=TAB_TRACE)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(args.out)
    base.unlink(missing_ok=True)

    print(f"built {args.out}")
    print(f"tabs  {len(wb.sheetnames)}: {wb.sheetnames}")
    print()
    print(f"work date {work_date}, cutoff {snap.snapshot_at}")
    print(f"{len(summary)} employee rows, {len(trace)} real task rows")
    print(f"counts {snap.counts()}")
    verified = sum(1 for r in snap.results
                   if r.assignment_verification == af.VERIFIED)
    print(f"assignment counts verified for {verified} of "
          f"{len(snap.results)} employees")
    print(f"totals {snap.totals()}")
    print()
    print("The Central Task Queue is deliberately EMPTY: these 93 tasks "
          "already live in person_board_post and on the employees' own "
          "sheets. Copying them in would create a second queue.")
    print("Nothing was written to Google, the database or any sheet.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
