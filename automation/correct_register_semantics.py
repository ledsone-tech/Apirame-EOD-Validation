"""Correct the column labels that imply the register assigns tasks.

    python automation/correct_register_semantics.py --validate
    python automation/correct_register_semantics.py --apply

The earlier migration appended columns whose names say the PH Dashboard
Daily Task Register is an assignment source. It is not: it is the
employee's end-of-day work summary. This renames those headers in place
and appends the columns needed to keep completion separate from
corroboration.

Renaming is safe where appending was necessary
----------------------------------------------
A rename writes ROW 4 ONLY and moves nothing, so every data value stays
in the column it was written to. The values underneath were already
computed from the register as evidence - what was wrong was the label
over them, and in two cases the question being asked.

`PH Register - Registered by 09:00` was the worst of them: no employee
is expected to file an EOD summary before 09:00, so the column asked a
question whose honest answer is always no, and invited a lead to chase
people over it. At 09:00 the useful question about the register is
whether YESTERDAY's summary arrived, which is what the new label asks.

What gets appended
------------------
Three columns that have nowhere to live otherwise:

* `Assigned Task Verification` - the verdict on work actually assigned,
  from `eod_semantics.verify_assigned_task`
* `EOD Summary Match` - whether a summary could be LINKED to the task
  by product id or account, or `EOD_SUMMARY_PRESENT_UNMATCHED`
* `EOD Evidence Note` - why, in words a lead can act on

Backup first. `--apply` refuses without a verified one.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import team18_migration as mig          # noqa: E402

SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
TEAM18_ID = "1n8M2v3muDI5tLfKZlad4b5rXFlHupWuJhm1oUsM_jwk"
BACKUPS = Path.home() / ".eod_secrets" / "team18_backups.json"

#: `{tab: {old heading: new heading}}`. Applied by POSITION of the old
#: heading, so a heading that is not where we expect aborts the whole
#: thing rather than being written somewhere plausible.
RENAMES = {
    "09-00 Assignment QA": {
        # Asked whether an evening summary had arrived before 09:00.
        "PH Register - Registered by 09:00":
            "EOD Summary (Prev Day) Received",
        "PH Register Count": "EOD Summary (Prev Day) Tasks",
        "PH Register Health": "EOD Evidence Source Health",
    },
    "Today's Assignments": {
        "PH Register Row ID": "EOD Summary Ref (Self-Reported)",
    },
    "15-00 EOD Validation": {
        "PH Register Submitted": "EOD Summary",
        "PH Register Submitted At": "EOD Summary Submitted At",
        "PH Register Tasks": "EOD Summary Tasks",
        "PH Register Hours": "EOD Summary Hours",
        "PH Register Product IDs": "EOD Summary Product IDs",
        "PH Register Proof URLs": "EOD Summary Proof State",
        # Was "PH Register Late" - a verdict nobody approved.
        "PH Register Late": "EOD Summary Timing",
    },
}

#: Appended, in this order, after whatever the tab already has.
APPEND = {
    "15-00 EOD Validation": (
        "Assigned Task Verification",
        "EOD Summary Match",
        "EOD Evidence Note",
    ),
}


def a1(t: str) -> str:
    return "'" + t.replace("'", "''") + "'"


def col(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def verified_backup():
    if not BACKUPS.is_file():
        return None
    try:
        entries = json.loads(BACKUPS.read_text(encoding="utf-8")) \
            .get("backups", [])
    except (json.JSONDecodeError, OSError):
        return None
    good = [b for b in entries if b.get("verified") is True
            and b.get("source_id") == TEAM18_ID]
    return good[-1] if good else None


def read_live(session):
    meta = session.get(f"{SHEETS}/{TEAM18_ID}", params={"fields":
        "sheets(properties(sheetId,title,gridProperties(columnCount)))"})
    meta.raise_for_status()
    props = {s["properties"]["title"]: s["properties"]
             for s in meta.json()["sheets"]}
    titles = sorted(set(RENAMES) | set(APPEND))
    got = session.get(f"{SHEETS}/{TEAM18_ID}/values:batchGet",
                      params=[("ranges",
                               f"{a1(t)}!A{mig.HEADER_ROW}:BZ"
                               f"{mig.HEADER_ROW}") for t in titles])
    got.raise_for_status()
    live = {}
    for t, vr in zip(titles, got.json()["valueRanges"]):
        rows = vr.get("values") or [[]]
        live[t] = {
            "sheet_id": props[t]["sheetId"],
            "headers": [str(c).strip() for c in (rows[0] if rows else [])],
            "grid": props[t].get("gridProperties", {})
                           .get("columnCount", 26)}
    return live


def plan(live):
    """`(rename_cells, append_cells, widen, problems, already)`."""
    rename_cells, append_cells, widen = [], [], []
    problems, already = [], []

    for tab, mapping in RENAMES.items():
        hdr = live[tab]["headers"]
        for old, new in mapping.items():
            if new in hdr:
                already.append(f"{tab}: {new!r} already in place")
                continue
            if old not in hdr:
                problems.append(
                    f"{tab}: expected a column headed {old!r} and found "
                    f"neither it nor {new!r}. Refusing to guess which "
                    f"column was meant.")
                continue
            i = hdr.index(old) + 1
            rename_cells.append(
                (tab, f"{a1(tab)}!{col(i)}{mig.HEADER_ROW}", new, old, i))

    for tab, additions in APPEND.items():
        hdr = [h for h in live[tab]["headers"] if h]
        tail = tuple(hdr[-len(additions):])
        if tail == tuple(additions):
            already.append(f"{tab}: {len(additions)} appended already")
            continue
        clash = [a for a in additions if a in hdr]
        if clash:
            problems.append(
                f"{tab}: {clash} already present but not as the final "
                f"columns; appending would duplicate a heading and the "
                f"styler resolves columns BY heading.")
            continue
        start = len(hdr) + 1
        end = start + len(additions) - 1
        append_cells.append(
            (tab, f"{a1(tab)}!{col(start)}{mig.HEADER_ROW}:"
                  f"{col(end)}{mig.HEADER_ROW}", list(additions), start))
        if end > live[tab]["grid"]:
            widen.append({"appendDimension": {
                "sheetId": live[tab]["sheet_id"],
                "dimension": "COLUMNS",
                "length": end - live[tab]["grid"]}})
    return rename_cells, append_cells, widen, problems, already


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--validate", action="store_true")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    import google_credentials as gc
    session = gc.authorize().http_client.session

    live = read_live(session)
    renames, appends, widen, problems, already = plan(live)

    backup = verified_backup()
    print(f"backup     {backup['spreadsheet_id'][:14]}... verified "
          f"{backup.get('created_at')}" if backup else
          "backup     NONE VERIFIED")

    if already:
        print("\nalready correct:")
        for a in already:
            print(f"  {a}")
    if problems:
        print("\nREFUSED:")
        for p in problems:
            print(f"  {p}")
        return 2

    print(f"\n--- renames, row {mig.HEADER_ROW} only, nothing moves ---")
    for tab, rng, new, old, i in renames:
        print(f"  {tab:<22} col {i:>2}  {old}")
        print(f"  {'':<22}         -> {new}")
    if not renames:
        print("  (none)")

    print("\n--- appended ---")
    for tab, rng, vals, start in appends:
        print(f"  {tab:<22} from column {start}: {', '.join(vals)}")
    if not appends:
        print("  (none)")
    print(f"\n--- grid widening --- {len(widen)} request(s)")

    if not renames and not appends:
        print("\nnothing to do.")
        return 0

    if not args.apply:
        print("\nVALIDATE ONLY: nothing changed.")
        return 0
    if not backup:
        print("\nrefused: no verified backup recorded. Run "
              "automation/backup_team18_workbook.py --create")
        return 2

    if widen:
        r = session.post(f"{SHEETS}/{TEAM18_ID}:batchUpdate",
                         json={"requests": widen})
        if r.status_code != 200:
            print(f"FAILED widening [{r.status_code}]: {r.text[:200]}")
            return 1
        print(f"\nwidened    {len(widen)} grid(s)")

    data = [{"range": rng, "values": [[new]]}
            for _, rng, new, _, _ in renames]
    data += [{"range": rng, "values": [vals]}
             for _, rng, vals, _ in appends]
    r = session.post(f"{SHEETS}/{TEAM18_ID}/values:batchUpdate",
                     json={"valueInputOption": "RAW", "data": data})
    if r.status_code != 200:
        print(f"FAILED [{r.status_code}]: {r.text[:300]}")
        return 1
    print(f"wrote      {len(data)} header cell(s)")

    after = read_live(session)
    ok = True
    for tab, mapping in RENAMES.items():
        hdr = after[tab]["headers"]
        for old, new in mapping.items():
            if new not in hdr:
                print(f"  PROBLEM  {tab}: {new!r} not present after write")
                ok = False
            elif old in hdr:
                print(f"  PROBLEM  {tab}: the old heading {old!r} is "
                      f"STILL there, so two columns now describe the "
                      f"same thing")
                ok = False
    for tab, additions in APPEND.items():
        hdr = [h for h in after[tab]["headers"] if h]
        if tuple(hdr[-len(additions):]) != tuple(additions):
            print(f"  PROBLEM  {tab}: appended columns not in place")
            ok = False
    print(f"verified   {ok}")
    for tab in sorted(set(RENAMES) | set(APPEND)):
        print(f"  {tab:<24} "
              f"{len([h for h in after[tab]['headers'] if h])} headers")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
