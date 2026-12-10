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

Validating the LIVE configuration without moving it anywhere
------------------------------------------------------------
On a deployment the configuration is the environment variable
`DEPARTMENT_EOD_ACCESS_JSON`, and it names people. `--from-env` reads it
from the environment instead of a file, and `--redact` replaces every
username in the output with a stable pseudonym, so the whole of a
production audit can be done without the value or anybody's name being
written to a disk, pasted into a report, or shown to anyone reading over
your shoulder:

    DEPARTMENT_EOD_ACCESS_JSON="$(...)" \
        python automation/manage_access.py --from-env --check --redact

A pseudonym is `user-<first 6 hex of sha256(username)>`. It is stable
across runs, so two audits can be compared, and it is not an encryption:
anyone holding the list of usernames could confirm a guess. It exists so
a report can say "three department heads, one of them granting nothing"
without saying who.

Usage
-----
    python automation/manage_access.py --check
    python automation/manage_access.py --list
    python automation/manage_access.py --assign jsmith \
        --role DEPARTMENT_HEAD --departments ebay
    python automation/manage_access.py --assign jsmith \
        --role TEAM_LEADER --teams team23 --write
    python automation/manage_access.py --revoke jsmith --write
    python automation/manage_access.py --from-env --check --redact
    python automation/manage_access.py --migrate            # dry run
    python automation/manage_access.py --migrate --write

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


def pseudonym(username: str) -> str:
    """A stable, non-reversing label for a username.

    Not encryption: anyone holding the list of usernames could confirm a
    guess. It is here so an audit can be reported - counts, roles, which
    departments - without a person's name appearing in it.
    """
    import hashlib
    digest = hashlib.sha256(username.encode("utf-8")).hexdigest()
    return f"user-{digest[:6]}"


def label(username: str, redact: bool) -> str:
    return pseudonym(username) if redact else username


def read_env() -> tuple:
    """The configuration from DEPARTMENT_EOD_ACCESS_JSON.

    This is what a deployment actually reads, so it is what an audit of a
    deployment has to look at. A file on disk may be stale or may not
    exist at all.
    """
    raw = os.environ.get("DEPARTMENT_EOD_ACCESS_JSON")
    if not raw:
        return None, ("DEPARTMENT_EOD_ACCESS_JSON is not set in this "
                      "shell. Nothing was read, and nothing is assumed: "
                      "an empty audit is not a clean one.")
    try:
        data = json.loads(raw)
    except Exception as exc:                                   # noqa: BLE001
        return None, (f"DEPARTMENT_EOD_ACCESS_JSON is set but is not "
                      f"readable as JSON ({type(exc).__name__}). On a "
                      f"deployment that means DEFAULT DENY for everyone "
                      f"except a Django superuser.")
    if not isinstance(data, dict):
        return None, "DEPARTMENT_EOD_ACCESS_JSON does not hold an object"
    data.setdefault("users", {})
    if not isinstance(data["users"], dict):
        return None, ("DEPARTMENT_EOD_ACCESS_JSON has a 'users' key that "
                      "is not an object, so every lookup denies")
    return data, "read from DEPARTMENT_EOD_ACCESS_JSON"


def superusers_from_env() -> tuple:
    """Usernames that `PH_USERS` makes Django superusers, and staff.

    Why an access audit has to read this too: a Django superuser is
    resolved as scope ALL *whatever the access file says*
    (`access.resolve_scope(..., is_superuser=True)`), so `PH_USERS`
    carries MAIN_ADMIN authority that the access file never mentions. An
    audit that read only the access file would report one main admin
    while production had three.
    """
    raw = os.environ.get("PH_USERS")
    if not raw:
        return (), (), "PH_USERS is not set in this shell"
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("not an object")
    except Exception as exc:                                   # noqa: BLE001
        return (), (), (f"PH_USERS is set but unreadable "
                        f"({type(exc).__name__})")
    supers, staff = [], []
    for username, spec in sorted(data.items()):
        if not isinstance(spec, dict):
            continue
        if spec.get("superuser"):
            supers.append(username)
        elif spec.get("staff"):
            staff.append(username)
    return tuple(supers), tuple(staff), (
        f"PH_USERS names {len(data)} account(s)")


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


def describe(username: str, config: dict, *, redact: bool = False) -> str:
    """What this person can actually open, by resolving it for real.

    `redact` scrubs the username out of the resolver's own reason text as
    well as out of the label. The reason quotes the username - "no access
    entry for 'jsmith'" - so printing it verbatim under a pseudonym would
    have defeated the whole mode. Caught by running it, not by reading it.
    """
    scope = access.resolve_scope(username, config)
    if scope.kind == access.NONE:
        reason = scope.reason
        if redact:
            reason = reason.replace(f"'{username}'",
                                    f"'{pseudonym(username)}'")
            reason = reason.replace(username, pseudonym(username))
        return f"NO ACCESS - {reason}"
    role = scope.role or f"{scope.kind} (not one of the three roles)"
    parts = [role]
    parts.append("departments: " + (", ".join(scope.departments) or "none"))
    parts.append("teams: " + (", ".join(scope.teams) or "none"))
    if scope.staff_id:
        parts.append("own rows only")
    return " | ".join(parts)


def check(config: dict, where: str, *, redact: bool = False) -> int:
    """Validate, and print what every entry resolves to. Writes nothing."""
    print(f"access configuration: {where}")
    permission = config.get("permission")
    print(f"extra Django permission required: {permission or 'none'}")
    print(f"departments this build knows: "
          f"{', '.join(d.slug for d in contracts.DEPARTMENTS)}")
    print(f"teams this build knows: {', '.join(access.ph_team_keys())}")
    if redact:
        print("usernames are REDACTED: user-<6 hex of sha256(username)>")
    print()

    users = config.get("users") or {}
    if not users:
        print("No users are assigned. Default is deny, so nobody but a "
              "Django superuser can open anything.")
        return EXIT_NOTHING_TO_DO

    denied, admins, legacy = [], [], []
    for username in sorted(users):
        scope = access.resolve_scope(username, config)
        shown = label(username, redact)
        print(f"  {shown:<28} "
              f"{describe(username, config, redact=redact)}")
        if scope.kind == access.NONE:
            denied.append(shown)
        if scope.kind == access.ALL:
            admins.append(shown)
        if scope.kind not in (access.NONE,) and not scope.role:
            legacy.append(shown)

    print()
    print(f"{len(users)} entr{'y' if len(users) == 1 else 'ies'}, "
          f"{len(admins)} main admin(s), {len(denied)} granting nothing, "
          f"{len(legacy)} not yet on one of the three roles")

    # A Django superuser is scope ALL whatever this file says, so an audit
    # that read only this file would under-report who holds everything.
    supers, staff, note = superusers_from_env()
    print()
    print(f"Django accounts: {note}")
    if supers:
        print(f"  {len(supers)} account(s) are DJANGO SUPERUSERS and are "
              f"resolved as MAIN_ADMIN whatever this file says:")
        for username in supers:
            print(f"    - {label(username, redact)}"
                  f"{' (also in this file)' if username in users else ''}")
        print("  Each is an unaudited MAIN_ADMIN. Prefer a MAIN_ADMIN "
              "entry in the access file and keep superuser for one "
              "break-glass account.")
    if staff:
        print(f"  {len(staff)} account(s) are Django STAFF and can open "
              f"/admin/. They hold no permission, so the admin index is "
              f"empty for them - but /admin/ is reachable:")
        for username in staff:
            print(f"    - {label(username, redact)}")

    problems = False
    if denied:
        # Not a crash and not a silent drop: an entry that grants nothing
        # is usually a typo, and the person it names believes they have
        # access.
        print()
        print("These entries grant NOTHING. Each is most likely a typo, "
              "and the person named probably believes otherwise:")
        for shown in denied:
            print(f"  - {shown}")
        problems = True

    if legacy:
        print()
        print(f"{len(legacy)} entr{'y' if len(legacy) == 1 else 'ies'} "
              f"still "
              f"{'uses' if len(legacy) == 1 else 'use'} the older 'scope' "
              f"spelling and so resolve to no approved role. Run "
              f"--migrate to see what moving them would change; it "
              f"refuses to change anyone's access.")
        problems = True

    if not admins and not supers:
        print()
        print("No entry is a MAIN_ADMIN and no Django superuser exists. "
              "Nobody can reach every department, and account management "
              "is not available in the app.")
        problems = True
    return EXIT_NOTHING_TO_DO if problems else EXIT_OK


#: The migration the requester asked for: the old scope spellings onto the
#: three approved roles. SELF is deliberately absent - see `migrate`.
SCOPE_ROLE_MIGRATION = {
    access.ALL: access.MAIN_ADMIN,
    access.DEPARTMENT: access.DEPARTMENT_HEAD,
}


def effective(username: str, config: dict) -> tuple:
    """Everything that decides what this person can open.

    The migration is checked against this and nothing else. Comparing the
    rendered description would compare wording; comparing the resolved
    scope compares access.
    """
    s = access.resolve_scope(username, config)
    return (s.kind, tuple(s.departments), tuple(s.teams), s.staff_id)


def migrate(config: dict, *, redact: bool = False) -> tuple:
    """Rewrite the old `scope` spellings as the three approved roles.

    The guarantee, and the only reason this is safe to run against a live
    configuration: every rewritten entry is resolved BEFORE and AFTER, and
    if any one of them would open a different set of departments or teams
    the whole migration is refused. Nobody is locked out and nobody is
    widened by this; it changes the spelling, not the access.

    `SELF` is not migrated, because there is nothing to migrate it to.
    It is not one of the three roles, `TEAM_LEADER` would widen it from
    one person's own rows to a whole team, and deleting it would lock the
    holder out. That is the requester's decision, so it is reported and
    left exactly as it is.
    """
    users = config.get("users") or {}
    updated = json.loads(json.dumps(config))
    moved, left, notes = [], [], []

    for username in sorted(users):
        entry = users[username]
        if not isinstance(entry, dict):
            left.append((username, "entry is not an object; grants nothing"))
            continue
        if entry.get("role"):
            left.append((username, "already on a role"))
            continue
        kind = entry.get("scope")
        if kind == access.SELF:
            left.append((username, "scope SELF - not one of the three "
                                   "roles; the requester's decision"))
            continue
        role = SCOPE_ROLE_MIGRATION.get(kind)
        if role is None:
            left.append((username, f"scope {kind!r} grants nothing already"))
            continue

        fresh = {k: v for k, v in entry.items() if k != "scope"}
        fresh["role"] = role
        updated["users"][username] = fresh
        moved.append((username, kind, role))

    # The check that makes this non-disruptive.
    for username in sorted(users):
        before, after = effective(username, config), effective(username,
                                                               updated)
        if before != after:
            return None, [
                f"REFUSING the whole migration: {label(username, redact)} "
                f"would not keep the same access.",
                f"  before: {before}",
                f"  after:  {after}",
                "No file was changed. This is the check that exists so a "
                "migration cannot lock anyone out or widen anyone.",
            ], []
    return updated, notes, (moved, left)


def report_migration(moved, left, *, redact: bool = False) -> None:
    if moved:
        print(f"{len(moved)} entr{'y' if len(moved) == 1 else 'ies'} to "
              f"move, each keeping exactly the access it has now:")
        for username, kind, role in moved:
            print(f"  {label(username, redact):<28} {kind} -> {role}")
    else:
        print("Nothing to move: no entry uses the older 'scope' spelling.")
    if left:
        print()
        print(f"{len(left)} entr{'y' if len(left) == 1 else 'ies'} left "
              f"untouched:")
        for username, why in left:
            print(f"  {label(username, redact):<28} {why}")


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
    parser.add_argument("--from-env", action="store_true",
                        help="read DEPARTMENT_EOD_ACCESS_JSON instead of a "
                             "file - what a deployment actually reads")
    parser.add_argument("--redact", action="store_true",
                        help="replace every username in the output with a "
                             "stable pseudonym")
    parser.add_argument("--migrate", action="store_true",
                        help="rewrite the older 'scope' spellings as the "
                             "three roles, refusing if anyone's access "
                             "would change")
    args = parser.parse_args(argv)

    if args.from_env:
        config, note = read_env()
        where = "DEPARTMENT_EOD_ACCESS_JSON (this shell's environment)"
        path = config_path(args.file)
        if config is not None and (args.write and not args.file):
            print("REFUSING: --from-env with --write and no --file. The "
                  "environment is not a file this can save to, and "
                  "writing the live configuration to the default path "
                  "would put a file naming people into the repository "
                  "working tree. Pass --file to say where it should go.")
            return EXIT_SETUP
    else:
        path = config_path(args.file)
        config, note = read(path)
        where = str(path)

    if config is None:
        print(f"REFUSING: {note}")
        return EXIT_SETUP
    if note and not args.from_env:
        print(f"note: {note}")

    if args.migrate:
        updated, problems, outcome = migrate(config, redact=args.redact)
        if updated is None:
            for line in problems:
                print(line)
            return EXIT_FAILED
        moved, left = outcome
        report_migration(moved, left, redact=args.redact)
        if not moved:
            return EXIT_NOTHING_TO_DO
        if not args.write:
            print("\nDRY RUN - nothing written. Every entry above was "
                  "resolved before and after and keeps the same access. "
                  "Add --write to save.")
            return EXIT_NOTHING_TO_DO
        save(path, updated)
        print(f"\nwritten to {path}")
        print("On a deployment the application reads "
              "DEPARTMENT_EOD_ACCESS_JSON, not this file: set that "
              "variable to the new contents for the change to take "
              "effect there.")
        return EXIT_OK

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

    return check(config, where, redact=args.redact)


if __name__ == "__main__":                                 # pragma: no cover
    raise SystemExit(main())
