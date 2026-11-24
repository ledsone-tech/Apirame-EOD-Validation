"""Apply the three-source column migration to the live Utharsika tabs.

    python automation/migrate_team18_workbook.py --validate
    python automation/migrate_team18_workbook.py --apply

`--validate` reads the live workbook, builds the plan, and prints
exactly what `--apply` would change: every grid widening, every header
cell, and the rollback for each. It writes nothing.

`--apply` makes the change and then re-reads the workbook to verify it.
It refuses unless a VERIFIED backup of this workbook is recorded in
`~/.eod_secrets/team18_backups.json`, because a grid change is the one
step that cannot be undone by clearing a cell.

Scope
-----
Four tabs, header row 4 only, plus the column count on two grids. No
data row is read, written or moved. `Daily Archive Index`, the dated
archive tabs, `Central Task Queue`, `Publish Requests` and
`Employee Task Updates` are not in the plan and are not touched.

Why an explicit id
------------------
The DM workbook deliberately mirrors this layout and has four tabs with
IDENTICAL names, so tab names cannot distinguish the two workbooks.
`assert_team18_target` is what does: this script operates on one
spreadsheet id and refuses the DM id by name. Both ids are read from
the same places the rest of the system reads them, never typed from
memory - a wrong DM id here would make the refusal silently useless.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import team18_migration as mig   # noqa: E402

SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"

#: The one workbook this script may change: Team 18 / Utharsika,
#: "Yarl PH - Utharsika Team Central Task Queue & EOD (OPERATIONAL v2)".
TEAM18_ID = "1n8M2v3muDI5tLfKZlad4b5rXFlHupWuJhm1oUsM_jwk"

BACKUPS = Path.home() / ".eod_secrets" / "team18_backups.json"
DM_CONFIG = Path.home() / ".eod_secrets" / "dm_delivery.json"


def dm_id() -> str | None:
    """The DM workbook id, read from DM's own config.

    Read rather than hard-coded on purpose. A hard-coded id that drifts
    from the real one turns the refusal below into a no-op that still
    looks like a guard.
    """
    if not DM_CONFIG.is_file():
        return None
    try:
        return json.loads(DM_CONFIG.read_text(encoding="utf-8")) \
            .get("spreadsheet_id")
    except (json.JSONDecodeError, OSError):
        return None


def assert_team18_target(sheet_id: str) -> str:
    """The only gate between this migration and another workbook."""
    if sheet_id and sheet_id == dm_id():
        raise mig.MigrationError(
            "that is the Digital Marketing workbook. It mirrors the "
            "Team 18 layout and shares four tab names, so every name "
            "would look right and the migration would still be wrong.")
    if sheet_id != TEAM18_ID:
        raise mig.MigrationError(
            f"{str(sheet_id)[:12]}... is not the Utharsika workbook. "
            f"This migration is written against one workbook's live "
            f"schema, read 2026-11-24, and must not be applied "
            f"anywhere else.")
    return sheet_id


def verified_backup() -> dict | None:
    """The most recent VERIFIED backup of this workbook, if any."""
    if not BACKUPS.is_file():
        return None
    try:
        entries = json.loads(BACKUPS.read_text(encoding="utf-8")) \
            .get("backups", [])
    except (json.JSONDecodeError, OSError):
        return None
    good = [b for b in entries
            if b.get("verified") is True
            and b.get("source_id") == TEAM18_ID]
    return good[-1] if good else None


def read_live(session, sheet_id: str) -> dict:
    """`{title: {sheet_id, headers, grid_columns}}` for the four tabs."""
    meta = session.get(f"{SHEETS}/{sheet_id}", params={"fields":
        "sheets(properties(sheetId,title,gridProperties(columnCount)))"})
    if meta.status_code != 200:
        raise mig.MigrationError(
            f"cannot read the workbook [{meta.status_code}]: "
            f"{meta.text[:200]}")
    props = {s["properties"]["title"]: s["properties"]
             for s in meta.json()["sheets"]}

    wanted = [t for t in mig.ADDITIONS if t in props]
    ranges = [f"{mig._a1(t)}!A{mig.HEADER_ROW}:BZ{mig.HEADER_ROW}"
              for t in wanted]
    got = session.get(f"{SHEETS}/{sheet_id}/values:batchGet",
                      params=[("ranges", r) for r in ranges])
    if got.status_code != 200:
        raise mig.MigrationError(
            f"cannot read the header rows [{got.status_code}]: "
            f"{got.text[:200]}")
    vrs = got.json().get("valueRanges", [])

    live = {}
    for title, vr in zip(wanted, vrs):
        rows = vr.get("values") or [[]]
        live[title] = {
            "sheet_id": props[title]["sheetId"],
            "headers": rows[0] if rows else [],
            "grid_columns":
                props[title].get("gridProperties", {}).get("columnCount")
                or 26}
    return live


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--validate", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--sheet-id", default=TEAM18_ID)
    args = ap.parse_args()

    try:
        target = assert_team18_target(args.sheet_id)
    except mig.MigrationError as exc:
        print(f"refused: {exc}")
        return 2

    import google_credentials as gc
    session = gc.authorize().http_client.session

    try:
        live = read_live(session, target)
        plan = mig.build_plan(live)
    except mig.MigrationError as exc:
        print(f"refused: {exc}")
        return 2

    backup = verified_backup()
    print(f"workbook   {target[:14]}...  Utharsika, verified target")
    if backup:
        print(f"backup     {backup['spreadsheet_id'][:14]}... verified "
              f"{backup.get('created_at', '?')}")
    else:
        print("backup     NONE VERIFIED")

    print(f"\n{'tab':<24}{'now':>5}{'after':>7}{'grid':>6}"
          f"{'widen':>7}  state")
    for tab in plan.tabs:
        print(f"{tab.title[:23]:<24}"
              f"{len(tab.current_headers):>5}"
              f"{len(tab.final_headers):>7}"
              f"{tab.grid_columns:>6}"
              f"{('+' + str(tab.columns_to_add)) if tab.needs_widening else '-':>7}"
              f"  {'already migrated' if tab.already_migrated else 'to migrate'}")

    if plan.is_noop:
        print("\nnothing to do: every tab already carries its columns.")
        return 0

    reqs = mig.requests_for(plan)
    print("\n--- grid changes ---")
    for req in reqs:
        a = req["appendDimension"]
        tab = [t for t in plan.tabs if t.sheet_id == a["sheetId"]][0]
        print(f"  {tab.title:<24} append {a['length']} empty "
              f"{a['dimension'].lower()} at the right-hand end")
    if not reqs:
        print("  (none)")

    print("\n--- header cells ---")
    for title, rng, values in mig.header_writes(plan):
        print(f"  {rng}")
        print(f"      {' | '.join(values[0])}")

    print("\n--- rollback ---")
    for step in mig.rollback_plan(plan):
        print(f"  {step}")

    if not args.apply:
        print("\nVALIDATE ONLY: nothing was changed.")
        return 0

    if not backup:
        print("\nrefused: no VERIFIED backup of this workbook is "
              "recorded. Run:\n"
              "    python automation/backup_team18_workbook.py --create\n"
              "A grid change cannot be undone by clearing a cell.")
        return 2

    # 1. widen the grids, so the header cells have somewhere to land.
    if reqs:
        r = session.post(f"{SHEETS}/{target}:batchUpdate",
                         json={"requests": reqs})
        if r.status_code != 200:
            print(f"\nFAILED widening the grid [{r.status_code}]: "
                  f"{r.text[:300]}\nNo header was written.")
            return 1
        print(f"\nwidened    {len(reqs)} grid(s)")

    # 2. the header cells. RAW: a heading is text, not a formula.
    data = [{"range": rng, "values": vals}
            for _, rng, vals in mig.header_writes(plan)]
    r = session.post(f"{SHEETS}/{target}/values:batchUpdate",
                     json={"valueInputOption": "RAW", "data": data})
    if r.status_code != 200:
        print(f"FAILED writing headers [{r.status_code}]: "
              f"{r.text[:300]}")
        return 1
    print(f"wrote      {len(data)} header range(s)")

    # 3. read it back. Google accepting a write has never meant the
    #    values landed where they were meant to.
    after = read_live(session, target)
    ok, problems = mig.verify(plan, after)
    print(f"verified   {ok}")
    for p in problems:
        print(f"  PROBLEM  {p}")
    if not ok:
        return 1

    for tab in plan.tabs:
        print(f"  {tab.title:<24} "
              f"{len(after[tab.title]['headers'])} headers, "
              f"grid {after[tab.title]['grid_columns']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
