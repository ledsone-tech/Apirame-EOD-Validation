"""Break the `KIND:GENERAL` latch by running the bank through the runner
that PART F recognises. Previews by default; commits only when told to.

    python automation/recover_kind_general.py --i-am-the-database-owner
    python automation/recover_kind_general.py --i-am-the-database-owner --commit

THE LATCH, which is what this exists for.

`LPT-022-L1` lives INSIDE `KIND:GENERAL`. Once that scope is closed by a
`SELFTEST FAIL`, the gate holds the test's own post on the closed permit,
which sets `v_q`; `v_q IS NOT NULL` means the lead-mirror `ELSIF` is
never reached, so the test reports `mirrors=0` and fails - which keeps
the scope closed. The test can then never pass again on its own.

`fn_person_board_content_gate` already contains the escape (PART F): a
`SELFTEST FAIL%` closure is NOT applied when `lpt_running` is `on` and
the call stack holds `fn_leader_promise_run(`. The daily 05:30 bank runs
through **`fn_lpt_run_scope`**, which that regex cannot match, so the
escape never engages and the closure latches.

`fn_leader_promise_run(p_reason)` IS the function PART F names. Running
the bank through it should let the test see an unheld post, reach the
mirror branch, and pass - reopening the scope through the engine's own
`send_permit_own_tests_reopen_scopes` rule.

COST AND LOCKS, because this is not free. `fn_leader_promise_run` runs
the FULL bank - 281 tests, over nine minutes - and its
`fn_lpt_setup_evidence('INDEX')` step TRUNCATEs
`staging_ai.listing_sku_index`, taking an ACCESS EXCLUSIVE lock on that
table for the whole transaction. A first attempt died on the default
120s `statement_timeout` inside exactly that TRUNCATE. The 05:30
schedule does this same work daily in about ten minutes, so the
footprint is routine at that hour and intrusive at any other. Prefer a
quiet moment.

The scoped runner `fn_lpt_run_scope` is cheap by comparison - it skips
the INDEX setup entirely - but PART F cannot see it, so every GENERAL
test's post would be held by the closed permit and recorded FAIL. That
is why this script uses the full bank and not the scoped runner.

WHAT THIS DOES NOT DO. No DDL. It does not UPDATE `send_permit` or
`leader_promise_test` itself, does not force any scope OPEN, and writes
no approval record: every change is whatever the engine's own self-test
run decides, which is the same thing the 05:30 schedule does daily. The
test posts are rolled back by the function's own `LPT_ROLLBACK`.

Without `--commit` the whole transaction is rolled back, so the run is a
true preview: it shows whether the theory holds while persisting
nothing. With `--commit` it still refuses to commit unless `LPT-022-L1`
actually passed AND `KIND:GENERAL` actually reads OPEN - a worse state is
never persisted on purpose.
"""

from __future__ import annotations

import argparse
import json
import pathlib

TEST_ID = "LPT-022-L1"
SCOPE = "KIND:GENERAL"

STATE = """
SELECT (SELECT last_got  FROM staging_ai.leader_promise_test WHERE test_id = %s),
       (SELECT last_run_at FROM staging_ai.leader_promise_test WHERE test_id = %s),
       (SELECT state     FROM staging_ai.send_permit WHERE scope = %s),
       (SELECT left(coalesce(reason,''), 160) FROM staging_ai.send_permit WHERE scope = %s)
"""


def dsn() -> str:
    p = pathlib.Path.home() / ".eod_secrets" / "team18_delivery.json"
    if not p.exists():
        raise SystemExit(f"no credential at {p}")
    return json.loads(p.read_text(encoding="utf-8"))["dsn"]


def show(cur, label: str) -> tuple:
    cur.execute(STATE, (TEST_ID, TEST_ID, SCOPE, SCOPE))
    got, at, state, reason = cur.fetchone()
    print(f"  {label}")
    print(f"    {TEST_ID:<12} {str(got)[:88]}")
    print(f"    {'last run':<12} {at}")
    print(f"    {SCOPE:<12} {state}")
    print(f"    {'reason':<12} {str(reason)[:120]}")
    return got, state


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--i-am-the-database-owner", action="store_true",
                    dest="owner")
    ap.add_argument("--commit", action="store_true",
                    help="persist the self-test run's own decisions")
    ap.add_argument("--reason", default="RECOVER_LATCH_PARTF")
    ap.add_argument("--statement-timeout", default="20min",
                    help="the full bank is 281 tests and its INDEX setup "
                         "rebuilds listing_sku_index; the default 120s is "
                         "not enough (default: 20min)")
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

        before_got, before_state = show(cur, "BEFORE")
        print()

        #: The INDEX setup TRUNCATEs staging_ai.listing_sku_index, which takes
        #: an ACCESS EXCLUSIVE lock for as long as this transaction lives -
        #: minutes. lock_timeout keeps us from queueing behind another writer
        #: forever; it does not shorten the lock we take ourselves. The 05:30
        #: schedule performs this same operation daily in about ten minutes,
        #: so the footprint is routine at that hour and intrusive at others.
        #: set_config, not SET: `SET LOCAL x = %s` is a syntax error because
        #: SET does not take bound parameters. is_local=true scopes both to
        #: this transaction, which is what SET LOCAL would have done.
        cur.execute("SELECT set_config('statement_timeout', %s, true)",
                    (args.statement_timeout,))
        cur.execute("SELECT set_config('lock_timeout', '30s', true)")
        print(f"  statement_timeout={args.statement_timeout}, lock_timeout=30s")
        print(f"  running staging_ai.fn_leader_promise_run({args.reason!r}) ...")
        print("  (281 tests; expect several minutes)")
        cur.execute("SELECT staging_ai.fn_leader_promise_run(%s)", (args.reason,))
        verdict = cur.fetchone()[0]
        print(f"    returned: {str(verdict)[:400]}\n")

        after_got, after_state = show(cur, "AFTER (uncommitted)")

        passed = after_got is not None and "mirrors=1" in str(after_got)
        opened = after_state == "OPEN"
        print(f"\n  {TEST_ID} shows mirrors=1 : {passed}")
        print(f"  {SCOPE} reads OPEN     : {opened}")

        if not args.commit:
            print("\nPREVIEW: rolling back. Re-run with --commit to keep it.")
        elif passed and opened:
            conn.commit()
            committed = True
            print("\nCOMMITTED: the self-test run's own decisions are persisted.")
        else:
            print("\nNOT COMMITTING: the run did not both pass the test and "
                  "open the scope, so a worse state is not persisted.")
        return 0 if (passed and opened) else 1
    finally:
        if not committed:
            conn.rollback()
            print("rolled back; nothing persisted.")
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
