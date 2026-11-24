"""Back up the Utharsika workbook before a schema migration.

    python automation/backup_team18_workbook.py --dry-run
    python automation/backup_team18_workbook.py --create

What it does
------------
Creates a NEW spreadsheet and copies every tab's values into it, then
reads the copy back and compares it cell for cell against the source.
A backup nobody verified is a file, not a backup.

Why it copies values rather than the file
-----------------------------------------
`drive.files.copy` would clone formatting, formulas and notes in one
call, and it needs the Drive scope. This project's token is
`auth/spreadsheets` and nothing wider, deliberately: that scope cannot
read or alter any other file in the account. So the backup is a value
copy made through the Sheets API, and the limitation is stated rather
than worked around:

* **values and formulas are copied** (read with `FORMULA`, so a cell
  holding `=HYPERLINK(...)` arrives as that formula, not as its result);
* **formatting, conditional formats, filters, notes, protected ranges
  and data validation are NOT copied.**

For a pre-migration rollback that is the right trade: the migration
being guarded against is additive and touches columns, so what must
survive is the DATA. `automation/style_team18_workbook.py` rebuilds the
formatting from the header text on demand.

Read budget
-----------
Every tab is fetched in ONE `values:batchGet`, because the Sheets read
quota counts requests per minute and reading twenty-four tabs one at a
time has tripped 429 on this workbook before.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
SL = ZoneInfo("Asia/Colombo")

#: The workbook being protected. Passed explicitly so this script can
#: never be pointed somewhere by accident.
SOURCE_ID = "1n8M2v3muDI5tLfKZlad4b5rXFlHupWuJhm1oUsM_jwk"

#: Where the backup's id is recorded, outside the repo.
LEDGER = Path.home() / ".eod_secrets" / "team18_backups.json"


def a1(title: str) -> str:
    return "'" + title.replace("'", "''") + "'"


def col(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def read_source(session, source_id: str) -> tuple[dict, dict]:
    """`(metadata, {title: rows})`, in two requests."""
    meta = session.get(f"{SHEETS}/{source_id}", params={"fields":
        "properties(title,timeZone,locale),"
        "sheets(properties(sheetId,title,index,gridProperties("
        "rowCount,columnCount,frozenRowCount)))"})
    if meta.status_code != 200:
        raise RuntimeError(
            f"cannot read the source workbook [{meta.status_code}]: "
            f"{meta.text[:200]}")
    meta = meta.json()

    ranges = []
    for sh in meta["sheets"]:
        p = sh["properties"]
        g = p.get("gridProperties", {})
        ranges.append(f"{a1(p['title'])}!A1:"
                      f"{col(g.get('columnCount') or 26)}"
                      f"{g.get('rowCount') or 1000}")

    # FORMULA, so a HYPERLINK arrives as its formula and not its text.
    got = session.get(f"{SHEETS}/{source_id}/values:batchGet",
                      params=[("ranges", r) for r in ranges]
                      + [("valueRenderOption", "FORMULA")])
    if got.status_code != 200:
        raise RuntimeError(
            f"cannot read the source values [{got.status_code}]: "
            f"{got.text[:200]}")
    vrs = got.json().get("valueRanges", [])
    if len(vrs) != len(meta["sheets"]):
        raise RuntimeError(
            f"asked for {len(meta['sheets'])} tabs, got {len(vrs)} back; "
            f"refusing to call a partial read a backup")

    data = {}
    for sh, vr in zip(meta["sheets"], vrs):
        data[sh["properties"]["title"]] = vr.get("values") or []
    return meta, data


def create_backup(session, meta: dict, data: dict) -> dict:
    """Create the copy and write every tab into it."""
    stamp = datetime.now(SL).strftime("%Y-%m-%d %H%M")
    title = f"BACKUP {stamp} — {meta['properties']['title']}"[:95]

    sheets = []
    for i, sh in enumerate(meta["sheets"]):
        p = sh["properties"]
        g = p.get("gridProperties", {})
        sheets.append({"properties": {
            "sheetId": i + 1, "title": p["title"], "index": i,
            "gridProperties": {
                "rowCount": max(g.get("rowCount") or 1000, 1),
                "columnCount": max(g.get("columnCount") or 26, 1),
                "frozenRowCount": g.get("frozenRowCount") or 0}}})

    resp = session.post(SHEETS, json={
        "properties": {"title": title,
                       "timeZone": meta["properties"].get("timeZone"),
                       "locale": meta["properties"].get("locale")},
        "sheets": sheets})
    if resp.status_code != 200:
        raise RuntimeError(
            f"could not create the backup [{resp.status_code}]: "
            f"{resp.text[:300]}")
    created = resp.json()
    backup_id = created["spreadsheetId"]

    # RAW, not USER_ENTERED. USER_ENTERED lets Google RE-PARSE each
    # value, so the string "2026-11-24" came back as the date serial
    # 46350 and the verification - correctly - refused to call that a
    # faithful copy. RAW stores every cell as the exact string that was
    # read, so the round trip is byte-identical and the comparison
    # means something.
    #
    # A formula therefore lands as its own text, e.g. the characters
    # `=HYPERLINK(...)`. That is the right way round for a backup: a
    # RESTORE writes with USER_ENTERED, which turns that text back into
    # a live formula. Fidelity now, revival on the way back.
    payload = []
    for sh in meta["sheets"]:
        t = sh["properties"]["title"]
        rows = data.get(t) or []
        if not rows:
            continue
        width = max(len(r) for r in rows)
        payload.append({
            "range": f"{a1(t)}!A1:{col(width)}{len(rows)}",
            "values": rows})

    for chunk in _chunks(payload, 8):
        r = session.post(f"{SHEETS}/{backup_id}/values:batchUpdate",
                         json={"valueInputOption": "RAW",
                               "data": chunk})
        if r.status_code != 200:
            raise RuntimeError(
                f"backup created ({backup_id}) but a value write failed "
                f"[{r.status_code}]: {r.text[:200]}. The backup is "
                f"INCOMPLETE and must not be relied on.")

    return {"spreadsheet_id": backup_id, "title": title,
            "url": created.get("spreadsheetUrl", ""),
            "tabs": len(meta["sheets"])}


def verify(session, source: dict, backup_id: str,
           meta: dict) -> tuple[bool, list]:
    """Read the copy back and compare it to the source, cell for cell."""
    ranges = []
    for sh in meta["sheets"]:
        p = sh["properties"]
        g = p.get("gridProperties", {})
        ranges.append(f"{a1(p['title'])}!A1:"
                      f"{col(g.get('columnCount') or 26)}"
                      f"{g.get('rowCount') or 1000}")
    got = session.get(f"{SHEETS}/{backup_id}/values:batchGet",
                      params=[("ranges", r) for r in ranges]
                      + [("valueRenderOption", "FORMULA")])
    if got.status_code != 200:
        return False, [f"could not read the backup back "
                       f"[{got.status_code}]"]
    vrs = got.json().get("valueRanges", [])

    problems = []
    for sh, vr in zip(meta["sheets"], vrs):
        t = sh["properties"]["title"]
        want = _norm(source.get(t) or [])
        have = _norm(vr.get("values") or [])
        if want != have:
            # Say WHERE, not just that they differ.
            if len(want) != len(have):
                problems.append(
                    f"{t}: {len(want)} rows in the source, "
                    f"{len(have)} in the backup")
                continue
            for i, (a, b) in enumerate(zip(want, have)):
                if a != b:
                    problems.append(
                        f"{t}: row {i + 1} differs "
                        f"(source {a[:2]!r} vs backup {b[:2]!r})")
                    break
    return not problems, problems


def _norm(rows: list) -> list:
    out = []
    for row in rows:
        cells = ["" if c is None else str(c) for c in row]
        while cells and cells[-1] == "":
            cells.pop()
        out.append(cells)
    while out and not out[-1]:
        out.pop()
    return out


def _chunks(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def record(entry: dict) -> None:
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    existing = []
    if LEDGER.is_file():
        try:
            existing = json.loads(LEDGER.read_text(encoding="utf-8")) \
                .get("backups", [])
        except (json.JSONDecodeError, OSError):
            existing = []
    existing.append(entry)
    LEDGER.write_text(json.dumps({"backups": existing}, indent=2),
                      encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--create", action="store_true",
                    help="create and verify the backup")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--source", default=SOURCE_ID)
    args = ap.parse_args()

    import google_credentials as gc
    session = gc.authorize().http_client.session

    meta, data = read_source(session, args.source)
    cells = sum(sum(len(r) for r in rows) for rows in data.values())
    print(f"source      {meta['properties']['title'][:56]!r}")
    print(f"tabs        {len(meta['sheets'])}")
    print(f"non-empty   {sum(1 for v in data.values() if v)} tabs hold values")
    print(f"cells       ~{cells}")
    for sh in meta["sheets"][:8]:
        t = sh["properties"]["title"]
        print(f"  {t[:40]:<42} {len(data.get(t) or []):>5} rows")
    if len(meta["sheets"]) > 8:
        print(f"  ... and {len(meta['sheets']) - 8} more")

    if not args.create:
        print("\ndry run: nothing created. Pass --create to back up.")
        return 0

    result = create_backup(session, meta, data)
    print(f"\ncreated     {result['spreadsheet_id']}")
    print(f"title       {result['title']}")

    ok, problems = verify(session, data, result["spreadsheet_id"], meta)
    print(f"verified    {ok}")
    for p in problems[:10]:
        print(f"  MISMATCH  {p}")

    result["verified"] = ok
    result["problems"] = problems[:20]
    result["created_at"] = datetime.now(SL).isoformat(timespec="seconds")
    result["source_id"] = args.source
    result["copies"] = "values and formulas only; not formatting"
    record(result)
    print(f"recorded    {LEDGER}")
    if not ok:
        print("\nTHE BACKUP DID NOT VERIFY. Do not migrate against it.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
