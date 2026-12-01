"""
Offer a team's APPROVED publishers in the Central Task Queue's Publisher
dropdown, and nobody else.

    python automation/set_queue_publisher_dropdown.py --team team23
    python automation/set_queue_publisher_dropdown.py --team team23 --apply

The defect this fixes
---------------------
Team 23's dropdown offered one value, `SYSTEM`, under this help text::

    No human publisher is approved for this team, so none is offered.
    publishers.entries is empty and no queue row can reach the database.

Both sentences were true when the tab was built and neither is true now.
`config/team23_pilot.json` carries Jasmini (staff_id 139) and the standing
approval in `~/.eod_secrets/team23_publishers.json` makes her
`Publisher.authorised`. Nothing rebuilt the dropdown, so the sheet went on
refusing a publisher the engine would have accepted: the queue owner typed
a task, found no name to pick, and the `.gs` validation failed the row on
`Publisher is empty`. Team 19 was in the same state; Team 22 was not,
because adding Jubista happened to go through a script that also touched
the list.

Why the list is computed, never typed
-------------------------------------
The options come from `task_queue.load_pilot_config(...).publishers`
filtered on `.authorised` - the SAME property `publish_request_worker`
re-checks before it writes anything to PostgreSQL. So the dropdown cannot
drift from the gate in either direction:

* a name the gate would refuse is never offered, and
* withdrawing an approval (deleting the overlay file) and re-running this
  removes the name from the sheet.

A dropdown is a convenience, not a permission. Offering a name here grants
nothing - the worker still re-checks - and this script writes nothing at
all when no publisher is approved, rather than quietly leaving `SYSTEM`
looking like an endorsement.

`SYSTEM` stays on the list because `queue_refresh` writes it into the
Publisher column of every mirrored row; dropping it would flag every
imported row as invalid.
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

from collector import publish_profile as pp          # noqa: E402
from collector import task_queue as tq               # noqa: E402
from collector import team_profile as tp             # noqa: E402
from set_queue_dropdowns import (                    # noqa: E402
    HEADER_ROW, FIRST_DATA_ROW, TAB,
    cell_text, column_of, read_state, validation_extent)

SL = ZoneInfo("Asia/Colombo")
PUBLISHER_HEADER = "Publisher"

#: Written by `queue_refresh` on every mirrored row, so it must stay
#: selectable whatever the human approvals say.
SYSTEM = "SYSTEM"


def approved_labels(team_key: str) -> tuple[list[str], list[str]]:
    """`(authorised, refused)` publisher labels for this team.

    Authorisation is `Publisher.authorised`, which needs a staff_id AND
    both approval fields. The overlay path comes from the team's publish
    profile: passing it is what the production workers do, and omitting
    it silently reads TEAM 18's overlay, because `PUBLISHER_OVERLAY`
    names that file. That is how this bug hides - every team looks
    unapproved from any caller that forgets the argument.
    """
    prof = pp.get_profile(team_key)
    cfg = tq.load_pilot_config(prof.config_file, overlay=prof.overlay_path)
    ok = [p.label for p in cfg.publishers if p.authorised]
    no = [p.label for p in cfg.publishers if not p.authorised]
    return ok, no


def options_for(labels: list[str]) -> list[str]:
    """The dropdown list: approved people first, then SYSTEM."""
    return [*labels, SYSTEM]


def input_message(team_key: str, labels: list[str]) -> str:
    prof = pp.get_profile(team_key)
    who = ", ".join(labels)
    return (f"{who} may publish for this team: a standing approval on this "
            f"PC, in {prof.overlay_path.name}. {SYSTEM} is written by the "
            f"mirror import on rows copied from elsewhere - do not pick it "
            f"by hand. This list is not the permission: "
            f"publish_request_worker re-checks the same approval before "
            f"anything reaches the database.")


def sheet_id_for(team_key: str, override: str | None = None) -> str:
    if override:
        return override
    path = tp.get_profile(team_key).delivery_file
    sid = json.loads(Path(path).read_text(encoding="utf-8")).get(
        "spreadsheet_id")
    if not sid:
        raise RuntimeError(f"no 'spreadsheet_id' in {path}")
    return str(sid)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    tp.add_team_argument(ap)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--sheet-id", default=None)
    args = ap.parse_args(argv)

    import google_credentials as gc
    import run_live_checkpoint as runner

    labels, refused = approved_labels(args.team)
    sheet_id = sheet_id_for(args.team, args.sheet_id)
    client = gc.authorize()
    book = client.open_by_key(sheet_id)
    http = getattr(book.client, "http_client", book.client)

    sheet = runner.retry(lambda: read_state(http, sheet_id))
    gid = sheet["properties"]["sheetId"]
    rows = (sheet.get("data") or [{}])[0].get("rowData") or []
    headers = [cell_text(c) for c in (rows[HEADER_ROW - 1].get("values") or [])]
    col = column_of(headers, PUBLISHER_HEADER)
    last_row = validation_extent(rows, col)

    before = None
    for i in range(FIRST_DATA_ROW - 1, min(last_row, len(rows))):
        cells = rows[i].get("values") or []
        if col < len(cells) and cells[col].get("dataValidation"):
            before = cells[col]["dataValidation"]
            break
    current = [v.get("userEnteredValue") for v in
               ((before or {}).get("condition", {}).get("values") or [])]
    wanted = options_for(labels)

    print(f"team     : {args.team}")
    print(f"workbook : {book.title}")
    print(f"column   : {chr(65 + col)} ({PUBLISHER_HEADER}), rows "
          f"{FIRST_DATA_ROW}-{last_row}")
    print(f"mode     : {'APPLY' if args.apply else 'DRY RUN (nothing sent)'}")
    print()
    print(f"approved  : {labels or 'NOBODY'}")
    if refused:
        print(f"not approved (never offered): {refused}")
    print(f"current list : {current or 'none'}")
    print(f"new list     : {wanted}")

    if not labels:
        print("\nNo publisher is approved for this team, so there is no "
              "name to offer and this script will not write. Record a "
              "standing approval in "
              f"{pp.get_profile(args.team).overlay_path} first.")
        return 2
    if current == wanted and not args.apply:
        print("\nAlready correct. Nothing to do.")
        return 0
    if not args.apply:
        print("\nNothing was sent.")
        return 0

    stamp = datetime.now(SL).isoformat(timespec="seconds")
    backup = (ROOT / "03_Data"
              / f"_queue_publisher_validation_before_{args.team}.json")
    backup.parent.mkdir(parents=True, exist_ok=True)
    backup.write_text(json.dumps(
        {"captured_at": stamp, "team": args.team, "tab": TAB,
         "column": chr(65 + col), "rows": [FIRST_DATA_ROW, last_row],
         "dataValidation": before}, indent=1), encoding="utf-8")
    print(f"\nbacked the old rule up to {backup}")

    rule = {"condition": {"type": "ONE_OF_LIST",
                          "values": [{"userEnteredValue": v}
                                     for v in wanted]},
            "strict": True, "showCustomUi": True,
            "inputMessage": input_message(args.team, labels)}
    requests = [{"setDataValidation": {
        "range": {"sheetId": gid, "startRowIndex": FIRST_DATA_ROW - 1,
                  "endRowIndex": last_row, "startColumnIndex": col,
                  "endColumnIndex": col + 1},
        "rule": rule}}]
    runner.retry(lambda: http.batch_update(sheet_id, {"requests": requests}))
    print(f"set the dropdown on rows {FIRST_DATA_ROW}-{last_row}")

    # -- read back, on the FIRST data row, which had no rule before --------
    after = runner.retry(lambda: read_state(http, sheet_id))
    after_rows = (after.get("data") or [{}])[0].get("rowData") or []
    first = after_rows[FIRST_DATA_ROW - 1].get("values") or []
    dv = (first[col].get("dataValidation") or {}) if col < len(first) else {}
    got = [v.get("userEnteredValue")
           for v in (dv.get("condition", {}).get("values") or [])]
    ok = got == wanted
    print(f"\nread back    : {got}")
    print(f"dropdown set : {ok}")

    other = {}
    for name in ("Assigned To", "Priority", "Current Status", "Sync Status"):
        try:
            j = column_of(headers, name)
        except RuntimeError:
            continue
        d = (first[j].get("dataValidation") or {}) if j < len(first) else {}
        other[name] = len(d.get("condition", {}).get("values") or [])
    print(f"other dropdowns (option counts): {other}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
