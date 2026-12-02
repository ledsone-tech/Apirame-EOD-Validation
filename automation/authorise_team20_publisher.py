"""Record the Team 20 publisher approval and identity, on this PC only.

    python automation/authorise_team20_publisher.py              # dry run
    python automation/authorise_team20_publisher.py --write      # apply

Two protected files, both outside the repository, neither ever committed:

* `~/.eod_secrets/team20_publishers.json`  - Gate A's approval overlay.
  Keyed by the `label` in `config/team20_pilot.json`, it may fill in
  `approved_by` and `approved_at` and nothing else: it cannot introduce a
  publisher or set a `staff_id`, so it can never invent an identity.
* `~/.eod_secrets/team_publisher_identities.json` - Gate B's registry,
  mapping the Google account that clicks Publish to a staff id and team.

WHAT IS RECORDED, AND WHY IT IS WORDED THIS WAY
-----------------------------------------------
The instruction of 2026-12-02 says "Management approval has now been
granted" but **names no approver, no approval date and no reference**. It
also says, in the same message, "Do not fabricate the approver's name,
approval timestamp, or approval evidence."

So `approved_by` records what can actually be evidenced: the account
owner's own written instruction in this session, which is the identical
basis on which teams 18, 19, 22 and 23 were enabled. It does NOT record a
sign-off by Suman - CLAUDE.md still names that as the requirement for live
task publishing, and nothing here evidences it. `_management_signoff`
stays PENDING and says so. Writing a manager's name into these files on
the strength of an unattributed assertion is the one thing the
instruction forbids.

This script prints no credential, no feed key and no registry body: it
reports field names and lengths only. It refuses to overwrite an existing
approval, so re-running it cannot silently change who is authorised.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))

SECRETS = Path.home() / ".eod_secrets"
OVERLAY = SECRETS / "team20_publishers.json"
IDENTITIES = SECRETS / "team_publisher_identities.json"

LABEL = "Renuha"
STAFF_ID = 114
TEAM_KEY = "team20"
WHEN = "2026-12-02"

#: Deliberately NOT a constant here. CLAUDE.md forbids committing staff
#: identifiers, and a work address is one; it is passed with --email and
#: lands only in the git-ignored registry. The script prints its length,
#: never its value.
EMAIL = ""

APPROVED_BY = ("Account owner (Yarl PH operator), instruction in session "
               "2026-12-02")

APPROVAL_NOTE = (
    "STANDING authorisation, not a per-task approval. Recorded on the "
    "account owner's written instruction of 2026-12-02: 'Management "
    "approval has now been granted to proceed with Renuha Team 20's "
    "existing task publishing integration.' THAT INSTRUCTION NAMES NO "
    "APPROVER and gives no approval date or reference, so this records the "
    "account owner's own authorisation - the same basis as teams 18, 19, "
    "22 and 23 - and NOT a management sign-off by Suman, which CLAUDE.md "
    "names as the requirement for live task publishing and which remains "
    "unevidenced. Withdraw by deleting this file.")

IDENTITY_BASIS = (
    "Three independent grounds, no name matching: (1) identity bridge "
    "resolves ph_staff_user_id 90 / allocation 154 to canonical staff 114, "
    "mapping_state VERIFIED_3_SOURCES; (2) staging_ai.sub_team_lead names "
    "114 as Renuha Team's lead; (3) staging_ai.v_registry_person_today "
    "holds this exact company_email for staff 114 with "
    "registry_ownership_role 'PH Sub-team Lead'. The address was supplied "
    "by the account owner on 2026-12-02 and matches (3). NOT verified "
    "against a real Apps Script Session.getActiveUser() for this person - "
    "that can only be observed when they click Publish, and the gate "
    "refuses with CELL_DISAGREES if the session email differs.")


def describe(path: Path) -> str:
    if not path.exists():
        return "absent"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return f"unreadable ({type(exc).__name__})"
    if isinstance(raw, dict):
        return f"present, {len(raw)} top-level key(s): {sorted(raw)[:6]}"
    return f"present, {type(raw).__name__}"


def write_overlay(*, write: bool) -> int:
    print(f"\nGate A overlay  {OVERLAY.name}")
    print(f"  before: {describe(OVERLAY)}")
    raw: dict = {}
    if OVERLAY.exists():
        try:
            raw = json.loads(OVERLAY.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"  REFUSED: unreadable ({type(exc).__name__}). Not "
                  f"overwriting a file that may hold an approval.")
            return 1
    #: The key is `publishers`, a LIST, because that is what
    #: `task_queue._overlay_approvals` reads. The file this script found
    #: here first carried an empty `entries` list - the wrong key, written
    #: when the team was staged - so it granted nothing whatever it said.
    #: Fail-closed, but silently so; it is replaced with the real shape and
    #: the dead key is dropped rather than left to confuse the next reader.
    raw.pop("entries", None)
    pubs = raw.setdefault("publishers", [])
    if not isinstance(pubs, list):
        print("  REFUSED: 'publishers' is not a list.")
        return 1
    for e in pubs:
        if e.get("label") == LABEL and e.get("approved_by"):
            print(f"  {LABEL} is ALREADY approved here; refusing to "
                  f"overwrite. Delete the entry by hand to change it.")
            return 0
    raw.setdefault(
        "_what",
        "Standing publisher approvals for Renuha Team (PH team 20). Gate A "
        "only. This file grants nothing by itself: the publisher must also "
        "be named with a staff_id in config/team20_pilot.json.")
    raw["_recorded_at"] = WHEN
    pubs.append({"label": LABEL,
                 "approved_by": APPROVED_BY,
                 "approved_at": WHEN,
                 "note": APPROVAL_NOTE})
    if not write:
        print(f"  would add {LABEL}: approved_by=<{len(APPROVED_BY)} chars>, "
              f"approved_at={WHEN}, note=<{len(APPROVAL_NOTE)} chars>")
        print(f"  key would be 'publishers' (a list), matching the loader")
        return 0
    SECRETS.mkdir(parents=True, exist_ok=True)
    OVERLAY.write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
    print(f"  WROTE {LABEL}: approved_at={WHEN}")
    print(f"  after:  {describe(OVERLAY)}")
    return 0


def write_identity(*, write: bool, email: str) -> int:
    print(f"\nGate B registry {IDENTITIES.name}")
    print(f"  before: {describe(IDENTITIES)}")
    if not IDENTITIES.exists():
        print("  REFUSED: the shared registry is absent. It holds the other "
              "teams' identities; this script will not create it from "
              "scratch and risk replacing them.")
        return 1
    try:
        raw = json.loads(IDENTITIES.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"  REFUSED: unreadable ({type(exc).__name__}).")
        return 1
    entries = raw.get("entries")
    if not isinstance(entries, list):
        print("  REFUSED: 'entries' is not a list.")
        return 1
    for e in entries:
        if str(e.get("email", "")).strip().lower() == email:
            print(f"  this email is ALREADY registered to staff "
                  f"{e.get('staff_id')} / {e.get('team_key')}; refusing to "
                  f"change it.")
            return 0
        if e.get("staff_id") == STAFF_ID:
            print(f"  staff {STAFF_ID} is ALREADY registered under another "
                  f"email; refusing to add a second.")
            return 1
    entries.append({"email": email,
                    "staff_id": STAFF_ID,
                    "team_key": TEAM_KEY,
                    "confirmed": True,
                    "basis": IDENTITY_BASIS,
                    "confirmed_by": APPROVED_BY,
                    "confirmed_at": WHEN})
    if not write:
        print(f"  would append 1 entry: staff={STAFF_ID} team={TEAM_KEY} "
              f"email=<{len(email)} chars> confirmed=True")
        print(f"  registry would hold {len(entries)} entries")
        return 0
    IDENTITIES.write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
    print(f"  APPENDED staff={STAFF_ID} team={TEAM_KEY}; registry now holds "
          f"{len(entries)} entries")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--email", required=True,
                    help="the publisher's company Google address. Required: "
                         "it is never stored in this repository.")
    args = ap.parse_args(argv)
    email = args.email.strip().lower()
    if "@" not in email:
        print("REFUSED: --email does not look like an address.")
        return 2

    #: The shipped config must already name this publisher with this
    #: staff_id, or the overlay is pointless - it cannot introduce one.
    from collector import task_queue as tq
    cfg = tq.load_pilot_config(ROOT / "config" / "team20_pilot.json",
                               use_overlay=False)
    named = {p.label: p.staff_id for p in cfg.publishers}
    print(f"shipped config  config/team20_pilot.json")
    print(f"  publishers: {named}")
    if named.get(LABEL) != STAFF_ID:
        print(f"  REFUSED: the committed config does not name {LABEL!r} with "
              f"staff_id {STAFF_ID}. The overlay cannot introduce a "
              f"publisher, so approving here would grant nothing.")
        return 2
    print(f"  {LABEL} is named with staff_id {STAFF_ID}, approved_by "
          f"{cfg.publishers[0].approved_by!r} (the committed file approves "
          f"nobody, as intended)")

    rc = write_overlay(write=args.write)
    rc = max(rc, write_identity(write=args.write, email=email))
    if not args.write:
        print("\nDRY RUN: nothing was written.")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
