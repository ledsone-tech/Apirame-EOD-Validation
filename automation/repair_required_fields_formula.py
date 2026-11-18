"""Rewrite the live queue tab's required-field formulas so they check all of
them. P2.

    python automation/repair_required_fields_formula.py --sheet-id <id>
    python automation/repair_required_fields_formula.py --sheet-id <id> --apply

The defect this repairs: `automation/add_gate_columns.py` appended
`Objective`, `Objective How` and `Value GBP/week` to the right-hand end of
the `Central Task Queue` header row - deliberately, so that no existing
formula shifted - and nothing then widened the two formula columns to cover
them. The result was a validation column that answered confidently and
wrongly: row 6 of the live tab read `INCOMPLETE: title, deliverable,
acceptance criteria` when six required fields were in fact empty, and row 5
read `OK` with `Value GBP/week` blank, which the Prime gate would hold.

What this does, and only this:

  * reads the header row and derives every column letter from it, so the
    repair fits the tab's real layout rather than a remembered one;
  * refuses outright if a required column is not on the tab - a formula
    that cannot check a field must not claim to;
  * rewrites the `Required Fields` and `Missing` cells of the data rows
    that already carry those formulas, in one batch, from
    `collector.queue_validation`;
  * reads them back and prints the verdict each row now shows.

It writes two formula columns. It never touches a task's own fields, never
issues a Task ID, never submits anything and never touches an employee's My
Work sheet. Re-running it is safe: the formulas it writes are the formulas
it would write again.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import queue_validation as qv      # noqa: E402

WORKSHEET = "Central Task Queue"
TASK_ID = "Task ID"


def find_header_row(values: list[list[str]]) -> int:
    """0-based index of the header row, found by the Task ID header."""
    for i, row in enumerate(values[:12]):
        if any(str(c).strip() == TASK_ID for c in row):
            return i
    raise SystemExit(f"no {TASK_ID!r} header found on {WORKSHEET!r}; refusing "
                     f"to guess where the columns are")


def rows_to_repair(formulas: list[list[str]], first_data_row: int,
                   result_i: int, missing_i: int) -> list[int]:
    """The data rows that already carry both formulas.

    Only those: writing a formula into a row that never had one would
    extend the validated range, which is a change to the sheet's shape
    rather than a repair of its logic.
    """
    out = []
    for offset, row in enumerate(formulas):
        def cell(i):
            return str(row[i]) if i < len(row) else ""
        if cell(result_i).startswith("=") and cell(missing_i).startswith("="):
            out.append(first_data_row + offset)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--sheet-id", default=os.environ.get("EOD_TEAM18_SHEET_ID"))
    ap.add_argument("--apply", action="store_true",
                    help="write the formulas; without it, dry run")
    args = ap.parse_args(argv)

    if not args.sheet_id:
        print("BLOCKED: pass --sheet-id or set EOD_TEAM18_SHEET_ID")
        return 2

    import google_credentials as gcred

    client = gcred.authorize(gcred.credential_path())
    book = client.open_by_key(args.sheet_id)
    ws = book.worksheet(WORKSHEET)

    values = ws.get_all_values()
    hdr_i = find_header_row(values)
    headers = [str(c).strip() for c in values[hdr_i]]
    first_data_row = hdr_i + 2                      # 1-based sheet row

    col = qv.letters(headers)
    absent = [h for h in (*qv.REQUIRED_HEADERS, qv.RESULT_COLUMN,
                          qv.MISSING_COLUMN) if h not in col]
    if absent:
        print(f"BLOCKED: the tab has no column(s) {absent}. A formula that "
              f"cannot check a required field must not report on it.")
        return 3

    result_i = headers.index(qv.RESULT_COLUMN)
    missing_i = headers.index(qv.MISSING_COLUMN)
    formulas = ws.get(
        f"A{first_data_row}:"
        f"{qv.column_letter(len(headers))}{ws.row_count}",
        value_render_option="FORMULA")
    targets = rows_to_repair(formulas, first_data_row, result_i, missing_i)

    print("=" * 72)
    print(f" REPAIR REQUIRED-FIELD FORMULAS - "
          f"{'APPLY' if args.apply else 'DRY RUN'}")
    print("=" * 72)
    print(f"workbook        : {book.title}")
    print(f"tab             : {WORKSHEET}")
    print(f"header row      : sheet row {hdr_i + 1}")
    print(f"formula rows    : {len(targets)}"
          + (f"  ({targets[0]}-{targets[-1]})" if targets else ""))
    print(f"required fields : {len(qv.REQUIRED)}")
    for h, label in qv.REQUIRED:
        gate = "  <- Prime gate, was NOT checked" if h in qv.GATE_FIELDS \
            else ""
        print(f"    {col[h]:>2}  {h:<22} {label}{gate}")

    if not targets:
        print("\nNothing to repair: no data row carries both formulas.")
        return 0

    sample = targets[0]
    print(f"\nnew {qv.RESULT_COLUMN!r} (row {sample}):")
    print(f"  {qv.result_formula(headers, sample)}")
    print(f"new {qv.MISSING_COLUMN!r} (row {sample}):")
    print(f"  {qv.missing_formula(headers, sample)}")

    if not args.apply:
        print("\nDRY RUN: nothing was changed. Re-run with --apply.")
        return 0

    updates = []
    for r in targets:
        updates.append({"range": f"{col[qv.RESULT_COLUMN]}{r}",
                        "values": [[qv.result_formula(headers, r)]]})
        updates.append({"range": f"{col[qv.MISSING_COLUMN]}{r}",
                        "values": [[qv.missing_formula(headers, r)]]})
    ws.batch_update(updates, value_input_option="USER_ENTERED")
    print(f"\nwrote {len(updates)} cells "
          f"({len(targets)} rows x 2 columns)")

    # Read back. A formula is only repaired if the sheet now holds it and
    # the value it produces can be seen.
    after_f = ws.get(f"{col[qv.RESULT_COLUMN]}{targets[0]}:"
                     f"{col[qv.MISSING_COLUMN]}{targets[-1]}",
                     value_render_option="FORMULA")
    after_v = ws.get(f"{col[qv.RESULT_COLUMN]}{targets[0]}:"
                     f"{col[qv.MISSING_COLUMN]}{targets[-1]}")
    bad = 0
    for offset, r in enumerate(targets):
        want = qv.result_formula(headers, r)
        got = (str(after_f[offset][0]) if offset < len(after_f)
               and after_f[offset] else "")
        if got != want:
            bad += 1
            if bad <= 5:
                print(f"  row {r}: READ BACK MISMATCH\n    want {want}"
                      f"\n    got  {got}")
    print("\nREAD BACK")
    print(f"  rows checked        : {len(targets)}")
    print(f"  formula mismatches  : {bad}")
    shown = 0
    for offset, r in enumerate(targets):
        row = after_v[offset] if offset < len(after_v) else []
        verdict = str(row[0]) if row else ""
        detail = str(row[1]) if len(row) > 1 else ""
        if not verdict and not detail:
            continue
        shown += 1
        if shown <= 10:
            print(f"  row {r:<4} {verdict:<12} {detail[:90]}")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
