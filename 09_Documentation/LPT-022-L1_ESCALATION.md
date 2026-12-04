# Escalation: LPT-022-L1 closes KIND:GENERAL every morning

**For:** the `dbhub_mcp` database owner / DBA
**Raised:** 2026-12-04
**Patches to deploy:** `09_Documentation/LPT-022-L1_OWNER_PATCH.sql`
**Applier (no psql needed):** `automation/apply_lpt022_owner_patch.py`

Staff are identified by `staff_id` here, not by name, per `CLAUDE.md`.

## What is happening

Every morning the 05:40 self-test `LPT-022-L1` fails with
`SENT mirrors=0`, closes `send_permit` scope `KIND:GENERAL`, and stops
task delivery for every GENERAL team until someone runs the full
281-test bank. The same test passes when run later the same day.

**The test is correct.** A supervisor approval mirror really is not being
created in the morning.

## Root cause

`fn_lpt_case` inserts the member task, then counts the reviewer mirror:

```sql
SELECT count(*) FROM person_board_post m
 WHERE m.source_ref ~ ('^LEADREV:(.*,)?'||v_id||'(,|$)')
```

`fn_person_board_content_gate` creates that mirror two ways:

* an open `APPROVE for <member>:` batch row exists for that reviewer
  today -> **UPDATE** it, appending the new post id;
* none exists, which is the case for the **first task of the day** ->
  **INSERT** a fresh `LEADREV:<post id>` row.

Both write a `source_ref` the count matches, and the count has no
`closed_at` filter, so both should answer 1.

The fresh row is a new **open TASK row belonging to the reviewer**, so it
meets `trg_board_post_staff_guard`. BEFORE INSERT triggers fire in
**alphabetical order**, and `trg_board_post_staff_guard` sorts after
`trg_board_post_content_gate` - so it runs on the mirror the gate has
just made. When that reviewer already holds `board_open_task_cap` open
TASK/URGENT items it moves the row to `person_board_hold` and
**`RETURN NULL`**; its own comment says *"the insert reports 0 rows"*. It
is the only one of the seven BEFORE INSERT triggers on this table that
contains `RETURN NULL`.

An UPDATE never meets a BEFORE INSERT trigger. That is the whole
05:40-fails / 12:28-passes pattern.

## Evidence

Measured on the live database 2026-12-04, every case inside a transaction
that was rolled back; `person_board_post` held 25134 rows before and
after:

| case | path | cap guard | result |
|---|---|---|---|
| batch row present | UPDATE | active | `SENT mirrors=1` PASS |
| no batch row | fresh INSERT | active | `SENT mirrors=0` **FAIL** |
| no batch row | fresh INSERT | mirror exempt | `SENT mirrors=1` PASS |

`board_open_task_cap` = 25. Three reviewers sit at exactly 25.

**This is not only a test problem.** `person_board_hold` holds **23 real
LEADREV rows** - supervisor approval lines no lead ever saw:

| reviewer staff_id | swallowed | period | held_reason |
|---|---|---|---|
| 136 | 17 | 2026-11-25 .. 2026-12-04 | `29 open TASK/URGENT items >= cap 25` |
| 24 | 5 | 2026-12-03 | `25 open TASK/URGENT items >= cap 25` |
| 139 | 1 | 2026-12-03 | `25 open TASK/URGENT items >= cap 25` |

Those rows are **not** released by either patch. Releasing them is a
business decision about real approval lines and belongs to whoever owns
those boards.

## The patches

Both go through `staging_ai.fn_mywork_patch_function`, the deployment
path this database already uses (46 patches recorded in
`staging_ai.mywork_ladder_patch`). It returns `ALREADY` when the change
is present, so re-running is safe, and raises `MYWORK_PATCH_DRIFT`
unless its anchor appears exactly once. **Both anchors verified at
exactly 1 occurrence on 2026-12-04.**

### Patch 1 - `LPT-022-L1-MIRROR-CAP-EXEMPT` (the fix)

One extra conjunct in `trg_board_post_staff_guard()` (1.6 KB), so the cap
does not apply to a `LEADREV:` row. Resulting condition:

```sql
IF TG_OP = 'INSERT' AND NEW.closed_at IS NULL
   AND NEW.priority IN ('TASK','URGENT') AND v_cap IS NOT NULL
   AND COALESCE(NEW.source_ref,'') NOT LIKE 'LEADREV:%'
   AND coalesce(current_setting('staging_ai.board_release', true),'') <> 'on' THEN
```

**Why this is not a weakening.** The cap exists to stop flooding a person
with *work*. A LEADREV row is an approval line, and it is already bounded
by design: at most one per reviewer, member and day, because every later
task UPDATEs that same row (`lead_review_batch_max` 20 caps how many
tasks one line carries). The **UPDATE path already ignores the cap
entirely**, so the two paths merely disagreed with each other - and that
disagreement is the bug. After the patch the cap still applies to every
real member task, unchanged.

### Patch 2 - `LPT-PARTF-SCOPED-RUNNER` (secondary)

PART F of the gate lets a `SELFTEST FAIL%` permit be bypassed while a
self-test runs, but names only `fn_leader_promise_run`:

```
AND v_stack ~ 'function (staging_ai\.)?fn_leader_promise_run\('
```

`fn_lpt_run_scope` sets `staging_ai.lpt_running` too but is not named, so
a scoped re-run of `KIND:GENERAL` is held by the very closure it is
trying to clear. The patch adds it as a second recognised caller. The
exemption still requires `lpt_running = 'on'` **and** a
`SELFTEST FAIL%` reason.

## Why patch 2 matters more than it looks

**There is currently no way to recover `KIND:GENERAL` without closing
`JOB:NLED_LISTING_PACK`.** There is no single-test runner; the only two
routes are:

* `fn_leader_promise_run()` - the full 281-test bank. SECURITY DEFINER,
  owned by `dbhub_mcp`, a **superuser**, so the `LPT-NLP-*` failures are
  genuine, not permission artefacts. It closes
  `JOB:NLED_LISTING_PACK` on every run, and it `TRUNCATE`s
  `staging_ai.listing_sku_index` under ACCESS EXCLUSIVE for minutes.
* `fn_lpt_run_scope()` - blocked by PART F, i.e. by patch 2.

So until patch 2 is deployed, every recovery of `KIND:GENERAL` costs an
NLED closure.

## Deploy

As `dbhub_mcp` (or `postgres`). `psql` is not installed on the
operations PC, so either run the SQL file directly or use:

```
python automation/apply_lpt022_owner_patch.py --dsn-file <file>           # check only
python automation/apply_lpt022_owner_patch.py --dsn-file <file> --apply
```

The DSN is read from a file, never an argument, and is never printed.
The check mode changes nothing and reports the role, both owners, and
whether each anchor is still unique.

## Verify

```
python 06_QA/verify_leadrev_mirror_paths.py     # exit 1 before, 0 after patch 1
python 06_QA/check_kind_general.py              # permit state + the test's own row
```

```sql
SELECT patch_key, applied_at, undone_at FROM staging_ai.mywork_ladder_patch
 WHERE patch_key IN ('LPT-022-L1-MIRROR-CAP-EXEMPT','LPT-PARTF-SCOPED-RUNNER');
```

## Rollback

Both patches are independently reversible by calling
`fn_mywork_patch_function` with the anchor and replacement swapped, then
setting `undone_at`. Exact statements are at the foot of
`LPT-022-L1_OWNER_PATCH.sql`.

## Who can do this

`pg_has_role`, measured 2026-12-04: `ops_admin`, `mcp_dbhub` and
`apirame_ro` can none of them act as `dbhub_mcp`, which owns both target
functions and is a superuser. No credential this project holds can
deploy these patches, and none was searched for.
