r"""Decide whether the gate's new-row INSERT branch is the defect.

    python automation/test_mirror_insert_branch.py --i-am-the-database-owner

THE EVIDENCE THAT PROMPTED THIS. LPT-022-L1 FAILED at 05:40 today and
PASSED at 12:28, 12:42 and 12:50. The gate picks between two branches by
whether the reviewer already holds an OPEN same-day batch row:

    SELECT p.post_id, p.source_ref INTO v_bt ... WHERE p.staff_id = v_rev_id
      AND p.source_ref LIKE 'LEADREV:%' AND p.closed_at IS NULL
      AND p.text LIKE 'APPROVE for '||v_person.name||':%'
      AND (p.created_at AT TIME ZONE 'Asia/Colombo')::date = v_today ...
    IF v_bt.post_id IS NOT NULL THEN  -- batch UPDATE: append the id
    ELSE                              -- new row: INSERT 'LEADREV:'||post_id

At 05:40 on a fresh day no such row exists yet, so the ELSE branch runs.
By midday one exists, so the UPDATE branch runs. The failures line up
with the ELSE branch and the passes with the UPDATE branch, which is the
hypothesis I had argued against on the grounds that single-id LEADREV
refs do appear in production.

WHAT THIS DOES. Two passes, each in its own transaction, both rolled
back:

  A  as-is. Whatever branch today's data selects.
  B  with the reviewer's open same-day batch row(s) closed first, forcing
     the ELSE branch - the 05:40 shape, reproduced at any hour.

If A passes and B reports mirrors=0, the new-row INSERT branch is the
defect and the 05:40 failure is explained, including why it recurs every
morning and clears itself by mid-morning.

It writes nothing permanently: autocommit is off and both passes end in
ROLLBACK, so the closed batch rows, the test post and any mirror are all
restored. The only trace is consumed sequence values.
"""

from __future__ import annotations

import argparse
import json
import pathlib

PICK = """
SELECT al.ref_id, hm.staff_id AS holder, c.name, c.review_staff_id
  FROM staging_ai.ph_id_allocation al
  JOIN staging_ai.ph_holder_staff_map hm ON hm.ph_staff_user_id = al.staff_user_id
  JOIN staging_ai.v_person_canonical c   ON c.staff_id = hm.staff_id
 WHERE al.ref_id ~ '^B0[A-Z0-9]{8}$' AND upper(al.platform)='AMAZON'
   AND al.market='UK' AND c.review_staff_id IS NOT NULL
   AND c.review_level IN ('TL','STL')
 ORDER BY al.ref_id LIMIT 1
"""

BATCH = """
SELECT p.post_id, p.source_ref
  FROM staging_ai.person_board_post p
 WHERE p.staff_id = %s AND p.source_ref LIKE 'LEADREV:%%'
   AND p.closed_at IS NULL AND p.text LIKE 'APPROVE for '||%s||':%%'
   AND (p.created_at AT TIME ZONE 'Asia/Colombo')::date
       = (now() AT TIME ZONE 'Asia/Colombo')::date
 ORDER BY p.post_id DESC
"""

CLOSE = """
UPDATE staging_ai.person_board_post SET closed_at = now()
 WHERE post_id = ANY (%s)
"""

CALL = """
SELECT staging_ai.fn_lpt_case(%s, 'TASK', %s, %s, NULL,
                              'Prime promise-test', 'PH', NULL)
"""

DETAIL = ("Found in this week's check: this item is blocking work until it is "
          "fixed, and it sits in your area of work so you are the right "
          "person. NOT_MEASURED.")


def dsn() -> str:
    p = pathlib.Path.home() / ".eod_secrets" / "team18_delivery.json"
    if not p.exists():
        raise SystemExit(f"no credential at {p}")
    return json.loads(p.read_text(encoding="utf-8"))["dsn"]


def run(conn, label: str, force_insert_branch: bool) -> str:
    cur = conn.cursor()
    try:
        cur.execute("SELECT set_config('staging_ai.acting_bot','Prime',true)")
        cur.execute("SELECT set_config('staging_ai.lpt_running','on',true)")
        cur.execute(PICK)
        ref, holder, name, rev = cur.fetchone()
        cur.execute(BATCH, (rev, name))
        rows = cur.fetchall()
        print(f"  {label}")
        print(f"    holder={holder} ({name})  reviewer={rev}  ref={ref}")
        print(f"    open same-day batch rows for the reviewer: {len(rows)}")
        for pid, sref in rows[:3]:
            n = len(str(sref)[8:].split(",")) if sref else 0
            print(f"      BP-{pid} holds {n} id(s)")
        if force_insert_branch and rows:
            cur.execute(CLOSE, ([r[0] for r in rows],))
            print(f"    closed {cur.rowcount} batch row(s) -> ELSE branch forced")
        elif force_insert_branch:
            print("    none to close; the ELSE branch would run anyway")
        branch = "new-row INSERT" if (force_insert_branch or not rows) else "batch UPDATE"
        print(f"    branch the gate will take: {branch}")
        cur.execute(CALL, (holder, f"Update the title for {ref} on Amazon UK",
                           DETAIL))
        got = cur.fetchone()[0]
        print(f"    got = {str(got)[:150]}")
        return str(got)
    finally:
        conn.rollback()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--i-am-the-database-owner", action="store_true", dest="owner")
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
    try:
        cur = conn.cursor()
        cur.execute("SELECT current_user, current_setting('transaction_read_only')")
        user, ro = cur.fetchone()
        conn.rollback()
        print(f"connected as {user}, transaction_read_only={ro}")
        print("both passes are rolled back; nothing is kept\n")
        if ro == "on":
            print("REFUSED: read-only session.")
            return 3

        a = run(conn, "A. as-is (today's data decides the branch)", False)
        print()
        b = run(conn, "B. batch row closed first (the 05:40 shape)", True)

        print("\n--- reading ---")
        if "mirrors=1" in a and "mirrors=0" in b:
            print("  CONFIRMED: the new-row INSERT branch does not produce a")
            print("  countable mirror, while the batch UPDATE branch does.")
            print("  That is the 05:40 failure, and it explains why the test")
            print("  fails every morning and passes by mid-morning. The fix")
            print("  belongs in that ELSE branch of the gate.")
        elif "mirrors=1" in a and "mirrors=1" in b:
            print("  NOT the branch. Both shapes mirror correctly, so the")
            print("  05:40 failure needs another explanation - most likely")
            print("  something about 05:40 itself rather than the data shape.")
        elif "mirrors=0" in a:
            print("  Pass A already fails, so today's branch is broken too;")
            print("  the midday passes must have differed in some other way.")
        else:
            print(f"  Unexpected: A={a[:60]!r} B={b[:60]!r}")
        return 0
    finally:
        conn.rollback()
        conn.close()
        print("\nrolled back; nothing persisted.")


if __name__ == "__main__":
    raise SystemExit(main())
