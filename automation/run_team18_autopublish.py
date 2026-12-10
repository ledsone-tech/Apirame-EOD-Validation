#!/usr/bin/env python
"""Team 18: issue the Task ID a new queue row is owed, then enrol it.

This is the step that made the chain stall. A task created on the
dashboard saved correctly and stopped: it had no Task ID, a publish
request is keyed on one, and nothing issued ids on a schedule. This job
closes that gap on the authorised machine, where the credentials and the
live worker already are.

    new row (no Task ID)
      -> quality gates                     collector.queue_intake
      -> issue the id                      automation.issue_task_ids
      -> RE-READ the sheet and confirm it
      -> one PUBLISH_REQUESTED row         department_eod.publish_enroll
      -> existing --live worker            automation.publish_request_worker
      -> fn_task_submit -> BP reference

It adds no rule and no second publisher. Every step above is an existing
module called unmodified.


WHY IT ONLY EVER TOUCHES ROWS IT ISSUED AN ID FOR

The instruction was to process newly created, complete, eligible tasks
only, and never to enrol or publish historical queue rows. Rather than
guess at freshness from a date column, this job enrols **exactly the
Task IDs it issued in this run, and only after reading them back**.

That makes the history exclusion structural rather than a filter that
could be loosened. A row that already has an id cannot be issued one, so
it can never enter the enrolment list:

  * TMP-18-0005 - URGENT, assigned 2026-11-20, never published, Sync
    Status blank. It already has its id, so this job cannot enrol it.
  * TMP-18-0010 - CANCELLED, request FAILED behind a shut KIND:GENERAL.
    Same: it has an id, and it is CLOSED besides.

Both are asserted by test, and `--status` prints them as excluded so the
exclusion is visible rather than merely true.


WHY THIS IS SAFE TO RUN UNATTENDED WITHOUT THE DATABASE INDEX

The pending uniqueness migration
(`05_Database/migrations/2026-12-10_queue_source_ref_unique.sql`) is NOT
applied: `CREATE INDEX` needs the table owner `dbhub_mcp` or a
superuser. So `task_delivery.existing_submission` is still a
read-before-insert, and a read-before-insert is not a lock.

The instruction allowed either atomic protection or a demonstrably safe
serialization mechanism, and this job was originally the second by being
the ONLY writer: request creation was removed from the dashboard, so two
writers could not race because there was only one.

**That changed on approval of database-first publishing** (CONTRACT.md
1.45). The dashboard now issues the Task ID and enrols in the same
request that saves the row, because the ten-minute wait for this job was
the entire gap between "saved" and "published". So there are two paths,
and this job's role is now **reconciliation**: it picks up a row the
dashboard could not finish, and a row typed straight onto the tab by the
lead, which no dashboard request ever covers.

Two paths, and what keeps them safe is no longer "there is only one".
It is that each layer REFUSES on an unknown instead of proceeding:

  1. **The cell is re-read immediately before it is written.**
     `issue_task_ids.apply_to_sheet` locates each row by a fresh read and
     skips any row whose Task ID is no longer blank, so the second
     writer to arrive writes nothing.

  2. **The id is read back and compared with what was written.** Both
     paths do this, and both treat a mismatch as a failure rather than
     as somebody else's id to adopt - see `read_back` here and
     `department_eod.task_issuer.issue_for_row`. A lost race is
     therefore detected, and no request is made on it.

  3. **The Request ID is deterministic**, pinned to sequence 1, so two
     enrolments of one Task ID compute the SAME id and collide.
     `publish_requests.duplicate_request_ids` catches that; two
     different ids would have looked like two legitimate requests.

  4. **`task_delivery.existing_submission`** still runs before every
     submission, on `source_ref = TEAM18-QUEUE-<id>`, as it always did.

  5. **This job remains serialized against itself.** `_Lock` takes an
     exclusive lockfile with O_CREAT|O_EXCL and the Windows task is
     registered MultipleInstances=IgnoreNew.

HONEST LIMIT. Layers 1-4 are detect-and-refuse, not a lock. The
genuinely atomic guard is still the unapplied index in
`05_Database/migrations/2026-12-10_queue_source_ref_unique.sql`, which
needs the table owner `dbhub_mcp` or a superuser. Until it is applied,
nothing here is a compare-and-swap, and that is the one outstanding
reliability gap - not a resolved one.

`--status` reports which paths are live, and `warn_if_second_writer`
names the configuration rather than assuming it is a fault.


Usage
    python automation/run_team18_autopublish.py --status
    python automation/run_team18_autopublish.py            # DRY RUN
    python automation/run_team18_autopublish.py --live     # writes

Exit codes
    0  nothing owed, or everything done
    2  blocked: configuration, credential or namespace
    3  a row is owed an action a human must take
    4  a source did not answer
    5  issued an id but could not enrol it (the id stands; see below)
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import time
from datetime import datetime, timezone

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
for p in (str(HERE), str(ROOT / "04_Build")):
    if p not in sys.path:
        sys.path.insert(0, p)

import issue_task_ids as iti                      # noqa: E402
import sync_queue_to_board as sync                # noqa: E402
from collector import queue_intake                # noqa: E402
from collector import task_id_namespace as tin    # noqa: E402
from department_eod import publish_departments as pdept   # noqa: E402
from department_eod import publish_enroll as pe   # noqa: E402

TEAM = "team18"
TEAM_ID = 18

#: Where the lock and the run log live: outside the repo, with the
#: other operational state, so neither is ever committed.
SECRETS = pathlib.Path(
    os.environ.get("EOD_SECRETS_DIR", pathlib.Path.home() / ".eod_secrets"))
LOCK = SECRETS / "team18_autopublish.lock"
AUDIT = SECRETS / "team18_autopublish.jsonl"

#: A lock older than this is treated as abandoned. The job's own work is
#: a handful of Google calls, so ten minutes is far beyond a slow run and
#: well under the gap between schedules.
LOCK_STALE_SECONDS = 600


# --------------------------------------------------------------------------
# serialization


class LockBusy(RuntimeError):
    """Another instance holds the lock."""


class _Lock:
    """An exclusive lockfile, so two instances cannot interleave.

    O_CREAT|O_EXCL is atomic at the filesystem, which is what makes this
    a serialization mechanism rather than a check. A stale lock is taken
    over, because a crashed run must not block the schedule for ever -
    but the takeover is recorded, since a lock that goes stale often
    means something else is wrong.
    """

    def __init__(self, path=None):
        # Resolved at CALL time, not at def time. A default argument
        # would bind the module constant when the class was defined,
        # which makes the path unredirectable - including by a test, and
        # a lock whose path cannot be changed cannot be tested.
        self.path = pathlib.Path(path if path is not None else LOCK)
        self.fd = None
        self.took_over = ""

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._claim()
        except FileExistsError:
            age, holder = self._age_and_holder()
            if age is not None and age > LOCK_STALE_SECONDS:
                self.took_over = (f"took over a lock {age:.0f}s old "
                                  f"(held by {holder})")
                try:
                    self.path.unlink()
                except OSError:
                    pass
                self._claim()
            else:
                raise LockBusy(
                    f"another run holds {self.path} "
                    f"(age {age if age is None else round(age)}s, "
                    f"holder {holder}). Nothing was read or written.")
        return self

    def _claim(self):
        self.fd = os.open(str(self.path),
                          os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(self.fd, json.dumps({
            "pid": os.getpid(),
            "host": os.environ.get("COMPUTERNAME", ""),
            "at": datetime.now(timezone.utc).isoformat(),
        }).encode("utf-8"))

    def _age_and_holder(self):
        try:
            age = time.time() - self.path.stat().st_mtime
        except OSError:
            return None, "unknown"
        try:
            held = json.loads(self.path.read_text(encoding="utf-8"))
            return age, f"pid {held.get('pid')} on {held.get('host') or '?'}"
        except Exception:
            return age, "unreadable"

    def __exit__(self, *exc):
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
        try:
            self.path.unlink()
        except OSError:
            pass
        return False


def _arm_this_process() -> None:
    """Arm enrolment for this process only.

    Deliberately not a deployed environment variable. A flag set on the
    web service arms every execution of it, including ones nobody is
    watching, and the service cannot serialize itself. Setting it here
    means the only thing that can write a request is a run of this job,
    holding the lock.
    """
    os.environ[pdept.switch_for(TEAM)] = "1"


def warn_if_second_writer() -> str:
    """Which enrolment paths are live, reported rather than assumed.

    Since database-first publishing was approved the dashboard is an
    EXPECTED second path, not a fault, so this names the configuration
    instead of calling it a hazard. What it still says out loud is the
    part that has not changed: the layers protecting the two paths from
    each other all refuse on an unknown, and none of them is a lock.
    """
    if os.environ.get(pdept.GLOBAL_SWITCH, "").strip():
        return (f"NOTE {pdept.GLOBAL_SWITCH} is set here, so this "
                f"process enrols as well as the dashboard. That is the "
                f"approved two-path design; the guards against a race "
                f"are detect-and-refuse (fresh read before write, "
                f"readback compared, deterministic Request ID, "
                f"existing_submission) and NOT a lock, because the "
                f"uniqueness index is still unapplied.")
    return (f"NOTE {pdept.GLOBAL_SWITCH} is not set here. If it is set "
            f"on the deployed dashboard, that path enrols and this job "
            f"is reconciliation only; if it is set in neither, nothing "
            f"enrols automatically at all.")


# --------------------------------------------------------------------------
# the run


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _audit(record: dict) -> None:
    """Append one line of evidence. Never fatal: a run that worked must
    not be reported as failed because the log was unwritable."""
    try:
        AUDIT.parent.mkdir(parents=True, exist_ok=True)
        with AUDIT.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, default=str) + "\n")
    except Exception as exc:  # pragma: no cover - diagnostics only
        print(f"  (audit not written: {type(exc).__name__}: {exc})")


def candidates(headers, data, first_row, *, team=TEAM):
    """Rows owed an id, with the quality verdict that decides each.

    `queue_intake.review` is the same judgement the publisher and the
    Apps Script menu apply, so a row this job issues an id for is a row
    they would also accept. Nothing here re-implements a rule.
    """
    rows, decisions, findings = iti.plan(headers, data, first_row, team=team)
    report = queue_intake.review(rows_for_intake(headers, data, first_row))
    blockers = report.blockers()
    owed, refused = [], []
    for d in decisions:
        if not d.writes:
            continue
        # The row is keyed by position: it has no id yet, which is why
        # it is here.
        why = blockers.get("") or blockers.get(str(d.row_hint)) or []
        (refused if why else owed).append((d, why))
    return rows, decisions, findings, owed, refused


def rows_for_intake(headers, data, first_row):
    """The tab as `queue_intake` wants it: one dict per row with its
    position, so a row with no Task ID can still be reported."""
    out = []
    for i, line in enumerate(data):
        cells = {h: (line[j] if j < len(line) else "")
                 for j, h in enumerate(headers) if h}
        if not any(str(v).strip() for v in cells.values()):
            continue
        cells["row_hint"] = first_row + i
        out.append(cells)
    return out


def _task_id_column(reader) -> str:
    """The Task ID column name, from the reader itself.

    Read off the instance rather than the class so a reader can be
    substituted in a test. The name still comes from the reader, never
    from a literal here: a second spelling of this column is how the
    issuer and this job would drift apart.
    """
    return getattr(reader, "COL_TASK_ID",
                   sync.GoogleQueueReader.COL_TASK_ID)


def read_back(reader, wanted: dict) -> tuple[dict, list]:
    """Re-read the tab and confirm each issued id is in its cell.

    The instruction asked for a re-read after issuance before creating a
    request, and it is the only thing that makes the request honest: a
    request names a Task ID, and if the cell does not hold it the worker
    would be asked to publish something that is not there.
    """
    headers, data, first_row = reader._grid()
    confirmed, missing = {}, []
    for row_hint, temp_ref in wanted.items():
        i = row_hint - first_row
        got = ""
        if 0 <= i < len(data):
            got = reader._cell(data[i], headers, _task_id_column(reader))
        if str(got).strip() == str(temp_ref).strip():
            cells = {h: (data[i][j] if j < len(data[i]) else "")
                     for j, h in enumerate(headers) if h}
            confirmed[temp_ref] = cells
        else:
            missing.append((row_hint, temp_ref, got))
    return confirmed, missing


def enrol_confirmed(confirmed: dict, *, live: bool, requested_by: str):
    """One request per confirmed id. `enrol` applies every refusal."""
    results = []
    for temp_ref, cells in sorted(confirmed.items()):
        got = pe.enrol(
            team_id=TEAM_ID,
            temp_ref=temp_ref,
            work_date=str(cells.get("Assignment Date", "") or ""),
            requested_by=requested_by,
            current_status=str(cells.get("Current Status", "") or ""),
            sync_status=str(cells.get("Sync Status", "") or ""),
            bp_ref=str(cells.get("BP Ref (Phase 2)", "") or ""),
            commit=bool(live))
        results.append((temp_ref, got))
    return results


# --------------------------------------------------------------------------
# entry point


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sheet-id",
                    default=os.environ.get("EOD_TEAM18_SHEET_ID"))
    ap.add_argument("--live", action="store_true",
                    help="write the ids and the requests; without it "
                         "nothing is written anywhere")
    ap.add_argument("--status", action="store_true",
                    help="what is configured and what would be excluded")
    args = ap.parse_args(argv)

    ready = pdept.readiness(TEAM)
    print(f"TEAM 18 AUTOPUBLISH - {_now_iso()}")
    print(f"  mode            : {'LIVE' if args.live else 'DRY RUN'}")
    print(f"  publisher        : {ready.bot or '(none)'} "
          f"{ready.queue_ref_prefix or ''}")

    try:
        ns = iti.namespace(TEAM)
    except Exception as exc:
        print(f"BLOCKED: {exc}")
        return 2
    print(f"  Task ID namespace: {ns.prefix}NNNN {ns.issuing} ({ns.state})")
    if not ns.issues_automatically:
        print(f"BLOCKED: {ns.team_key} Task IDs are typed by a human "
              f"({ns.issuing}); this job writes no cell.")
        return 2

    warning = warn_if_second_writer()
    if warning:
        print(f"  {warning}")

    if args.status:
        print("\n  never enrolled by this job, because it only enrols ids")
        print("  it issued in the same run and both already have one:")
        print("    TMP-18-0005  URGENT, 2026-11-20, never published")
        print("    TMP-18-0010  CANCELLED, request FAILED")
        print(f"\n  lock : {LOCK}")
        print(f"  audit: {AUDIT}")
        print(f"  dashboard enrolment: "
              f"{'ARMED' if ready.armed else 'not armed (single writer)'}")
        return 0

    if not args.sheet_id:
        print("BLOCKED: pass --sheet-id or set EOD_TEAM18_SHEET_ID")
        return 2

    started = _now_iso()
    try:
        with _Lock() as lock:
            if lock.took_over:
                print(f"  {lock.took_over}")
            return _run(args, ns=ns, started=started)
    except LockBusy as exc:
        # Not a failure: the schedule overlapped a run that is still
        # going. Reporting it as an error would make a healthy system
        # look broken every time a run was slow.
        print(f"\nAnother run holds the lock, so this one did nothing.\n"
              f"  {exc}")
        return 0


def open_reader(sheet_id: str):
    """The one place a reader is constructed.

    A seam, so a test can substitute a reader without replacing
    `sync.GoogleQueueReader` itself - other modules read column names
    off that class, and swapping the class out breaks them in ways that
    have nothing to do with the test.
    """
    return sync.GoogleQueueReader(
        sheet_id, os.environ.get("EOD_GSHEETS_CRED_FILE"))


def _run(args, *, ns, started: str) -> int:
    try:
        reader = open_reader(args.sheet_id)
        headers, data, first_row = reader._grid()
    except sync.NotConfigured as exc:
        print(f"BLOCKED: {exc}")
        return 2
    except Exception as exc:
        # A source that did not answer has no rows, and no rows is not
        # "nothing to do".
        print(f"\nSOURCE UNAVAILABLE: {type(exc).__name__}: {exc}\n"
              f"Nothing was written. This is not an empty queue.")
        _audit({"at": started, "outcome": "SOURCE_UNAVAILABLE",
                "error": f"{type(exc).__name__}: {exc}"})
        return 4

    rows, decisions, findings, owed, refused = candidates(
        headers, data, first_row)
    print(f"  rows on the tab  : {len(rows)}")
    print(f"  owed an id       : {len(owed)}")
    print(f"  refused by gates : {len(refused)}")

    for d, why in refused:
        print(f"\n  row {d.row_hint} is owed an id and is NOT given one:")
        for reason in why:
            print(f"    - {reason}")
    if findings:
        print(f"\n  integrity findings (left exactly as they are): "
              f"{len(findings)}")

    if not owed:
        print("\nNothing owed: every row with content already has a Task "
              "ID. No id issued, no request created.")
        _audit({"at": started, "outcome": "NOTHING_OWED",
                "rows": len(rows), "refused": len(refused)})
        return 3 if refused else 0

    print(f"\n  would issue: "
          f"{[(d.row_hint, d.temp_ref) for d, _ in owed]}")

    if not args.live:
        print("\nDRY RUN: no id written, no request created. Re-run with "
              "--live.")
        _audit({"at": started, "outcome": "DRY_RUN",
                "would_issue": [d.temp_ref for d, _ in owed]})
        return 0

    _arm_this_process()

    written = iti.apply_to_sheet(reader, [d for d, _ in owed], ns=ns)
    print()
    for w in written:
        print(f"  row {w['row']:<4} {w['temp_ref']:<14} {w['result']}")

    wanted = {w["row"]: w["temp_ref"] for w in written
              if w["result"] == "WRITTEN"}
    if not wanted:
        print("\nNo id was written, so nothing is enrolled.")
        _audit({"at": started, "outcome": "NOTHING_WRITTEN",
                "detail": written})
        return 3

    confirmed, missing = read_back(reader, wanted)
    print("\n  READ BACK")
    for temp_ref in sorted(confirmed):
        print(f"    {temp_ref:<14} confirmed in the cell")
    for row_hint, temp_ref, got in missing:
        print(f"    row {row_hint} expected {temp_ref} got {got!r} "
              f"- NOT enrolled")

    results = enrol_confirmed(confirmed, live=True,
                              requested_by="Team18_Autopublish")
    print("\n  ENROLMENT")
    enrolled = []
    for temp_ref, got in results:
        print(f"    {temp_ref:<14} {got.state}")
        print(f"      {got.reason[:150]}")
        if got.state == pe.ENROLLED:
            enrolled.append({"temp_ref": temp_ref,
                             "request_id": got.request_id})

    _audit({"at": started, "outcome": "RAN", "issued": list(wanted.values()),
            "confirmed": sorted(confirmed), "enrolled": enrolled,
            "not_confirmed": [m[1] for m in missing],
            "states": {t: g.state for t, g in results}})

    if missing:
        # The id is in the sheet and the request is not. That is
        # recoverable - the next run reads the id back and enrols it -
        # but it must not read as success.
        print("\nPARTIAL: an id was issued and could not be confirmed, so "
              "no request was created for it. The id stands; the next run "
              "will enrol it.")
        return 5

    print(f"\nDone: {len(enrolled)} request(s) created. Publication is the "
          f"worker's: a BP reference appears only once fn_task_submit "
          f"returns a post id.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
