"""Seed a team's Task ID high-water mark from what already exists.

    python automation/seed_task_id_sequence.py --team team19            # DRY RUN
    python automation/seed_task_id_sequence.py --team team19 --write
    python automation/seed_task_id_sequence.py --team team19 --status

Dry run is the default. `--write` is the only flag that changes the store.

Why seeding is a separate, deliberate act
-----------------------------------------
`collector.task_id_sequence` refuses to allocate until the team is
seeded, because a mark that started at zero on a team that already has
ids would reissue every one of them. So the mark has to be told what
history exists, once, from evidence.

It reads two places and takes the GREATER:

* the team's `Central Task Queue` tab - the ids a lead can see;
* `staging_ai.person_board_post` - the ids that were PUBLISHED.

The database is the one that matters most. A row deleted from the sheet
is gone from the sheet and still in `person_board_post` for ever, and
that published id must never be handed out again. Seeding from the sheet
alone is the same mistake as allocating from the sheet.

Read-only against the database
------------------------------
Every query goes through `collector.sources.assert_read_only` via
`live_team18.LiveDb`, which opens the session READ ONLY. This script
never writes to PostgreSQL; the only thing it writes is the local store
file.

Team 18 is refused
------------------
Team 18 allocates from the tab, by the decision recorded in
`CONTRACT.md`. It is not in `STORE_TEAMS` and seeding it is refused, so
this script cannot change its behaviour.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))
sys.path.insert(0, str(ROOT / "04_Build"))

import google_credentials as gcred                   # noqa: E402
from collector import live_team18 as lt              # noqa: E402
from collector import task_id_namespace as tin       # noqa: E402
from collector import task_id_sequence as seq        # noqa: E402

TAB = "Central Task Queue"
HEADER_ROW = 4
FIRST_DATA_ROW = 5
COL_TASK_ID = "Task ID"


def _delivery(team: str) -> dict:
    path = Path.home() / ".eod_secrets" / f"{team}_delivery.json"
    if not path.is_file():
        raise SystemExit(f"missing {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def sheet_max(team: str, prefix: str, sheet_id: str) -> tuple[int, list[str]]:
    """The highest sequence of THIS team's ids on the queue tab."""
    client = gcred.authorize(gcred.credential_path())
    ws = client.open_by_key(sheet_id).worksheet(TAB)
    values = ws.get_all_values()
    if len(values) < HEADER_ROW:
        return 0, []
    header = values[HEADER_ROW - 1]
    if COL_TASK_ID not in header:
        raise SystemExit(f"{TAB} has no {COL_TASK_ID!r} column")
    col = header.index(COL_TASK_ID)
    refs = [str(r[col]).strip() for r in values[FIRST_DATA_ROW - 1:]
            if len(r) > col and str(r[col]).strip()]
    mine = [r for r in refs if seq.sequence_of(r, prefix) is not None]
    top = max((seq.sequence_of(r, prefix) or 0 for r in mine), default=0)
    return top, refs


def db_max(team: str, prefix: str, dsn: str) -> tuple[int, int]:
    """The highest PUBLISHED sequence of this team's ids.

    Matched on the Task ID inside `source_ref`, not on the queue prefix:
    `TMP-DM-0001` was once published as `TEAM18-QUEUE-TMP-DM-0001`
    (BP-589157), so a published id can sit under another team's queue
    prefix. The id itself is the team-scoped part, so that is what is
    searched.
    """
    db = lt.LiveDb(dsn)
    db.connect()
    rows = db.query(
        """
        SELECT coalesce(source_ref, '') AS ref
          FROM staging_ai.person_board_post
         WHERE coalesce(source_ref, '') LIKE %s
        """,
        (f"%{prefix}%",),
    )
    seqs = []
    for r in rows:
        ref = r["ref"]
        at = ref.upper().find(prefix.upper())
        if at < 0:
            continue
        got = seq.sequence_of(ref[at:], prefix)
        if got is not None:
            seqs.append(got)
    return (max(seqs) if seqs else 0), len(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--team", required=True, choices=list(seq.STORE_TEAMS),
                    help="team18 is refused: it allocates from the tab")
    ap.add_argument("--write", action="store_true",
                    help="write the mark (otherwise report only)")
    ap.add_argument("--status", action="store_true",
                    help="print the stored state and stop")
    args = ap.parse_args(argv)

    ns = tin.namespace(args.team, reload=True)
    prefix = ns.prefix

    if args.status:
        state = seq.state(args.team)
        print(f"team         : {args.team}  ({prefix})")
        print(f"store        : {seq.store_path()}")
        if not state:
            print("state        : NOT SEEDED - nothing can be allocated")
            return 0
        print(f"high_water   : {state['high_water']}  "
              f"(next would be {seq.format_ref(prefix, state['high_water'] + 1)})")
        print(f"seeded_at    : {state['seeded_at']}")
        print(f"seeded_from  : {state['seeded_from']}")
        print(f"allocations  : {len(state.get('issued', []))} recorded")
        return 0

    delivery = _delivery(args.team)
    s_max, refs = sheet_max(args.team, prefix, delivery["spreadsheet_id"])
    d_max, d_rows = db_max(args.team, prefix, delivery["dsn"])
    mark = max(s_max, d_max)

    print(f"team            : {args.team}  ({prefix}, {ns.issuing})")
    print(f"sheet rows      : {len(refs)} with a Task ID")
    print(f"sheet max       : {s_max}")
    print(f"published rows  : {d_rows} carrying {prefix} in source_ref")
    print(f"database max    : {d_max}")
    print(f"-> high_water   : {mark}  "
          f"(first id would be {seq.format_ref(prefix, mark + 1)})")
    print(f"store           : {seq.store_path()}")
    print(f"already seeded  : {seq.is_seeded(args.team)}")

    if not args.write:
        print("\nDRY RUN. The store was not changed. Re-run with --write.")
        return 0

    if seq.is_seeded(args.team):
        print("\nAlready seeded. Refusing: re-seeding could LOWER the mark "
              "and reissue a used id. Use --status to see it.")
        return 2

    evidence = (f"sheet {TAB} max={s_max} over {len(refs)} id rows; "
                f"staging_ai.person_board_post max={d_max} over {d_rows} "
                f"rows matching {prefix}; read {Path(__file__).name}")
    got = seq.seed(args.team, sheet_max=s_max, db_max=d_max,
                   evidence=evidence)
    print(f"\nseeded. high_water = {got}")
    print(f"The next automatic id for {args.team} would be "
          f"{seq.format_ref(prefix, got + 1)}.")
    print("Nothing is allocated yet, and this team is still "
          f"{ns.issuing}: no cell is written until that changes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
