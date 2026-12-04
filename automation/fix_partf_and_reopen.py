r"""Widen PART F to name the scoped runner, then let the engine reopen
`KIND:GENERAL` itself. Previews by default; commits only if it worked.

    python automation/fix_partf_and_reopen.py --i-am-the-database-owner
    python automation/fix_partf_and_reopen.py --i-am-the-database-owner --commit

WHY THIS IS THE FIX, by elimination rather than by theory.

`LPT-022-L1` is not broken: run through `fn_leader_promise_run` on
2026-12-04 at 12:28 it returned `SENT mirrors=1 | ... lead line on
Jasmini's sheet (R-092)`. Neither is the gate. What is broken is that
`KIND:GENERAL` cannot get back to OPEN, and there are only two routes:

* `fn_leader_promise_run` reopens scopes only when `v_fail = 0` across
  the WHOLE bank. 22 of 316 tests fail, in unrelated scopes. Worse, its
  closing pass would also close `JOB:NLED_LISTING_PACK`, which is
  currently OPEN - committing that run would break NLED delivery to fix
  PH delivery.
* `fn_job_send_permit_own_tests_reopen` exists for exactly this problem.
  Its own comment: "fn_leader_promise_run reopens a scope only when the
  whole test bank passes, so one unrelated failing test keeps every
  closed job shut." It reopens a scope when every non-manual test OF
  THAT SCOPE passed in the latest run. To feed it, the scope's tests
  must be run - and the only scoped runner is `fn_lpt_run_scope`.

PART F, inside `fn_person_board_content_gate`, skips a `SELFTEST FAIL%`
closure while a self-test is running, so a test's own post is not held by
the closure the test itself caused. It recognises the runner by name:

    AND v_stack ~ 'function (staging_ai\.)?fn_leader_promise_run\('

`fn_lpt_run_scope` cannot match that, though its own comment says it runs
the tests "exactly as fn_leader_promise_run does". So under the scoped
runner every `KIND:GENERAL` test's post IS held by the closed permit, the
mirror branch is never reached, the tests record FAIL, and the reopener
correctly refuses. That single missing name is what makes the closure
permanent.

THE CHANGE. One regex, one occurrence, verified present exactly once:

    fn_leader_promise_run\(  ->  fn_(leader_promise_run|lpt_run_scope)\(

It does not weaken the `mirrors=1` assertion, disable any test, force any
scope OPEN, bypass `send_permit`, or write an approval record. It extends
an EXISTING, intended exemption to the second runner the engine already
ships. Everything after it is the engine's own machinery deciding.

SAFETY. The original definition is written to a dated file before
anything is applied, so it can be restored by hand. DDL is transactional
in PostgreSQL, so a rollback here also restores the old function body.
Without `--commit` the whole transaction rolls back and nothing persists.
With `--commit` it still refuses unless ALL THREE hold: `LPT-022-L1`
reads PASS, `KIND:GENERAL` reads OPEN, and `JOB:NLED_LISTING_PACK` is
still OPEN - so this cannot trade one team's delivery for another's.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib

TEST_ID = "LPT-022-L1"
SCOPE = "KIND:GENERAL"
CANARY = "JOB:NLED_LISTING_PACK"

OLD = r"function (staging_ai\.)?fn_leader_promise_run\("
NEW = r"function (staging_ai\.)?fn_(leader_promise_run|lpt_run_scope)\("

DEFN = """
SELECT pg_get_functiondef(p.oid)
  FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
 WHERE n.nspname = 'staging_ai' AND p.proname = 'fn_person_board_content_gate'
"""

CHECK = """
SELECT (SELECT last_result FROM staging_ai.leader_promise_test WHERE test_id = %s),
       (SELECT left(coalesce(last_got,''),70) FROM staging_ai.leader_promise_test WHERE test_id = %s),
       (SELECT state FROM staging_ai.send_permit WHERE scope = %s),
       (SELECT state FROM staging_ai.send_permit WHERE scope = %s)
"""


def dsn() -> str:
    p = pathlib.Path.home() / ".eod_secrets" / "team18_delivery.json"
    if not p.exists():
        raise SystemExit(f"no credential at {p}")
    return json.loads(p.read_text(encoding="utf-8"))["dsn"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--i-am-the-database-owner", action="store_true", dest="owner")
    ap.add_argument("--commit", action="store_true")
    ap.add_argument("--statement-timeout", default="15min")
    args = ap.parse_args(argv)
    if not args.owner:
        print(__doc__)
        print("REFUSED: pass --i-am-the-database-owner to run it.")
        return 2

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
        print(f"mode {'COMMIT IF IT WORKS' if args.commit else 'PREVIEW (always rolled back)'}\n")
        if ro == "on":
            print("REFUSED: read-only session. Nothing was written.")
            return 3
        cur.execute("SELECT set_config('statement_timeout', %s, true)",
                    (args.statement_timeout,))
        cur.execute("SELECT set_config('lock_timeout', '30s', true)")

        cur.execute(CHECK, (TEST_ID, TEST_ID, SCOPE, CANARY))
        res, got, state, canary = cur.fetchone()
        print(f"  BEFORE  {TEST_ID}={res} {SCOPE}={state} {CANARY}={canary}")
        print(f"          got: {got}")
        if canary != "OPEN":
            print(f"\n  NOTE: {CANARY} is already {canary}, so it cannot be "
                  f"used as a canary. Refusing, to stay conservative.")
            return 4

        cur.execute(DEFN)
        src = cur.fetchone()[0]
        n = src.count(OLD)
        print(f"\n  PART F target found {n} time(s) in {len(src)} chars")
        if n != 1:
            print("  REFUSED: expected exactly one occurrence.")
            return 4

        stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        backup = (pathlib.Path.home() / ".eod_secrets" /
                  f"fn_person_board_content_gate.before_partf_{stamp}.sql")
        backup.write_text(src, encoding="utf-8")
        print(f"  original saved to {backup}")

        cur.execute(src.replace(OLD, NEW, 1))
        print("  PART F widened to name fn_lpt_run_scope as well")

        print(f"\n  running fn_lpt_run_scope({SCOPE!r}) ...")
        cur.execute("SELECT staging_ai.fn_lpt_run_scope(%s, %s)",
                    (SCOPE, "PARTF_FIX"))
        scoped = cur.fetchone()[0]
        fails = [r for r in scoped if not r.get("pass")]
        print(f"    {len(scoped)} tests, {len(fails)} FAIL")
        for r in fails[:6]:
            print(f"      FAIL {r['id']}: {str(r['got'])[:84]}")

        print("\n  running fn_job_send_permit_own_tests_reopen() ...")
        cur.execute("SELECT staging_ai.fn_job_send_permit_own_tests_reopen()")
        print(f"    {cur.fetchone()[0]}")

        cur.execute(CHECK, (TEST_ID, TEST_ID, SCOPE, CANARY))
        res2, got2, state2, canary2 = cur.fetchone()
        print(f"\n  AFTER   {TEST_ID}={res2} {SCOPE}={state2} {CANARY}={canary2}")
        print(f"          got: {got2}")

        ok = (res2 == "PASS" and state2 == "OPEN" and canary2 == "OPEN")
        print(f"\n  {TEST_ID} PASS        : {res2 == 'PASS'}")
        print(f"  {SCOPE} OPEN  : {state2 == 'OPEN'}")
        print(f"  {CANARY} still OPEN : {canary2 == 'OPEN'}")

        if not args.commit:
            print("\nPREVIEW: rolling back. Re-run with --commit to keep it.")
        elif ok:
            conn.commit()
            committed = True
            print("\nCOMMITTED.")
            cur.execute(CHECK, (TEST_ID, TEST_ID, SCOPE, CANARY))
            print(f"  re-read after commit: {cur.fetchone()}")
        else:
            print("\nNOT COMMITTING: not all three conditions hold.")
        return 0 if ok else 1
    finally:
        if not committed:
            conn.rollback()
            print("rolled back; nothing persisted.")
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
