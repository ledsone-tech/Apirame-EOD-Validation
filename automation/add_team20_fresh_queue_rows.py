"""Fresh Team 20 queue rows for the three held ACOS tasks.

    python automation/add_team20_fresh_queue_rows.py          # dry run
    python automation/add_team20_fresh_queue_rows.py --live   # write

WHY NEW ROWS. `TMP-20-0004/0005/0006` reached `fn_task_submit` and were
closed on arrival (`BP-715107/715105/715106`, Q5 wrong team), so their
`source_ref`s - `TEAM20-QUEUE-TMP-20-000{4,5,6}` - are permanently spent.
`task_delivery.existing_submission` finds those closed posts and will
never submit against them again. A new Task ID is the only way, and the
old rows stay exactly as they are as the record of what happened.

WHAT CHANGES, AND WHAT MUST NOT. Every cell is COPIED from the source row
by reading it, never retyped, so Instructions, Deliverable, Acceptance
Criteria, Objective and Objective How stay byte-identical to the content
Renuha approved. Four cells differ:

    Task ID         the new id
    BP Ref          blank - the publisher writes it back
    Sync Status     blank - queue_intake must validate and promote the row
                    itself (SET_PENDING_SYNC). Writing PENDING_SYNC here
                    would skip the twelve-field check on a row I had just
                    written, which is the check that catches my own typo.
    Deadline        2026-07-12 -> the new date. The old one is 145 days
                    past, and Q18 holds a task that arrives after its own
                    deadline - it would fail again for a second reason.

Assigned Date is set to today, matching TMP-20-0001/0002/0003, which were
issued and delivered the same way on 2026-12-04.

WHY Q5 NOW PASSES. Not because anything was disguised: the titles still
say ACOS and the rule still matches them. `task_kind_rule` kind PPC now
allows Portfolio Holders, on Apirame's written approval of 2026-12-04
("Approval 1 - PPC Rule Change"), applied by
`automation/apply_ppc_rule_approval.py`, which records the approval and
prints its own rollback. No department was changed and no override was
written.

It refuses if any new id already exists anywhere on the tab, if a target
row is not empty, if a source row's assignee is not the expected person,
or if a source row is not where it is expected.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import google_credentials as gc                     # noqa: E402

TAB = "Central Task Queue"
HEADER_ROW = 4
N_COLS = 20

C_TASK_ID, C_BP_REF, C_ASSIGNED, C_DEADLINE, C_SYNC = 1, 2, 10, 11, 14

NEW_DEADLINE = "2026-12-09"
NEW_ASSIGNED = "2026-12-04"

#: (source Task ID, new Task ID, who it is for - checked, never written)
PAIRS = (("TMP-20-0004", "TMP-20-0007", "Vaishnavi"),
         ("TMP-20-0005", "TMP-20-0008", "Tharshana"),
         ("TMP-20-0006", "TMP-20-0009", "Shanthini"))


def a1(col: int) -> str:
    out, n = "", col
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(ord("A") + rem) + out
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--live", action="store_true")
    args = ap.parse_args(argv)

    sid = json.loads((pathlib.Path.home() / ".eod_secrets" /
                      "team20_delivery.json").read_text(encoding="utf-8")
                     )["spreadsheet_id"]
    ws = gc.authorize().open_by_key(sid).worksheet(TAB)
    vals = ws.get_all_values()

    ids_on_tab = {str(r[0]).strip() for r in vals[HEADER_ROW:] if r}
    rows_by_id = {str(r[0]).strip(): (i, r)
                  for i, r in enumerate(vals, start=1)
                  if i > HEADER_ROW and r and str(r[0]).strip()}
    last = max((i for i, r in enumerate(vals, start=1)
                if any(str(c).strip() for c in r)), default=HEADER_ROW)
    print(f"tab    {TAB}  ({len(vals)} value rows, last populated {last})")
    print(f"header row {HEADER_ROW}; new rows start at {last + 1}\n")

    payload = []
    for n, (src_id, new_id, who) in enumerate(PAIRS):
        if new_id in ids_on_tab:
            print(f"REFUSED: {new_id} is already on the tab.")
            return 2
        if src_id not in rows_by_id:
            print(f"REFUSED: source row {src_id} not found.")
            return 2
        src_i, src = rows_by_id[src_id]
        row = list(src[:N_COLS]) + [""] * max(0, N_COLS - len(src))
        if str(row[2]).strip() != who:
            print(f"REFUSED: {src_id} is assigned to {row[2]!r}, "
                  f"expected {who!r}.")
            return 2

        old_deadline = row[C_DEADLINE - 1]
        row[C_TASK_ID - 1] = new_id
        row[C_BP_REF - 1] = ""
        row[C_SYNC - 1] = ""
        row[C_ASSIGNED - 1] = NEW_ASSIGNED
        row[C_DEADLINE - 1] = NEW_DEADLINE

        target = last + 1 + n
        if any(str(c).strip() for c in (vals[target - 1] if target <= len(vals) else [])):
            print(f"REFUSED: target row {target} is not empty.")
            return 2
        payload.append((target, row))
        print(f"  {new_id}  <- copy of {src_id} (row {src_i}) -> row {target}")
        print(f"     assigned to   {row[2]}   publisher {row[3]}")
        print(f"     title         {row[4][:64]}")
        print(f"     instructions  {len(row[5])} chars   "
              f"deliverable {len(row[6])}   acceptance {len(row[7])}")
        print(f"     deadline      {old_deadline} -> {row[C_DEADLINE-1]}  "
              f"(assigned {row[C_ASSIGNED-1]})")
        print(f"     objective     {row[16]}")
        print(f"     BP Ref {row[1]!r}   Sync Status {row[C_SYNC-1]!r}")

    if not args.live:
        print("\nDRY RUN: nothing written. Re-run with --live.")
        return 0

    for target, row in payload:
        ws.update(f"A{target}:{a1(N_COLS)}{target}", [row],
                  value_input_option="USER_ENTERED")
    print(f"\nwrote {len(payload)} row(s). Reading them back:")

    back = ws.get(f"A{payload[0][0]}:{a1(N_COLS)}{payload[-1][0]}")
    ok = True
    for (target, row), got in zip(payload, back):
        got = list(got) + [""] * max(0, N_COLS - len(got))
        same = all(str(a) == str(b) for a, b in zip(row, got))
        print(f"  row {target}: Task ID {got[0]!r}  deadline {got[C_DEADLINE-1]!r}"
              f"  sync {got[C_SYNC-1]!r}  identical={same}")
        ok = ok and same and got[0] == row[0]
    print("\nREAD BACK OK" if ok else "\nREAD BACK MISMATCH - investigate")
    return 0 if ok else 5


if __name__ == "__main__":
    raise SystemExit(main())
