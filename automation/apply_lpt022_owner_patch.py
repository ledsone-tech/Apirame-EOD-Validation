"""Apply the LPT-022-L1 owner patches. No psql needed.

    python automation/apply_lpt022_owner_patch.py --dsn-file <path>   # check
    python automation/apply_lpt022_owner_patch.py --dsn-file <path> --apply

`--dsn-file` is a file holding the connection string: either a JSON object
with a "dsn" key, or a single line that is the DSN. A file, never an
argument, so the credential does not reach the process list, the shell
history or this program's output. Nothing here prints or logs a DSN.

WHO CAN RUN IT. Only a role that owns the two functions, which measured
on 2026-12-04 means a SUPERUSER:

    staging_ai.trg_board_post_staff_guard()     owner dbhub_mcp (superuser)
    staging_ai.fn_person_board_content_gate()   owner dbhub_mcp (superuser)

and `pg_has_role` says ops_admin, mcp_dbhub and apirame_ro can none of
them act as dbhub_mcp. The check below refuses early and says so rather
than failing halfway through with a permission error.

WHAT IT RUNS. The two statements in
`09_Documentation/LPT-022-L1_OWNER_PATCH.sql`, through
`staging_ai.fn_mywork_patch_function` - the deployment path this database
already uses, 46 patches recorded in `staging_ai.mywork_ladder_patch`. It
returns ALREADY if the change is present, so re-running is safe, and
raises MYWORK_PATCH_DRIFT unless its anchor appears exactly once, so a
function that has changed since today cannot be silently mangled.

Each patch runs in its OWN transaction, committed separately. Patch 1 is
the fix for the morning failure; patch 2 is defence in depth. If patch 2
drifts, patch 1 stays applied - the opposite order would be worse.

WHY THE CAP EXEMPTION IS NOT A WEAKENING. See the SQL file. In short: the
cap stops flooding a person with WORK, a LEADREV row is an approval line
bounded to one per reviewer, member and day, and the batch-UPDATE path
already ignores the cap - so the two paths disagreed and that was the bug.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ROOT = pathlib.Path(__file__).resolve().parents[1]

TARGETS = ("staging_ai.trg_board_post_staff_guard()",
           "staging_ai.fn_person_board_content_gate()")

GUARD_ANCHOR = ("IF TG_OP = 'INSERT' AND NEW.closed_at IS NULL AND "
                "NEW.priority IN ('TASK','URGENT') AND v_cap IS NOT NULL")
GUARD_REPL = GUARD_ANCHOR + (
    "\n     AND COALESCE(NEW.source_ref,'') NOT LIKE 'LEADREV:%'")

PARTF_ANCHOR = r"function (staging_ai\.)?fn_leader_promise_run\("
PARTF_REPL = r"function (staging_ai\.)?fn_(leader_promise_run|lpt_run_scope)\("

PATCHES = (
    ("LPT-022-L1-MIRROR-CAP-EXEMPT", TARGETS[0], GUARD_ANCHOR, GUARD_REPL,
     "the reviewer's task cap no longer swallows a fresh LEADREV mirror"),
    ("LPT-PARTF-SCOPED-RUNNER", TARGETS[1], PARTF_ANCHOR, PARTF_REPL,
     "PART F also recognises fn_lpt_run_scope"),
)

WHOAMI = """
SELECT current_user,
       (SELECT rolsuper FROM pg_roles WHERE rolname = current_user),
       pg_has_role(current_user, 'dbhub_mcp', 'USAGE')
"""

OWNER = """
SELECT pg_get_userbyid(p.proowner)
  FROM pg_proc p WHERE p.oid = %s::regprocedure
"""

ANCHOR_HITS = """
SELECT (length(d) - length(replace(d, %(a)s, ''))) / greatest(length(%(a)s),1),
       position(%(r)s in d) > 0
  FROM (SELECT pg_get_functiondef(%(fn)s::regprocedure) AS d) z
"""


def read_dsn(path: pathlib.Path) -> str:
    raw = path.read_text(encoding="utf-8").strip()
    if raw.startswith("{"):
        return json.loads(raw)["dsn"]
    return raw.splitlines()[0].strip()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dsn-file", required=True,
                    help="file holding the DSN (JSON with a dsn key, or one "
                         "line). Never pass a DSN on the command line.")
    ap.add_argument("--apply", action="store_true",
                    help="actually patch; without it, only check")
    args = ap.parse_args(argv)

    path = pathlib.Path(args.dsn_file).expanduser()
    if not path.exists():
        print(f"no such file: {path}")
        #: A bare POSIX-looking path is not what it looks like here. Git
        #: Bash rewrites /secure/path to C:\Program Files\Git\secure\path
        #: BEFORE this program is started, so the argument has already
        #: lost its leading slash by the time it is parsed - which is why
        #: this tests the resolved path, not what was typed.
        if "Git" in path.parts and "Program Files" in path.parts:
            print("note: a leading / was rewritten to the Git install "
                  "directory before this program saw it. Use a Windows "
                  "path (C:/...) or one under ~/.")
        print("\nThe file holds the owner connection string and nothing "
              "else. Either form works:")
        print('  {"dsn": "postgresql://USER:PASSWORD@HOST:PORT/DBNAME"}')
        print("  postgresql://USER:PASSWORD@HOST:PORT/DBNAME")
        print("\nUSER must be dbhub_mcp or postgres; no other role on this "
              "server owns the two functions. Keep the file outside the "
              "repo - ~/.eod_secrets/ is where this project's credentials "
              "already live.")
        return 2

    from psycopg import connect                        # noqa: PLC0415

    conn = connect(read_dsn(path))
    conn.autocommit = True
    cur = conn.cursor()

    cur.execute(WHOAMI)
    who, is_super, can_act = cur.fetchone()
    print(f"connected as   {who}   superuser={is_super}   "
          f"can act as dbhub_mcp={can_act}")

    owners = {}
    for fn in TARGETS:
        cur.execute(OWNER, (fn,))
        owners[fn] = cur.fetchone()[0]
        print(f"  {fn}  owner {owners[fn]}")

    allowed = bool(is_super) or bool(can_act)
    if not allowed:
        print(f"\nREFUSED: {who} cannot replace a function owned by "
              f"{', '.join(sorted(set(owners.values())))}.")
        print("This needs the owner role (a superuser on this server). "
              "Nothing was changed.")
        print("Re-run with --dsn-file pointing at that credential.")

    print()
    ready = True
    for key, fn, anchor, repl, why in PATCHES:
        cur.execute(ANCHOR_HITS, {"a": anchor, "r": repl, "fn": fn})
        hits, already = cur.fetchone()
        state = ("ALREADY APPLIED" if already else
                 "ready" if hits == 1 else f"DRIFT: anchor found {hits} times")
        print(f"{key}")
        print(f"   {why}")
        print(f"   {fn}: {state}")
        if not already and hits != 1:
            ready = False

    if not allowed:
        return 3
    if not ready:
        print("\nREFUSED: an anchor is not unique. The live function has "
              "changed; re-read it before patching. Nothing was changed.")
        return 4
    if not args.apply:
        print("\nCHECK ONLY. Nothing was changed. Re-run with --apply.")
        return 0

    print()
    rc = 0
    for key, fn, anchor, repl, _why in PATCHES:
        try:
            cur.execute("SELECT staging_ai.fn_mywork_patch_function("
                        "%s, %s, %s, %s)", (key, fn, anchor, repl))
            print(f"{key}: {cur.fetchone()[0]}")
        except Exception as exc:                        # noqa: BLE001
            #: Each patch is its own transaction (autocommit), so patch 1
            #: survives a failure in patch 2.
            print(f"{key}: FAILED  {type(exc).__name__}: "
                  f"{str(exc).splitlines()[0][:150]}")
            rc = 5

    cur.execute("SELECT patch_key, applied_at::timestamp(0), undone_at "
                "  FROM staging_ai.mywork_ladder_patch "
                " WHERE patch_key = ANY(%s) ORDER BY patch_key",
                ([p[0] for p in PATCHES],))
    print("\nrecorded:")
    for r in cur.fetchall():
        print(f"  {r[0]}  applied {r[1]}  undone {r[2]}")

    conn.close()
    print("\nNow verify both mirror paths:")
    print("  python 06_QA/verify_leadrev_mirror_paths.py")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
