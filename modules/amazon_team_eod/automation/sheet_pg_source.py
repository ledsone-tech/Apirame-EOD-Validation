"""Sheet + PostgreSQL source adapter for the AH EOD tabs.

The second source mode, beside the Firestore one. It reads the Google EOD
Register (authoritative for content in this mode) and, when the credential gate
allows it, `registry.team_eod` for an independent second reading.

**It emits the same shape the Firestore capture has** - a `documents` mapping of
`<date>_<person>` to a day document whose task rows sit in per-task-type arrays.
That is deliberate: `build_ah_workbook_firestore.py` then builds all three tabs
unchanged, so there is one set of tab rules, one set of NOT VERIFIED reasons and
one place to fix a bug. Nothing about the tabs is duplicated for this mode.

What this mode genuinely cannot supply, and therefore leaves empty so the
builder reports NOT VERIFIED rather than a guess:

  * the two task types in `settings_app.sheetSkipTypes` - they are not in the
    Register at all (requirement 12)
  * `leave` / `leaveType` / `leaveNote` - the Register has no leave column
  * `priority` - not exported
  * the stable per-task `id` - not exported, so carry-over stays uncomputable
  * the Firestore server `_updateTime` - replaced by a per-person-day block
    hash (requirement 10), which detects *that* a block changed, not when

Read-only: the Google read uses the existing credential at `auth/spreadsheets`
scope against a workbook this account cannot edit, and every SQL statement is a
SELECT on a READ ONLY session.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

SL = timezone(timedelta(hours=5, minutes=30))
HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
DATA = os.path.join(PROJECT, "03_Data")
PERIES_AUTOMATION = (r"C:\Users\LED 222"
                     r"\Peries-EOD-Validation-Team-Configurable\automation")

SHEET_COLS = ["Date", "Person", "Task ID", "Task type", "Task",
              "Accounts / Warehouses", "ASINs / IDs", "Remarks / Links",
              "Hours", "Other fields", "Status", "Added at", "Last saved",
              "Saved by", "person_id"]

#: The Register's display values -> the status values the builder counts with.
#: Taken from the application's own `stl()` mapping, not invented here.
STATUS_FROM_SHEET = {"done": "done", "in progress": "progress",
                     "to do": "pending", "": ""}

TAB = "Amazon Team"


# --------------------------------------------------------------- the register

def read_register(sheet_id: str) -> dict:
    """Live, read-only read of the EOD Register. Returns the raw grid."""
    sys.path.insert(0, PERIES_AUTOMATION)
    import google_credentials as gcred
    client = gcred.authorize(gcred.credential_path())
    book = client.open_by_key(sheet_id)
    ws = book.worksheet(TAB)
    values = ws.get_all_values()
    if not values or values[0] != SHEET_COLS:
        raise SystemExit(
            "BLOCKED: the Register's columns are not the verified set.\n"
            f"  expected: {SHEET_COLS}\n  found   : {values[0] if values else []}\n"
            "Re-map before building; a shifted column would mis-report every row.")
    return {"title": book.title,
            "read_at": datetime.now(SL).isoformat(timespec="seconds"),
            "tabs": [{"title": w.title, "gid": w.id} for w in book.worksheets()],
            "values": {TAB: values}}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")[:40]


def block_hash(rows: list[dict]) -> str:
    """Requirement 10: a stable hash of one person-day's rows.

    Order-independent and whitespace-normalised, so a hash changes only when
    the recorded WORK changes - not when the loader reorders rows or the block
    is re-pushed unchanged. `Last saved` is deliberately excluded: it moves for
    the whole block on every save, so including it would flag every re-push as
    a revision.
    """
    parts = sorted(
        "\x1f".join((r.get(c) or "").strip() for c in SHEET_COLS
                    if c != "Last saved")
        for r in rows)
    return hashlib.sha256("\x1e".join(parts).encode("utf-8")).hexdigest()[:32]


def documents_from_register(snap: dict) -> tuple[dict, dict, set, dict]:
    """Register grid -> Firestore-shaped documents + the label map."""
    values = snap["values"][TAB]
    hdr = values[0]
    by_day: dict[tuple[str, str], list[dict]] = {}
    for raw in values[1:]:
        if not any(raw):
            continue
        row = dict(zip(hdr, raw))
        key = (row["Date"], row["person_id"])
        by_day.setdefault(key, []).append(row)

    docs, labels = {}, {}
    hours_ids = {"__hours__"}
    col_names = {"__hours__": "Hours", "__other__": "Other fields"}

    for (date, person), rows in by_day.items():
        doc = {"_name": f"{date}_{person}",
               "_updateTime": None,          # no server clock in this mode
               "date": date, "person": person,
               "_block_hash": block_hash(rows),
               "_last_saved_seen": max((r.get("Last saved") or "")
                                       for r in rows),
               "_source_mode": "sheet+postgres"}
        for row in rows:
            cat = "s_" + _slug(row["Task type"])
            # The builder wants (code, label). The Register has no code column,
            # but every Task ID carries it as its letter prefix - AH001 -> AH.
            # Derived, not invented; a row with no prefix yields "?".
            m = re.match(r"^([A-Za-z]+)", row["Task ID"] or "")
            labels.setdefault(cat, [m.group(1) if m else "?",
                                    row["Task type"]])
            doc.setdefault(cat, []).append({
                "tid": row["Task ID"],
                "id": "",                     # no stable task id downstream
                "name": row["Task"],
                "account": row["Accounts / Warehouses"],
                "asins": row["ASINs / IDs"],
                "remarks": row["Remarks / Links"],
                "status": STATUS_FROM_SHEET.get(
                    (row["Status"] or "").strip().lower(),
                    (row["Status"] or "").strip().lower()),
                "at": row["Added at"],
                "priority": "",               # not exported
                "imgs": [],                   # links live in remarks instead
                "cf": {"__hours__": row["Hours"],
                       "__other__": row["Other fields"]},
                "_saved_by": row["Saved by"],
            })
        docs[doc["_name"]] = doc
    return docs, labels, hours_ids, col_names


# ------------------------------------------------------------- postgres (gated)

def read_postgres(dates: list[str], allow_dev: bool = False) -> dict:
    """The five reconciliation tables. Read-only, on a READ ONLY session.

    Two paths. Production needs the rotated credential and is what a scheduled
    run uses. Development uses the credential the requester supplied, which was
    verified SELECT-only, and exists so reconciliation and testing can be
    completed while rotation is outstanding. A development reading is tagged as
    such everywhere it appears, and never unlocks the scheduled path.
    """
    sys.path.insert(0, HERE)
    import pg_credential_gate as gate

    prod = gate.state()
    if prod["usable"]:
        dsn, path, risk = gate.dsn(), "production", ""
    elif allow_dev and gate.dev_state()["usable"]:
        dsn = gate.dev_dsn("integration_testing")
        path, risk = "development", gate.DEV_RISK
    else:
        return {"_available": False, "_path": "none",
                "_reason": prod["reason"],
                "_instruction": gate.ROTATION_INSTRUCTION, "by_day": {}}

    out = {"_available": True, "_path": path, "_risk": risk,
           "_read_at": datetime.now(SL).isoformat(timespec="seconds"),
           "_session": "READ ONLY", "by_day": {}}

    import psycopg
    with psycopg.connect(**dsn) as conn:
        conn.autocommit = True
        with conn.cursor() as cur:
            # conn.read_only applies to explicit transactions, and with
            # autocommit on there are none - it silently has no effect, and
            # `show transaction_read_only` returns `off`. Observed, then
            # fixed. This sets it at session level, which autocommit honours,
            # so the SERVER refuses any write this process could attempt.
            cur.execute("set session characteristics as "
                        "transaction read only")
            # Prove it, rather than asserting it.
            cur.execute("show transaction_read_only")
            out["_transaction_read_only"] = cur.fetchone()[0]
            cur.execute("select current_user, current_database()")
            out["_user"], out["_database"] = cur.fetchone()
            cur.execute("""
                select has_table_privilege('registry.team_eod','SELECT'),
                       has_table_privilege('registry.team_eod','INSERT'),
                       has_table_privilege('registry.team_eod','UPDATE'),
                       has_table_privilege('registry.team_eod','DELETE')
            """)
            sel, ins, upd, dele = cur.fetchone()
            out["_privileges"] = {"select": sel, "insert": ins,
                                 "update": upd, "delete": dele}

            # registry.team_eod - the mirror rows themselves
            cur.execute("""
                select work_date::text, lower(person_name), staff_id,
                       employee_id,
                       count(*), count(*) filter (where lower(status)='done'),
                       count(*) filter (where lower(status) in
                                        ('progress','in progress')),
                       count(reference), count(details), count(account),
                       max(loaded_at)::text,
                       array_agg(task_id order by task_id),
                       array_agg(lower(coalesce(status,'')) order by task_id)
                  from registry.team_eod
                 where team = 'Amazon' and work_date = any(%s::date[])
                 group by 1,2,3,4
            """, (dates,))
            for (d, person, staff, emp, n, done, prog, nref, ndet, nacc,
                 loaded, ids, sts) in cur.fetchall():
                out["by_day"][f"{d}_{person}"] = {
                    "tasks": n, "done": done, "in_progress": prog,
                    "staff_id": staff, "employee_id": emp,
                    "evidence_refs": nref, "asin_refs": ndet,
                    "account_filled": nacc,
                    "loaded_at": loaded, "task_ids": list(ids),
                    "statuses": dict(zip(ids, sts))}

            def grab(key, sql, args=()):
                try:
                    cur.execute(sql, args)
                    cols = [c.name for c in cur.description]
                    out[key] = [dict(zip(cols, [
                        v.isoformat() if hasattr(v, "isoformat") else
                        (float(v) if type(v).__name__ == "Decimal" else v)
                        for v in r])) for r in cur.fetchall()]
                except Exception as exc:                      # noqa: BLE001
                    out[key] = {"_error": f"{type(exc).__name__}: "
                                          f"{str(exc)[:200]}"}

            grab("team_eod_daily", """
                select * from registry.team_eod_daily
                 where team = 'Amazon' and work_date = any(%s::date[])
                 order by work_date, person_name
            """, (dates,))
            grab("team_eod_source", """
                select * from registry.team_eod_source where team = 'Amazon'
            """)
            grab("sheet_sync_log", """
                select * from registry.sheet_sync_log
                 where sheet = 'TEAM_EOD_AMAZON'
                 order by run_at desc limit 10
            """)
            grab("staff_directory", """
                select * from staging_ai.v_staff_directory
                 where department = 'Amazon'
            """)

    src = (out.get("team_eod_source") or [{}])
    if isinstance(src, list) and src:
        out["last_synced_at"] = src[0].get("last_synced_at")
        out["rows_last"] = src[0].get("rows_last")
    return out


# ------------------------------------------------- assigned tasks (the board)

#: The five Amazon staff ids, verified against staging_ai.v_staff_directory
#: where department = 'Amazon': 27 staff 27, 30 staff 30, 37 staff 37,
#: 164 staff 164, 176 staff 176.
AH_STAFF = [27, 30, 37, 164, 176]


def read_board_tasks(work_date: str, allow_dev: bool = False) -> dict:
    """Tasks assigned to the Amazon roster on the central board.

    `staging_ai.person_board_post` is the one write authority for assignments
    in this architecture, so it is the assignment source - NOT the EOD review
    website, whose rows are an employee's report of work done, not an
    assignment anybody issued.

    Read-only. Returns per-staff lists plus the producers that posted them,
    because knowing WHO posted a task is what stops a new AH publisher from
    duplicating an existing producer's work.
    """
    sys.path.insert(0, HERE)
    import pg_credential_gate as gate
    prod = gate.state()
    if prod["usable"]:
        dsn, path = gate.dsn(), "production"
    elif allow_dev and gate.dev_state()["usable"]:
        dsn, path = gate.dev_dsn("integration_testing"), "development"
    else:
        return {"_available": False, "_reason": prod["reason"], "by_staff": {}}

    import psycopg
    out = {"_available": True, "_path": path, "by_staff": {},
           "producers": {}, "_work_date": work_date}
    with psycopg.connect(**dsn) as conn:
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("set session characteristics as transaction read only")
            cur.execute("""
                select staff_id, post_id, source_ref, priority, due_on::text,
                       text, detail, created_at::text, created_by, owner_bot,
                       closed_at::text, close_note, objective
                  from staging_ai.person_board_post
                 where staff_id = any(%s)
                   and (due_on = %s::date or (closed_at is null
                        and created_at::date <= %s::date))
                 order by staff_id, created_at
            """, (AH_STAFF, work_date, work_date))
            cols = [c.name for c in cur.description]
            for row in cur.fetchall():
                rec = dict(zip(cols, row))
                out["by_staff"].setdefault(str(rec["staff_id"]), []).append(rec)
                bot = rec.get("owner_bot") or "(none)"
                out["producers"][bot] = out["producers"].get(bot, 0) + 1
            cur.execute("""
                select staff_id, name, designation, department
                  from staging_ai.v_staff_directory
                 where department = 'Amazon' order by staff_id
            """)
            out["directory"] = [{"staff_id": r[0], "name": r[1],
                                 "designation": r[2], "department": r[3]}
                                for r in cur.fetchall()]
    out["_counts"] = {k: len(v) for k, v in out["by_staff"].items()}
    return out


# ---------------------------------------------------------------- the capture

def capture(sheet_id: str, dates: list[str],
            allow_dev_pg: bool = False) -> dict:
    snap = read_register(sheet_id)
    docs, labels, hours_ids, col_names = documents_from_register(snap)
    pg = read_postgres(dates, allow_dev_pg)
    # The assignment records that actually exist for this roster. Read-only:
    # showing them is reporting, not publishing, and the queue tab says so.
    board = read_board_tasks(dates[0], allow_dev_pg) if dates else {
        "_available": False, "_reason": "no date given", "by_staff": {}}
    return {
        "_board": board,
        "_source": {
            "mode": "sheet+postgres",
            "store": "Google Sheet 'EOD Register' tab 'Amazon Team'"
                     " + registry.team_eod (reconciliation only)",
            "read_api": "Sheets v4 read-only via the existing OAuth token; "
                        "PostgreSQL SELECT on a READ ONLY session",
            "captured_at": snap["read_at"],
            "document_count": len(docs),
            "postgres_available": pg["_available"],
            "postgres_path": pg.get("_path", "none"),
            "postgres_risk": pg.get("_risk", ""),
            "postgres_reason": pg.get("_reason", ""),
            "excluded_task_types": ["Note", "Team Related Tasks"],
            "_excluded_note":
                "INTENTIONALLY EXCLUDED at source by "
                "eod_tasks/settings_app.sheetSkipTypes, so these rows are not "
                "in the Register and this mode cannot see them. Flagged, not "
                "worked around; management must approve an export change "
                "(B-15) or Firestore access (B-13) to include them.",
            "fields_unavailable_in_this_mode": [
                "leave / leaveType / leaveNote", "task priority",
                "stable per-task id (so carry-over stays NOT VERIFIED)",
                "Firestore server _updateTime (replaced by a block hash)"],
        },
        "documents": docs,
        "_labels": labels,
        "_hours_ids": sorted(hours_ids),
        "_col_names": col_names,
        "_register_snapshot": snap,
        "_postgres": pg,
    }


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheet-id", required=True)
    ap.add_argument("--dates", nargs="*", default=[])
    ap.add_argument("--out", default="")
    ap.add_argument("--allow-dev-pg", action="store_true",
                    help="use the development read-only PostgreSQL path for "
                         "integration testing while rotation is outstanding")
    a = ap.parse_args()

    cap = capture(a.sheet_id, a.dates, a.allow_dev_pg)
    src = cap["_source"]
    print(f"mode              : {src['mode']}")
    print(f"read at           : {src['captured_at']}")
    print(f"person-days       : {src['document_count']}")
    print(f"task rows         : "
          f"{sum(len(v) for d in cap['documents'].values() for k, v in d.items() if isinstance(v, list))}")
    print(f"postgres          : "
          f"{'available' if src['postgres_available'] else 'BLOCKED - ' + src['postgres_reason']}")
    if a.out:
        stamp = datetime.now(SL).strftime("%Y-%m-%dT%H%M")
        path = os.path.join(DATA, a.out.replace("<stamp>", stamp))
        json.dump(cap, open(path, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        print(f"written           : {os.path.basename(path)}")
