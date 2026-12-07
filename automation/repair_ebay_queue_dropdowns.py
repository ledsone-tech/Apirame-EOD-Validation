"""Repair the eBay Central Task Queue's data-validation rules.

WHAT WAS WRONG, read from the live workbook on 2026-12-04:

  * `Assigned To` (C) had **no** rule at all. A lead typed a name
    free-hand, and a name the roster does not spell that way resolves to
    no staff id, so the row is refused. That is the TMP-22-0001 failure:
    Team 22's dropdown offered `Illakiya`, the roster said `Ilakkiya`,
    the lead picked a valid dropdown value and the task reached nobody.
  * `Publisher` (D) had **no** rule, so any name could be typed into the
    column that decides who is allowed to publish.
  * Every existing rule (I, L, N, Q) stopped at **row 60** on a
    500-row grid. Rows 61+ silently had no dropdown, which is what
    "the dropdowns are missing" looks like to somebody adding a task.

WHY THE VALUES ARE NOT LITERALS IN THIS FILE: a committed list of names
goes stale, and a stale queue dropdown is the documented way a task
reaches nobody. `Assigned To` is built from the same `_roster()` the
publisher resolves against, so the sheet and the resolver agree by
construction. `Publisher` is built from the pilot config's **authorised**
publishers only. Neither list is written down here, and neither can be,
because CLAUDE.md forbids committing staff names.

Staff 205 is deliberately held out of `Assigned To`: no eBay Dashboard
assignee id exists for that person, and the owner's instruction of
2026-12-04 was to keep them blocked until one does. Their name is in the
sources file so the system knows who they are; it is not an invitation
to assign them work that could not be matched.

READ-ONLY BY DEFAULT. Nothing is written without `--live`, and `--live`
takes a full backup of every existing rule first, outside the repo.

    python automation/repair_ebay_queue_dropdowns.py            # dry run
    python automation/repair_ebay_queue_dropdowns.py --live     # apply
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(HERE))

from collector import task_queue as tq          # noqa: E402
from collector import team_profile as _tp        # noqa: E402

TEAM = "ebay"
TAB = "Central Task Queue"
HEADER_ROW = 4                  # headers live on row 4; data starts at 5
FIRST_DATA_ROW = 5

#: The columns this script is allowed to touch, by header name. Anything
#: not named here is left exactly as the workbook has it - including the
#: `O`/`P` formulas, `Task ID`, `BP Ref` and `Created At`.
ASSIGNEE_COL = "Assigned To"
PUBLISHER_COL = "Publisher"

BACKUP_DIR = pathlib.Path.home() / ".eod_secrets" / "ebay_queue_backups"


def delivery_config() -> dict:
    """The git-ignored delivery file, for the spreadsheet id only."""
    prof = _tp.get_profile(TEAM)
    for attr in ("delivery_file", "sources_file"):
        p = getattr(prof, attr, None)
        if p is not None and pathlib.Path(p).name.endswith(
                "delivery.json") and pathlib.Path(p).is_file():
            return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
    p = pathlib.Path.home() / ".eod_secrets" / "ebay_delivery.json"
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


def roster_names() -> dict[int, str]:
    """`{staff_id: the name the publisher resolves}` - the one source."""
    from sync_queue_to_board import GoogleQueueReader as G
    r = G.__new__(G)
    r.team_key = TEAM
    r._roster_cache = None
    r.pilot_path = ROOT / "config" / f"{TEAM}_pilot.json"
    r._pilot = lambda: tq.load_pilot_config(r.pilot_path)
    return dict(r._roster())


def blocked_staff() -> set[int]:
    cfg = delivery_config()
    return {int(s) for s in (cfg.get("blocked_staff") or [])}


def authorised_publisher_ids() -> list[int]:
    """Only a publisher the config actually authorises reaches the sheet."""
    cfg = tq.load_pilot_config(ROOT / "config" / f"{TEAM}_pilot.json")
    out = []
    for entry in (getattr(cfg, "publishers", None) or {}).get("entries", []) \
            if isinstance(getattr(cfg, "publishers", None), dict) else []:
        sid = entry.get("staff_id")
        if sid is not None:
            out.append(int(sid))
    if not out:                       # read the JSON directly as a fallback
        raw = json.loads((ROOT / "config" / f"{TEAM}_pilot.json")
                         .read_text(encoding="utf-8"))
        for entry in raw.get("publishers", {}).get("entries", []):
            if entry.get("staff_id") is not None:
                out.append(int(entry["staff_id"]))
    return sorted(set(out))


def wanted_lists() -> tuple[list[str], list[str], dict]:
    """The two lists to install, plus the evidence for each."""
    roster = roster_names()
    blocked = blocked_staff()
    assignees = [roster[s] for s in sorted(roster) if s not in blocked]
    pubs = [roster[s] for s in authorised_publisher_ids() if s in roster]
    why = {
        "assignee_source": "GoogleQueueReader._roster() - pilot config "
                           "overlaid with the git-ignored sources file",
        "assignees_held_out": sorted(blocked),
        "publisher_source": "config/ebay_pilot.json publishers.entries, "
                            "staff_id only",
        "publisher_staff_ids": authorised_publisher_ids(),
    }
    return assignees, pubs, why


def open_book():
    """The same authorisation path publish_to_sheets uses, no other."""
    import gspread
    import google_credentials
    gc_client = google_credentials.authorize(None, gspread_module=gspread)
    sid = delivery_config().get("spreadsheet_id")
    if not sid:
        raise SystemExit("no spreadsheet_id in ~/.eod_secrets/"
                         "ebay_delivery.json - nothing to repair")
    return gc_client.open_by_key(sid)


def read_state(book) -> dict:
    """Every existing rule on the tab, plus the grid size and headers."""
    sheet = book.worksheet(TAB)
    meta = book.fetch_sheet_metadata({
        "ranges": [f"'{TAB}'!A1:Z{sheet.row_count}"],
        "fields": "sheets(properties(title,sheetId,gridProperties),"
                  "data(rowData(values(dataValidation,userEnteredValue))))"})
    sh = meta["sheets"][0]
    rows = (sh.get("data") or [{}])[0].get("rowData") or []
    headers = [c.get("userEnteredValue", {}).get("stringValue")
               for c in (rows[HEADER_ROW - 1].get("values") or [])] \
        if len(rows) >= HEADER_ROW else []
    rules = {}
    for ri, rd in enumerate(rows, 1):
        for ci, c in enumerate(rd.get("values") or [], 1):
            dv = c.get("dataValidation")
            if dv:
                rules.setdefault(ci, {"rows": [], "rule": dv})["rows"].append(ri)
    return {"sheet": sheet, "sheet_id": sh["properties"]["sheetId"],
            "grid": sh["properties"]["gridProperties"],
            "headers": headers, "rules": rules}


def col_of(headers: list, name: str) -> int:
    for i, h in enumerate(headers, 1):
        if (h or "").strip() == name:
            return i
    raise SystemExit(f"no {name!r} column on {TAB!r}; refusing to guess one")


def one_of(values: list[str]) -> dict:
    return {"condition": {"type": "ONE_OF_LIST",
                          "values": [{"userEnteredValue": v} for v in values]},
            "showCustomUi": True, "strict": True}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--live", action="store_true",
                    help="apply the change (default: report only)")
    args = ap.parse_args(argv)

    assignees, pubs, why = wanted_lists()
    if not assignees:
        print("no assignable roster names resolved - refusing to install an "
              "empty dropdown, which would block every task")
        return 2
    if not pubs:
        print("no AUTHORISED publisher resolved - refusing to install an "
              "empty Publisher dropdown")
        return 2

    book = open_book()
    st = read_state(book)
    last_row = int(st["grid"]["rowCount"])
    c_assignee = col_of(st["headers"], ASSIGNEE_COL)
    c_publisher = col_of(st["headers"], PUBLISHER_COL)

    print(f"{TAB}: grid {last_row} rows x {st['grid']['columnCount']} cols, "
          f"frozen {st['grid'].get('frozenRowCount')}")
    print("existing rules:")
    for ci in sorted(st["rules"]):
        r = st["rules"][ci]
        vals = [v.get("userEnteredValue") for v in
                r["rule"].get("condition", {}).get("values", [])]
        print(f"   col {chr(64+ci)} rows {min(r['rows'])}-{max(r['rows'])}"
              f"  {len(vals)} values")

    plan = []
    plan.append((c_assignee, ASSIGNEE_COL, assignees, "ADD"))
    plan.append((c_publisher, PUBLISHER_COL, pubs, "ADD"))
    for ci in sorted(st["rules"]):
        if ci in (c_assignee, c_publisher):
            continue
        r = st["rules"][ci]
        if max(r["rows"]) < last_row:
            vals = [v.get("userEnteredValue") for v in
                    r["rule"].get("condition", {}).get("values", [])]
            plan.append((ci, (st["headers"][ci-1] or "?"), vals, "EXTEND"))

    print("\nplan:")
    for ci, name, vals, how in plan:
        print(f"   {how:<6} col {chr(64+ci)} {name!r:<18} rows "
              f"{FIRST_DATA_ROW}-{last_row}  {len(vals)} values")
        if how == "ADD":
            print(f"          {vals}")
    print("\nevidence:")
    for k, v in why.items():
        print(f"   {k}: {v}")

    if not args.live:
        print("\nDRY RUN - nothing written. Re-run with --live to apply.")
        return 0

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = BACKUP_DIR / f"queue_validation_{stamp}.json"
    backup.write_text(json.dumps(
        {"spreadsheet_id": book.id, "tab": TAB, "captured_at": stamp,
         "grid": st["grid"], "headers": st["headers"],
         "rules": {str(k): {"rows": [min(v["rows"]), max(v["rows"])],
                            "rule": v["rule"]}
                   for k, v in st["rules"].items()}},
        indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nbacked up every existing rule to {backup}")

    reqs = []
    for ci, _name, vals, _how in plan:
        reqs.append({"setDataValidation": {
            "range": {"sheetId": st["sheet_id"],
                      "startRowIndex": FIRST_DATA_ROW - 1,
                      "endRowIndex": last_row,
                      "startColumnIndex": ci - 1, "endColumnIndex": ci},
            "rule": one_of(vals)}})
    book.batch_update({"requests": reqs})
    print(f"applied {len(reqs)} setDataValidation requests")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
