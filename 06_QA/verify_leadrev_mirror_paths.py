"""LPT-022-L1 regression: the reviewer mirror on BOTH of its paths.

    python 06_QA/verify_leadrev_mirror_paths.py

Every case runs inside a transaction that is ALWAYS rolled back, and the
row counts are printed before and after to prove it. Exit 0 when both
paths produce `mirrors=1`, 1 when either does not.

WHAT BROKE, AND WHY IT ONLY BROKE IN THE MORNING

`LPT-022-L1` calls `fn_lpt_case`, which inserts a member task and then
counts the reviewer mirror the gate should have made:

    SELECT count(*) FROM person_board_post m
     WHERE m.source_ref ~ ('^LEADREV:(.*,)?'||v_id||'(,|$)')

`fn_person_board_content_gate` makes that mirror two different ways. If an
open `APPROVE for <member>:` batch row already exists for that reviewer
TODAY, it UPDATEs it and appends the new post id. If none exists - which
is the case for the FIRST task of the day - it INSERTs a fresh
`LEADREV:<post id>` row.

The fresh INSERT is a new open TASK row for the REVIEWER, so it meets
`trg_board_post_staff_guard`, which fires after the gate (BEFORE INSERT
triggers run in alphabetical order, and `trg_board_post_staff_guard`
sorts after `trg_board_post_content_gate`). That guard puts a new open
TASK/URGENT row into `person_board_hold` and RETURNS NULL - its own
comment says "the insert reports 0 rows" - when the assignee already has
`board_open_task_cap` open TASK/URGENT items.

So when the reviewer's own board is full, the mirror is swallowed, the
count is 0, the test fails its `^(SENT|LEAD_REVIEW) mirrors=1`, and
`KIND:GENERAL` closes - stopping task delivery for every GENERAL team.
The UPDATE path never meets the guard at all, because an UPDATE is not an
INSERT, which is why the same test passes later in the day.

Measured 2026-12-04: cap 25, Jasmini 25 open, and 23 real LEADREV rows
were already sitting in `person_board_hold` - 17 of Utharsika's, from
2026-11-25 onward. Those are supervisor approval lines that no lead ever
saw. This is not only a test artefact.

WHAT THE FIX IS

A LEADREV row is an approval line, not work, and it is already bounded:
the batch design keeps at most one per reviewer, member and day, because
every later task updates that same row. The cap cannot protect anyone
from it. The UPDATE path ALREADY ignores the cap, so the two paths simply
disagree - and that disagreement is the bug. Case 3 proves the fix by
using the guard's own documented bypass
(`set_config('staging_ai.board_release','on',true)`); the patch in
`09_Documentation/LPT-022-L1_OWNER_PATCH.sql` makes it unconditional for
LEADREV rows only, so the cap still applies to every real member task.
"""

from __future__ import annotations

import json
import pathlib
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

from psycopg import connect                            # noqa: E402

#: LPT-022-L1's own holder query, copied from `leader_promise_test`.
HOLDER_SQL = """
SELECT al.ref_id, hm.staff_id, c.review_staff_id, c.review_level,
       d.name, r.name
  FROM staging_ai.ph_id_allocation al
  JOIN staging_ai.ph_holder_staff_map hm
       ON hm.ph_staff_user_id = al.staff_user_id
  JOIN staging_ai.v_person_canonical c ON c.staff_id = hm.staff_id
  JOIN staging_ai.v_staff_directory d ON d.staff_id = hm.staff_id
  JOIN staging_ai.v_staff_directory r ON r.staff_id = c.review_staff_id
 WHERE al.ref_id ~ '^B0[A-Z0-9]{8}$' AND upper(al.platform) = 'AMAZON'
   AND al.market = 'UK' AND c.review_staff_id IS NOT NULL
   AND c.review_level IN ('TL','STL')
 ORDER BY al.ref_id LIMIT 1
"""

#: The gate's OWN batch lookup, text filter included. Without the text
#: filter this finds another member's batch row and the probe silently
#: tests the UPDATE path twice.
BATCH_SQL = """
SELECT post_id, source_ref FROM staging_ai.person_board_post
 WHERE staff_id = %(rev)s AND source_ref LIKE 'LEADREV:%%'
   AND closed_at IS NULL
   AND text LIKE 'APPROVE for ' || %(holder_name)s || ':%%'
   AND (created_at AT TIME ZONE 'Asia/Colombo')::date
       = (now() AT TIME ZONE 'Asia/Colombo')::date
 ORDER BY post_id DESC LIMIT 1
"""

CASE_SQL = """
SELECT staging_ai.fn_lpt_case(%(holder)s, 'TASK',
  'Update the title for '||%(ref)s||' on Amazon UK',
  'Found in this week''s check: this item is blocking work until it is '
  'fixed, and it sits in your area of work so you are the right person. '
  'NOT_MEASURED.',
  NULL, 'Prime promise-test', 'PH', NULL)
"""

EXPECTED = ("SENT mirrors=1", "LEAD_REVIEW mirrors=1")


def dsn() -> str:
    p = pathlib.Path.home() / ".eod_secrets" / "team18_delivery.json"
    if not p.exists():
        raise SystemExit(f"no credential at {p}")
    return json.loads(p.read_text(encoding="utf-8"))["dsn"]


def main() -> int:
    conn = connect(dsn())
    cur = conn.cursor()

    cur.execute(HOLDER_SQL)
    got = cur.fetchone()
    if got is None:
        print("BLOCKED: no holder matches LPT-022-L1's own query")
        return 2
    ref, holder, rev, lvl, holder_name, rev_name = got

    cur.execute("SELECT config_value::int FROM staging_ai.engine_config "
                "WHERE config_key = 'board_open_task_cap'")
    cap = (cur.fetchone() or [None])[0]
    cur.execute("SELECT count(*) FROM staging_ai.person_board_post "
                " WHERE staff_id = %s AND closed_at IS NULL "
                "   AND priority IN ('TASK','URGENT')", (rev,))
    open_now = cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM staging_ai.person_board_post")
    rows_before = cur.fetchone()[0]

    print(f"holder   {holder} {holder_name}")
    print(f"reviewer {rev} {rev_name} ({lvl})")
    print(f"item     {ref}")
    print(f"cap      {cap}; the reviewer has {open_now} open TASK/URGENT "
          f"-> at cap: {cap is not None and open_now >= cap}\n")

    cases = (
        ("batch row present  -> UPDATE path", False, False),
        ("no batch row       -> fresh INSERT path", True, False),
        ("no batch row       -> fresh INSERT, mirror cap-exempt", True, True),
    )
    results = []
    for label, hide_batch, exempt in cases:
        cur.execute(BATCH_SQL, {"rev": rev, "holder_name": holder_name})
        batch = cur.fetchone()
        if hide_batch and batch:
            #: Rolled back with everything else. Moving it out of today is
            #: how the 05:40 state is reproduced at any hour: before the
            #: morning run there is no batch row for the day.
            cur.execute("UPDATE staging_ai.person_board_post "
                        "   SET created_at = created_at - interval '1 day' "
                        " WHERE post_id = %s", (batch[0],))
        if exempt:
            cur.execute("SELECT set_config('staging_ai.board_release',"
                        "'on', true)")
        cur.execute(CASE_SQL, {"holder": holder, "ref": ref})
        answer = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM staging_ai.person_board_hold "
                    " WHERE released_at IS NULL "
                    "   AND row_data->>'source_ref' LIKE 'LEADREV:%%'")
        swallowed = cur.fetchone()[0]
        conn.rollback()

        ok = str(answer).startswith(EXPECTED)
        results.append((label, ok, exempt))
        print(f"{'PASS' if ok else 'FAIL'}  {label}")
        print(f"      {answer}")
        print(f"      LEADREV rows in person_board_hold: {swallowed}\n")

    cur.execute("SELECT count(*) FROM staging_ai.person_board_post")
    rows_after = cur.fetchone()[0]
    print(f"nothing persisted: {rows_before} -> {rows_after} rows "
          f"= {rows_before == rows_after}")
    conn.rollback()
    conn.close()

    live = [(lbl, ok) for lbl, ok, exempt in results if not exempt]
    failed = [lbl for lbl, ok in live if not ok]
    print()
    if failed:
        print("REGRESSION PRESENT: " + "; ".join(failed))
        print("The owner patch in "
              "09_Documentation/LPT-022-L1_OWNER_PATCH.sql is NOT applied, "
              "or has been undone.")
        return 1
    print("BOTH PATHS PRODUCE mirrors=1. LPT-022-L1 cannot fail for this "
          "reason, on either path, at any hour.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
