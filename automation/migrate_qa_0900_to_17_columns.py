"""Reshape the live 09-00 Assignment QA tab from 25 columns to 17.

    python automation/migrate_qa_0900_to_17_columns.py --validate
    python automation/migrate_qa_0900_to_17_columns.py --apply

This is a REORDER as well as a removal, which is why it cannot be done
by deleting columns. Three of the seventeen survivors MOVE:

    Highest Priority        11 -> 9
    Feed Health             14 -> 15
    Assignment QA Result    15 -> 16

Deleting the eight unwanted columns by index would leave those three
wherever the arithmetic put them, and every value would still look
plausible under the wrong heading. So each row is rebuilt BY HEADER
NAME from the row that is there, and the result is compared against the
original cell by cell before anything is written.

The conditional formats are the real hazard
-------------------------------------------
All twenty-seven rules are CUSTOM_FORMULA keyed on a column LETTER -
nine on `$K` (Highest Priority), nine on `$N` (Feed Health), nine on
`$O` (Assignment QA Result). Those are exactly the three columns that
move. Left alone, every rule would colour the wrong column against the
wrong values, and the tab would look fine.

Each rule is therefore rewritten with its own new range and its own new
letter, chosen from the rule's CURRENT range so the three groups cannot
be confused with one another. A blanket string replacement would turn
`$N`->`$O` and then that `$O`->`$P`, collapsing two groups into one.

Row alignment
-------------
The tab carries blank separator rows between date groups (rows 10, 16,
22, 28, 34 as at 2026-11-24). The write spans the full height with
blanks for separators, because a contiguous block drifts one row at
every separator and hangs each value on the wrong person.

Backup
------
`--apply` refuses without a verified backup of this workbook. The eight
removed columns include historical values, and the backup is where they
continue to exist.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
TEAM18_ID = "1n8M2v3muDI5tLfKZlad4b5rXFlHupWuJhm1oUsM_jwk"
TAB = "09-00 Assignment QA"
HEADER_ROW = 4
FIRST_DATA_ROW = 5
BACKUPS = Path.home() / ".eod_secrets" / "team18_backups.json"

#: The seventeen, in the approved order. Imported from the runner so the
#: sheet and the generator cannot disagree about what the tab is.
def target_headers() -> list:
    import run_live_checkpoint as rlc
    return list(rlc.QA_HEADERS)


REMOVED = [
    "Completed Rows", "Escalated To Them", "Updates Verified by 09:00",
    "EOD Summary (Prev Day) Received", "EOD Summary (Prev Day) Tasks",
    "My Work Health", "Central Queue Health",
    "EOD Evidence Source Health",
]


class MigrationError(RuntimeError):
    """The tab is not the shape this migration was written for."""


def col(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def a1(t: str) -> str:
    return "'" + t.replace("'", "''") + "'"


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


def read_tab(session):
    meta = session.get(f"{SHEETS}/{TEAM18_ID}", params={"fields":
        "sheets(properties(sheetId,title,gridProperties),"
        "conditionalFormats,basicFilter)"})
    meta.raise_for_status()
    sh = next((x for x in meta.json()["sheets"]
               if x["properties"]["title"] == TAB), None)
    if sh is None:
        raise MigrationError(f"no {TAB!r} tab")

    got = session.get(f"{SHEETS}/{TEAM18_ID}/values:batchGet",
                      params=[("ranges", f"{a1(TAB)}!A1:AZ1000"),
                              ("valueRenderOption", "FORMULA")])
    got.raise_for_status()
    vals = got.json()["valueRanges"][0].get("values") or []
    if len(vals) < HEADER_ROW:
        raise MigrationError("the tab has no header row")
    header = [str(c).strip() for c in vals[HEADER_ROW - 1]]
    rows = [(i, r) for i, r in enumerate(vals[HEADER_ROW:],
                                         start=FIRST_DATA_ROW)
            if any(str(c).strip() for c in r)]
    return sh, header, rows, vals


def remap(header, rows, wanted):
    """Rebuild each row by HEADER NAME. Returns (pairs, audit)."""
    present = [h for h in header if h]
    missing = [w for w in wanted if w not in present]
    if missing:
        raise MigrationError(
            f"the live tab has no column(s) {missing}, so the new layout "
            f"cannot be built from what is there. Refusing to invent "
            f"them or to shift the rest into their place.")

    index = {h: i for i, h in enumerate(header) if h}
    pairs, audit = [], []
    for row_i, values in rows:
        def cell(name):
            i = index[name]
            return str(values[i]) if i < len(values) else ""
        new = [cell(w) for w in wanted]
        pairs.append((row_i, new))
        audit.append((row_i, {w: cell(w) for w in wanted},
                      {r: (str(values[index[r]])
                           if r in index and index[r] < len(values) else "")
                       for r in REMOVED if r in index}))
    return pairs, audit


def aligned(pairs, width):
    if not pairs:
        return None, None
    first, last = min(i for i, _ in pairs), max(i for i, _ in pairs)
    by_row = dict(pairs)
    block = [by_row.get(i, [""] * width) for i in range(first, last + 1)]
    return (f"{a1(TAB)}!A{first}:{col(width)}{last}", block)


#: Which column each conditional-format group keys on, BEFORE the move.
#: Chosen from the rule's own current range, so the three groups stay
#: distinct - a blanket letter replacement would merge two of them.
CF_GROUPS = {
    10: "Highest Priority",       # startColumnIndex 10 -> column K
    13: "Feed Health",            # -> column N
    14: "Assignment QA Result",   # -> column O
}


def cf_requests(sheet_id, cfs, wanted, row_count):
    """Delete every existing rule and re-add it, remapped."""
    out = []
    for i in reversed(range(len(cfs))):
        out.append({"deleteConditionalFormatRule":
                    {"sheetId": sheet_id, "index": i}})

    added = []
    for cf in cfs:
        rngs = cf.get("ranges") or []
        if not rngs:
            continue
        start = rngs[0].get("startColumnIndex")
        name = CF_GROUPS.get(start)
        rule = cf.get("booleanRule")
        if name is None or rule is None:
            # Not one of the three known palettes. Dropped rather than
            # guessed at: a rule whose target cannot be identified would
            # be re-added against whatever column now sits at its old
            # index, which is the failure this migration is avoiding.
            continue
        if name not in wanted:
            continue
        new_i = wanted.index(name)              # 0-based
        old_letter = col(start + 1)
        new_letter = col(new_i + 1)

        cond = dict(rule.get("condition") or {})
        vals = []
        for v in (cond.get("values") or []):
            text = v.get("userEnteredValue", "")
            vals.append({"userEnteredValue":
                         text.replace(f"${old_letter}", f"${new_letter}")})
        cond["values"] = vals

        added.append({"addConditionalFormatRule": {
            "index": 0,
            "rule": {
                "ranges": [{"sheetId": sheet_id,
                            "startRowIndex": HEADER_ROW,
                            "endRowIndex": row_count,
                            "startColumnIndex": new_i,
                            "endColumnIndex": new_i + 1}],
                "booleanRule": {"condition": cond,
                                "format": rule.get("format") or {}}}}})
    # Re-add in reverse so the final on-sheet order matches the original.
    out.extend(reversed(added))
    return out, len(added)


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--validate", action="store_true")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    import google_credentials as gc
    session = gc.authorize().http_client.session

    wanted = target_headers()
    sh, header, rows, vals = read_tab(session)
    sheet_id = sh["properties"]["sheetId"]
    grid = sh["properties"]["gridProperties"]
    cfs = sh.get("conditionalFormats") or []
    live = [h for h in header if h]
    backup = verified_backup()

    print(f"tab            {TAB!r}  sheetId {sheet_id}")
    print(f"grid           {grid.get('rowCount')} x "
          f"{grid.get('columnCount')}  frozen "
          f"rows={grid.get('frozenRowCount')} "
          f"cols={grid.get('frozenColumnCount')}")
    print(f"headers now    {len(live)}")
    print(f"headers after  {len(wanted)}")
    print(f"data rows      {len(rows)}")
    print(f"cond. formats  {len(cfs)}")
    print(f"backup         "
          f"{backup['spreadsheet_id'][:14] + '... verified' if backup else 'NONE VERIFIED'}")

    if len(live) == len(wanted) and live == wanted:
        print("\nnothing to do: the tab already carries the 17.")
        return 0

    try:
        pairs, audit = remap(header, rows, wanted)
    except MigrationError as exc:
        print(f"\nrefused: {exc}")
        return 2

    print(f"\n--- column mapping ---")
    for new_i, name in enumerate(wanted, start=1):
        old_i = live.index(name) + 1
        move = "" if old_i == new_i else f"   <- was {old_i}"
        print(f"  {new_i:>2} {col(new_i)}  {name:<36}{move}")
    print(f"\n--- removed from the active report ({len(REMOVED)}) ---")
    for r in REMOVED:
        here = (f"col {live.index(r) + 1}" if r in live else "ABSENT")
        print(f"  {r:<36} {here}")

    rng, block = aligned(pairs, len(wanted))
    tail_from = len(wanted) + 1
    tail_to = max(grid.get("columnCount") or 26, len(live))
    print(f"\n--- writes ---")
    print(f"  header   {a1(TAB)}!A{HEADER_ROW}:{col(len(wanted))}{HEADER_ROW}")
    print(f"  data     {rng}  ({len(block)} rows)")
    print(f"  clear    {col(tail_from)}{HEADER_ROW}:"
          f"{col(tail_to)}{grid.get('rowCount')}  (the old tail)")

    reqs, n_cf = cf_requests(sheet_id, cfs, wanted,
                             grid.get("rowCount") or 1000)
    print(f"\n--- conditional formats ---")
    print(f"  delete {len(cfs)}, re-add {n_cf} remapped")
    for start, name in sorted(CF_GROUPS.items()):
        if name in wanted:
            print(f"    {name:<24} ${col(start + 1)} -> "
                  f"${col(wanted.index(name) + 1)}")
    if n_cf != len(cfs):
        print(f"  NOTE {len(cfs) - n_cf} rule(s) could not be identified "
              f"by their column and will NOT be re-added")

    # Prove the remap preserved every surviving value, before writing.
    bad = 0
    for row_i, kept, dropped in audit:
        orig = {h: (str(r[i]) if i < len(r) else "")
                for h, i in [(h, live.index(h)) for h in wanted]
                for r in [dict(rows)[row_i]]}
        for name in wanted:
            if kept[name] != orig[name]:
                bad += 1
                if bad <= 3:
                    print(f"  MISMATCH row {row_i} {name}: "
                          f"{kept[name]!r} vs {orig[name]!r}")
    print(f"\nvalue check    {len(audit) * len(wanted) - bad} of "
          f"{len(audit) * len(wanted)} surviving cells identical")
    if bad:
        print("refused: the remap changed a value it was only meant to "
              "move.")
        return 1

    if not args.apply:
        print("\nVALIDATE ONLY: nothing changed.")
        print("sample migrated row:")
        for name, v in list(zip(wanted, block[0]))[:17]:
            print(f"    {name:<36} {str(v)[:34]}")
        return 0

    if not backup:
        print("\nrefused: no verified backup. The eight removed columns "
              "hold historical values and the backup is where they keep "
              "existing. Run automation/backup_team18_workbook.py "
              "--create")
        return 2

    # 1. header + data, in one call
    r = session.post(f"{SHEETS}/{TEAM18_ID}/values:batchUpdate",
                     json={"valueInputOption": "RAW", "data": [
                         {"range": f"{a1(TAB)}!A{HEADER_ROW}:"
                                   f"{col(len(wanted))}{HEADER_ROW}",
                          "values": [wanted]},
                         {"range": rng, "values": block}]})
    if r.status_code != 200:
        print(f"FAILED writing [{r.status_code}]: {r.text[:300]}")
        return 1
    print(f"\nwrote          {r.json().get('totalUpdatedCells')} cells")

    # 2. clear the old tail
    c = session.post(f"{SHEETS}/{TEAM18_ID}/values:batchClear",
                     json={"ranges": [
                         f"{a1(TAB)}!{col(tail_from)}{HEADER_ROW}:"
                         f"{col(tail_to)}{grid.get('rowCount')}"]})
    if c.status_code != 200:
        print(f"FAILED clearing the tail [{c.status_code}]: "
              f"{c.text[:200]}")
        return 1
    print(f"cleared        columns {col(tail_from)}-{col(tail_to)}")

    # 3. conditional formats and the filter
    reqs.append({"setBasicFilter": {"filter": {"range": {
        "sheetId": sheet_id,
        "startRowIndex": HEADER_ROW - 1,
        "endRowIndex": max(r for r, _ in pairs),
        "startColumnIndex": 0,
        "endColumnIndex": len(wanted)}}}})
    b = session.post(f"{SHEETS}/{TEAM18_ID}:batchUpdate",
                     json={"requests": reqs})
    if b.status_code != 200:
        print(f"FAILED formats/filter [{b.status_code}]: {b.text[:300]}")
        return 1
    print(f"formats        {n_cf} rule(s) remapped, filter set to "
          f"{len(wanted)} columns")

    # 4. read back
    sh2, header2, rows2, _ = read_tab(session)
    live2 = [h for h in header2 if h]
    ok = live2 == wanted and len(rows2) == len(rows)
    print(f"\nread-back      {len(live2)} headers, {len(rows2)} rows "
          f"(was {len(rows)})")
    if live2 != wanted:
        print(f"  PROBLEM headers are {live2}")
    cfs2 = sh2.get("conditionalFormats") or []
    print(f"               {len(cfs2)} conditional format(s)")
    for cf in cfs2[:1]:
        v = ((cf.get("booleanRule") or {}).get("condition") or {})
        print(f"               first rule keys on "
              f"{[x.get('userEnteredValue', '')[:18] for x in (v.get('values') or [])]}")
    print(f"verified       {ok}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
