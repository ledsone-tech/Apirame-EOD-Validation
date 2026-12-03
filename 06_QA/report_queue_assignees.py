"""Who the Central Task Queue rows really belong to - dry run, read only.

    python 06_QA/report_queue_assignees.py
    python 06_QA/report_queue_assignees.py --team team22

Writes nothing anywhere. For each team it reads THAT TEAM'S OWN queue tab,
resolves every `Assigned To` name against that team's verified roster, and
prints the corrected employee-wise task counts beside the counts the old
behaviour produced, so the two can be compared before any live report run.

The two defects it measures, both verified on 2026-12-03:

  1. `run_three_source_checkpoint` read the queue through
     `rlc.operational_sheet_id()` without rebinding `run_live_checkpoint`'s
     own globals, so EVERY team read team 18's queue tab. Proven by
     calling `set_team(t)` then `operational_sheet_id()` for each team and
     comparing the id with the team's own.
  2. Each queue row was then attributed to EVERY member of the team,
     because `mine_queue` filtered only on `assigned_to` being non-empty
     and `reconcile` defaulted the staff id to the employee being
     processed.

`--pace` spaces the per-team Google reads out, because the Sheets read
quota is counted per minute per user.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import google_credentials as gc                          # noqa: E402
from collector import team_profile as tp                 # noqa: E402
from collector import queue_assignee as qa               # noqa: E402

TEAMS = ("team18", "team19", "team20", "team22", "team23")
ALIASES = ROOT / "config" / "queue_assignee_aliases.json"


def _checkpoint_module():
    """`run_three_source_checkpoint`, for its `_read_queue` only."""
    spec = importlib.util.spec_from_file_location(
        "rtsc_for_report",
        ROOT / "automation" / "run_three_source_checkpoint.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["rtsc_for_report"] = mod
    spec.loader.exec_module(mod)
    return mod


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--team", action="append", default=None)
    ap.add_argument("--pace", type=float, default=12.0)
    args = ap.parse_args(argv)

    teams = args.team or list(TEAMS)
    rtsc = _checkpoint_module()
    client = gc.authorize()

    print("DRY RUN - reads only, writes nothing.\n")
    print(f"aliases  {ALIASES}"
          f"{'' if ALIASES.is_file() else '   (absent: no aliases)'}\n")

    rc = 0
    unresolved_all: list[tuple] = []
    for n, team in enumerate(teams):
        if n and args.pace:
            time.sleep(args.pace)
        profile = tp.get_profile(team)
        registry = json.loads(
            profile.sources_file.read_text(encoding="utf-8"))
        resolver = qa.build(registry, team, ALIASES)

        own_id = json.loads(
            profile.delivery_file.read_text(encoding="utf-8"))[
                "spreadsheet_id"]
        try:
            rows = rtsc._read_queue(client.open_by_key(own_id))
        except Exception as exc:                         # noqa: BLE001
            print(f"{team}: queue UNAVAILABLE "
                  f"{type(exc).__name__}: {str(exc)[:70]}")
            rc = max(rc, 1)
            continue

        print(f"{team}  -  {len(rows)} queue row(s), "
              f"roster of {len(resolver.members)}")
        if resolver.duplicate_names:
            print(f"  DUPLICATE NAMES ON ROSTER: "
                  f"{sorted(resolver.duplicate_names)}")
            rc = max(rc, 1)
        if resolver.bad_aliases:
            print(f"  ALIAS POINTS OFF-TEAM: {resolver.bad_aliases}")
            rc = max(rc, 1)

        per_staff: dict = {}
        unresolved: dict = {}
        for row in rows:
            found = resolver.verify_against_roster(
                resolver.resolve(row.get("assigned_to")),
                row.get("staff_id"))
            if found.is_resolved:
                per_staff.setdefault(found.staff_id, []).append(row)
            else:
                unresolved.setdefault(
                    (found.raw_name, found.state, found.detail),
                    []).append(row)

        #: What the old behaviour produced: every row to every member.
        before = len(rows) * len(resolver.members)
        after = sum(len(v) for v in per_staff.values())
        print(f"  attributions  before {before:4}   after {after:4}   "
              f"unresolved {sum(len(v) for v in unresolved.values()):3}")
        for sid, got in sorted(per_staff.items(),
                               key=lambda kv: -len(kv[1])):
            member = resolver.by_staff_id[sid]
            print(f"    staff {sid:<5} {member.employee[:24]:24} "
                  f"{len(got):3} task(s)   was {len(rows)}")
        for sid, member in sorted(resolver.by_staff_id.items()):
            if sid not in per_staff:
                print(f"    staff {sid:<5} {member.employee[:24]:24} "
                      f"  0 task(s)   was {len(rows)}")
        for (raw, state, detail), got in unresolved.items():
            print(f"    UNRESOLVED {raw!r} x{len(got)}  {state}")
            print(f"               {detail[:72]}")
            unresolved_all.append((team, raw, state, len(got)))
            rc = max(rc, 1)
        print()

    if unresolved_all:
        print("Spellings needing a declared alias or a lead's answer:")
        for team, raw, state, k in unresolved_all:
            print(f"  {team:8} {raw!r:24} x{k:<3} {state}")
    else:
        print("Every queue row resolved to exactly one roster member.")
    print("\nNothing was written. Compare the counts above before any "
          "live report run.")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
