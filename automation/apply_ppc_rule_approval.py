"""Approval 1: add Portfolio Holders to the Q5 PPC rule.

    python automation/apply_ppc_rule_approval.py              # show, change nothing
    python automation/apply_ppc_rule_approval.py --apply

WHAT IT CHANGES. One row: staging_ai.task_kind_rule WHERE kind = 'PPC',
column allowed_departments, adding 'Portfolio Holders'. The text_regex is
NOT touched, enabled is NOT touched, no other kind is touched, and no
other gate, permit or config is touched.

WHY, AND WHAT IT COSTS. Q5 reads this row. Portfolio Holders is already
allowed on LISTING_CONTENT and DESIGN, which is why the same three people
received and completed TMP-20-0001/0002/0003 (eBay listing work) on the
same day that TMP-20-0004/0005/0006 (ACOS work) were held on arrival. The
gate was not blocking the people; it was blocking the KIND of work.

This is a GLOBAL rule. After it, every PPC-worded task can reach every
Portfolio Holder, on every team, permanently - not only Team 20. The rule
exists because of the opposite problem: its own note records
"Manoranjani 30 Oct: Inventory got PPC pause tasks". That is the cost,
and it is the reason this needs a recorded approval rather than a
judgement call.

APPROVAL. Apirame, written instruction 2026-12-04, "Approval 1 - PPC Rule
Change", after being shown the blast radius above and confirming that
Vaishnavi (324), Tharshana (144) and Shanthini (36) are approved
Portfolio Holders employees who must remain in that department.

NOT DONE HERE, deliberately: no department is changed, no
staff_department_override row is written, no task title is reworded, and
no gate or self-test is disabled.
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

KIND = "PPC"
ADD = "Portfolio Holders"
APPROVAL = ("Apirame 4 Dec 2026 (Approval 1 - PPC Rule Change): "
            "+ Portfolio Holders, so PH staff can run PPC on their own ASINs")

READ = """
SELECT allowed_departments, note, updated_by,
       (updated_at AT TIME ZONE 'Asia/Colombo')::timestamp(0)
  FROM staging_ai.task_kind_rule WHERE kind = %s
"""

#: array_append only if absent, so a second run is a no-op rather than a
#: duplicate entry. The note is appended to, never replaced: the 30 Oct
#: and 1 Nov history is why this rule exists and must stay readable.
WRITE = """
UPDATE staging_ai.task_kind_rule
   SET allowed_departments = allowed_departments || %(add)s::text,
       note = note || ' | ' || %(approval)s,
       updated_by = %(by)s,
       updated_at = now()
 WHERE kind = %(kind)s
   AND NOT (%(add)s::text = ANY (allowed_departments))
RETURNING allowed_departments, note
"""


def dsn() -> str:
    p = pathlib.Path.home() / ".eod_secrets" / "team18_delivery.json"
    if not p.exists():
        raise SystemExit(f"no credential at {p}")
    return json.loads(p.read_text(encoding="utf-8"))["dsn"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apply", action="store_true",
                    help="commit the change; without it, nothing is written")
    args = ap.parse_args(argv)

    from psycopg import connect                         # noqa: PLC0415

    conn = connect(dsn())
    conn.autocommit = False
    cur = conn.cursor()
    print(f"connected as {cur.execute('SELECT current_user').fetchone()[0]}\n")

    before = cur.execute(READ, (KIND,)).fetchone()
    if before is None:
        print(f"no task_kind_rule row for kind {KIND!r} - refusing")
        return 3
    depts, note, by, when = before
    print(f"BEFORE  allowed_departments = {depts}")
    print(f"        updated_by {by} at {when}")
    print(f"        note: {note}\n")

    if ADD in depts:
        print(f"{ADD!r} is already allowed on {KIND}. Nothing to do.")
        conn.rollback()
        return 0

    print("ROLLBACK, keep this:")
    print("  UPDATE staging_ai.task_kind_rule")
    print(f"     SET allowed_departments = ARRAY{depts}::text[],")
    print(f"         note = {note!r},")
    print(f"         updated_by = {by!r}")
    print(f"   WHERE kind = {KIND!r};\n")

    cur.execute(WRITE, {"add": ADD, "approval": APPROVAL,
                        "by": "Apirame via Claude", "kind": KIND})
    after = cur.fetchone()
    if after is None:
        print("the UPDATE matched no row - refusing, nothing written")
        conn.rollback()
        return 4
    print(f"AFTER   allowed_departments = {after[0]}")

    #: The one thing that must not change: every other kind, and this
    #: row's regex and enabled flag.
    rows = cur.execute("SELECT kind, text_regex, enabled, allowed_departments"
                       "  FROM staging_ai.task_kind_rule ORDER BY kind"
                       ).fetchall()
    assert len(rows) == 5, rows
    for k, rx, en, ds in rows:
        if k == KIND:
            assert ADD in ds and en is True, (k, ds, en)
        else:
            assert ADD in ds or k in ("PURCHASE", "SALES_PRICING"), (k, ds)

    if not args.apply:
        conn.rollback()
        print("\nDRY RUN: rolled back, nothing written. Re-run with --apply.")
        return 0

    conn.commit()
    print("\nCOMMITTED.")
    print(f"  re-read: {cur.execute(READ, (KIND,)).fetchone()[0]}")
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
