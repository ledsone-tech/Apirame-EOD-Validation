"""Controlled task-addition and validation test against a team's LIVE queue.

    python 06_QA/verify_team_queue_roundtrip.py --team team19            # dry run
    python 06_QA/verify_team_queue_roundtrip.py --team team19 --live     # writes

Adds two test rows to the team's `Central Task Queue`, reads them back,
judges them with the same Python rules the Apps Script mirrors, then
**deletes them** and checks the tab is the width and length it started.

What this does and does not prove
---------------------------------
It proves the data path: the tab accepts a row, the row reads back
unchanged, and `collector.queue_validation` + `collector.queue_rules`
reach the verdict they should on a good row and on a deliberately broken
one.

It does **not** exercise the installed Apps Script. A Sheets **API**
write does not fire `onEdit`, and no API can fire `onOpen` or click a
menu item - simple triggers only run on a real edit in a browser. So the
Apps Script side of validation is tested two other ways:

* `06_QA/tests/gs/test_team_queue_validation_gs.js` loads each team's
  real generated files into a sandbox and runs them (96 checks).
* `06_QA/tests/test_queue_rules_gs_parity.py` fails if `QV_RULES` and
  `collector.queue_rules` ever disagree.

A human clicking `Task Queue -> Validate Selected Task` once, with an
`onOpen` execution visible afterwards in
`automation/inspect_apps_script.py --processes`, is the only thing that
closes that last gap. It is listed as a remaining step, not claimed here.

Safety
------
* Dry run is the default. `--live` is the only flag that writes.
* It **refuses a tab that already has data rows** unless `--force`, so it
  cannot disturb a real queue. Teams 19/22/23 are templates with 0 rows.
* The test rows use Task ID `TMP-<n>-9901` / `-9902`, far above any
  issued sequence, and are deleted in a `finally` block.
* If deletion fails it says so loudly and names the rows, because a
  leftover test row in a lead's queue is worse than a failed test.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))
sys.path.insert(0, str(ROOT / "04_Build"))

import google_credentials as gcred            # noqa: E402
from collector import queue_rules as qr       # noqa: E402
from collector import queue_validation as qv  # noqa: E402
from collector import task_id_namespace as tin  # noqa: E402

TAB = "Central Task Queue"
HEADER_ROW = 4
FIRST_DATA_ROW = 5

#: The 19 live columns, in order, as `fake_sheet.js` records them.
COLUMNS = [
    'Task ID', 'BP Ref (Phase 2)', 'Assigned To', 'Publisher', 'Task Title',
    'Instructions', 'Deliverable', 'Acceptance Criteria', 'Priority',
    'Assignment Date', 'Deadline', 'Current Status', 'Created At',
    'Sync Status', 'Required Fields', 'Missing',
    'Objective', 'Objective How', 'Value £/week',
]


def _row(prefix: str, seq: str, *, broken: bool) -> list[str]:
    """A complete row, or one broken in two specific ways.

    Broken deliberately in the two shapes that matter and that a
    presence-only check would miss: an objective that is a well-formed
    value and not an allowed one, and a deadline before the assignment
    date. `Objective = OBJ-9` is the BP-294275 shape - it reads OK on the
    tab, reaches fn_task_submit and is closed instantly by MD-094 Q19.
    """
    return [
        f"{prefix}{seq}",                      # Task ID
        "",                                     # BP Ref - never typed
        "Member One", "Publisher One",
        "QA round-trip test row - safe to delete",
        "Automated check from 06_QA/verify_team_queue_roundtrip.py. "
        "This row is deleted by the same run that created it.",
        "Nothing. This is a test row.",
        "The row is removed and the tab is unchanged.",
        "\U0001f7e2 LATER",
        "2026-11-28" if not broken else "2026-11-28",
        "2026-11-29" if not broken else "2026-11-27",   # deadline < assigned
        "ASSIGNED", "", "", "", "",
        "OBJ-2" if not broken else "OBJ-9",
        "A test row, so the stated value is nil.",
        "NOT_MEASURED",
    ]


def _judge(cells: dict) -> tuple[str, list[str]]:
    """`collector.queue_rules` is the authority; this only formats it.

    `verdict` covers both layers - presence first, because the value of
    an empty cell cannot be judged - and is the same function the Apps
    Script's `QV_RULES` mirrors, with
    `test_queue_rules_gs_parity.py` failing if they ever disagree. So
    nothing is re-implemented here.
    """
    problems = qr.check(cells)
    blocking = qr.blocking(problems)
    return qr.verdict(cells), [
        f"{p.field}/{p.rule}" for p in blocking
    ]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--team", required=True,
                    choices=["team19", "team22", "team23"],
                    help="team18 is excluded: it is the production queue")
    ap.add_argument("--live", action="store_true", help="actually write")
    ap.add_argument("--force", action="store_true",
                    help="proceed even if the tab already has data rows")
    args = ap.parse_args(argv)

    ns = tin.namespace(args.team, reload=True)
    sid = json.loads(
        (Path.home() / ".eod_secrets"
         / f"{args.team}_delivery.json").read_text(encoding="utf-8")
    )["spreadsheet_id"]

    print(f"team          : {args.team}  (namespace {ns.prefix}, "
          f"{ns.issuing})")
    print(f"tab           : {TAB}")

    client = gcred.authorize(gcred.credential_path())
    sheet = client.open_by_key(sid).worksheet(TAB)

    values = sheet.get_all_values()
    existing = [r for r in values[FIRST_DATA_ROW - 1:]
                if any(str(c).strip() for c in r)]
    print(f"rows before   : {len(existing)}")

    if existing and not args.force:
        print(f"\nREFUSING: the tab already has {len(existing)} data "
              f"row(s). This test appends and deletes rows, and will not "
              f"do that to a queue somebody is using. Pass --force only "
              f"if you are certain.")
        return 2

    header = values[HEADER_ROW - 1] if len(values) >= HEADER_ROW else []
    if header[:len(COLUMNS)] != COLUMNS:
        print("\nHEADER MISMATCH - the tab is not the shape this test "
              "knows. Refusing.")
        for i, (got, want) in enumerate(zip(header, COLUMNS), start=1):
            if got != want:
                print(f"  col {i}: got {got!r}, want {want!r}")
        return 2
    print(f"header        : all {len(COLUMNS)} columns match")

    good = _row(ns.prefix, "9901", broken=False)
    bad = _row(ns.prefix, "9902", broken=True)

    gc_ = dict(zip(COLUMNS, good))
    bc_ = dict(zip(COLUMNS, bad))
    gv, gp = _judge(gc_)
    bv, bp = _judge(bc_)

    print(f"\njudged LOCALLY, before any write:")
    print(f"  {ns.prefix}9901 (complete) -> {gv}  {gp or ''}")
    print(f"  {ns.prefix}9902 (broken)   -> {bv}  {bp or ''}")

    if gv != "READY_TO_PUBLISH":
        print("\nFAIL: the complete row was not judged ready. The test "
              "fixture or the rules changed; not writing anything.")
        return 1
    if bv == "READY_TO_PUBLISH":
        print("\nFAIL: the BROKEN row was judged ready. That is the "
              "BP-294275 shape passing a gate; not writing anything.")
        return 1
    print("  both verdicts are correct")

    if not args.live:
        print("\nDRY RUN. Nothing was written to Google. Re-run with "
              "--live to do the append/read-back/delete cycle.")
        return 0

    first = FIRST_DATA_ROW + len(existing)
    wrote = False
    try:
        sheet.update(f"A{first}:S{first + 1}", [good, bad],
                     value_input_option="USER_ENTERED")
        wrote = True
        print(f"\nappended rows {first} and {first + 1}")

        back = sheet.get(f"A{first}:S{first + 1}")
        ok = True
        for label, sent, got in (("9901", good, back[0]),
                                 ("9902", bad, back[1])):
            # Columns 15/16 are the sheet's own formulas and 2/13/14 are
            # left blank on purpose, so only what we typed is compared.
            for idx in (0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 16, 17, 18):
                if str(sent[idx]).strip() != str(got[idx]).strip():
                    print(f"  READ-BACK MISMATCH {label} col {idx + 1}: "
                          f"sent {sent[idx]!r}, got {got[idx]!r}")
                    ok = False
        print("  read-back: " + ("every typed cell matches"
                                 if ok else "MISMATCHES above"))
        if not ok:
            return 1
    finally:
        if wrote:
            try:
                sheet.batch_clear([f"A{first}:S{first + 1}"])
                after = [r for r in sheet.get_all_values()[FIRST_DATA_ROW - 1:]
                         if any(str(c).strip() for c in r)]
                print(f"cleaned up    : rows {first}-{first + 1} cleared; "
                      f"rows now {len(after)} (was {len(existing)})")
                if len(after) != len(existing):
                    print("  WARNING: row count did not return to its "
                          "starting value. CHECK THE TAB BY HAND.")
                    return 1
            except Exception as exc:                      # noqa: BLE001
                print(f"\n*** CLEANUP FAILED: {exc}")
                print(f"*** DELETE ROWS {first} AND {first + 1} OF "
                      f"'{TAB}' BY HAND. They are the two "
                      f"{ns.prefix}990x test rows.")
                return 1

    print("\nPASS. Task addition, read-back, validation of a good and a "
          "broken row, and cleanup all succeeded.")
    print("NOT covered: the installed Apps Script. An API write does not "
          "fire onEdit, so a human must click Task Queue -> Validate "
          "Selected Task once.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
