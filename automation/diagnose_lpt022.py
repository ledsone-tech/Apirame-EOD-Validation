"""Run the LPT-022-L1 diagnostic against a WRITABLE session, and roll back.

    python automation/diagnose_lpt022.py

Answers the one question read-only access cannot: why `fn_lpt_case`
returns `SENT mirrors=0` when every condition in
`fn_person_board_content_gate`'s mirror branch measures TRUE.

WHAT THIS DOES AND DOES NOT DO.

It calls `staging_ai.fn_lpt_case` twice with the case `LPT-022-L1` runs,
inside an explicit transaction that is **always rolled back**:

  1. in a plain session
  2. with the two session settings `fn_lpt_run_scope` applies
     (`acting_bot`, `lpt_running`)

Whichever of the two flips the result names the cause.

It does **no DDL**: it does not touch `fn_person_board_content_gate`,
`fn_lpt_case`, `leader_promise_test` or `send_permit`. It never commits -
`autocommit` is off and the only exit paths roll back. The post it
inserts, and any reviewer mirror the gate creates from it, are both
undone, so nothing reaches an employee's board. The one trace it leaves
is a consumed `post_id` sequence value, which a rollback never returns;
`fn_lpt_run_scope` consumes those every morning for the same reason.

It needs a session that is NOT read-only, which is why it exists as a
script for the operator to run rather than something the assistant can
do: the MCP connection is pinned `transaction_read_only = on`, and
`~/.eod_secrets/team18_delivery.json` records `WRITING DISABLED` with a
standing approval scoped to queue publishing only. Running this is
therefore a deliberate human act, and `--i-am-the-database-owner` has to
be passed to say so.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys

CASE_TEXT = "Update the title for {ref} on Amazon UK"
CASE_DETAIL = (
    "Found in this week's check: this item is blocking work until it is "
    "fixed, and it sits in your area of work so you are the right person. "
    "NOT_MEASURED."
)

PICK = """
SELECT al.ref_id, hm.staff_id AS holder
  FROM staging_ai.ph_id_allocation al
  JOIN staging_ai.ph_holder_staff_map hm ON hm.ph_staff_user_id = al.staff_user_id
  JOIN staging_ai.v_person_canonical c   ON c.staff_id = hm.staff_id
 WHERE al.ref_id ~ '^B0[A-Z0-9]{8}$' AND upper(al.platform)='AMAZON'
   AND al.market='UK' AND c.review_staff_id IS NOT NULL
   AND c.review_level IN ('TL','STL')
 ORDER BY al.ref_id LIMIT 1
"""

CALL = """
SELECT staging_ai.fn_lpt_case(%s, 'TASK', %s, %s, NULL,
                              'Prime promise-test', 'PH', NULL)
"""


def dsn() -> str:
    p = pathlib.Path.home() / ".eod_secrets" / "team18_delivery.json"
    if not p.exists():
        raise SystemExit(f"no credential at {p}")
    return json.loads(p.read_text(encoding="utf-8"))["dsn"]


def one_pass(conn, label: str, settings: dict) -> str:
    """One rolled-back attempt. Returns fn_lpt_case's verdict."""
    cur = conn.cursor()
    try:
        for k, v in settings.items():
            cur.execute("SELECT set_config(%s, %s, true)", (k, v))
        cur.execute(PICK)
        row = cur.fetchone()
        if not row:
            return "NO CANDIDATE ASIN"
        ref, holder = row
        cur.execute(CALL, (holder, CASE_TEXT.format(ref=ref), CASE_DETAIL))
        got = cur.fetchone()[0]
        print(f"  {label:<28} holder={holder} ref={ref}")
        print(f"  {'':<28} got = {got}")
        return got
    finally:
        conn.rollback()                      # ALWAYS, on every path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--i-am-the-database-owner", action="store_true",
                    dest="owner",
                    help="required: confirms a deliberate human act")
    args = ap.parse_args(argv)
    if not args.owner:
        print(__doc__)
        print("REFUSED: pass --i-am-the-database-owner to run it.")
        return 2

    try:
        import psycopg
        connect, kind = psycopg.connect, "psycopg3"
    except ImportError:
        try:
            import psycopg2 as psycopg
            connect, kind = psycopg.connect, "psycopg2"
        except ImportError:
            print("REFUSED: neither psycopg nor psycopg2 is installed.")
            return 2

    conn = connect(dsn())
    conn.autocommit = False                  # nothing here is ever committed
    print(f"driver {kind}; autocommit off; every pass is rolled back\n")
    try:
        cur = conn.cursor()
        cur.execute("SELECT current_user, current_setting('transaction_read_only')")
        user, ro = cur.fetchone()
        conn.rollback()
        print(f"  connected as {user}, transaction_read_only={ro}")
        if ro == "on":
            print("\nREFUSED: this session is read-only too, so the "
                  "diagnostic cannot run. Nothing was written.")
            return 3
        print()

        plain = one_pass(conn, "1. plain session", {})
        print()
        runner = one_pass(conn, "2. runner's settings", {
            "staging_ai.acting_bot": "Prime",
            "staging_ai.lpt_running": "on",
        })

        print("\n--- reading ---")
        if "mirrors=1" in plain and "mirrors=1" in runner:
            print("  Both PASS. The case works when called directly, so the")
            print("  cause is in fn_lpt_run_scope's own execution, not in")
            print("  the gate and not in fn_lpt_case. Next: instrument the")
            print("  runner, not the trigger.")
        elif "mirrors=1" in plain and "mirrors=0" in runner:
            print("  CAUSE FOUND: one of the runner's two session settings")
            print("  suppresses the mirror. Re-run setting them one at a")
            print("  time to say which. The fix belongs in the HARNESS.")
        elif "SEND_PERMIT CLOSED" in plain:
            print("  THE LATCH. LPT-022-L1 is itself inside KIND:GENERAL, so")
            print("  once that scope closed, the gate holds the test's own")
            print("  post on the closed permit. That sets v_q, and a non-null")
            print("  v_q means the mirror ELSIF is never reached - mirrors=0,")
            print("  fail, scope stays closed. PART F is the designed escape")
            print("  but names only fn_leader_promise_run, while the daily")
            print("  bank runs through fn_lpt_run_scope. Next:")
            print("  automation/recover_kind_general.py")
        elif "mirrors=0" in plain:
            print("  Reproduced OUTSIDE the runner, so session settings are")
            print("  not the cause. The mirror branch is being skipped even")
            print("  though all six of its conditions measure TRUE. Add one")
            print("  RAISE NOTICE above the ELSIF printing v_q, v_direct,")
            print("  v_rev_id, v_rev_lvl, v_leadtask_ok, v_exempt,")
            print("  v_bt.post_id, NEW.value_gbp_week, NEW.value_kind.")
        else:
            print(f"  Unexpected pair: {plain!r} / {runner!r}")
        return 0
    finally:
        conn.rollback()
        conn.close()
        print("\nrolled back; connection closed. Nothing was committed.")


if __name__ == "__main__":
    raise SystemExit(main())
