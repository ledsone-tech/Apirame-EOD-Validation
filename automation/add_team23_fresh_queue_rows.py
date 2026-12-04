"""Add TMP-23-0006 and TMP-23-0007 to the Team 23 Central Task Queue, by
copying the approved content of TMP-23-0004/0005 verbatim.

    python automation/add_team23_fresh_queue_rows.py           # dry run
    python automation/add_team23_fresh_queue_rows.py --live    # write

WHY NEW ROWS AND NOT A RETRY.

`TMP-23-0004` and `TMP-23-0005` were submitted at 10:01 and 10:03 on
2026-12-04 carrying an `[Listing content]` prefix that the Prime
provenance gate correctly refused:

    HELD_BY_PRIME_GATE (trigger): listing content not from channel_listing

Their posts `BP-712902` / `BP-712903` are closed, and their queue rows
read `SUPERSEDED`. Re-running them cannot deliver anything: the
idempotency key `source_ref = TEAM23-QUEUE-<TMP id>` would find those
held posts and `task_delivery.existing_submission` would recover the
references instead of submitting. Fresh Task IDs are the only route, and
the approval of 2026-12-04 asked for exactly these two.

WHAT IS COPIED AND WHAT IS NOT.

Every cell is copied from the source row by reading it, never retyped, so
the long Instructions, Deliverable and Acceptance Criteria - including
their embedded newlines and the ten eBay IDs - are byte-identical to the
content already approved. Three columns differ:

* `Task ID`          -> the new id
* `BP Ref (Phase 2)` -> blank, because no post exists yet
* `Sync Status`      -> blank, NOT `PENDING_SYNC`

The last one is deliberate. A blank Sync Status makes the publisher's own
intake validate the row and promote it (`SET_PENDING_SYNC`), so the twelve
required fields are checked by the machine rather than asserted by me.
Writing `PENDING_SYNC` directly would skip that check on a row I had just
created. The cost is that the first live pass promotes and a second one
submits.

`Required Fields` and `Missing` (columns 15 and 16) are empty on the
source rows - no formula to carry - so they are left empty here too. The
schedules check the twelve fields in Python rather than trusting those
cells, so this does not affect eligibility.

REFUSALS. It will not write if either new Task ID already appears
anywhere on the tab, if the target rows are not empty, or if a source row
is not the expected Task ID. Nothing is ever overwritten.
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

C_TASK_ID, C_BP_REF, C_SYNC = 1, 2, 14             # 1-based

#: (source Task ID, new Task ID, who it is for - checked, not written)
PAIRS = (("TMP-23-0004", "TMP-23-0006", "Dilani"),
         ("TMP-23-0005", "TMP-23-0007", "Theepana"))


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
                      "team23_delivery.json").read_text(encoding="utf-8")
                     )["spreadsheet_id"]
    ws = gc.authorize().open_by_key(sid).worksheet(TAB)
    vals = ws.get_all_values()

    ids_on_tab = {str(r[0]).strip() for r in vals[HEADER_ROW:] if r}
    rows_by_id = {str(r[0]).strip(): (i, r)
                  for i, r in enumerate(vals, start=1) if r and str(r[0]).strip()}

    for _, new_id, _ in PAIRS:
        if new_id in ids_on_tab:
            print(f"REFUSED: {new_id} already exists on the tab.")
            return 1

    last = max(i for i, r in enumerate(vals, start=1)
               if any(str(c).strip() for c in r))
    print(f"tab    {TAB}  ({len(vals)} value rows, last populated {last})")
    print(f"mode   {'LIVE' if args.live else 'DRY RUN'}\n")

    payload = []
    for offset, (src_id, new_id, who) in enumerate(PAIRS):
        if src_id not in rows_by_id:
            print(f"REFUSED: source row {src_id} not found.")
            return 1
        src_i, src = rows_by_id[src_id]
        row = list(src[:N_COLS]) + [""] * max(0, N_COLS - len(src))
        if str(row[2]).strip() != who:
            print(f"REFUSED: {src_id} is assigned to "
                  f"{row[2]!r}, expected {who!r}.")
            return 1
        row[C_TASK_ID - 1] = new_id
        row[C_BP_REF - 1] = ""
        row[C_SYNC - 1] = ""
        target = last + 1 + offset
        if any(str(c).strip() for c in (vals[target - 1] if target <= len(vals) else [])):
            print(f"REFUSED: target row {target} is not empty.")
            return 1
        payload.append((target, row))
        print(f"  {new_id}  <- copy of {src_id} (row {src_i}) -> row {target}")
        print(f"     assigned to   {row[2]}   publisher {row[3]}")
        print(f"     title         {row[4][:66]}")
        print(f"     instructions  {len(row[5])} chars, "
              f"{row[5].count('16')} id-like tokens")
        print(f"     dates         assigned {row[9]}  deadline {row[10]}")
        print(f"     objective     {row[16]} / {row[18]}")
        print(f"     BP Ref        {row[1]!r}   Sync Status {row[13]!r}")

    if not args.live:
        print("\nDRY RUN: nothing was sent to Google.")
        return 0

    first = payload[0][0]
    rng = f"A{first}:{a1(N_COLS)}{payload[-1][0]}"
    ws.update(rng, [r for _, r in payload], value_input_option="RAW")
    print(f"\nWROTE {rng}")

    back = ws.get(rng)
    ok = True
    for (target, row), got in zip(payload, back):
        got = list(got) + [""] * max(0, N_COLS - len(got))
        same = all(str(a) == str(b) for a, b in zip(row, got))
        print(f"  read back row {target}: Task ID {got[0]!r} "
              f"Sync {got[13]!r}  identical={same}")
        ok = ok and same and got[0] == row[0]
    print("\ndone" if ok else "\nFAILED read-back")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
