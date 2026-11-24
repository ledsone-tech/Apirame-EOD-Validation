"""Mirror today's already-assigned tasks onto the Central Task Queue.

The lead asked to see the whole day in one place: the tasks she published
herself AND the ones the bots assigned to her team. Those bot tasks already
exist in `person_board_post` with their own BP Refs and are already on each
employee's My Work sheet. Nothing is created here and nothing is sent: this
appends a READ-ONLY MIRROR of them to the queue.

What stops a mirror becoming a second task
------------------------------------------
Three independent guards, each sufficient on its own:

1. The Task ID is `BOT-BP-<id>`, which `task_identity.is_temp_ref` rejects,
   so `eligible_rows` refuses the row on identity before it looks at
   anything else.
2. `Sync Status` is `SYNCED` - the task does exist - and the publish gate
   requires `PENDING_SYNC`.
3. `queue_reconcile.source_ref_for` raises on a `BOT-` id, so even a direct
   call cannot mint an idempotency key that would match nothing and read
   as "never submitted".

`queue_intake` classifies such a row `IMPORTED`, which is deliberately not
in `NEEDS_ATTENTION`: otherwise the 08:30 pass would exit 3 every morning
for every bot task on the board.

What it will not do
-------------------
* It never writes to PostgreSQL. The session is opened READ ONLY.
* It never touches an existing row. It appends, and it skips any BP Ref
  already on the tab, so running it twice adds nothing.
* It never touches a manual `TMP-` row, or any cell a lead typed.
* An employee it cannot map to a Team 18 member is reported and skipped,
  never guessed.

Run:
    python automation/import_assigned_tasks_to_queue.py --sheet-id <id>
    python automation/import_assigned_tasks_to_queue.py --sheet-id <id> --apply
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import live_team18 as lt            # noqa: E402
from collector import task_identity as ti          # noqa: E402
from collector import task_queue as tq             # noqa: E402

SL = ZoneInfo("Asia/Colombo")
TAB = "Central Task Queue"
HEADER_ROW = 4

#: The column the colour rules read. Added if absent.
SOURCE_COL = "Task Source"
SRC_BOT = "BOT_ASSIGNED"
SRC_MANUAL = "MANUAL_QUEUE"
SRC_UNKNOWN = "UNKNOWN"


def task_source(row: dict) -> str:
    """Where this task came from, from evidence only.

    `source_ref` is the one unambiguous marker: the Central Task Queue
    stamps `TEAM18-QUEUE-<Task ID>` on everything it submits, and nothing
    else writes that prefix. Everything else with a bot author is
    bot-assigned. Anything we cannot place stays UNKNOWN - the lead is
    better served by an honest blank than by a confident guess.
    """
    ref = str(row.get("source_ref") or "")
    if ref.startswith("TEAM18-QUEUE-"):
        return SRC_MANUAL
    if (row.get("author_llm") or row.get("owner_bot")
            or str(row.get("created_by") or "").strip()):
        return SRC_BOT
    return SRC_UNKNOWN


def mirror_row(post: dict, header: list[str], name: str) -> list:
    """One queue row mirroring one existing post, in header order."""
    bp = lt.bp_ref(post)
    created = lt.iso(post.get("created_at"))
    cells = {
        "Task ID": f"{ti.IMPORTED_PREFIX}{bp}",
        "BP Ref (Phase 2)": bp,
        "Assigned To": name,
        "Publisher": str(post.get("created_by") or "")[:200],
        "Task Title": (str(post.get("text") or "").strip()
                       .splitlines() or [""])[0][:300],
        "Instructions": str(post.get("detail") or post.get("text") or "")[:900],
        "Priority": str(post.get("priority") or ""),
        "Assignment Date": created[:10],
        "Deadline": str(post.get("due_on") or "")[:10],
        "Current Status": lt.pg_status(post),
        "Created At": created,
        # The task exists. SYNCED is the honest word and it is also the one
        # the publish gate refuses.
        "Sync Status": ti.SYNCED,
        SOURCE_COL: SRC_BOT,
    }
    return [cells.get(h, "") for h in header]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sheet-id", required=True)
    ap.add_argument("--date", default=datetime.now(SL).strftime("%Y-%m-%d"))
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)

    import google_credentials as gc
    pilot = tq.load_pilot_config()

    db = lt.LiveDb()
    if not db.connect():
        print(f"database unavailable: {db.status} - {db.blocker}")
        return 4
    posts = db.query("""
        SELECT post_id, staff_id, priority, text, detail, due_on,
               created_at, created_by, closed_at, close_note,
               source_ref, owner_bot, author_llm
          FROM staging_ai.person_board_post
         WHERE staff_id = ANY(%s) AND created_at::date = %s
         ORDER BY staff_id, post_id""",
        (list(pilot.roster), args.date))
    db.close()

    client = gc.authorize(os.environ.get("EOD_GSHEETS_CRED_FILE"))
    book = client.open_by_key(args.sheet_id)
    ws = book.worksheet(TAB)
    header = [h.strip() for h in ws.row_values(HEADER_ROW)]

    added_source_col = False
    if SOURCE_COL not in header:
        header = header + [SOURCE_COL]
        added_source_col = True

    # Everything already on the tab, by BP Ref, so a re-run adds nothing.
    bp_col = header.index("BP Ref (Phase 2)") + 1
    on_tab = {v.strip() for v in ws.col_values(bp_col)[HEADER_ROW:] if v.strip()}

    print(f"work date        {args.date}")
    print(f"posts in scope   {len(posts)}")
    print(f"already on tab   {len(on_tab)} BP Ref(s)")
    print(f"mode             {'APPLY' if args.apply else 'DRY RUN'}")
    if added_source_col:
        print(f"                 will add column {SOURCE_COL!r}")
    print()

    new_rows, skipped = [], []
    for p in posts:
        bp = lt.bp_ref(p)
        src = task_source(p)
        if src == SRC_MANUAL:
            skipped.append((bp, "published from this queue; already a row"))
            continue
        if bp in on_tab:
            skipped.append((bp, "already on the tab"))
            continue
        name = pilot.roster.get(p["staff_id"])
        if not name:
            skipped.append((bp, f"staff {p['staff_id']} is not a Team 18 "
                                f"member in the pilot config"))
            continue
        new_rows.append(mirror_row(p, header, name))
        print(f"  + {ti.IMPORTED_PREFIX}{bp}  {name:<10} "
              f"{str(p.get('priority') or ''):<8} "
              f"{(str(p.get('text') or '').splitlines() or [''])[0][:54]}")

    print(f"\n  {len(new_rows)} to mirror, {len(skipped)} skipped")
    for bp, why in skipped[:12]:
        print(f"    - {bp}: {why}")

    if not args.apply:
        print("\nDRY RUN: nothing was written. Add --apply to write.")
        return 0
    if not new_rows:
        print("\nnothing to do")
        return 0

    if added_source_col:
        if ws.col_count < len(header):
            ws.add_cols(len(header) - ws.col_count)
        ws.update([[SOURCE_COL]],
                  f"{_a1(len(header))}{HEADER_ROW}", value_input_option="RAW")
    ws.append_rows(new_rows, value_input_option="RAW",
                   table_range=f"A{HEADER_ROW}")
    after = {v.strip() for v in ws.col_values(bp_col)[HEADER_ROW:] if v.strip()}
    landed = sum(1 for r in new_rows if str(r[bp_col - 1]) in after)
    print(f"\nappended {len(new_rows)} row(s); {landed} read back")
    return 0 if landed == len(new_rows) else 1


def _a1(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


if __name__ == "__main__":
    raise SystemExit(main())
