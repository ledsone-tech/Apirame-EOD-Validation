"""KIND:GENERAL after a self-test: is GENERAL publishing open or stopped?

    python 06_QA/check_kind_general.py

Read-only: a READ ONLY transaction, no writes, no recovery attempted.
Exit 0 when the scope is OPEN, 1 when it is CLOSED, 2 when it cannot be
read. Safe to run from a scheduled task.

WHY THIS EXISTS. `LPT-022-L1` runs at 05:40 and closes `KIND:GENERAL`
when it fails, which stops task delivery for every GENERAL team. Nothing
announces that: the queue publisher simply refuses later in the day. This
prints the permit state, the test's own last result, and - the part worth
reading - whether a recovery is available at all.

RECOVERY IS NOT ALWAYS AVAILABLE. There is no single-test runner. The
only two routes are `fn_leader_promise_run()`, the full 281-test bank,
which also closes `JOB:NLED_LISTING_PACK` and TRUNCATEs
`listing_sku_index` under ACCESS EXCLUSIVE; and `fn_lpt_run_scope()`,
which PART F does not recognise, so it is held by the closure it is
trying to clear. If the standing instruction forbids an NLED closure,
then a CLOSED scope stays closed until the owner patches land. This
script says so rather than implying a fix is one command away.
"""

from __future__ import annotations

import argparse
import datetime
import io
import json
import os
import pathlib
import sys
import zoneinfo

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

SL = zoneinfo.ZoneInfo("Asia/Colombo")

#: Where an unattended run leaves its evidence. Beside the checkpoint log
#: this project already keeps, so there is one place to look after a
#: morning nobody watched. A trigger firing is not evidence that anything
#: was checked; this file is.
DEFAULT_LOG = pathlib.Path(
    os.environ.get("LOCALAPPDATA", pathlib.Path.home())) / "kind_general_watch.log"

from psycopg import connect                            # noqa: E402

PERMITS = """
SELECT scope, state,
       (changed_at AT TIME ZONE 'Asia/Colombo')::timestamp(0),
       left(coalesce(reason, ''), 130)
  FROM staging_ai.send_permit
 WHERE scope IN ('KIND:GENERAL','JOB:NLED_LISTING_PACK','BOT:PRIME')
 ORDER BY scope
"""

TEST = """
SELECT last_result, left(coalesce(last_got,''), 110),
       (last_run_at AT TIME ZONE 'Asia/Colombo')::timestamp(0),
       last_run_reason
  FROM staging_ai.leader_promise_test
 WHERE test_id = 'LPT-022-L1'
"""

#: Has the fix landed? If it has, a closure is NOT this bug.
PATCHES = """
SELECT patch_key,
       (applied_at AT TIME ZONE 'Asia/Colombo')::timestamp(0), undone_at
  FROM staging_ai.mywork_ladder_patch
 WHERE patch_key IN ('LPT-022-L1-MIRROR-CAP-EXEMPT','LPT-PARTF-SCOPED-RUNNER')
 ORDER BY patch_key
"""

#: Reviewers at the cap are the ones whose mirror gets eaten tomorrow.
AT_CAP = """
WITH cap AS (SELECT config_value::int c FROM staging_ai.engine_config
              WHERE config_key = 'board_open_task_cap'),
rev AS (SELECT DISTINCT review_staff_id r FROM staging_ai.v_person_canonical
         WHERE review_staff_id IS NOT NULL AND review_level IN ('TL','STL'))
SELECT (SELECT c FROM cap),
       count(*) FILTER (WHERE n >= (SELECT c FROM cap)),
       count(*)
  FROM (SELECT rev.r,
               (SELECT count(*) FROM staging_ai.person_board_post p
                 WHERE p.staff_id = rev.r AND p.closed_at IS NULL
                   AND p.priority IN ('TASK','URGENT')) n
          FROM rev) z
"""


def dsn() -> str:
    p = pathlib.Path.home() / ".eod_secrets" / "team18_delivery.json"
    if not p.exists():
        raise SystemExit(f"no credential at {p}")
    return json.loads(p.read_text(encoding="utf-8"))["dsn"]


def main() -> int:
    try:
        conn = connect(dsn())
        conn.read_only = True
        cur = conn.cursor()
    except Exception as exc:                            # noqa: BLE001
        print(f"CANNOT READ: {type(exc).__name__}: {str(exc).splitlines()[0]}")
        return 2

    state = None
    print("send_permit")
    for scope, st, when, reason in cur.execute(PERMITS).fetchall():
        if scope == "KIND:GENERAL":
            state = st
        print(f"  {scope:<24} {st:<7} {when}")
        if reason:
            print(f"      {reason}")

    row = cur.execute(TEST).fetchone()
    if row:
        res, got, when, why = row
        print(f"\nLPT-022-L1  {res}  at {when}  reason {why}")
        print(f"  {got}")

    print("\nowner patches")
    found = {k: (a, u) for k, a, u in cur.execute(PATCHES).fetchall()}
    for key in ("LPT-022-L1-MIRROR-CAP-EXEMPT", "LPT-PARTF-SCOPED-RUNNER"):
        if key in found:
            applied, undone = found[key]
            print(f"  {key}: applied {applied}"
                  + (f", UNDONE {undone}" if undone else ""))
        else:
            print(f"  {key}: NOT APPLIED")

    cap, at_cap, total = cur.execute(AT_CAP).fetchone()
    print(f"\nboard_open_task_cap {cap}: {at_cap} of {total} reviewers are "
          f"at or over it")
    if at_cap and "LPT-022-L1-MIRROR-CAP-EXEMPT" not in found:
        print("  -> the next 05:40 run will close KIND:GENERAL again")

    conn.close()
    print()
    if state == "OPEN":
        print("KIND:GENERAL is OPEN. GENERAL task publishing is working.")
        return 0
    print(f"KIND:GENERAL is {state}. GENERAL task publishing is STOPPED.")
    if "LPT-PARTF-SCOPED-RUNNER" not in found:
        print("Recovery needs the full 281-test bank, which also closes "
              "JOB:NLED_LISTING_PACK. If that is not permitted, this scope "
              "stays closed until the owner patches are deployed: see "
              "09_Documentation/LPT-022-L1_ESCALATION.md")
    else:
        print("Scoped recovery is available (patch 2 is applied):")
        print("  SELECT staging_ai.fn_lpt_run_scope('KIND:GENERAL','RECHECK');")
        print("  SELECT staging_ai.fn_job_send_permit_own_tests_reopen();")
    return 1


def run_and_log(argv=None) -> int:
    """`main` plus an appended, timestamped copy for an unattended run."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--log", nargs="?", const=str(DEFAULT_LOG), default=None,
                    help=f"also append the report here (default "
                         f"{DEFAULT_LOG})")
    args = ap.parse_args(argv)

    if args.log is None:
        return main()

    #: Captured rather than tee'd so a failure to write the log cannot
    #: lose the report itself - it still goes to stdout either way.
    buf = io.StringIO()
    real = sys.stdout
    try:
        sys.stdout = buf
        rc = main()
    finally:
        sys.stdout = real
    body = buf.getvalue()
    print(body, end="")

    stamp = datetime.datetime.now(SL).strftime("%Y-%m-%d %H:%M:%S %Z")
    verdict = {0: "OPEN", 1: "CLOSED"}.get(rc, "UNREADABLE")
    try:
        path = pathlib.Path(args.log)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(f"\n===== {stamp}  KIND:GENERAL {verdict}  "
                     f"(exit {rc}) =====\n{body}")
        print(f"appended to {path}")
    except OSError as exc:
        #: Reported, not raised: the check succeeded, only the copy failed.
        print(f"could not write {args.log}: {exc}")
    return rc


if __name__ == "__main__":
    raise SystemExit(run_and_log())
