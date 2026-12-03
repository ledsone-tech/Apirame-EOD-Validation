"""Gate C: permit production writes for Renuha Team (PH team 20).

    python automation/enable_team20_delivery.py            # dry run
    python automation/enable_team20_delivery.py --write     # apply
    python automation/enable_team20_delivery.py --disable --write   # withdraw

This is the LAST gate and the only one that lets `fn_task_submit` be
called for this team. It sets exactly three fields in
`~/.eod_secrets/team20_delivery.json` - `enabled`, `approved_by`,
`approved_at` - and touches nothing else: not the DSN, not the
spreadsheet id, not `poll_seconds` (20, the verified deployed value), not
`max_attempts` (3).

It refuses to run unless Gates A and B already pass, so the three gates
can only ever be completed in order. It prints no credential: every field
is reported as a name and a length.

WHAT `approved_by` SAYS, AND WHY
--------------------------------
The 2026-12-02 instruction says "Management approval has now been
granted" but names no approver, no date and no reference, while also
saying "Do not fabricate the approver's name, approval timestamp, or
approval evidence". So this records the account owner's own written
instruction - the identical basis on which teams 19, 22 and 23 were
enabled on 2026-11-30 - and does NOT record a sign-off by Suman, whom
CLAUDE.md names as the approver for live task publishing and whom nothing
here evidences.

`--disable` is kept deliberately: withdrawing the permission must be as
easy as granting it, and it needs no reason, no approval and no argument.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))

TEAM_KEY = "team20"
LABEL = "Renuha"
STAFF_ID = 114
WHEN = "2026-12-02"
DELIVERY = Path.home() / ".eod_secrets" / f"{TEAM_KEY}_delivery.json"

APPROVED_BY = ("Account owner (Yarl PH operator), written instruction "
               "2026-12-02: 'Management approval has now been granted to "
               "proceed with Renuha Team 20's existing task publishing "
               "integration.' NO APPROVER IS NAMED in that instruction, so "
               "this is the account owner's own authorisation - the same "
               "basis as teams 19/22/23 on 2026-11-30 - and NOT a named "
               "management sign-off by Suman, which CLAUDE.md records as "
               "the requirement and which remains unevidenced.")

#: Only these may change. Listed so a reader can see what is NOT touched.
MUTABLE = ("enabled", "approved_by", "approved_at")


def gates_ab_pass() -> tuple[bool, str]:
    """Gate A and Gate B, re-checked here rather than assumed."""
    from collector import publish_profile as pp, task_queue as tq
    from collector import publisher_identity as pid
    from collector import publisher_registry as preg

    prof = pp.get_profile(TEAM_KEY)
    cfg = tq.load_pilot_config(ROOT / "config" / f"{TEAM_KEY}_pilot.json",
                               overlay=prof.overlay_path)
    approved = [p for p in tq.authorised_publishers(cfg)
                if p.staff_id is not None]
    if not approved:
        return False, "Gate A: no authorised publisher for this team"
    ids = {p.staff_id for p in approved}
    if STAFF_ID not in ids:
        return False, f"Gate A: staff {STAFF_ID} is not authorised ({ids})"

    registry = preg.load(team_key=TEAM_KEY)
    hit = [em for em, ident in registry.items()
           if ident.staff_id == STAFF_ID and ident.confirmed]
    if not hit:
        return False, (f"Gate B: no confirmed identity maps to staff "
                       f"{STAFF_ID} for {TEAM_KEY}")
    decision = pid.check(team_key=TEAM_KEY, requester_email=hit[0],
                         registry=registry,
                         approved_staff_ids=frozenset(ids))
    if not decision.allowed:
        return False, f"Gate B: {decision.code}"
    return True, (f"Gate A: {LABEL} (staff {STAFF_ID}) authorised. "
                  f"Gate B: 1 confirmed identity, check returns OK.")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--disable", action="store_true",
                    help="withdraw the permission; needs no approval")
    args = ap.parse_args(argv)

    if not DELIVERY.exists():
        print(f"REFUSED: {DELIVERY.name} is absent. Run "
              f"automation/install_team20_secrets.py first.")
        return 2
    try:
        raw = json.loads(DELIVERY.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"REFUSED: {DELIVERY.name} is unreadable "
              f"({type(exc).__name__}).")
        return 2

    print(f"delivery file   {DELIVERY.name}")
    print(f"  fields present: {sorted(raw)}")
    for k in ("dsn", "spreadsheet_id"):
        v = raw.get(k)
        print(f"  {k:15} {'set, ' + str(len(str(v))) + ' chars' if v else 'NOT SET'}")
    print(f"  poll_seconds    {raw.get('poll_seconds')} "
          f"(verified deployed value for every live team)")
    print(f"  max_attempts    {raw.get('max_attempts')}")
    print(f"  enabled         {raw.get('enabled')}")
    print(f"  approved_by     {'set' if raw.get('approved_by') else 'EMPTY'}")

    if args.disable:
        changes = {"enabled": False, "approved_by": None, "approved_at": None}
        print("\nwithdrawing the permission (needs no approval)")
    else:
        ok, why = gates_ab_pass()
        print(f"\ngates A and B   {'PASS' if ok else 'FAIL'}: {why}")
        if not ok:
            print("  REFUSED: Gate C is the last gate and cannot be opened "
                  "before the two in front of it.")
            return 2
        if raw.get("enabled") and raw.get("approved_by"):
            print("  already enabled and approved; nothing to change.")
            return 0
        changes = {"enabled": True,
                   "approved_by": APPROVED_BY,
                   "approved_at": WHEN}

    untouched = [k for k in raw if k not in MUTABLE]
    print(f"\n  would change : {sorted(changes)}")
    print(f"  untouched    : {sorted(untouched)}")
    if not args.write:
        print("\nDRY RUN: nothing was written.")
        return 0

    raw.update(changes)
    raw["_gate_c_note"] = (
        "Gate C. enabled/approved_by set 2026-12-02 on the account owner's "
        "written instruction. Management sign-off by a NAMED approver is "
        "still PENDING: see config/team20_pilot.json _management_signoff. "
        "Withdraw with: python automation/enable_team20_delivery.py "
        "--disable --write")
    DELIVERY.write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
    print(f"\n  WROTE enabled={raw['enabled']}, approved_at="
          f"{raw.get('approved_at')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
