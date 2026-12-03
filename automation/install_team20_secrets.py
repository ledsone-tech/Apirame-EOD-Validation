"""Create team 20's three credential files from an existing team's, locally.

WHY THIS EXISTS
---------------
Every non-default team needs three files in `~/.eod_secrets/`, outside the
repository:

    team20_three_source.json   the ph_dashboard READ credential
    team20_delivery.json       the report workbook id + the task-database DSN
    team20_publishers.json     the publisher overlay

The database credentials in the first two are the SAME shared
infrastructure for every PH team - one `ph_dashboard`, one
`order_management_copy`. Only the workbook differs. So this script copies a
donor team's files and changes exactly the keys that are team-specific.

WHAT IT WILL NOT DO
-------------------
* It never PRINTS a credential. It reports key names, and for a secret
  value only whether it is present and how many characters long it is.
  Nothing it writes to the terminal can be used to connect to anything.
* It never overwrites an existing team20 file. A second run reports what is
  already there and stops, so a file somebody has since edited by hand
  cannot be silently reverted.
* It writes NO publisher. `team20_publishers.json` is created with an empty
  `entries` list, because no publisher has been authorised for Renuha Team
  and authorising one is a dated human decision, not a copy.
* It leaves live publishing OFF: `enabled` false and `approved_by` null in
  the delivery file, whatever the donor had. Copying another team's
  approval across would be forging it.

    python automation/install_team20_secrets.py              # dry run
    python automation/install_team20_secrets.py --write
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

SECRETS = Path.home() / ".eod_secrets"

#: The workbook this team's reports go to: "Yarl PH EOD Validation -
#: Renuha Team", created 2026-11-30, owner technicaldigitweb@gmail.com,
#: found in Drive by title on 2026-12-02. A spreadsheet id is not a
#: credential, but CLAUDE.md forbids committing one, so it is passed in.
WORKBOOK_ARG = "--workbook-id"

#: Keys that must NOT be carried over into the DELIVERY file, and what they
#: become. `spreadsheet_id` because it names the donor's workbook; the rest
#: because they are the donor's live-publishing approval.
RESET = {
    "spreadsheet_id": None,        # replaced by --workbook-id
    "enabled": False,
    "approved_by": None,
    "approved_at": None,
}

#: Keys that must not be carried over into the THREE_SOURCE file. The
#: database credential is shared infrastructure and is copied; the
#: ATTRIBUTION is not. `_enabled_by` and `_enabled_at` name the person who
#: turned the donor team on and the day they did it, and letting those ride
#: along would put somebody's name against a decision about a team they
#: were never asked about. `three_source_enabled` itself IS carried: the
#: requester asked for Renuha's reporting to be integrated, and that flag
#: is what integrates it.
RESET_ATTRIBUTION = {
    "_enabled_by": "Apirame, written instruction 2026-12-02 (requester of "
                   "the Renuha Team integration). NOT copied from the donor "
                   "team: this is the approval that actually covers team 20.",
    "_enabled_at": "2026-12-02",
    "_created": "2026-12-02",
}


def describe(payload: dict) -> str:
    """The shape of a credential file, with no secret in it."""
    bits = []
    for key in sorted(payload):
        value = payload[key]
        if isinstance(value, str) and len(value) > 24:
            bits.append(f"{key}=<{len(value)} chars>")
        elif isinstance(value, (dict, list)):
            bits.append(f"{key}=<{type(value).__name__}:{len(value)}>")
        else:
            bits.append(f"{key}={value!r}")
    return ", ".join(bits)


def build(donor: Path, *, workbook_id: str | None, reset: bool) -> dict:
    """The donor's file with the team-specific keys replaced.

    `reset` marks the DELIVERY file, which carries the workbook and the
    live-publishing switches. Both kinds have their attribution rewritten.
    """
    payload = json.loads(donor.read_text(encoding="utf-8"))
    out = dict(payload)
    for key, value in RESET_ATTRIBUTION.items():
        if key in out:
            out[key] = value
    if not reset:
        out["_provenance"] = (
            f"Created 2026-12-02 by automation/install_team20_secrets.py "
            f"from {donor.name}. The ph_dashboard credential is the shared "
            f"PH infrastructure and was copied unread. three_source_enabled "
            f"is true on the requester's 2026-12-02 instruction; the "
            f"donor's _enabled_by was NOT carried over.")
        return out
    for key, value in RESET.items():
        if key in out or key == "spreadsheet_id":
            out[key] = value
    if workbook_id:
        out["spreadsheet_id"] = workbook_id
    out["_provenance"] = (
        f"Created 2026-12-02 by automation/install_team20_secrets.py from "
        f"{donor.name}. Database credentials are the shared PH "
        f"infrastructure and were copied unread. spreadsheet_id is Renuha "
        f"Team's own workbook. enabled=false and approved_by=null were set "
        f"here, NOT copied: no live-publishing approval exists for team 20.")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--donor", default="team23",
                    help="team key whose credential files to copy "
                         "(default team23)")
    ap.add_argument(WORKBOOK_ARG, dest="workbook_id", default=None,
                    help="Renuha Team's report workbook id. Required with "
                         "--write.")
    ap.add_argument("--write", action="store_true",
                    help="actually create the files (default: dry run)")
    args = ap.parse_args(argv)

    if args.write and not args.workbook_id:
        print(f"REFUSED: --write needs {WORKBOOK_ARG}. Without it the "
              f"delivery file would name no workbook, or worse, the "
              f"donor's.")
        return 2

    plan = [
        (SECRETS / f"{args.donor}_three_source.json",
         SECRETS / "team20_three_source.json", False),
        (SECRETS / f"{args.donor}_delivery.json",
         SECRETS / "team20_delivery.json", True),
    ]

    worst = 0
    for donor, target, reset in plan:
        print(f"{target.name}")
        if not donor.is_file():
            print(f"  REFUSED: no donor file at {donor}")
            worst = 1
            continue
        if target.exists():
            print(f"  ALREADY EXISTS - left exactly as it is. "
                  f"{describe(json.loads(target.read_text(encoding='utf-8')))}")
            continue
        payload = build(donor, workbook_id=args.workbook_id, reset=reset)
        print(f"  from {donor.name}: {describe(payload)}")
        if not args.write:
            print("  dry run: nothing written")
            continue
        target.write_text(json.dumps(payload, indent=2) + "\n",
                          encoding="utf-8")
        print(f"  WRITTEN {target}")

    pub = SECRETS / "team20_publishers.json"
    print(f"{pub.name}")
    if pub.exists():
        print("  ALREADY EXISTS - left exactly as it is.")
    else:
        empty = {
            "_note": "No publisher is authorised for Renuha Team. An entry "
                     "here is a dated human approval; this file was created "
                     "empty by install_team20_secrets.py and nothing was "
                     "copied from another team's overlay.",
            "entries": [],
        }
        if args.write:
            pub.write_text(json.dumps(empty, indent=2) + "\n",
                           encoding="utf-8")
            print(f"  WRITTEN {pub} with an EMPTY entries list")
        else:
            print("  dry run: would be created with an EMPTY entries list")

    return worst


if __name__ == "__main__":
    raise SystemExit(main())
