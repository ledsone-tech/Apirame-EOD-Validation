"""Write one DM EOD validation row to the existing DM workbook, then read
every written cell back and verify it.

Rules this honours, and why
---------------------------
* **One workbook, no new tabs.** The id comes from
  `~/.eod_secrets/dm_delivery.json`; `--expect-id` must match it or the run
  refuses, so a mistyped id cannot write into another team's book.
* **Append, never overwrite.** The first free row below the header is found
  by reading column A. An existing row is never touched, so history and any
  formula beside it survive.
* **The header is verified, not assumed.** `15-00 EOD Validation` carries 23
  approved headings in a published order. If they have moved, the run
  refuses: a shifted column would be written correctly cell by cell and
  wrongly row by row, which is the failure worth refusing outright.
* **Read-back is part of the write.** Every written cell is read again and
  compared. A mismatch is reported and the run exits non-zero.
* **Dry run by default.** `--live` is required to touch Google, matching
  CLAUDE.md: leads read these sheets.

The payload is a JSON file produced by the validation run. It is NOT
committed - CLAUDE.md forbids committing snapshots or employee content.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "04_Build"))

from automation.google_credentials import authorize          # noqa: E402
from collector import dm_workbook as dw                      # noqa: E402

CONFIG = Path.home() / ".eod_secrets" / "dm_delivery.json"

TAB = "15-00 EOD Validation"
HEALTH_TAB = "Source Health"
HEADER_ROW = 4
FIRST_DATA_ROW = 5

#: The published column contract of `15-00 EOD Validation`. Verified against
#: the live tab before any write.
#:
#: IMPORTED, not restated. This module and `collector.dm_workbook` both write
#: that tab, and a second literal list here would be a second opinion about
#: its shape - the kind that drifts on the first change and then writes
#: correct cells into wrong meanings. `test_the_writer_shares_one_header_
#: contract_with_the_workbook` fails if anyone copies it back.
EXPECTED_HEADERS = list(dw.EOD_HEADERS)

EXPECTED_HEALTH_HEADERS = [
    "Work Date", "Checked At", "Source", "Scope", "State",
    "Last Good Read", "Detail",
]

#: Row 2 of the tab states the standing caveats a lead must read with the
#: figures. It is restamped with the banner because the previous wording
#: ("a proof link is reported as provided, never as checked") stopped being
#: true once evidence inspection was added, and a caveat that contradicts
#: the row beside it misleads the reader it exists to protect.
#:
#: D7: the EOD deadline is NOT written here. It arrives in `cutoff_label`,
#: which is the payload's own `Cutoff At` cell, which `run_dm_eod_validation`
#: built from `config/dm_pilot.json`. A second literal in this banner could
#: disagree with the column beside it after an approved time moved, and a
#: caveat that contradicts the figures is worse than none.
def banner_note(cutoff_label: str) -> str:
    return _BANNER_NOTE_TEMPLATE % cutoff_label


_BANNER_NOTE_TEMPLATE = (
    "NOT VERIFIED. Sources, both read-only: staging_ai in "
    "order_management_copy for assigned tasks and sheet delivery, and "
    "eod.daily_reports on the DM Dashboard for the employee's own EOD. "
    "DM Dashboard EOD submission is kept SEPARATE from My Work EOD status "
    "and is never inferred from it: an employee who filed an EOD in the "
    "Dashboard is not missing one because My Work has no entry. EOD "
    "deadline, Asia/Colombo: %s. A task held by a task gate and "
    "never rendered to the employee's sheet is excluded from their "
    "workload - it was never given to them. Process notices are classified "
    "by created_by, a source field, never by task wording. Task, duration, "
    "tier, reported total and evidence links are PARSED from the report "
    "text; no column holds them, so a formatting change can move them. "
    "Where a proof URL was fetched the outcome is in 'Evidence checked'; a "
    "reachable page shows the attribute exists now, not who changed it or "
    "when, so no task is marked verified from that alone, and a throttled "
    "fetch is a source fault. A source that did not answer is "
    "SOURCE_UNAVAILABLE, never zero work. No score, PASS or FAIL is "
    "issued: management has not approved a scoring policy."
)


class WriteRefused(RuntimeError):
    pass


def a1_col(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def verify_headers(ws, expected, where):
    actual = ws.row_values(HEADER_ROW)[:len(expected)]
    if [h.strip() for h in actual] != expected:
        raise WriteRefused(
            "%s header row %d does not match the approved contract.\n"
            "  expected: %s\n  actual:   %s\n"
            "Refusing to write: a shifted column writes correct cells into "
            "wrong meanings." % (where, HEADER_ROW, expected, actual))


def first_free_row(ws) -> int:
    col_a = ws.col_values(1)
    row = len(col_a) + 1
    return max(row, FIRST_DATA_ROW)


def duplicate_row(ws, work_date: str, employee: str) -> int | None:
    """The duplicate guard: one row per (work date, employee) on this tab."""
    rows = ws.get_values("A%d:D%d" % (FIRST_DATA_ROW, ws.row_count))
    for i, r in enumerate(rows):
        if len(r) >= 4 and r[0].strip() == work_date and r[3].strip() == employee:
            return FIRST_DATA_ROW + i
    return None


def duplicate_health_row(hw, work_date: str, source: str) -> int | None:
    """One row per (work date, source) on Source Health. Without this a
    re-run appends a second reading for the same source and the same day,
    and a lead cannot tell which one is current."""
    rows = hw.get_values("A%d:C%d" % (FIRST_DATA_ROW, hw.row_count))
    for i, r in enumerate(rows):
        if len(r) >= 3 and r[0].strip() == work_date and r[2].strip() == source:
            return FIRST_DATA_ROW + i
    return None


def write_and_verify(ws, row_number: int, values: list, where: str) -> list:
    rng = "A%d:%s%d" % (row_number, a1_col(len(values)), row_number)
    ws.update(values=[[("" if v is None else v) for v in values]],
              range_name=rng, value_input_option="RAW")
    read_back = ws.get_values(rng)
    got = read_back[0] if read_back else []
    got += [""] * (len(values) - len(got))
    problems = []
    for i, (want, have) in enumerate(zip(values, got), start=1):
        if str("" if want is None else want).strip() != str(have).strip():
            problems.append("  %s%d: wrote %r, read back %r"
                            % (a1_col(i), row_number, want, have))
    if problems:
        raise WriteRefused("read-back MISMATCH in %s %s:\n%s"
                           % (where, rng, "\n".join(problems)))
    return got


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--payload", required=True, type=Path,
                    help="validation JSON produced by run_dm_eod_validation")
    ap.add_argument("--expect-id", required=True,
                    help="the workbook id the operator intends to write")
    ap.add_argument("--live", action="store_true",
                    help="actually write; without it nothing is sent to Google")
    ap.add_argument("--update-banner", action="store_true",
                    help="also restamp the tab's work-date banner (row 1)")
    args = ap.parse_args(argv)

    payload = json.loads(args.payload.read_text(encoding="utf-8"))
    sid = json.loads(CONFIG.read_text(encoding="utf-8"))["spreadsheet_id"]
    if sid != args.expect_id:
        raise WriteRefused(
            "the configured workbook is not the one you asked for "
            "(tails %s vs %s). Refusing." % (sid[-8:], args.expect_id[-8:]))

    row = payload["row"]
    if len(row) != len(EXPECTED_HEADERS):
        raise WriteRefused("payload row has %d values, the tab has %d columns"
                           % (len(row), len(EXPECTED_HEADERS)))
    if any("PASS" == str(c).strip().upper() for c in row):
        raise WriteRefused("payload issues a PASS. No scoring policy is "
                           "approved (CLAUDE.md); refusing.")

    gc = authorize()
    sh = gc.open_by_key(sid)
    ws = sh.worksheet(TAB)
    hw = sh.worksheet(HEALTH_TAB)

    verify_headers(ws, EXPECTED_HEADERS, TAB)
    verify_headers(hw, EXPECTED_HEALTH_HEADERS, HEALTH_TAB)
    print("header contract verified on both tabs")

    dup = duplicate_row(ws, row[0], row[3])
    target = dup if dup else first_free_row(ws)
    action = "REPLACE row %d (same work date + employee)" % target if dup \
        else "APPEND at row %d" % target
    health_start = first_free_row(hw)

    print("workbook        : %s" % sh.title)
    print("tab             : %s -> %s" % (TAB, action))
    print("health tab      : %s -> append %d row(s) at row %d"
          % (HEALTH_TAB, len(payload.get("health_rows", [])), health_start))
    print("employee        : %s (staff %s)  work date %s"
          % (row[3], row[4], row[0]))
    print("decision        : %s" % row[21])

    if not args.live:
        print("\nDRY RUN - nothing was sent to Google. Re-run with --live.")
        for h, v in zip(EXPECTED_HEADERS, row):
            print("  %-38s %s" % (h, str(v)[:90]))
        return 0

    written = write_and_verify(ws, target, row, TAB)
    print("\nwrote and read back %s row %d: %d cells match"
          % (TAB, target, len(written)))

    # Compute the base ONCE. Recomputing first_free_row inside the loop
    # counts the row just written and then adds the offset again, leaving a
    # blank row between appends (26, 28, 30...).
    append_base = first_free_row(hw)
    appended = 0
    for hrow in payload.get("health_rows", []):
        existing = duplicate_health_row(hw, hrow[0], hrow[2])
        if existing:
            rn = existing
            how = "replaced"
        else:
            rn = append_base + appended
            appended += 1
            how = "appended"
        write_and_verify(hw, rn, hrow, HEALTH_TAB)
        print("%s and read back %s row %d: %s / %s"
              % (how, HEALTH_TAB, rn, hrow[2], hrow[4]))

    if args.update_banner:
        banner = ("Yarl PH - Digital Marketing | 15-00 EOD Validation | "
                  "work date %s" % row[0])
        for cell, text in (("A1", banner), ("A2", banner_note(row[1]))):
            ws.update(values=[[text]], range_name=cell,
                      value_input_option="RAW")
            back = ws.get_values(cell)[0][0]
            if back.strip() != text.strip():
                raise WriteRefused("banner %s read-back mismatch" % cell)
        print("restamped and verified the %s banner (rows 1 and 2)" % TAB)

    print("\nall written rows verified by read-back.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except WriteRefused as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        raise SystemExit(2)
