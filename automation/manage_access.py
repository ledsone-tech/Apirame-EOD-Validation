"""Assign and revoke department and team access. Read-only unless --write.

What this is for
----------------
The main admin's job, from the requester's brief: "Main Admin must be able
to assign and revoke department/team access." This is the tool that does
it, and it is a command rather than a page in the dashboard for a reason
worth stating plainly.

A page would have to write somewhere. The dashboard's database role is
`apirame_ro` and READ ONLY (CONTRACT.md 3.1), the deployment's filesystem
is ephemeral, and there is no approved writable store - so an in-app
editor would either need a privilege this project does not have or would
save assignments that vanish on the next restart. Access that silently
reverts is worse than access that has to be typed. So the file is the
record, this validates and edits it, and the deployment reads it from
`DEPARTMENT_EOD_ACCESS_JSON`.

Every change is a DRY RUN until `--write` is passed, and every resulting
entry is checked by resolving it through `department_eod.access` itself -
not by a second copy of the rules here. A tool that validated assignments
against its own idea of them is how you get a file that this accepts and
the application denies.

Usage
-----
    python automation/manage_access.py --check
    python automation/manage_access.py --list
    python automation/manage_access.py --assign jsmith \
        --role DEPARTMENT_HEAD --departments ebay
    python automation/manage_access.py --assign jsmith \
        --role TEAM_LEADER --teams team23 --write
    python automation/manage_access.py --revoke jsmith --write

Exit codes (CONTRACT.md 5.1)
----------------------------
0 done  1 failed  2 setup or approval error  3 nothing to do, or a human is
owed something. `rc=0` never means the access is *right* - only that the
file now says what you asked it to say.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "04_Build") not in sys.path:
    sys.path.insert(0, str(ROOT / "04_Build"))

from department_eod import access, contracts                      # noqa: E402

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_SETUP = 2
EXIT_NOTHING_TO_DO = 3

DEFAULT_PATH = ROOT / "config" / "department_eod_access.json"


def config_path(override=None) -> Path:
    if override:
        return Path(override)
    from_env = os.environ.get("DEPARTMENT_EOD_ACCESS_FILE")
    return Path(from_env) if from_env else DEFAULT_PATH


def read(path: Path):
    """The file as stored, plus a note. A missing file is not an error:
    it is the state before anybody has been assigned anything."""
    if not path.is_file():
        return {"users": {}}, f"{path} does not exist yet"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:                                   # noqa: BLE001
        return None, f"{path} is not readable as JSON: {exc}"
    if not isinstance(data, dict):
        return None, f"{path} does not hold a JSON object"
    data.setdefault("users", {})
    if not isinstance(data["users"], dict):
        return None, f"{path} has a 'users' key that is not an object"
    return data, ""


def describe(username: str, config: dict) -> str:
    """What this person can actually open, by resolving it for real."""
    scope = access.resolve_scope(username, config)
    if scope.kind == access.NONE:
        return f"NO ACCESS - {scope.reason}"
    role = scope.role or f"{scope.kind} (not one of the three roles)"
    parts = [role]
    parts.append("departments: " + (", ".join(scope.departments) or "none"))
    parts.append("teams: " + (", ".join(scope.teams) or "none"))
    if scope.staff_id:
        parts.append("own rows only")
    return " | ".join(parts)


def check(config: dict, path: Path) -> int:
    """Validate, and print what every entry resolves to. Writes nothing."""
    print(f"access file: {path}")
    permission = config.get("permission")
    print(f"extra Django permission required: {permission or 'none'}")
    print(f"departments this build knows: "
          f"{', '.join(d.slug for d in contracts.DEPARTMENTS)}")
    print(f"teams this build knows: {', '.join(access.ph_team_keys())}")
    print()

    users = config.get("users") or {}
    if not users:
        print("No users are assigned. Default is deny, so nobody but a "
              "Django superuser can open anything.")
        return EXIT_NOTHING_TO_DO

    denied = []
    admins = []
    for username in sorted(users):
        line = describe(username, config)
        print(f"  {username:<28} {line}")
        if line.startswith("NO ACCESS"):
            denied.append(username)
        if access.resolve_scope(username, config).kind == access.ALL:
            admins.append(username)

    print()
    print(f"{len(users)} entr{'y' if len(users) == 1 else 'ies'}, "
          f"{len(admins)} main admin(s), {len(denied)} granting nothing")

    if denied:
        # Not a crash and not a silent drop: an entry that grants nothing
        # is usually a typo, and the person it names believes they have
        # access.
        print()
        print("These entries grant NOTHING. Each is most likely a typo, "
              "and the person named probably believes otherwise:")
        for username in denied:
            print(f"  - {username}")
        return EXIT_NOTHING_TO_DO

    if not admins:
        print()
        print("No entry is a MAIN_ADMIN. Only a Django superuser can "
              "reach every department, and account management is not "
              "available in the app.")
        return EXIT_NOTHING_TO_DO
    return EXIT_OK


def assign(config: dict, username: str, role: str,
           departments, teams) -> tuple[dict, str]:
    """Return the config with `username` assigned, or an error."""
    if role not in access.ROLES:
        return None, (f"'{role}' is not one of the three roles: "
                      f"{', '.join(access.ROLES)}")

    entry: dict = {"role": role}
    if role == access.DEPARTMENT_HEAD:
        known = [d.slug for d in contracts.DEPARTMENTS]
        unknown = [s for s in departments if s not in known]
        if unknown:
            return None, (f"not a department this build knows: "
                          f"{', '.join(unknown)}. The departments are: "
                          f"{', '.join(known)}")
        if not departments:
            return None, "DEPARTMENT_HEAD needs at least one --departments"
        entry["departments"] = list(departments)
    elif role == access.TEAM_LEADER:
        known = list(access.ph_team_keys())
        unknown = [k for k in teams if k not in known]
        if unknown:
            return None, (f"not a team this build knows: "
                          f"{', '.join(unknown)}. The teams are: "
                          f"{', '.join(known)}. Team-level access exists "
                          f"only where a team registry does, which is PH.")
        if not teams:
            return None, "TEAM_LEADER needs at least one --teams"
        entry["teams"] = list(teams)
    elif departments or teams:
        return None, ("MAIN_ADMIN already reaches every department and "
                      "every team; naming some would read as a limit that "
                      "is not applied")

    updated = json.loads(json.dumps(config))
    updated.setdefault("users", {})[username] = entry

    # The check that matters: resolve the result through the application's
    # own access module. If it does not grant what was asked for, the file
    # is not written.
    scope = access.resolve_scope(username, updated)
    if scope.kind != access.ROLE_SCOPE[role]:
        return None, (f"writing that entry would not grant {role}: the "
                      f"application resolves it as {scope.kind} because "
                      f"{scope.reason}")
    return updated, ""


def revoke(config: dict, username: str) -> tuple[dict, str]:
    users = config.get("users") or {}
    if username not in users:
        return None, (f"'{username}' has no entry, so there is nothing to "
                      f"revoke. Default is deny: they already open nothing.")
    updated = json.loads(json.dumps(config))
    del updated["users"][username]
    scope = access.resolve_scope(username, updated)
    if scope.kind != access.NONE:
        return None, (f"removing that entry would still leave "
                      f"{scope.kind} access: {scope.reason}")
    return updated, ""


def save(path: Path, config: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Assign and revoke department and team access.")
    parser.add_argument("--file", help="access file (default: "
                                       "config/department_eod_access.json)")
    parser.add_argument("--check", action="store_true",
                        help="validate and show what each entry resolves to")
    parser.add_argument("--list", action="store_true", dest="list_users",
                        help="same as --check")
    parser.add_argument("--assign", metavar="USERNAME")
    parser.add_argument("--revoke", metavar="USERNAME")
    parser.add_argument("--role", choices=list(access.ROLES))
    parser.add_argument("--departments", nargs="*", default=[])
    parser.add_argument("--teams", nargs="*", default=[])
    parser.add_argument("--write", action="store_true",
                        help="actually save. Without it this is a dry run.")
    args = parser.parse_args(argv)

    path = config_path(args.file)
    config, note = read(path)
    if config is None:
        print(f"REFUSING: {note}")
        return EXIT_SETUP
    if note:
        print(f"note: {note}")

    if args.assign and args.revoke:
        print("REFUSING: --assign and --revoke in one run. Do one, check "
              "the result, then do the other.")
        return EXIT_SETUP

    if args.assign:
        if not args.role:
            print("REFUSING: --assign needs --role "
                  f"({', '.join(access.ROLES)})")
            return EXIT_SETUP
        before = describe(args.assign, config)
        updated, error = assign(config, args.assign, args.role,
                                args.departments, args.teams)
        if updated is None:
            print(f"REFUSING: {error}")
            return EXIT_SETUP
        after = describe(args.assign, updated)
        print(f"{args.assign}")
        print(f"  before: {before}")
        print(f"  after:  {after}")
        if not args.write:
            print("\nDRY RUN - nothing written. Add --write to save.")
            return EXIT_NOTHING_TO_DO
        save(path, updated)
        print(f"\nwritten to {path}")
        print("On a deployment the application reads "
              "DEPARTMENT_EOD_ACCESS_JSON, not this file: set that "
              "variable to the new contents for the change to take "
              "effect there.")
        return EXIT_OK

    if args.revoke:
        before = describe(args.revoke, config)
        updated, error = revoke(config, args.revoke)
        if updated is None:
            print(f"NOTHING TO DO: {error}")
            return EXIT_NOTHING_TO_DO
        print(f"{args.revoke}")
        print(f"  before: {before}")
        print(f"  after:  {describe(args.revoke, updated)}")
        if not args.write:
            print("\nDRY RUN - nothing written. Add --write to save.")
            return EXIT_NOTHING_TO_DO
        save(path, updated)
        print(f"\nwritten to {path}")
        return EXIT_OK

    if args.check or args.list_users or True:
        return check(config, path)


if __name__ == "__main__":                                 # pragma: no cover
    raise SystemExit(main())
