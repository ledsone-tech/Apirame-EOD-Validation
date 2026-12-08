"""Show, on TAB 02, what each Amazon member's My Work sheet holds today.

TAB 02 has two zones, and the split is the whole point of this module:

      row 1        the band strip
      row 2        the 21 headings - the only header row on the tab
      rows 3-32    READ-ONLY. What the board holds for the roster today,
                   directly under the headings, because that is what a
                   person opening the tab needs to see first.
      row 33       one line: counts, the colour key, where to type
      rows 35-84   the Team Lead TYPES here, formulas and dropdowns intact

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

#: Changing this number is the only way to move the boundary, and
#: `reserved()` refuses anything above it.
#: THE LAYOUT, reversed on 2026-12-07 after seeing it on screen.
#:
#:   row 1        the band strip
#:   row 2        the 21 headings - the ONLY header row on this tab now
#:   rows 3-32    the READ-ONLY report: what each member's My Work sheet
#:                holds today. Directly under the headings, because that is
#:                what a person opening the tab needs to see first.
#:   row 33       one line: the counts, the colour key, and where to type
#:   rows 35-84   the Team Lead's entry rows
#:
#: It used to be the other way round - 50 empty entry rows, then a banner,
#: then a SECOND copy of the headings, then the data far below the fold.
#: Opening the tab showed a blank green field and nothing else.
#:
#: The report rows carry Task ID "BOT-<post_id>", which is not decoration:
#: the template's own Required Fields formula reads
#: IF(LEFT(A3,4)="BOT-","MIRROR",...), so the contract already expects
#: mirrored rows to sit in the same grid as typed ones and marks them.
REPORT_FIRST_ROW = 3
REPORT_LAST_ROW = 32
SEPARATOR_ROW = 33
LEAD_FIRST_ROW = 35
LEAD_LAST_ROW = 84

#: The rows this module may write. Everything else on the tab - the band,
#: the headings, and every one of the lead's entry rows - is refused.
RESERVED_FIRST_ROW = REPORT_FIRST_ROW
RESERVED_LAST_ROW = SEPARATOR_ROW

#: The report uses the SAME 21 columns as the lead's rows above it, read
#: from the queue contract rather than retyped, so row 55 cannot drift from
#: row 2. A second schema for the same tab would make two column meanings
#: for one column letter.
def canonical_headings() -> list[str]:
    sys.path.insert(0, r"C:/Users/LED 222/Peries-EOD-Validation-Team-Configurable/04_Build")
    from collector import dm_queue as tmpl
    return [c.heading for c in tmpl.COLUMNS]


#: What the source genuinely has no column for. Worded as 04 ASSIGNMENT
#: MIRROR already words it, so the same absence reads the same way on both
#: tabs - and never as a blank, which would look like nobody filled it in.
ABSENT = "not recorded in the source"
NOT_READ = "not selected by the source read"

#: Only these two shapes of source_ref are not assigned work.
NOT_AN_ASSIGNMENT = {
    "EOD-MISS:": "EOD REMINDER - not assigned work",
    "LEADTASK:": "LEAD NAG - not assigned work",
}
ASSIGNED = "existing assigned task, read-only"
QUEUE_REF_PREFIX = "AH-QUEUE-"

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
    row = int(digits)
    end = body.split(":")[-1]
    end_digits = "".join(c for c in end if c.isdigit())
    last_row = int(end_digits) if end_digits else row
    if row < RESERVED_FIRST_ROW or last_row > RESERVED_LAST_ROW:
        raise ValueError(
            f"REFUSED: {a1!r} covers rows {row}-{last_row}. This module may "
            f"only write rows {RESERVED_FIRST_ROW}-{RESERVED_LAST_ROW}: the "
            f"band and headings are above it and the Team Lead's entry rows "
            f"{LEAD_FIRST_ROW}-{LEAD_LAST_ROW} are below. Nothing written.")
    return f"'{TAB}'!{body}"


def roster() -> dict[int, str]:
    d = json.loads((HERE.parent / "config" / "ah_mywork_sources.json")
                   .read_text(encoding="utf-8"))
    return {int(s["staff_id"]): s["employee"] for s in d["sources"]}


def kind_of(source_ref: str) -> str:
    for prefix, label in NOT_AN_ASSIGNMENT.items():
        if (source_ref or "").startswith(prefix):
            return label
    if (source_ref or "").startswith(QUEUE_REF_PREFIX):
        return "AH QUEUE - published from this tab"
    return ASSIGNED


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
    # Newest assignment first, so what the team was given TODAY is at the
    # top of the band instead of buried under three-week-old rows. It used
    # to sort by staff then due date, which put a task assigned on 17
    # November above one assigned this morning and left the lead unable to
    # see today's work at a glance.
    posts.sort(key=lambda r: (str(r.get("created_at") or ""),
                              r["post_id"]), reverse=True)
    return posts, got.get("_path", "unknown")


def assigned_on(post: dict, work_date: str) -> bool:
    """Was this task put on the board ON the work date?

    created_at is the board's own creation clock. This is NOT the same
    question as "is it open today" - 8 of these are open and none was
    assigned today - and the two were indistinguishable on the tab until
    the rows started saying which they are.
    """
    return str(post.get("created_at") or "")[:10] == work_date


def rows_for(posts: list[dict], names: dict[int, str],
             work_date: str = "") -> list[list[str]]:
    """One board task per row, mapped onto the 21 canonical columns.

    Three mappings are deliberate, and all three are places where guessing
    would have put a wrong fact in a column that looks authoritative:

    * `Publisher` is left as a classification, NOT `owner_bot`. TAB 04
      ASSIGNMENT MIRROR does put owner_bot there ("Grok Bot"), and that is
      the mapping this module was told not to repeat: owner_bot is the
      producer that created the record, while Publisher means the person who
      published it through this tab. Nobody did. owner_bot goes to
      `Task Source`, where provenance belongs.
    * `Current Status` records only what the source knows - that the row is
      open. It is NOT an employee's completion: nothing in
      person_board_post is the employee saying they finished, and only their
      own My Work column A is that.
    * `Created At` is the database creation time, which is not the same fact
      as the employee doing anything.

    `BP Ref (Phase 2)` is `BP-<post_id>`, the ref the employee actually sees
    on their My Work sheet - verified earlier, 8 of 8 refs resolving to the
    right staff id. TAB 04 puts `source_ref` in that column instead, which
    is a different thing; this module does not copy that, and TAB 04 has not
    been changed on the quiet either.
    """
    out = []
    for p in posts:
        text = " ".join(str(p.get("text") or "").split())
        detail = " ".join(str(p.get("detail") or "").split())
        kind = kind_of(p.get("source_ref") or "")
        row = [""] * 21
        ref = p.get("source_ref") or ""
        from_queue = ref.startswith(QUEUE_REF_PREFIX)
        # A row published from this tab keeps its real queue Task ID; a bot
        # row gets the template's BOT- marker, which its Required Fields
        # formula reads as MIRROR. So the two kinds stay tellable apart by
        # column A alone, which is also what the row colour tests.
        row[0] = (ref[len(QUEUE_REF_PREFIX):] if from_queue
                  else f"BOT-{p['post_id']}")
        row[1] = f"BP-{p['post_id']}"                   # BP Ref (Phase 2)
        row[2] = names.get(p["staff_id"], f"staff {p['staff_id']}")
        # Publisher names WHO published it, and that is legitimately a bot
        # or a person: the producer bot for a board row, the Team Lead for
        # anything published from this tab. An earlier version put
        # "n/a - not published from this tab" in every one of these, which
        # was too cautious - it threw away a fact the source does hold.
        row[3] = (str(p.get("created_by") or "Amazon Team Lead") if from_queue
                  else str(p.get("owner_bot") or "not recorded in the source"))
        row[4] = text[:300]                             # Task Title
        row[5] = (detail or text)[:400]                 # Instructions
        row[6] = ABSENT                                 # Deliverable
        row[7] = ABSENT                                 # Acceptance Criteria
        row[8] = str(p.get("priority") or "")           # Priority
        row[9] = str(p.get("created_at") or "")[:10]    # Assignment Date
        row[10] = str(p.get("due_on") or "no due date")  # Deadline
        row[11] = "OPEN - no employee completion in this source"
        row[12] = str(p.get("created_at") or "")[:16]   # Created At
        # Sync Status carries the one fact the lead was missing: whether
        # this was assigned TODAY or carried over, and how old it is.
        when = "ASSIGNED TODAY" if assigned_on(p, work_date) else (
            f"CARRIED OVER from {str(p.get('created_at') or '')[:10]}"
            if p.get("created_at") else "CARRIED OVER")
        row[13] = f"{when} - MIRROR - {kind}"          # Sync Status
        row[14] = "MIRROR"                              # Required Fields
        row[15] = "Deliverable, Acceptance Criteria (no column in the source)"
        row[16] = str(p.get("objective") or "")         # Objective
        row[17] = NOT_READ                              # Objective How
        row[18] = NOT_READ                              # Value GBP/week
        # Task Source is provenance, not the publisher again - owner_bot
        # has moved to Publisher where it belongs. Worded as 04 ASSIGNMENT
        # MIRROR words it.
        row[19] = "staging_ai.person_board_post (SELECT, READ ONLY session)"
        row[20] = str(p.get("created_by") or "")        # Authority Ref
        out.append(row)
    return out


def separator(posts: list[dict], names: dict[int, str], stamp: str,
              work_date: str = "") -> str:
    """One line, not a paragraph.

    The old banner was four clauses of prose across a merged row and it
    read as clutter. Everything a person needs is short: how many of each
    kind are above, what the two row colours mean, and where to type.
    """
    real = sum(1 for p in posts
               if kind_of(p.get("source_ref") or "") == ASSIGNED)
    other = len(posts) - real
    with_work = {p["staff_id"] for p in posts}
    idle = sorted(n for i, n in names.items() if i not in with_work)
    # Today's count, stated outright. Saying "8 open" while every row was
    # assigned weeks ago is what made the tab look as though today were
    # missing. If nothing was assigned today, the line SAYS so rather than
    # leaving the lead to work it out from the dates.
    today = sum(1 for p in posts if assigned_on(p, work_date))
    carried = len(posts) - today
    head = (f"ASSIGNED TODAY ({work_date}) = {today}" if work_date
            else f"ABOVE = {len(posts)} row(s)")
    if work_date:
        head += f"   |   CARRIED OVER, still open = {carried}"
    bits = [head,
            f"of which {real} assigned task(s) + {other} reminder(s), "
            f"read-only, refreshed {stamp}",
            "GREEN = assigned by the Team Lead   BLUE = assigned by a bot"]
    if idle:
        bits.append("nothing open for " + ", ".join(idle))
    bits.append(f"TYPE YOUR NEW TASKS FROM ROW {LEAD_FIRST_ROW} DOWN")
    return "   |   ".join(bits)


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
    data = rows_for(posts, names, work_date)

    print(f"open posts for the roster : {len(posts)}")
    # Preview the columns a reader checks: ref, who, what kind of row it is,
    # the deadline, and the start of the title.
    for r in data:
        print(f"   {r[1]:<11s} {r[2]:<10s} {r[13]:<46s} "
              f"{r[10]:<12s} {r[4][:44]}")
    if not data:
        print("   (none - the block will show that, not a blank)")

    s_sess = pub.session()
    grid = s_sess.get(f"{API}/{book}?fields=sheets(properties(title,"
                      f"gridProperties(rowCount)),merges)", timeout=60).json()
    sh_meta = next(sh for sh in grid["sheets"]
                   if sh["properties"]["title"] == TAB)
    last = sh_meta["properties"]["gridProperties"]["rowCount"]

    # Row 55 must BE row 2, not merely resemble it. The headings come from
    # the queue contract, and then the live row 2 is read and compared: if
    # the workbook's own header row ever differs from the contract, the two
    # halves of this tab would carry the same letters with different
    # meanings, which is worse than refusing.
    pad = lambda r: (r + [""] * 21)[:21]

    # A merge anywhere in the lead's zone is a fault, and a silent one: a
    # write to a cell swallowed by a merge returns HTTP 200 with the range
    # it was asked for, and reads back EMPTY. That is what a stray B3:U3
    # merge did here - it looked exactly like something deleting the lead's
    # first row on every run, and cost a long hunt through innocent code.
    # Refuse loudly instead of writing a report above a broken row.
    merged = [m for m in (sh_meta.get("merges") or [])
              if LEAD_FIRST_ROW - 1 <= m.get("startRowIndex", 0)
              <= LEAD_LAST_ROW - 1]
    if merged:
        print("REFUSED: the Team Lead's zone contains a merged range, so "
              "cells inside it silently swallow writes.")
        for m in merged:
            print(f"  rows {m['startRowIndex']+1}-{m['endRowIndex']}, "
                  f"cols {m['startColumnIndex']+1}-{m['endColumnIndex']}")
        print("Run automation/repair_ah_queue_lead_zone.py --apply, which "
              "unmerges it and rebuilds the formulas and dropdowns from the "
              "contract. Nothing was written.")
        return 4

    want = canonical_headings()
    live_q = urllib.parse.quote(f"'{TAB}'!A2:U2")
    live = s_sess.get(f"{API}/{book}/values/{live_q}",
                      timeout=60).json().get("values", [[]])[0]
    if [h.strip() for h in live] != [h.strip() for h in want]:
        print("REFUSED: row 2 does not match the queue contract, so the "
              "report cannot be written under the same headers.")
        print(f"  row 2    : {live}")
        print(f"  contract : {want}")
        print("Nothing was written.")
        return 3
    print(f"headers   : the report sits directly under row 2's "
          f"{len(want)} headings - no second header row")

    # The data goes straight under the headings. No banner above it and no
    # repeated header row: row 2 already names these columns, and a second
    # copy of them was most of what made the tab look cluttered.
    body = data or [pad(["", "(nothing open on any My Work sheet today - "
                             "not an error: see the line below)"])]
    first = reserved(f"A{REPORT_FIRST_ROW}")
    clear_from = REPORT_FIRST_ROW + len(body)
    print(f"writes {first} ({len(body)} rows x 21), clears "
          f"A{clear_from}:U{REPORT_LAST_ROW}, then one line on row "
          f"{SEPARATOR_ROW}")
    if len(body) > REPORT_LAST_ROW - REPORT_FIRST_ROW + 1:
        print(f"REFUSED: {len(body)} rows do not fit the report band "
              f"{REPORT_FIRST_ROW}-{REPORT_LAST_ROW}. Widen the band in "
              f"both this module and style_ah_workbook rather than letting "
              f"it run into the lead's rows. Nothing was written.")
        return 5
    if not a.apply:
        print("PLAN ONLY. Re-run with --apply.")
        return 0

    r = s_sess.put(f"{API}/{book}/values/{urllib.parse.quote(first)}"
                   f"?valueInputOption=RAW",
                   json={"values": body}, timeout=120)
    if r.status_code >= 300:
        print(f"write FAILED: HTTP {r.status_code}")
        print(r.text[:400])
        return 2
    if clear_from <= REPORT_LAST_ROW:
        rng = reserved(f"A{clear_from}:U{REPORT_LAST_ROW}")
        c = s_sess.post(f"{API}/{book}/values:batchClear",
                        json={"ranges": [rng]}, timeout=120)
        if c.status_code >= 300:
            print(f"clear FAILED: HTTP {c.status_code}")
            print(c.text[:400])
            return 2

    # one compact line under the report: counts, colour key, where to type
    sep = s_sess.put(
        f"{API}/{book}/values/"
        f"{urllib.parse.quote(reserved(f'A{SEPARATOR_ROW}'))}"
        f"?valueInputOption=RAW",
        json={"values": [pad([separator(posts, names, stamp,
                                        work_date)])]},
        timeout=60)
    if sep.status_code >= 300:
        print(f"separator write FAILED: HTTP {sep.status_code}")
    print(f"block written. The lead's rows "
          f"{LEAD_FIRST_ROW}-{LEAD_LAST_ROW} were not touched.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
