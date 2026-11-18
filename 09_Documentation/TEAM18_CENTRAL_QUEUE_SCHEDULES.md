# The two Central Task Queue schedules — 17:45 and 08:30

Monday to Friday, Asia/Colombo, on this PC.

| Job | Time | What it does | Writes? |
|---|---|---|---|
| `Team18_Central_Queue_Publisher_1745` | 17:45 | publishes eligible queue rows through `fn_task_submit`, captures the real `post_id`, writes `BP-<post_id>` back | **installed dry run** — the action carries no `--live` |
| `Team18_Central_Queue_Publisher_0830` | 08:30 | reconciles the evening before, recovers missing BP Ref write-backs, checks feed delivery, lists approved tasks still unsubmitted | read-only in every mode |

Both are one script: `automation/run_queue_publisher.py --checkpoint 1745|0830`.

Install, remove, or read back:

```
powershell -ExecutionPolicy Bypass -File automation\install_central_queue_publisher_tasks.ps1 -WhatIf
powershell -ExecutionPolicy Bypass -File automation\install_central_queue_publisher_tasks.ps1
powershell -ExecutionPolicy Bypass -File automation\install_central_queue_publisher_tasks.ps1 -Remove
```

Run either by hand:

```
python automation/run_queue_publisher.py --status
python automation/run_queue_publisher.py --checkpoint 0830              # live read, read-only
python automation/run_queue_publisher.py --checkpoint 1745 --force      # dry run before the cutoff
python automation/run_queue_publisher.py --checkpoint 1745 --fixture    # no I/O at all
```

Exit codes, so Task Scheduler's *Last Run Result* means something:
`0` ok · `1` the pass failed · `2` misuse · `3` blocked, or the morning found
something that needs attention · `4` too early to publish.

---

## Why these two exist as a pair

Publishing is two writes in different systems that cannot be made atomic:
`fn_task_submit` writes a row to `person_board_post`, and then two cells have
to be written to a Google Sheet. Anything can happen in between — a dropped
connection, a Google 502, the PC sleeping.

So the evening pass is allowed to fail half way, and the morning pass exists
to find and finish what it left. That only works if the morning can
**recognise last night's work**, which is what the idempotency key is for.

## The idempotency key

Every submission carries

```
source_ref = TEAM18-QUEUE-<TMP id>          e.g. TEAM18-QUEUE-TMP-18-0001
```

built in exactly one place, `queue_reconcile.source_ref_for`, used by the
live queue reader and by the reconciliation. A test asserts the reader calls
that helper rather than formatting its own string, because two definitions
that drift apart would make the morning miss the evening's work and submit
it again.

Before **any** submission, both passes run
`task_delivery.existing_submission` over
`task_delivery.FIND_BY_SOURCE_REF_SQL`:

| What the lookup finds | What happens |
|---|---|
| no post | submit |
| one post | **recover** it — write that `BP-<post_id>` back, submit nothing |
| two or more posts | report for a human; nothing submitted, no reference written (the row no longer names one task) |
| the lookup could not run | **refuse to submit** |

That last row is the one worth keeping. An unknown answer is never read as
"nothing exists": a board writer that cannot search raises instead of
returning an empty list, and `sync_one` turns that into
`DUPLICATE_UNPROVEN` and sends nothing.

### What this replaced

The previous guard was the queue's own `Sync Status` column, which is set
*after* the insert. The code said so itself:

> a crash between submitting and writing back leaves the row PENDING_SYNC
> and it is retried — which is the safe direction, because `fn_task_submit`
> would then create a second task.

Retrying created a duplicate task on a real person's My Work sheet. The
direction was not safe. It is now: the row still stays PENDING_SYNC, but the
retry finds the existing post and recovers it.

## Database success, sheet write-back failure

`sync_queue_to_board._write_back` catches the failure instead of letting it
escape, because letting it escape would throw away the only `post_id` a
later pass could have recovered. The task is then reported as saved **and**
carrying `WRITEBACK_FAILED`, with the reference, in both the console output
and the audit log. The queue row stays `PENDING_SYNC`; the 08:30 pass finds
it by `source_ref` and writes the reference in, with `--live`.

## Eligibility — what 17:45 will publish

`run_queue_publisher.eligible_rows`, spelled out because it decides what
reaches a real person:

1. a usable Task ID (so a submission can be tied back to the row);
2. the assignee is a Team 18 member in `config/team18_pilot.json`;
3. `Current Status` is not `VERIFIED_COMPLETED`, `CANCELLED` or
   `SYSTEM_CLOSED`;
4. `Sync Status` is `PENDING_SYNC`;
5. the `Publisher` is **explicitly approved** — `task_queue.resolve_publisher`,
   which refuses a publisher whose identity mapping is unconfirmed (B-07) as
   well as one who is not named;
6. the Prime gate pre-flight passes (`task_delivery.preflight`), checked
   inside `sync_one` so its findings can be reported per task.

A skipped row is printed with its reason and logged as `not_eligible`. None
are skipped silently.

## What 08:30 reports

| State | Meaning |
|---|---|
| `DELIVERED` | read back on the assignee's own My Work sheet |
| `AWAITING_FEED` | saved, open, correctly routed, not carried yet (`PERSON_SHEET_FEED` runs ~every 40 min) |
| `BP_REF_MISSING` | a post exists; the queue row does not know its reference — recoverable |
| `HELD_BY_GATE` | has a `post_id` and will never arrive |
| `WRONG_EMPLOYEE` | written against somebody else |
| `AWAITING_SUBMISSION` | eligible and approved, no post yet |
| `FEED_UNREADABLE` | the employee's feed could not be read — a source fault, never a failed delivery and never a finding about the employee |
| `NEEDS_HUMAN` | duplicated, unconfirmable, or `SYNC_FAILED` with no post |
| `NOT_ELIGIBLE` | the queue row is closed |

Plus one line per employee feed: `OK` or `SOURCE_UNAVAILABLE`, with the task
count on the sheet. A feed that cannot be read is never counted as the
employee having no work.

## Live publishing is off

`--live` on the 17:45 pass needs **all** of:

* `enabled: true` in `~/.eod_secrets/team18_delivery.json`;
* `approved_by` naming whoever authorised production writes;
* an approved publisher in `config/team18_pilot.json`;
* the `--live` flag itself.

Today `enabled` is false, `approved_by` is null, and no publisher is
approved, so a `--live` pass refuses and says which of the three is missing.
The installed schedules carry no `--live` at all.

To turn it on once Suman approves: set `approved_by` and `enabled` in the
config, then re-run the installer with `-Live`. Nothing in the code changes.

The 08:30 pass never submits in any mode — it is handed a board reader whose
`submit()` raises, and its Postgres session is set `READ ONLY`.

## What the schedules do not touch

* the 09:00 and 15:00 QA jobs (`Team18_Assignment_QA_0900`,
  `Team18_EOD_Validation_1500`) and their installer — separate script,
  separate runner, asserted by test;
* the reporting tabs those jobs write (`09-00 Assignment QA`,
  `15-00 EOD Validation`, `Daily Archive Index`, …);
* employee My Work sheets — read-only, always. The only sheet cells this
  path can write are the `BP Ref (Phase 2)` and `Sync Status` cells of a
  queue row, through `write_back`, in one `batch_update`.

## Evidence to check, not trust

* `~/.eod_secrets/team18_delivery_audit.jsonl` — one line per task and per
  pass, with the checkpoint, the dry-run flag and every state change.
* `Get-ScheduledTaskInfo` for `LastRunTime` / `LastTaskResult`. A trigger
  that exists is not a run.
