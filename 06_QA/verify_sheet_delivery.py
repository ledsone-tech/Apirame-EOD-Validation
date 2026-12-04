"""Prove a published task is readable on the intended employee's own sheet.

    python 06_QA/verify_sheet_delivery.py team22:198:BP-714996 \
                                          team23:96:BP-714997 \
                                          team23:79:BP-714998

READ-ONLY. It opens a READ ONLY transaction and only ever calls `.get`
on a worksheet. Nothing here can write a cell or a row.

WHY A SEPARATE TOOL FROM THE PUBLISHER'S OWN CHECK.

`task_delivery.sync_one` already answers "is it on the sheet", and that
answer is what a delivery acknowledgement rests on. It does not answer
"is the RIGHT task on the sheet": it matches the BP ref and reports the
row, kind and due label, and stops there. A feed that rendered the row
from a stale cache, or a lead who edited the queue between submission and
feed, both pass that check.

So this tool compares the CONTENT either side of the feed: the listing
ids in the post's own text and detail in PostgreSQL, against the ids in
the row the employee can actually read. A missing id means the person was
sent a task they cannot complete, which reads as delivered everywhere
else in the chain.

It also prints the B3/B4 refresh cells, because `IMPORTDATA` is what
turns a rebuilt feed into a visible row: a stale `r=` stamp explains a
row that PostgreSQL says was delivered 40 minutes ago.

WHAT IS NOT PROOF. `employee_update` and `proof_link` are the employee's
own columns. They are printed so a human can see the row was not
disturbed - never to judge the delivery.
"""

from __future__ import annotations

import json
import pathlib
import re
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from psycopg import connect                            # noqa: E402

from collector import team_profile as tp               # noqa: E402
import delivery_worker as dw                           # noqa: E402
from collector import publish_profile as pp            # noqa: E402

#: eBay item ids and Amazon ASINs. Deliberately broad: a task that names
#: ids in a shape this misses is reported as "no ids", never as a match.
ID_RE = re.compile(r"\b(?:[0-9]{11,13}|B0[A-Z0-9]{8})\b")

POST_SQL = """
SELECT post_id, staff_id, source_ref,
       closed_at IS NULL AS still_open,
       coalesce(close_note, '') AS close_note,
       coalesce(text, '') AS text,
       coalesce(detail, '') AS detail
  FROM staging_ai.person_board_post
 WHERE post_id = %s
"""


def dsn() -> str:
    p = pathlib.Path.home() / ".eod_secrets" / "team18_delivery.json"
    if not p.exists():
        raise SystemExit(f"no credential at {p}")
    return json.loads(p.read_text(encoding="utf-8"))["dsn"]


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__.split("READ-ONLY")[0].strip())
        return 2

    jobs = []
    for spec in argv:
        try:
            team, staff, ref = spec.split(":")
            jobs.append((team, int(staff), ref.upper()))
        except ValueError:
            print(f"bad spec {spec!r}; want team:staff:BP-nnnnnn")
            return 2

    conn = connect(dsn())
    conn.read_only = True
    cur = conn.cursor()
    print(f"connected read-only; {len(jobs)} task(s) to verify\n")

    worst = 0
    for team, staff, ref in jobs:
        print(f"=== {ref}  staff {staff}  ({team}) " + "=" * 24)
        cur.execute(POST_SQL, (int(ref.split("-")[1]),))
        row = cur.fetchone()
        if row is None:
            print("  FAIL  no such post in person_board_post\n")
            worst = max(worst, 1)
            continue
        pid, pstaff, sref, open_, note, text, detail = row
        pg_ids = sorted(set(ID_RE.findall(text + " " + detail)))
        print(f"  PostgreSQL : {'OPEN' if open_ else 'CLOSED'}  "
              f"staff {pstaff}  source_ref {sref}")
        print(f"               {text[:64]}")
        if note:
            print(f"               close_note: {note[:90]}")
        print(f"               ids in post ({len(pg_ids)}): "
              f"{', '.join(pg_ids) or 'none'}")
        if int(pstaff) != staff:
            print(f"  FAIL  post belongs to staff {pstaff}, not {staff}\n")
            worst = max(worst, 1)
            continue

        profile = tp.get_profile(team)
        cfg = dw.load_config(
            profile.delivery_file,
            pilot_path=str(profile.config_file),
            overlay_path=str(pp.get_profile(team).overlay_path))
        sheets = dw._MyWorkSheets(cfg.mywork_sources_file())
        try:
            formula, url = sheets.read_refresh_cells(staff)
            stamp = (re.search(r"r=(\d+)", formula or "") or [None, "none"])[1]
            print(f"  feed cells : B3 {'set' if url else 'EMPTY'}   "
                  f"B4 r={stamp}")
        except (KeyError, Exception) as exc:            # noqa: BLE001
            print(f"  feed cells : unreadable ({type(exc).__name__}: "
                  f"{str(exc)[:60]})")

        sheet = sheets.sheet_for(staff)
        if sheet is None or not sheet.usable:
            print(f"  BLOCKED    sheet unreadable: "
                  f"{getattr(sheet, 'detail', 'not in registry')}\n")
            worst = max(worst, 2)
            continue
        task = sheet.by_ref().get(ref)
        if task is None:
            print(f"  FAIL       {ref} is NOT on {sheet.employee}'s sheet "
                  f"({len(sheet.by_ref())} tasks read)\n")
            worst = max(worst, 1)
            continue

        sheet_ids = sorted(set(ID_RE.findall(
            " ".join([task.description or "", task.note or "",
                      task.detail_link or ""]))))
        print(f"  Sheet      : {sheet.employee}'s own sheet, ROW "
              f"{task.row_number}, kind {task.row_kind}, due "
              f"{task.due_label or 'unstated'}")
        print(f"               {(task.description or '')[:64]}")
        print(f"               ids on row ({len(sheet_ids)}): "
              f"{', '.join(sheet_ids) or 'none'}")
        print(f"               employee's own columns: update="
              f"{task.employee_update!r} proof="
              f"{'yes' if task.proof_link else 'none'}")

        missing = [i for i in pg_ids if i not in sheet_ids]
        if pg_ids and missing:
            print(f"  PARTIAL    on the sheet, but {len(missing)} id(s) from "
                  f"the post are not on the row: {', '.join(missing)}")
            worst = max(worst, 1)
        elif pg_ids:
            print(f"  PASS       visible, and all {len(pg_ids)} ids match")
        else:
            print("  PASS       visible. The post names no ids, so there is "
                  "nothing to compare - not evidence that it should.")
        print()

    conn.close()
    print({0: "all verified", 1: "see FAIL/PARTIAL above",
           2: "a sheet was unreadable"}[worst])
    return worst


if __name__ == "__main__":
    raise SystemExit(main())
