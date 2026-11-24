"""Fill the 15:00 tab's EOD-evidence columns from the PH Dashboard.

    python automation/run_ph_evidence.py --status
    python automation/run_ph_evidence.py --dry-run
    python automation/run_ph_evidence.py --live

Runs AFTER the 15:00 checkpoint, inside the existing
`Team18_EOD_Validation_1500` job. No second scheduled task.

Why after, and why it cannot fail the checkpoint
------------------------------------------------
The checkpoint writes the 15:00 report's own columns; this fills the
appended EOD-evidence ones on the rows it just wrote. So it must run
second, and its exit code is logged but not propagated - the EOD
validation report is what a lead opens at 15:00, and a missing evidence
source must not take it down.

Evidence only
-------------
The register is the employee's end-of-day summary. It can corroborate
an assigned task and it can never create, close or fail one. This
runner therefore writes ONLY the evidence columns and never touches
`Tasks in scope`, `Decision`, or anything else the checkpoint wrote.

A source that did not answer
----------------------------
Exits 4 and writes NOTHING. It does not write zeros, and it does not
write a warning row in place of the data: the last verified reading
stays on the tab. `ph_reader.preflight` names the missing grant or
credential rather than failing with a bare permission error.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import eod_semantics as sem             # noqa: E402
from collector import identity_bridge as ib            # noqa: E402
from collector import ph_daily_register as phdr        # noqa: E402
from collector import ph_reader as pr                  # noqa: E402

SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
TEAM18_ID = "1n8M2v3muDI5tLfKZlad4b5rXFlHupWuJhm1oUsM_jwk"
TAB = "15-00 EOD Validation"
HEADER_ROW = 4
SL = ZoneInfo("Asia/Colombo")
TEAM_ID = 18

#: Only these. Everything else on the tab belongs to the checkpoint.
EVIDENCE_COLUMNS = (
    "EOD Summary", "EOD Summary Submitted At", "EOD Summary Tasks",
    "EOD Summary Hours", "EOD Summary Product IDs",
    "EOD Summary Proof State", "EOD Summary Timing",
    "EOD Summary Match", "EOD Evidence Note",
)


def a1(t):
    return "'" + t.replace("'", "''") + "'"


def col(n):
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def cells(header, row):
    idx = {h: i for i, h in enumerate(header)}

    def get(name, default=""):
        i = idx.get(name)
        return (str(row[i]).strip()
                if i is not None and i < len(row) else default)
    return get


def read_tab(session):
    got = session.get(f"{SHEETS}/{TEAM18_ID}/values:batchGet",
                      params=[("ranges", f"{a1(TAB)}!A{HEADER_ROW}:BZ1000")])
    got.raise_for_status()
    rows = got.json()["valueRanges"][0].get("values") or []
    header = [str(c).strip() for c in (rows[0] if rows else [])]
    data = [(i, r) for i, r in enumerate(rows[1:], start=HEADER_ROW + 1)
            if any(str(c).strip() for c in r)]
    return header, data


def contiguous_blocks(header):
    """The evidence columns, grouped into runs so the write is minimal
    and never spans a column the checkpoint owns."""
    idx = sorted(header.index(c) + 1 for c in EVIDENCE_COLUMNS
                 if c in header)
    runs, cur = [], []
    for n in idx:
        if cur and n == cur[-1] + 1:
            cur.append(n)
        else:
            if cur:
                runs.append(cur)
            cur = [n]
    if cur:
        runs.append(cur)
    return runs


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--date", default=None)
    args = ap.parse_args()

    work_date = args.date or datetime.now(SL).date().isoformat()
    cutoff = datetime.fromisoformat(f"{work_date}T15:00:00")

    pf = pr.preflight()
    try:
        where = pr.describe(pr.load_config())
    except pr.ReaderError:
        where = "(no configuration)"

    print(f"work date      {work_date}")
    print(f"ph_dashboard   {where}")
    print(f"preflight      {pf.state}")
    print(f"               {pf.detail[:220]}")
    if pf.tables:
        for t, g in pf.tables.items():
            need = "required" if t in pr.REQUIRED_TABLES else "optional"
            print(f"  {t:<24} SELECT={g['select']} ({need})")
    if pf.optional_missing:
        print(f"  creator attribution unavailable "
              f"({pf.optional_missing}) -> {phdr.CREATOR_NOT_VERIFIABLE}")

    if args.status:
        return 0

    if not pf.usable:
        print(f"\nSOURCE UNAVAILABLE: nothing written. The last verified "
              f"reading stays on {TAB!r}.")
        print("A source that did not answer has no rows, and no rows is "
              "not zero rows.")
        return 4

    # ---- read, read-only -------------------------------------------
    import psycopg
    dsn = pr.build_dsn(pr.load_config())
    with psycopg.connect(dsn, autocommit=True, connect_timeout=20,
                         options="-c default_transaction_read_only=on"
                         ) as cx:
        alloc = pr.query(cx, ib.ALLOC_SQL, {"team_id": TEAM_ID})
        emp_ids = [r["alloc_employee_id"] for r in alloc]
        reg_rows = pr.query(cx, phdr.ROWS_SQL,
                            phdr.query_params(employee_ids=emp_ids,
                                              work_date=work_date,
                                              tz="Asia/Colombo"))
    print(f"\nregister rows  {len(reg_rows)} for {work_date}")

    from collector import live_team18 as live
    db = live.LiveDb()
    map_rows = []
    if db.connect(attempts=2):
        try:
            map_rows = db.query(
                ib.MAP_SQL,
                {"staff_user_ids": [r["staff_user_id"] for r in alloc
                                    if r.get("staff_user_id")]})
        finally:
            db.close()
    identities = ib.build(alloc, map_rows)
    by_staff = {i.staff_id: a for a, i in identities.items()
                if i.staff_id}
    print(f"identities     "
          f"{sum(1 for i in identities.values() if i.is_resolved)}"
          f"/{len(identities)} resolved")

    registers = phdr.collect(reg_rows, identities=identities,
                             cutoff_at=cutoff)

    # ---- build the evidence cells ----------------------------------
    import google_credentials as gc
    session = gc.authorize().http_client.session
    header, rows = read_tab(session)
    missing_cols = [c for c in EVIDENCE_COLUMNS if c not in header]
    if missing_cols:
        print(f"refused: {TAB!r} has no column(s) {missing_cols}. Run the "
              f"semantics correction first.")
        return 2

    runs = contiguous_blocks(header)
    print(f"evidence cols  {len(EVIDENCE_COLUMNS)} in "
          f"{len(runs)} contiguous run(s): "
          f"{[f'{col(r[0])}-{col(r[-1])}' for r in runs]}")

    values = {}
    for row_i, r in rows:
        get = cells(header, r)
        if get("Work Date") != work_date:
            continue
        sid = get("Staff ID")
        alloc_id = by_staff.get(int(sid)) if sid.isdigit() else None
        reg = registers.get(alloc_id) if alloc_id else None
        if reg and reg.tasks:
            timing, note = sem.summary_timing(
                min(t.submitted_at for t in reg.tasks if t.submitted_at),
                cutoff)
            proofs = sum(1 for t in reg.tasks if (t.proof or "").strip())
            values[row_i] = {
                "EOD Summary": sem.EOD_SUMMARY_PRESENT,
                "EOD Summary Submitted At": min(
                    str(t.submitted_at) for t in reg.tasks
                    if t.submitted_at),
                "EOD Summary Tasks": len(reg.tasks),
                "EOD Summary Hours": round(
                    sum(t.hours or 0 for t in reg.tasks), 2),
                "EOD Summary Product IDs": sum(
                    len(t.product_ids or []) for t in reg.tasks),
                "EOD Summary Proof State": (
                    sem.PROOF_PRESENT_NOT_INSPECTED if proofs
                    else sem.PROOF_MISSING),
                "EOD Summary Timing": timing,
                "EOD Summary Match": sem.EOD_SUMMARY_PRESENT_UNMATCHED,
                "EOD Evidence Note": (note or "")[:240],
            }
        else:
            values[row_i] = {
                "EOD Summary": sem.EOD_SUMMARY_MISSING,
                "EOD Summary Submitted At": "",
                "EOD Summary Tasks": 0,
                "EOD Summary Hours": 0,
                "EOD Summary Product IDs": 0,
                "EOD Summary Proof State": sem.PROOF_MISSING,
                "EOD Summary Timing": sem.EOD_SUMMARY_MISSING,
                "EOD Summary Match": sem.EOD_SUMMARY_MISSING,
                "EOD Evidence Note": (
                    "no EOD summary for this date. Review, not a FAIL: "
                    "no submission deadline is approved."),
            }
    print(f"rows to fill   {len(values)} (work date {work_date})")

    if not values:
        print("nothing to fill: no row on the tab carries this work date")
        return 3

    payload = []
    first, last = min(values), max(values)
    for run in runs:
        names = [header[c - 1] for c in run]
        block = []
        for i in range(first, last + 1):
            v = values.get(i)
            block.append([v[n] for n in names] if v
                         else [""] * len(names))
        payload.append({
            "range": f"{a1(TAB)}!{col(run[0])}{first}:"
                     f"{col(run[-1])}{last}",
            "values": block})

    for p in payload:
        print(f"  write {p['range'].split('!')[1]}  "
              f"{len(p['values'])} rows x {len(p['values'][0])} cols")

    if not args.live:
        print("\nDRY RUN: nothing written.")
        return 0

    r = session.post(f"{SHEETS}/{TEAM18_ID}/values:batchUpdate",
                     json={"valueInputOption": "RAW", "data": payload})
    if r.status_code != 200:
        print(f"FAILED [{r.status_code}]: {r.text[:300]}")
        return 1
    print(f"\nwrote          {r.json().get('totalUpdatedCells')} cells")

    header2, rows2 = read_tab(session)
    same = len(rows2) == len(rows) and header2 == header
    print(f"read-back      {len(rows2)} rows (was {len(rows)}), "
          f"headers unchanged={header2 == header}")
    print(f"verified       {same}")
    return 0 if same else 1


if __name__ == "__main__":
    raise SystemExit(main())
