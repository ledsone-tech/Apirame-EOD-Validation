"""Acceptance check for the v3 feed SECURITY DEFINER migration.

    python 06_QA/verify_v3_feed_permission.py --team team20            # dry
    python 06_QA/verify_v3_feed_permission.py --team team20 --staff 36 # dry, one
    python 06_QA/verify_v3_feed_permission.py --team team20 --staff 36 --live

Runs the steps `11_Closure/sql/2026-12-02_v3_feed_security_definer.sql`
lists under "AFTER APPLYING", **as the publishing role itself** rather
than as the owner, because that is the only connection whose answer
matters.

Three things are asserted, in this order, and the capability test is not
attempted unless the first two pass:

1. `fn_job_person_sheet_feed_v3` is SECURITY DEFINER **and** its
   `search_path` is still pinned. An unpinned search_path on a SECURITY
   DEFINER function is the classic escalation bug, so this refuses rather
   than reporting success.
2. the publishing role still has **no** privilege on any of the four
   `mcp_dbhub` tables - above all `mywork_note_answer` and
   `mywork_llm_answer`, which hold employees' own answers. The whole point
   of Option A over a GRANT is that this stays false; if it is true, the
   migration was not the one that was approved.
3. the role can nevertheless rebuild a named employee's v3 feed.

`--live` is needed for a real rebuild; without it the function is called
with `p_dry = true`, which is its own dry mode and writes nothing.

It never prints a DSN, a password or a feed key.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))

FN = "staging_ai.fn_job_person_sheet_feed_v3"


def printable(value) -> str:
    """The v3 builder returns a human status string that contains emoji.

    A Windows console is cp1252, so printing it raises UnicodeEncodeError
    **after** the rebuild has already succeeded - which would otherwise be
    reported as a permission failure. The database result is never altered;
    only what is echoed to the terminal is.
    """
    return (str(value).encode("ascii", "backslashreplace")
            .decode("ascii"))
ANSWER_TABLES = ("staging_ai.mywork_note_answer", "staging_ai.mywork_llm_answer")
SLOT_TABLES = ("staging_ai.mywork_feed_slot", "staging_ai.mywork_sku_block")


def dsn_for(team: str) -> str:
    from collector import team_profile as tp
    path = tp.get_profile(team).delivery_file
    dsn = json.loads(path.read_text(encoding="utf-8")).get("dsn")
    if not dsn:
        raise SystemExit(f"no dsn in {path.name}")
    return dsn


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--team", default="team20")
    ap.add_argument("--staff", type=int, action="append", default=None)
    ap.add_argument("--live", action="store_true")
    args = ap.parse_args(argv)

    import psycopg

    dsn = dsn_for(args.team)
    who = urlparse(dsn).username or "?"
    print(f"connecting as {who} (from {args.team}'s delivery file; "
          f"the DSN itself is not printed)\n")

    rc = 0
    with psycopg.connect(dsn, autocommit=True) as conn:
        cur = conn.cursor()

        cur.execute("SELECT current_user")
        print(f"1. identity        {cur.fetchone()[0]}")

        # -- step 1: the flag, and the search_path that makes it safe ----
        cur.execute("""
            SELECT p.prosecdef, array_to_string(p.proconfig, ','),
                   pg_get_userbyid(p.proowner),
                   (SELECT rolsuper FROM pg_roles r
                     WHERE r.rolname = pg_get_userbyid(p.proowner))
              FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
             WHERE n.nspname = 'staging_ai'
               AND p.proname = 'fn_job_person_sheet_feed_v3'""")
        row = cur.fetchone()
        if not row:
            print("   FAIL the function is not visible to this role.")
            return 1
        secdef, cfg, owner, owner_super = row
        print(f"2. security        SECURITY "
              f"{'DEFINER' if secdef else 'INVOKER'}; runs as {owner}"
              f"{' (SUPERUSER)' if owner_super else ' (not a superuser)'}")
        print(f"   search_path     {cfg or 'NOT PINNED'}")
        if not secdef:
            print("   migration is NOT applied; nothing further to check.")
            return 1
        if not cfg or "search_path" not in cfg:
            print("   FAIL SECURITY DEFINER with an unpinned search_path. "
                  "Roll back with the rollback script before using it.")
            return 1
        if owner_super:
            print("   WARNING the definer is a SUPERUSER. That is wider "
                  "than this migration intended; report it.")
            rc = max(rc, 1)

        # -- step 2: the privilege that must NOT have appeared ------------
        print("3. employee-answer tables must stay unreachable")
        leaked = []
        for tbl in ANSWER_TABLES + SLOT_TABLES:
            cur.execute(
                "SELECT has_table_privilege(current_user, %s, 'SELECT'),"
                "       has_table_privilege(current_user, %s, 'INSERT'),"
                "       has_table_privilege(current_user, %s, 'UPDATE'),"
                "       has_table_privilege(current_user, %s, 'DELETE')",
                (tbl, tbl, tbl, tbl))
            s, i, u, d = cur.fetchone()
            mark = "OK" if not any((s, i, u, d)) else "LEAKED"
            if any((s, i, u, d)):
                leaked.append(tbl)
            print(f"   {mark:7} {tbl:38} "
                  f"sel={s} ins={i} upd={u} del={d}")
        if leaked:
            print(f"   FAIL this role has direct access to {leaked}. The "
                  f"approved migration grants no table privilege, so this "
                  f"is not the migration that was approved.")
            return 1

        # -- step 3: and yet it can rebuild ------------------------------
        staff = args.staff or [36, 144, 324]
        mode = "LIVE" if args.live else "DRY (p_dry = true)"
        print(f"4. rebuild, {mode}")
        for sid in staff:
            t0 = time.perf_counter()
            try:
                cur.execute(f"SELECT {FN}(%s, %s)", (sid, not args.live))
                out = cur.fetchone()[0]
                ms = (time.perf_counter() - t0) * 1000
                print(f"   OK      staff {sid:4}  {ms:7.1f} ms  "
                      f"-> {printable(out)[:70]}")
            except Exception as exc:                        # noqa: BLE001
                ms = (time.perf_counter() - t0) * 1000
                print(f"   FAIL    staff {sid:4}  {ms:7.1f} ms  "
                      f"{type(exc).__name__}: "
                      f"{printable(exc).strip()[:110]}")
                rc = max(rc, 1)

    print(f"\n{'PASS' if rc == 0 else 'PROBLEMS FOUND'}: the publishing role "
          f"{'can' if rc == 0 else 'cannot cleanly'} rebuild a v3 feed "
          f"without holding any privilege on the employee-answer tables.")
    if not args.live:
        print("This was a DRY run: no feed was changed.")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
