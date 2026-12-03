"""
Offer a team's OWN members in the Central Task Queue's `Assigned To`
dropdown, and nobody else.

    python automation/set_queue_assignee_dropdown.py --team team20
    python automation/set_queue_assignee_dropdown.py --team team20 --apply

The defect this fixes
---------------------
Renuha Team's queue offered five names, measured 2026-12-03::

    Arudchelvi · Abinaya · Utharsika · Jathisha · Yathushan

Those are TEAM 18's members. Team 20's members are not among them, and
every one of the five resolves `UNRESOLVED_NAME_NOT_ON_THIS_TEAM` against
team 20's roster. So the lead could not pick a real person at all: the row
reaches `run_queue_publisher`, `staff_id` is None, and the row is refused
with "does not match any name on this team's roster". The task never
reaches PostgreSQL, so it never reaches anybody's My Work sheet - not
team 20's, and not team 18's either. The workbook was cloned from team 18
and `build_team18_workbook._dv` wrote the list as a literal, so nothing
ever rebuilt it.

Measured on all five teams the same day - only team 22 was correct::

    team18  1 of 5 unusable   (`Abinaya`, roster says `Abinayaa`)
    team19  3 of 6 unusable   (`Sarbavi`, `Tharsika Jaffna`, `Mathumathy`)
    team20  5 of 5 unusable   (team 18's roster)
    team22  0 of 3 unusable
    team23  1 of 6 unusable   (`Neethira Bens`)

Why the list is computed, never typed
-------------------------------------
The options come from `queue_assignee.build(...).members` - the SAME
resolver `run_three_source_checkpoint` and the publish path use to turn
that cell into a staff_id. So the dropdown cannot drift from the resolver
in either direction: a spelling the resolver would refuse is never
offered, and a roster change followed by a re-run moves the sheet with it.
Every option is re-resolved here before anything is sent, and a single
failure refuses the whole write.

Who is deliberately NOT offered
-------------------------------
A person in the registry's `unresolved_members` - no
`ph_holder_staff_map` row, so no staff_id - is a real member the engine
cannot deliver to. `Mathumathy` (team 19) and team 23's unresolved member
are in that state. Offering them lets a lead assign work that is then
refused, so they are left off the list and printed as a blocker instead.
That is a missing bridge row for a human to confirm, not a spelling to
guess at: a name match is never accepted as identity here.

The spellings this does NOT fix
-------------------------------
Rows ALREADY typed with an old spelling (`Abinaya` for `Abinayaa`,
`Tharsika Jaffna` for `Tharsika (Jaf)`) stay unresolved. Those are for a
human to declare in the team's git-ignored alias file, one spelling to one
staff_id. This script only stops the next row being typed wrong.

A dropdown is help, not enforcement: the publisher still re-resolves the
name, and a pasted cell can still carry anything.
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

from collector import queue_assignee as qa            # noqa: E402
from collector import team_profile as tp              # noqa: E402
from set_queue_dropdowns import (                     # noqa: E402
    HEADER_ROW, FIRST_DATA_ROW, TAB,
    cell_text, column_of, read_state, validation_extent)
from set_queue_publisher_dropdown import sheet_id_for  # noqa: E402

SL = ZoneInfo("Asia/Colombo")
ASSIGNEE_HEADER = "Assigned To"

#: The same alias file `run_three_source_checkpoint` reads.
ALIAS_FILE = ROOT / "config" / "queue_assignee_aliases.json"


def roster_for(team_key: str) -> tuple[list[str], list[dict], qa.Resolver]:
    """`(offerable names, members with no staff_id, the resolver)`.

    Names keep the registry's own order and the registry's own spelling.
    The resolver is returned so the caller can prove, before writing,
    that every name it is about to offer resolves through it.
    """
    registry = json.loads(
        tp.get_profile(team_key).sources_file.read_text(encoding="utf-8"))
    resolver = qa.build(registry, team_key,
                        ALIAS_FILE if ALIAS_FILE.is_file() else None)
    names = [m.employee for m in resolver.members]
    return names, list(registry.get("unresolved_members") or []), resolver


def unresolvable(names: list[str], resolver: qa.Resolver) -> list[str]:
    """Which of these names the resolver would NOT turn into a person."""
    return [n for n in names if not resolver.resolve(n).is_resolved]


def input_message(team_key: str, names: list[str]) -> str:
    return (f"The {len(names)} members of this team, spelled as the "
            f"verified roster spells them. A name from another team, or "
            f"another spelling of one of these, has no staff_id on this "
            f"team and the publisher refuses the row - the task then "
            f"reaches nobody's My Work sheet. This list is computed from "
            f"the same roster the publisher resolves against.")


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

    wanted, no_staff_id, resolver = roster_for(args.team)
    sheet_id = sheet_id_for(args.team, args.sheet_id)
    client = gc.authorize()
    book = client.open_by_key(sheet_id)
    http = getattr(book.client, "http_client", book.client)

    sheet = runner.retry(lambda: read_state(http, sheet_id))
    gid = sheet["properties"]["sheetId"]
    rows = (sheet.get("data") or [{}])[0].get("rowData") or []
    headers = [cell_text(c) for c in (rows[HEADER_ROW - 1].get("values") or [])]
    col = column_of(headers, ASSIGNEE_HEADER)
    last_row = validation_extent(rows, col)

    before = None
    for i in range(FIRST_DATA_ROW - 1, min(last_row, len(rows))):
        cells = rows[i].get("values") or []
        if col < len(cells) and cells[col].get("dataValidation"):
            before = cells[col]["dataValidation"]
            break
    current = [v.get("userEnteredValue") for v in
               ((before or {}).get("condition", {}).get("values") or [])]

    print(f"team     : {args.team}")
    print(f"workbook : {book.title}")
    print(f"column   : {chr(65 + col)} ({ASSIGNEE_HEADER}), rows "
          f"{FIRST_DATA_ROW}-{last_row}")
    print(f"mode     : {'APPLY' if args.apply else 'DRY RUN (nothing sent)'}")
    print()
    print(f"current list : {current or 'none'}")
    print(f"new list     : {wanted}")
    stale = unresolvable(current, resolver)
    if stale:
        print(f"of the current options, {len(stale)} of {len(current)} "
              f"resolve to NOBODY on this team: {stale}")
    if no_staff_id:
        print(f"NOT offered: {len(no_staff_id)} member(s) the registry "
              f"could not map to a staff_id. They are real members with no "
              f"ph_holder_staff_map row, so a task assigned to them would "
              f"be refused. A human must confirm the bridge row.")

    if not wanted:
        print("\nThis team's registry lists no mappable member, so there "
              "is no name to offer and nothing will be written.")
        return 2
    cannot = unresolvable(wanted, resolver)
    if cannot:
        print(f"\nREFUSING to write: {cannot} would be offered but does "
              f"not resolve through the resolver that reads this column. "
              f"The dropdown must never offer a name the publisher "
              f"refuses.")
        return 2
    if current == wanted:
        print("\nAlready correct. Nothing to do.")
        return 0
    if not args.apply:
        print("\nNothing was sent.")
        return 0

    stamp = datetime.now(SL).isoformat(timespec="seconds")
    backup = (ROOT / "03_Data"
              / f"_queue_assignee_validation_before_{args.team}.json")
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
            "inputMessage": input_message(args.team, wanted)}
    requests = [{"setDataValidation": {
        "range": {"sheetId": gid, "startRowIndex": FIRST_DATA_ROW - 1,
                  "endRowIndex": last_row, "startColumnIndex": col,
                  "endColumnIndex": col + 1},
        "rule": rule}}]
    runner.retry(lambda: http.batch_update(sheet_id, {"requests": requests}))
    print(f"set the dropdown on rows {FIRST_DATA_ROW}-{last_row}")

    after = runner.retry(lambda: read_state(http, sheet_id))
    after_rows = (after.get("data") or [{}])[0].get("rowData") or []
    first = after_rows[FIRST_DATA_ROW - 1].get("values") or []
    dv = (first[col].get("dataValidation") or {}) if col < len(first) else {}
    got = [v.get("userEnteredValue")
           for v in (dv.get("condition", {}).get("values") or [])]
    print(f"\nread back    : {got}")
    print(f"dropdown set : {got == wanted}")

    other = {}
    for name in ("Publisher", "Priority", "Current Status", "Sync Status"):
        try:
            j = column_of(headers, name)
        except RuntimeError:
            continue
        d = (first[j].get("dataValidation") or {}) if j < len(first) else {}
        other[name] = len(d.get("condition", {}).get("values") or [])
    print(f"other dropdowns (option counts, unchanged): {other}")
    return 0 if got == wanted else 1


if __name__ == "__main__":
    raise SystemExit(main())
