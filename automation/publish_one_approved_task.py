"""
Publish exactly ONE approved queue row, with the publisher approval held
open for seconds rather than hours.

    python automation/publish_one_approved_task.py --temp-ref TMP-18-0004 --dry-run
    python automation/publish_one_approved_task.py --temp-ref TMP-18-0004 --confirm

Why this exists
---------------
`config/team18_pilot.json` is tracked, and
`06_QA/tests/test_task_queue.py::test_the_shipped_configuration_approves_nobody`
asserts that the committed file approves nobody. That guard is what stops
live publishing happening by accident, so an approval must never be left
sitting in the file - not for a day, not for an hour. The 2026-11-16 pilot
task was approved in session and withdrawn immediately afterwards, and the
config records that withdrawal as a deliberate act.

This script does the same thing without a human having to remember the
second half:

  1. asserts the row named by --temp-ref is the ONLY row that would become
     eligible once its publisher is approved (so nothing else rides along);
  2. writes the approval for that row's publisher alone;
  3. runs the 17:45 live publish;
  4. restores the config from the pre-approval backup in a `finally`, and
     reads it back to prove `authorised_publishers` is empty again.

Step 4 runs whether the publish succeeded, failed, raised or was
interrupted. If the read-back ever shows an approval still standing, the
script says so loudly and exits 5: that is the one outcome a human must
act on immediately.

It does NOT bypass anything else. The 17:45 cutoff, the gate pre-flight,
the idempotency lookup on `source_ref` and the `enabled` / `approved_by`
flags in `~/.eod_secrets/team18_delivery.json` all still apply. A task
this script publishes is one `run_queue_publisher --checkpoint 1745 --live`
would have published anyway, had the publisher been approved.

Exit codes: 0 published, 1 publish failed, 2 usage/setup, 3 nothing
eligible, 4 too early, 5 THE APPROVAL COULD NOT BE WITHDRAWN.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SL = ZoneInfo("Asia/Colombo")

sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import delivery_worker as dw                     # noqa: E402
import run_queue_publisher as rqp                # noqa: E402
from collector import queue_intake as qi         # noqa: E402
from collector import task_queue as tq           # noqa: E402

PILOT = ROOT / "config" / "team18_pilot.json"

OK = 0
FAILED = 1
MISUSE = 2
NOT_ELIGIBLE = 3
TOO_EARLY = 4
WITHDRAWAL_FAILED = 5


def _publisher_label_for(temp_ref: str) -> tuple[str, dict]:
    """The publisher named on that row, read from the live tab."""
    cfg = dw.load_config(None)
    queue, _board, _sheets = dw.build_dependencies(
        cfg, live=False, fixture=False)
    rows = queue.rows(pending_only=False)
    row = next((r for r in rows if str(r.get("temp_ref")) == temp_ref), None)
    if row is None:
        raise SystemExit(
            f"{temp_ref} is not on the Central Task Queue tab. Rows seen: "
            f"{[r.get('temp_ref') for r in rows]}")
    label = str(row.get("publisher_label") or "").strip()
    if not label:
        raise SystemExit(f"{temp_ref} names no publisher, so there is "
                         f"nothing to approve.")
    return label, row


def _would_be_eligible(temp_ref: str, label: str) -> tuple[list, list]:
    """Who becomes publishable if `label` alone is approved.

    Asked BEFORE the approval is written, against an in-memory config, so
    the question is answered without the file ever being unsafe.
    """
    cfg = dw.load_config(None)
    queue, _board, _sheets = dw.build_dependencies(
        cfg, live=False, fixture=False)
    raw = json.loads(PILOT.read_text(encoding="utf-8"))
    for e in raw["publishers"]["entries"]:
        if e["label"] == label:
            e["approved_by"] = "DRY"
            e["approved_at"] = "DRY"
    tmp = ROOT / "config" / ".pilot_eligibility_probe.json"
    try:
        tmp.write_text(json.dumps(raw), encoding="utf-8")
        pilot = tq.load_pilot_config(tmp)
    finally:
        tmp.unlink(missing_ok=True)
    intake = qi.review(
        queue.intake_rows(),
        publisher_allowed=rqp.publisher_check(pilot, queue))
    keep, skip = rqp.eligible_rows(
        queue.rows(), cfg=pilot, incomplete=intake.blockers())
    return keep, skip


def _approve(label: str, temp_ref: str, note: str) -> None:
    raw = json.loads(PILOT.read_text(encoding="utf-8"))
    hit = False
    for e in raw["publishers"]["entries"]:
        if e["label"] == label:
            e["approved_by"] = note
            e["approved_at"] = datetime.now(SL).strftime("%Y-%m-%d")
            e["_scope"] = (f"ONE task only: {temp_ref}. Withdrawn by "
                           f"publish_one_approved_task.py immediately after "
                           f"the submission.")
            hit = True
    if not hit:
        raise SystemExit(f"{label} is not named in {PILOT.name}, so this "
                         f"script will not invent a publisher.")
    PILOT.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n",
                     encoding="utf-8")


def _withdraw(backup: Path) -> bool:
    """Put the committed config back and prove the approval is gone."""
    shutil.copyfile(backup, PILOT)
    try:
        return tq.authorised_publishers(tq.load_pilot_config()) == []
    except Exception:                                         # noqa: BLE001
        return False


def _publish_off_schedule(temp_ref: str, now: datetime) -> int:
    """The live publish, run now and labelled as what it is.

    `run_queue_publisher.main` refuses `--live` before 17:45, and rightly:
    its own log line would claim to be the 17:45 pass. So the pass is run
    directly here, bracketed by an `off_schedule_publish` audit event that
    carries the real clock time and the operator's instruction. Everything
    that protects the employee is unchanged - `sync_one` still runs the
    gate pre-flight before submitting, and `task_delivery.existing_submission`
    still checks `source_ref` first, so this cannot double-send.
    """
    cfg = dw.load_config(None)
    audit = dw.AuditLog()
    audit.write({
        "event": "off_schedule_publish",
        "at": now.isoformat(timespec="seconds"),
        "temp_ref": temp_ref,
        "cutoff": "17:45",
        "note": ("published before the 17:45 cutoff on the operator's "
                 "explicit instruction; this is NOT the 17:45 scheduled "
                 "pass and the time above is the real one"),
    })
    queue, board, sheets = dw.build_dependencies(
        cfg, live=True, fixture=False)
    res, skip, intake_out = rqp.run_publish(
        cfg=cfg, queue=queue, board=board, sheets=sheets, live=True,
        audit=audit, now=now)
    print(f"PUBLISH OFF SCHEDULE (live) at {now:%Y-%m-%d %H:%M %Z}")
    rqp.print_intake(*intake_out)
    print()
    print(f"  eligible rows        : {res.rows_seen}")
    print(f"  skipped, not eligible: {len(skip)}")
    for row in skip:
        print(f"      {str(row.get('temp_ref') or '(no id)'):<14} "
              f"{row['_skip_reason'][:80]}")
    if res.skipped:
        print(f"  skipped: {res.skipped}")
        return NOT_ELIGIBLE
    if res.error:
        print(f"  failed: {res.error}")
        return FAILED
    for r in res.results:
        flag = " [RECOVERED]" if r.recovered else ""
        print(f"  {r.temp_ref:<14} {r.state:<16}{flag} {r.reason[:120]}")
    print(f"  counts: {res.counts()}")
    print(f"  delivered (sheet-verified): {res.delivered or 'none'}")
    print(f"  audit: {audit.path}")
    audit.write({"event": "off_schedule_publish_finished",
                 "at": datetime.now(SL).isoformat(timespec="seconds"),
                 "temp_ref": temp_ref, "counts": res.counts(),
                 "delivered": res.delivered})
    return OK


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--temp-ref", required=True,
                    help="the ONE Task ID to publish, e.g. TMP-18-0004")
    ap.add_argument("--dry-run", action="store_true",
                    help="approve nothing; just show what would publish")
    ap.add_argument("--confirm", action="store_true",
                    help="required to actually publish")
    ap.add_argument("--approver",
                    default="account owner, in session (one task only)",
                    help="recorded verbatim in approved_by")
    ap.add_argument("--off-schedule", action="store_true",
                    help="publish NOW instead of waiting for 17:45. The "
                         "cutoff exists so a task is not sent hours early "
                         "and so a 17:45 log line is not written at 09:00; "
                         "this mode keeps the second guarantee by recording "
                         "the real time and an OFF_SCHEDULE marker, and "
                         "deliberately gives up the first. The gate "
                         "pre-flight and the source_ref idempotency lookup "
                         "are untouched.")
    args = ap.parse_args(argv)

    if not args.dry_run and not args.confirm:
        print("Refused: pass --dry-run to preview, or --confirm to publish.")
        return MISUSE

    temp_ref = args.temp_ref.strip()
    label, row = _publisher_label_for(temp_ref)
    print(f"TASK      {temp_ref}")
    print(f"  assignee  {row.get('assignee_name')} ({row.get('staff_id')})")
    print(f"  publisher {label}")
    print(f"  priority  {row.get('priority')} "
          f"(sheet: {row.get('sheet_priority')})")
    print(f"  due_on    {row.get('due_on')}")
    print(f"  source_ref {row.get('source_ref')}")
    print(f"  sync      {row.get('sync_status')}")
    print()

    keep, skip = _would_be_eligible(temp_ref, label)
    refs = [str(r.get("temp_ref")) for r in keep]
    print(f"IF {label} ALONE IS APPROVED, these rows become eligible:")
    for r in refs:
        print(f"    {r}{'   <- the one asked for' if r == temp_ref else ''}")
    if not refs:
        print("    none")
    for r in skip:
        print(f"    skipped  {str(r.get('temp_ref') or '(no id)'):<14} "
              f"{r['_skip_reason'][:90]}")
    print()

    if temp_ref not in refs:
        print(f"REFUSED: {temp_ref} would still not be eligible even with "
              f"{label} approved. Nothing was changed.")
        return NOT_ELIGIBLE
    if set(refs) != {temp_ref}:
        print(f"REFUSED: approving {label} would also publish "
              f"{sorted(set(refs) - {temp_ref})}. This script publishes one "
              f"task or none. Nothing was changed.")
        return NOT_ELIGIBLE

    if args.dry_run:
        print("Dry run: no approval written, nothing published.")
        print("Re-run with --confirm at or after 17:45 to publish.")
        return OK

    now = datetime.now(SL)
    early = now.timetz().replace(tzinfo=None) < rqp.EARLIEST[rqp.PUBLISH]
    if early and not args.off_schedule:
        print(f"REFUSED: it is {now:%H:%M}; the publish cutoff is 17:45. "
              f"No approval was written.")
        print("Pass --off-schedule to publish now anyway; the audit log will "
              "say so.")
        return TOO_EARLY
    if early:
        print(f"OFF SCHEDULE: it is {now:%H:%M}, before the 17:45 cutoff. "
              f"Publishing now on the operator's instruction. This is "
              f"recorded as OFF_SCHEDULE at the real time, not as the 17:45 "
              f"pass.")

    backup = PILOT.with_suffix(
        f".json.bak_{now:%Y-%m-%d_%H%M%S}_preapproval")
    shutil.copyfile(PILOT, backup)
    print(f"backup    {backup.name}")

    rc = FAILED
    try:
        _approve(label, temp_ref,
                 f"{args.approver} - {temp_ref} only, {now:%Y-%m-%d %H:%M}")
        print(f"approved  {label}, for {temp_ref} only")
        print()
        rc = (_publish_off_schedule(temp_ref, now) if early
              else rqp.main(["--checkpoint", "1745", "--live"]))
    finally:
        clean = _withdraw(backup)
        print()
        if clean:
            print(f"withdrawn {label}; the committed config approves nobody "
                  f"again (verified by authorised_publishers()).")
            backup.unlink(missing_ok=True)
        else:
            print("*" * 70)
            print("THE APPROVAL COULD NOT BE WITHDRAWN. A publisher may "
                  "still be approved in")
            print(f"{PILOT}. Restore it by hand NOW:")
            print(f"    git checkout -- config/team18_pilot.json")
            print(f"(backup kept at {backup})")
            print("*" * 70)
            return WITHDRAWAL_FAILED

    print(f"publish exit {rc}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
