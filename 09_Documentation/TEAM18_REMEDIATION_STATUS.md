# Defect remediation — status after the 2026-11-16 development session

Supersedes the status columns of Deliverable A (2026-11-13). The root-cause
analysis in that document still stands; this records what has since been
built, tested, and left undone.

**Branch:** `dev/team18-central-task-queue` (uncommitted)
**Tests:** 482 passed, 4 skipped
**Deployed:** nothing

---

## Summary

| Defect | Root cause | Fix written | Tested | Merged | Deployed | QA accepted | Status |
|---|---|---|---|---|---|---|---|
| **F-01** false green | yes | yes (`6d41b8a`) | 3 tests | no | no | no | fix complete, unmerged |
| **F-02 / F-11** event window | yes | yes (`6d41b8a`) | 2 tests | no | no | no | fix complete, Rule B unconfirmed |
| **F-10** feed health | yes | **yes, new** | 20 tests | no | no | no | **integrated into the new pipeline only** |
| **F-12** row alignment | yes | **yes, new** | 35 tests | no | no | no | **fixed in the new pipeline only** |
| **I-01** assignment metrics | yes — not a defect | n/a | n/a | n/a | n/a | n/a | awaiting Suman's definition |
| **B-07** identity mapping | yes | n/a — not a code fix | n/a | n/a | no | no | unresolved; 0 of 24 confirmed |

---

## F-10 — task feed health

**What changed since 2026-11-13.** The audit recorded that both broken feeds
reported `OK UPDATE@A REF@C`, which made the fault undetectable. That is no
longer true. Read-only on 2026-11-16 at 08:15, `mywork_sheet_state` showed:

| staff | person | read_state | last_read_status | down_since |
|---|---|---|---|---|
| 122 | Abinaya | `LOADING` | `LOADING 1/3 (retried)` | 08:15 |
| 356 | Yathushan | `LOADING` | `LOADING 2/3 (retried)` | 07:56 |
| 85, 136, 325 | others | `OK` | `OK UPDATE@A REF@C RIGHT@O` | — |

The signal now exists upstream. The work was therefore not "build detection"
but "consume a signal that already exists" — a materially smaller job than
Deliverable A estimated.

**What was built.** `04_Build/collector/feed_health.py`:

* three states — `OK`, `SOURCE_UNAVAILABLE`, `SOURCE_UNKNOWN`;
* `LOADING`, `ERROR`, `DOWN`, `DENIED`, `FAILED` and a rejected feed key all
  mean unavailable;
* a feed reporting `OK` whose last good read is older than a threshold is
  also unavailable — the silent-staleness case the monitor does not flag;
* an unrecognised state and a person the monitor has never seen are
  `SOURCE_UNKNOWN`, never `OK`;
* `blocks_green()` gates both checkpoints, so no green verdict can be issued
  behind a bad feed;
* the upstream message is preserved verbatim as evidence;
* `down_since` and `observed_at` are carried into the snapshot, so a report
  rebuilt after the feed recovers still shows it was down when taken;
* a snapshot with no feed block cannot retrospectively certify a feed.

**What is still open.** The fix is wired into the *new* Team 18 pipeline
only. The existing five-team sheet publisher still does not read
`mywork_sheet_state` — `extract.py` selects it, but the snapshot path that
feeds the team sheets does not. Wiring it there is a separate change to a
running production pipeline and was not made. The upstream LOADING fault
itself is still unfixed and belongs to the feed owner.

---

## F-12 — BP task reference alignment

**Root cause, located precisely.** `mcp_snapshot_queries.sql` query 2 groups
tasks by the fields the rules engine reads and keeps `count(*)` per group.
`post_id` is aggregated away. After that point nothing ties a status, a note
and a proof link to a task except the position of its row.

**What was built.**

* `04_Build/collector/task_grain_queries.sql` — a task-grain capture, one row
  per task, carrying `BP-<post_id>`, with the F-02/F-11 cutoff bound
  retained.
* `04_Build/collector/task_identity.py` — `TaskRecord` with identity
  enforced in `__post_init__` (a `bp_ref` contradicting its `post_id` is
  refused), plus duplicate detection, missing-reference detection, and
  update-alignment checks that catch an update attached to a task belonging
  to somebody else (`FOREIGN_UPDATE`) or to no task in scope
  (`ORPHAN_UPDATE`).
* `parse_ref` raises rather than returning a sentinel, so a task whose
  identity cannot be read stops instead of travelling as id 0.
* `index_by_ref` refuses to build an index over duplicate references rather
  than letting one task overwrite another.
* Every row on every one of the eight sheet tabs carries its BP id.

**Regression cover for the specific symptom:** reordering the input,
inserting a row, and dropping a task out of scope are each asserted not to
change any other task's result.

**What is still open.** Same boundary as F-10: the existing grouped pipeline
is untouched. The upstream My Work integration was not modified — if the
IMPORTDATA sheet itself needs a stable id column, that is a change to a
production artefact and needs approval.

---

## F-01 and F-02 / F-11 — integrated, not re-done

Commit `6d41b8a` is preserved unchanged and is the parent of this branch.
Both fixes are present in the working tree and all 8 of their tests still
pass inside the 482.

The event bound remains **Rule B** — "at or before the 15:00 cutoff" — and
is recorded as a *development candidate* in
`config/team18_pilot.json.event_cutoff_rule`, not as approved policy. Rule A
would filter to the work date alone and would drop carried-forward claims.
Switching is a one-line change.

The new EOD check adds what the brief asked for on top: updates made on the
work date are distinguished from carried-forward ones, the age of each
event is shown in days, and an update after the cutoff is flagged `late`
rather than silently included.

---

## I-01 — confirmed not a defect

Deliverable A established that the two assignment views are both correct and
answer different questions. Nothing in this build changes that. What is
missing is an approved definition of "has an assignment", which is Suman's
(Q6). The new 09:00 check carries the undecided rule explicitly in
`AssignmentPolicy` rather than burying an assumption: the default records a
member with no task and escalates nothing.

---

## B-07 — unresolved, and now enforced

Re-checked read-only on 2026-11-16: all **24 rows** of
`staging_ai.ph_holder_staff_map` still have `confirmed_at IS NULL` and
`confirmed_by IS NULL`. No mapping has been signed off.

This build does not work around it. It enforces it:

* `config/team18_pilot.json` records `mapping_confirmed: false` for all five
  members, with each one's match basis;
* `resolve_publisher` denies every publisher that lacks both an identity and
  a recorded approval — which is all three today;
* a `candidate_staff_id` never authorises anything, so Satheesvaran 153
  cannot publish as "Sathees" on a name match;
* `publish_task.py --check-auth` exits 3 and prints each blocker.

---

## What this session did not fix

| | Why |
|---|---|
| The live five-team pipeline's blindness to feed health | changing a running production pipeline needs approval |
| The upstream `mywork_sheet_state` LOADING fault | belongs to the feed owner |
| Row identity in the employees' own My Work sheets | a production artefact |
| B-07 | a human sign-off, not code |
| I-01 | a definition, not code |
| The missing `Yarl_PH_EOD_Sheets` task | re-registering a publishing job is a decision |
