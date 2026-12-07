"""Show, on TAB 02, what each Amazon member's My Work sheet holds today.

TAB 02 now has two zones, and the split is the whole point of this module:

      row 1        the band strip          )
      row 2        the 21 column headers   )  the Team Lead's
      rows 3-52    the lead TYPES here     )  50 entry rows, formulas
                                              and dropdowns intact
      row 54       a banner
      row 55       a sub-header
      rows 56-202  READ-ONLY. What the board holds for the roster today.

Nothing here can reach the lead's rows, and that is enforced rather than
intended: every range this module writes is built by `reserved(a1)`, which
raises if the range starts above RESERVED_FIRST_ROW. The bounded clear ends
at the last row of the grid, so the block shrinks cleanly when there is less
to show, and still cannot climb.

WHY THIS IS A REPORT AND NOT AN ASSIGNMENT. The rows come from
`staging_ai.person_board_post`, the same table the My Work sheets render, and
every one already exists - showing an existing record is reporting. Nothing
is published, no `fn_task_submit` is called, and the `Kind` column says what
each row is, because two of them are NOT assignments:

  * `EOD-MISS:<date>`  an EOD deadline reminder from owner_bot 'Amazon'
                       ("EOD not delivered by 15:00 today"). It appears on
                       the employee's sheet, so it is shown - labelled, so
                       nobody reads it as work the lead assigned.
  * `LEADTASK:`        a nag addressed TO the lead, not work for anybody.

Calling either an "assigned task" is the exact mistake the authorisation
forbids: "Do not convert EOD records or LEADTASK reminders into assigned BP
tasks." So they are shown with their kind, never recoloured as assignments.

Read-only throughout: `SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY`
before the query, and the only Sheets calls are `values:update` and
`values:batchClear` inside the reserved zone.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import publish_ah_workbook as pub                     # noqa: E402

API = "https://sheets.googleapis.com/v4/spreadsheets"
TAB = "02 CENTRAL TASK QUEUE"

#: The first row this module may touch. Rows 3-52 belong to the Team Lead.
#: Changing this number is the only way to move the boundary, and
#: `reserved()` refuses anything above it.
#: Row 53 is the blank spacer between the two zones and belongs to the
#: reserved side, not the lead's - its template formulas have to be
#: clearable. The guard refused `O53:P202` when this said 54, which is the
#: guard doing its job; the boundary was wrong, not the rule.
RESERVED_FIRST_ROW = 53
LEAD_LAST_ROW = 52
BANNER_ROW = 54
SUBHEAD_ROW = 55
DATA_FIRST_ROW = 56

COLS = ["Ref", "Employee", "Kind", "Task", "Priority", "Due",
        "Created", "Source", "Owner", "Post ID"]

#: Only these two shapes of source_ref are not assigned work.
NOT_AN_ASSIGNMENT = {
    "EOD-MISS:": "EOD REMINDER - not assigned work",
    "LEADTASK:": "LEAD NAG - not assigned work",
}

def reserved(a1: str) -> str:
    """A1 range inside the reserved zone, or a refusal.

    The guard is here, in one place, rather than at each call site, so a
    future caller cannot forget it.
    """
    body = a1.split("!")[-1]
    first = body.split(":")[0]
    digits = "".join(c for c in first if c.isdigit())
    if not digits:
        raise ValueError(f"REFUSED: {a1!r} names no row, so it cannot be "
                         f"checked against the lead's rows.")
    if int(digits) < RESERVED_FIRST_ROW:
        raise ValueError(
            f"REFUSED: {a1!r} starts at row {digits}, inside the Team "
            f"Lead's entry rows 3-{LEAD_LAST_ROW}. This module may only "
            f"write row {RESERVED_FIRST_ROW} and below. Nothing was written.")
    return f"'{TAB}'!{body}"


def roster() -> dict[int, str]:
    d = json.loads((HERE.parent / "config" / "ah_mywork_sources.json")
                   .read_text(encoding="utf-8"))
    return {int(s["staff_id"]): s["employee"] for s in d["sources"]}


def kind_of(source_ref: str) -> str:
    for prefix, label in NOT_AN_ASSIGNMENT.items():
        if (source_ref or "").startswith(prefix):
            return label
    if (source_ref or "").startswith("AH-QUEUE-"):
        return "AH QUEUE - published from this tab"
    return "ASSIGNED TASK"


def fetch(work_date: str) -> tuple[list[dict], str]:
    """What the board holds for the roster today.

    Deliberately `sheet_pg_source.read_board_tasks`, the project's existing
    read, rather than a second query of the same table: its filter already
    IS "on their My Work sheet today" (open and created on or before today,
    or due today), it goes through `pg_credential_gate`, and it sets the
    read-only session. A second copy of this query would be a second opinion
    about what the team has been asked to do.
    """
    import sheet_pg_source as src
    got = src.read_board_tasks(work_date)
    if not got.get("_available"):
        return [], f"UNAVAILABLE: {got.get('_reason', 'no database path')}"
    posts = [r for rows in got["by_staff"].values() for r in rows
             if not r.get("closed_at")]
    posts.sort(key=lambda r: (r["staff_id"], r.get("due_on") or "9999",
                              r["post_id"]))
    return posts, got.get("_path", "unknown")


def rows_for(posts: list[dict], names: dict[int, str]) -> list[list[str]]:
    out = []
    for p in posts:
        text = " ".join(str(p.get("text") or "").split())
        out.append([
            f"BP-{p['post_id']}",
            names.get(p["staff_id"], f"staff {p['staff_id']}"),
            kind_of(p.get("source_ref") or ""),
            text[:300],
            str(p.get("priority") or ""),
            str(p.get("due_on") or "no due date"),
            str(p.get("created_at") or "")[:10],
            str(p.get("source_ref") or ""),
            str(p.get("owner_bot") or ""),
            str(p["post_id"]),
        ])
    return out


def banner(posts: list[dict], names: dict[int, str], stamp: str) -> str:
    real = sum(1 for p in posts
               if kind_of(p.get("source_ref") or "") == "ASSIGNED TASK")
    other = len(posts) - real
    with_work = {p["staff_id"] for p in posts}
    idle = sorted(n for i, n in names.items() if i not in with_work)
    bits = [f"OPEN ON MY WORK TODAY - READ ONLY, refreshed {stamp}",
            f"{real} assigned task(s)",
            f"{other} reminder(s) that are not assigned work"]
    if idle:
        bits.append("nothing open for: " + ", ".join(idle))
    bits.append(f"Type your own tasks in rows 3-{LEAD_LAST_ROW} above. "
                f"This block is rewritten at 17:50 and 09:00 and is not "
                f"yours to edit.")
    return "  |  ".join(bits)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--workbook", default="")
    ap.add_argument("--date", default="", help="work date; default today")
    a = ap.parse_args()

    book = a.workbook or json.loads(
        (HERE.parent / "config" / "ah_queue_workbook.json")
        .read_text(encoding="utf-8"))["spreadsheet_id"]
    names = roster()
    work_date = a.date or dt.date.today().isoformat()
    posts, path = fetch(work_date)
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    print(f"work date {work_date}, database path {path}")
    data = rows_for(posts, names)

    print(f"open posts for the roster : {len(posts)}")
    for r in data:
        print(f"   {r[0]:>10s} {r[1]:<10s} {r[2]:<34s} {r[5]:<12s} {r[3][:48]}")
    if not data:
        print("   (none - the block will show that, not a blank)")

    s = pub.session()
    grid = s.get(f"{API}/{book}?fields=sheets(properties(title,"
                 f"gridProperties(rowCount)))", timeout=60).json()
    last = next(sh["properties"]["gridProperties"]["rowCount"]
                for sh in grid["sheets"]
                if sh["properties"]["title"] == TAB)

    # Column A of the banner row carries a short tag, and the long banner
    # goes in B: column A is FROZEN on this tab, and Sheets refuses to merge
    # across a frozen boundary ("You can't merge frozen and non-frozen
    # columns"), so the merged banner has to start at B.
    body = [["TODAY", banner(posts, names, stamp)] + [""] * (len(COLS) - 2),
            COLS] + (data or [["(nothing open on any My Work sheet today)"]
                              + [""] * (len(COLS) - 1)])
    first = reserved(f"A{BANNER_ROW}")
    clear_from = BANNER_ROW + len(body)
    print(f"\nwrites {first} ({len(body)} rows), then clears "
          f"A{clear_from}:J{last}")
    if not a.apply:
        print("PLAN ONLY. Re-run with --apply.")
        return 0

    r = s.put(f"{API}/{book}/values/{urllib.parse.quote(first)}"
              f"?valueInputOption=RAW",
              json={"values": body}, timeout=120)
    if r.status_code >= 300:
        print(f"write FAILED: HTTP {r.status_code}\n{r.text[:400]}")
        return 2
    if clear_from <= last:
        rng = reserved(f"A{clear_from}:J{last}")
        c = s.post(f"{API}/{book}/values:batchClear",
                   json={"ranges": [rng]}, timeout=120)
        if c.status_code >= 300:
            print(f"clear FAILED: HTTP {c.status_code}\n{c.text[:400]}")
            return 2
    print(f"block written. Rows 3-{LEAD_LAST_ROW} were not touched.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
