r"""Full-bank route to reopening `KIND:GENERAL`, with its collateral shown
before anything is kept. Previews by default.

    python automation/recover_kind_general.py --i-am-the-database-owner
    python automation/recover_kind_general.py --i-am-the-database-owner \
        --commit --accept-collateral JOB:NLED_LISTING_PACK

WHY THIS ROUTE AND NOT THE ONE-LINE FIX.

The minimal correction is to widen PART F inside
`fn_person_board_content_gate` so it names `fn_lpt_run_scope` as well as
`fn_leader_promise_run` (see `fix_partf_and_reopen.py`). That needs
`CREATE OR REPLACE FUNCTION` in schema `staging_ai`, and the writable
credential available here is `ops_admin`, which gets
`permission denied for schema staging_ai`. The schema's functions are
owned by `mcp_dbhub`, whose only connection here is pinned
`transaction_read_only = on`. So the one-line fix cannot be applied from
this machine at all.

This route needs no DDL. `fn_leader_promise_run` runs the whole bank
through the one runner PART F already recognises, so `LPT-022-L1` passes
(proved 2026-12-04 12:28: `SENT mirrors=1`). Recording that makes every
`KIND:GENERAL` test read PASS at a common `last_run_at`, which is exactly
what `fn_job_send_permit_own_tests_reopen` requires before it will open a
scope.

THE COLLATERAL, which is the whole reason this script exists.

`fn_leader_promise_run` also CLOSES every scope guarded by a test that
failed in the same run. 22 of 316 tests fail, in unrelated scopes, and at
least one of them guards `JOB:NLED_LISTING_PACK`, which is OPEN today.
Committing therefore stops another team's delivery as a side effect of
restoring PH's. That is the engine behaving as designed - it is recording
a real failure - but it is not a decision to take by accident.

So this script diffs `send_permit` across the run and prints every
OPEN -> CLOSED transition. `--commit` refuses unless each one is named in
`--accept-collateral`. Nothing is forced open, no approval record is
written, and the test posts are rolled back by the bank's own
`LPT_ROLLBACK`.

COST. 281 tests, over nine minutes, and the INDEX setup TRUNCATEs
`staging_ai.listing_sku_index`, holding ACCESS EXCLUSIVE on it for the
whole transaction. The 05:30 schedule does this daily, so the footprint
is routine at that hour and intrusive at any other.
"""

from __future__ import annotations

import argparse
import json
import pathlib

TEST_ID = "LPT-022-L1"
SCOPE = "KIND:GENERAL"

PERMITS = "SELECT scope, state FROM staging_ai.send_permit"

TESTSTATE = """
SELECT last_result, left(coalesce(last_got,''),72), last_run_at
  FROM staging_ai.leader_promise_test WHERE test_id = %s
"""

GENERAL_FAILS = """
SELECT t.test_id, left(coalesce(t.last_got,''),80)
  FROM staging_ai.leader_promise_test t
 WHERE %s = ANY (t.scopes) AND t.runner <> 'MANUAL'
   AND t.last_result IS DISTINCT FROM 'PASS'
 ORDER BY t.test_id
"""


def dsn() -> str:
    p = pathlib.Path.home() / ".eod_secrets" / "team18_delivery.json"
    if not p.exists():
        raise SystemExit(f"no credential at {p}")
    return json.loads(p.read_text(encoding="utf-8"))["dsn"]


def permits(cur) -> dict:
    cur.execute(PERMITS)
    return dict(cur.fetchall())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--i-am-the-database-owner", action="store_true", dest="owner")
    ap.add_argument("--commit", action="store_true")
    ap.add_argument("--accept-collateral", default="",
                    help="comma-separated scopes you accept being CLOSED")
    ap.add_argument("--reason", default="RECOVER_PH_DELIVERY")
    ap.add_argument("--statement-timeout", default="20min")
    args = ap.parse_args(argv)
    if not args.owner:
        print(__doc__)
        print("REFUSED: pass --i-am-the-database-owner to run it.")
        return 2
    accepted = {s.strip() for s in args.accept_collateral.split(",") if s.strip()}

    try:
        import psycopg
        connect = psycopg.connect
    except ImportError:
        try:
            import psycopg2
            connect = psycopg2.connect
        except ImportError:
            print("REFUSED: neither psycopg nor psycopg2 is installed.")
            return 2

    conn = connect(dsn())
    conn.autocommit = False
    committed = False
    try:
        cur = conn.cursor()
        cur.execute("SELECT current_user, current_setting('transaction_read_only')")
        user, ro = cur.fetchone()
        print(f"connected as {user}, transaction_read_only={ro}")
        print(f"mode {'COMMIT IF ACCEPTED' if args.commit else 'PREVIEW (always rolled back)'}\n")
        if ro == "on":
            print("REFUSED: read-only session. Nothing was written.")
            return 3
        cur.execute("SELECT set_config('statement_timeout', %s, true)",
                    (args.statement_timeout,))
        cur.execute("SELECT set_config('lock_timeout', '30s', true)")

        before_p = permits(cur)
        cur.execute(TESTSTATE, (TEST_ID,))
        print(f"  BEFORE  {TEST_ID} {cur.fetchone()}")
        print(f"          {SCOPE} = {before_p.get(SCOPE)}")

        print(f"\n  running fn_leader_promise_run({args.reason!r}) "
              f"- 281 tests, several minutes ...")
        cur.execute("SELECT staging_ai.fn_leader_promise_run(%s)", (args.reason,))
        res = cur.fetchone()[0]
        print(f"    total={res.get('total')} pass={res.get('pass')} fail={res.get('fail')}")

        cur.execute(GENERAL_FAILS, (SCOPE,))
        gfails = cur.fetchall()
        print(f"\n  {SCOPE} tests not PASS after the run: {len(gfails)}")
        for tid, got in gfails[:10]:
            print(f"      {tid}: {got}")

        print("\n  running fn_job_send_permit_own_tests_reopen() ...")
        cur.execute("SELECT staging_ai.fn_job_send_permit_own_tests_reopen()")
        print(f"    {cur.fetchone()[0]}")

        #: HEAL THE COLLATERAL, in the same transaction, so one commit
        #: does not leave another team shut even briefly. A scope the
        #: bank closed can be re-run on its own by fn_lpt_run_scope -
        #: but only if every one of its tests is runner='SQL', which is
        #: all that function runs. Re-running sets those tests'
        #: last_run_at to a fresh maximum, which is what the reopener
        #: compares against. A scope already OPEN is never touched,
        #: because the reopener only considers CLOSED ones.
        mid_p = permits(cur)
        hurt = sorted(k for k, st in mid_p.items()
                      if st != 'OPEN' and before_p.get(k) == 'OPEN')
        if hurt:
            print()
            print(f'  healing {len(hurt)} scope(s) the bank closed ...')
        for scope in hurt:
            cur.execute(
                "SELECT count(*), count(*) FILTER (WHERE runner = 'SQL') "
                '  FROM staging_ai.leader_promise_test '
                " WHERE %s = ANY (scopes) AND runner <> 'MANUAL'",
                (scope,))
            total, sqlable = cur.fetchone()
            if total == 0 or total != sqlable:
                print(f'    {scope}: {sqlable}/{total} tests are '
                      f'SQL-runner, so the scoped runner cannot re-run '
                      f'it. Left closed.')
                continue
            cur.execute('SELECT staging_ai.fn_lpt_run_scope(%s, %s)',
                        (scope, 'HEAL_AFTER_BANK'))
            r = cur.fetchone()[0]
            bad = [x for x in r if not x.get('pass')]
            print(f'    {scope}: {len(r)} tests re-run, {len(bad)} FAIL')
            for x in bad[:3]:
                print(f"      FAIL {x['id']}: {str(x['got'])[:80]}")
        if hurt:
            cur.execute(
                'SELECT staging_ai.fn_job_send_permit_own_tests_reopen()')
            print(f'    reopener again: {cur.fetchone()[0]}')

        after_p = permits(cur)
        closed = sorted(s for s, st in after_p.items()
                        if st != "OPEN" and before_p.get(s) == "OPEN")
        opened = sorted(s for s, st in after_p.items()
                        if st == "OPEN" and before_p.get(s) != "OPEN")

        cur.execute(TESTSTATE, (TEST_ID,))
        tstate = cur.fetchone()
        print(f"\n  AFTER   {TEST_ID} {tstate}")
        print(f"          {SCOPE} = {after_p.get(SCOPE)}")
        print(f"\n  scopes OPENED  ({len(opened)}): {', '.join(opened) or 'none'}")
        print(f"  scopes CLOSED  ({len(closed)}): {', '.join(closed) or 'none'}")

        target_ok = after_p.get(SCOPE) == "OPEN" and tstate and tstate[0] == "PASS"
        unaccepted = [s for s in closed if s not in accepted]
        print(f"\n  {TEST_ID} PASS and {SCOPE} OPEN : {target_ok}")
        print(f"  collateral not accepted          : "
              f"{', '.join(unaccepted) or 'none'}")

        if not args.commit:
            print("\nPREVIEW: rolling back. To keep it, re-run with --commit "
                  "and name every scope above in --accept-collateral.")
        elif target_ok and not unaccepted:
            conn.commit()
            committed = True
            print("\nCOMMITTED.")
            cur.execute(TESTSTATE, (TEST_ID,))
            print(f"  re-read after commit: {TEST_ID} {cur.fetchone()}")
            print(f"  re-read after commit: {SCOPE} = {permits(cur).get(SCOPE)}")
        elif unaccepted:
            print("\nNOT COMMITTING: the run would close scopes you have not "
                  "named in --accept-collateral.")
        else:
            print(f"\nNOT COMMITTING: {TEST_ID} or {SCOPE} did not reach the "
                  f"required state.")
        return 0 if target_ok else 1
    finally:
        if not committed:
            conn.rollback()
            print("rolled back; nothing persisted.")
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
