# Department EOD Validation — a read-only module for `digitweb-eod`

Status 2026-12-08: **built and tested here, not integrated and not deployed.**
Three things outside this repository are owed before it can show a single real
figure. They are listed under *What is owed* and none of them is a code change.

## What it is

Five tabs added to Tamilselvan's Django application at `eod.ledsone.co.uk`:
Department Overview, PH / Utharsika, Amazon AH, eBay, Graphic Designing. They
read the daily task-board alignment snapshot that an existing collector
already produces and report it with claim, proof and verification kept apart.

It **stores nothing**. No model, no migration, no table, no content type, no
permission row — so `manage.py migrate` has nothing to do for it, and there is
no state it can corrupt. That is the reason the design looks thin: the numbers
already exist, and a second collector was out of scope.

Where the code is:

| What | Where |
|---|---|
| The app, as it drops into the host | `04_Build/department_eod/` |
| Semantics — what a column means | `04_Build/department_eod/alignment.py` |
| Department registry and the SQL | `04_Build/department_eod/contracts.py` |
| Who may see what (default deny) | `04_Build/department_eod/access.py` |
| Read-only DB access | `04_Build/department_eod/source.py` |
| Access file template | `config/department_eod_access.example.json` |
| Tests (184) | `06_QA/tests/test_department_eod_*.py` |
| Host code copies the tests run against | `06_QA/tests/django_host/` |

## The data contract

One source, read with bound parameters only:

```
order_management_copy  →  staging_ai.eod_task_alignment_daily
                          (defined by staging_ai.v_eod_task_alignment)
```

Columns, and what they actually mean — read off the view definition on
2026-12-08, not inferred from the names:

| Column | Shown as | Means |
|---|---|---|
| `tasks_allocated` | Open backlog | Items **still open** that day, plus any closed that day with proof. **Not** work newly assigned. |
| `not_updated` | Not updated | An open item with **no board event that day** by the ~15:10 snapshot. Not "never touched". |
| `due_today_not_updated` | Overdue & untouched | Of those, already past the due date. |
| `completed_with_proof` | Proof recorded | A proof event was logged. **Not** that anyone opened it. |
| `done_no_proof` | No proof | Claimed finished, no proof event. |
| `progressed`, `blocked` | In progress, Blocked | From that day's latest event per item. |

Two warnings that are in the code as comments and on the page as a footnote:

* **The columns are not additive.** `completed_with_proof`, `done_no_proof`
  and `blocked` are not restricted to the countable set `tasks_allocated`
  counts, so they can exceed it. No percentage is computed anywhere, and none
  should be derived from these figures.
* The source already works in **Asia/Colombo** and already excludes the
  EOD-reminder bot rows (`source_ref NOT LIKE 'EOD-MISS:%'`,
  `priority IN ('TASK','URGENT')`). The module must not undo either. The host
  app is `TIME_ZONE = 'UTC'`, 5h30m away, so the business timezone is named in
  `service.BUSINESS_TZ` and never inherited from the host's clock.

### What is deliberately never a number

| Column | Always reads | Because |
|---|---|---|
| Assigned today | `NOT VERIFIED` | The source records the open backlog, not assignment dates. |
| Evidence verified | `NOT INSPECTED` | No one has opened the proof links. A link is not evidence until inspected. |
| EOD submitted | `NOT VERIFIED` | This source records board events, not EOD filings; it cannot tell a missing filing from one it never sees. |
| Validation | `NOT VERIFIED` | **All 113 BLOS keys under `department = 'eod engine'` are `status = 'proposed'` with `management_approval = NULL`.** There is no approved threshold to judge against. |

Each cell carries its reason in a `title`, so the page explains itself.

## Department mapping — provisional, not confirmed

| Tab | Source `department` | State |
|---|---|---|
| PH / Utharsika | `Portfolio Holders` + roster 85/122/136/325/356 | `PROVISIONAL` |
| Amazon AH | `Amazon` (5 staff) | `PROVISIONAL` |
| eBay | `EBay` (9 staff) | `PROVISIONAL` |
| Graphic Designing | `Design team` (5 staff) | `PROVISIONAL` |

Nothing ships as `CONFIRMED`, and a test enforces that: confirming a mapping
is an approval, not an engineering act. Each tab states what would resolve it.

`PH / Utharsika` is a **team, not a department**, so it is the one tab
narrowed by roster as well: all five of Utharsika's people sit under
`Portfolio Holders` alongside 19 others. The roster is team 18's
`expected_staff_ids` from `config/teams.json`, a **2026-11-09 capture** from
`ph_dashboard.ph_allocation_team` — not a live read — and all five ids were
resolved against the source on 2026-12-08 (22–25 days of rows each). The page
shows that provenance, because a roster captured a month ago is a different
claim from one read live.

A roster id with no row for the day is named on the page as **absent**, not
rendered as a row of zeros: on 2026-12-07 four of the five had a row, and a
table of four people with no caveat invites the reader to think four is the
team.

## Integration into `digitweb-eod` — three edits, no migration

The host's own `apps/dashboard/README.md` documents this as the way a section
is added, and these are the same three edits:

1. Copy `04_Build/department_eod/` to `apps/department_eod/` on a branch of
   `digitweb-eod`.
2. `Django_ROI_App/settings.py` — add `'apps.department_eod'` to
   `INSTALLED_APPS`.
3. `Django_ROI_App/urls.py` — add
   `path('department-eod/', include('apps.department_eod.urls')),`
4. `apps/dashboard/templates/dashboard/_nav.html` — add, matching the entries
   beside it:
   ```
   <a href="{% url 'department_eod:index' %}" class="{% if section == 'department_eod' %}active{% endif %}">
       <svg><use href="#icon-report"></use></svg> Department EOD
   </a>
   ```

Then `config/department_eod_access.json` on the server, from the template.

**No `manage.py migrate` step.** The app declares no model. This matters more
than it looks: the host's pending migrations are a separate, unapproved
problem (see below), and this module neither depends on them nor adds to them.

Rollback is the reverse of the three edits — remove the `INSTALLED_APPS` entry,
the `include()` and the nav line. Nothing in the database changes either way,
so there is nothing to restore.

## What is owed (none of it is code)

1. **The connection file**, outside the repository:
   `~/.eod_secrets/department_eod_dsn.json`, `{"dsn": "postgresql://..."}`
   (override the path with `DEPARTMENT_EOD_DSN_FILE`). The session is opened
   `READ ONLY` at the server and every statement is screened before it is
   sent. **Use the `apirame_ro` credential, not the `eod` one** — see below.
   Until this file exists every read returns `DB_UNAVAILABLE` and every tab
   renders that reason instead of figures.
2. **Lead confirmation of the three provisional mappings**, and the staff_id
   list for Utharsika's team so the PH tab can select by roster.

### Which role to connect as — and no `GRANT` is needed

Re-checked 2026-12-08, after the first draft of this document claimed a
`GRANT` was owed. **It is not.** Seventeen login-capable roles already hold
`USAGE` on `staging_ai` and `SELECT` on `staging_ai.eod_task_alignment_daily`.
The module reads its DSN from a file outside the repository precisely so the
role is a deployment choice, not a code one, so the correct answer is to
connect as a role that already has the access rather than to widen another.

| Role | Reads the alignment table | Writable tables | Use it? |
|---|---|---|---|
| `apirame_ro` | yes | 1 (`INSERT` only, see below) | **yes** |
| `common` | yes | 1 (same) | member of `pg_read_all_data`, broader than needed |
| `bavan_ro` | yes | 12 | no |
| `sync_ro` | yes | **1241** | **no** — see the warning |
| `eod` | **no** | 1 (same) | no |

* **`apirame_ro` is the one to use.** Named for this work, login-capable, and
  of the 1241 tables in `staging_ai` it can write to exactly one.
* That one table is `staging_ai.amazon_pregate_requeue_log`, `INSERT` only,
  and the grant is to **PUBLIC** — every role in the cluster has it, `eod`
  included. It is irrelevant here twice over: the module's session is opened
  `READ ONLY` at the server, and `readonly.assert_read_only` refuses an
  `INSERT` before it reaches a cursor.
* **`sync_ro` is not read-only despite its name** — it can write all 1241
  `staging_ai` tables. Do not reach for it because of the suffix.
* **The `eod` role cannot be used, and giving it access would be the wrong
  fix.** It has no `USAGE` on `staging_ai`, so even the object-level `SELECT`
  it holds on four `staging_ai` objects
  (`amazon_pregate_requeue_log`, `nelliyadi_codify_map`, `v_job_permit_held`,
  `v_nelliyadi_codify`) is dead: without schema `USAGE` those grants cannot be
  exercised. Separately, `eod` connects to database `ROI`, which holds **no**
  `staging_ai` schema and has no `dblink` or `postgres_fdw` extension and no
  foreign server — so the alignment data is not reachable from the host app's
  own database at all, at any privilege level. That is the reason this module
  opens its own connection instead of using Django's `default` alias.

Separately, and **not** a dependency of this module: the host's permission
table is empty for all six deployed app labels, so every
`@signed_in('<label>.<codename>')` denies everyone but the shared `admin`
superuser. That is why this module checks **no** permission by default and
gates on sign-in plus its own access file. The day a permission exists and is
approved, naming it under `"permission"` in the access file enforces it with
no code change.

## The PH Workspace

`/department-eod/ph/` is the operational surface: all five PH teams, five
workflow tabs, and the one place a task is created.

### Tabs are a URL, not a client-side toggle

`?team=<slug>&tab=<key>` selects the panel and the **server renders that one
alone**. A tab is therefore linkable, survives a refresh, works with
JavaScript off, and cannot stack five sections down the page. A client-side
strip gives up all four the moment someone shares a link to "the 15:00 tab".

| Tab | Key | Shows |
|---|---|---|
| Today's Assignments | `assignments` | assigned / in scope / claimed done per employee |
| 09:00 Assignment QA | `qa0900` | assignment quality at the 09:00 reading |
| Escalation History | `escalations` | read-only; nothing is created or sent here |
| EOD Summary | `summary` | employee-wise submission, Sheet and board counts kept apart |
| 15:00 EOD Validation | `validation` | submission against the approved deadline, on evidence |

### Only Team 18 has a workbook

`ph_teams` reads `config/teams.json`; `sheet_registry` says which groups have
a verified spreadsheet id. Teams 19, 20, 22 and 23 show their real rosters
(6, 4, 3 and 5 people) and **no figures at all** — `NOT CONFIGURED`, not
zero, and never Team 18's numbers under another team's name. There is no
fallback id, because the only one available to fall back on is another
team's, and a task appended to the wrong team's queue is a cross-team write
no reader would catch.

### Add Task

Nothing in the form is invented:

| What | Where it comes from |
|---|---|
| the twelve columns | `collector.queue_validation.REQUIRED` |
| the eight priority labels | `collector.queue_rules.PRIORITY_VALUES` |
| the three objectives | `collector.task_delivery.VALID_OBJECTIVES` |
| every verdict | `collector.queue_rules.check` |
| the 80-character minimum | `collector.queue_rules.MIN_DETAIL_CHARS` |

A test re-derives the priority ladder from the publisher module itself, so
the form and the 17:45 publisher cannot drift. A label outside
`PRIORITY_MAP` publishes as `TASK`, silently demoting an URGENT task.

**The rules are imported lazily and never copied.** The vendored host does
not ship `collector`, so a module-scope import breaks `manage.py check`
there — which takes the whole site down, not just this feature. Vendoring
the columns and thresholds into `task_form` would make it work everywhere
and would be the worst thing in the repository: two copies of one rule set
in two repositories, with no test able to compare them. Where the rules
cannot be imported, task creation is **unavailable and says so**. A form
judged by a copy would accept tasks the publisher then refuses at
submission, closing them the same instant with `QUALITY_HOLD` — the employee
never sees the task and nothing fails loudly. That is how BP-294275 was lost.

`Instructions`, `Deliverable` and `Acceptance Criteria` are **parts of one
total**, not three fields with a minimum each: `composed_detail()` joins
them and the gate measures the result. The page counts what the gate counts
as you type, once, under the last of the three. No per-field minimum is
enforced, because none has been approved.

### Saving is not publishing

`sheet_writer.append_task` writes a queue row and nothing else. It issues no
Task ID and no BP reference, and never touches PostgreSQL — the board
belongs to the existing publisher, and a direct write would bypass the
idempotency key, the gates and the audit trail at once.

| State | Meaning |
|---|---|
| `DRY_RUN` | validated, nothing written — **the default** |
| `SAVED_TO_SHEET` | appended **and read back** |
| `DUPLICATE` | this idempotency key already saved a row; the original is named |
| `REFUSED` | the publisher's rules reject it, or the target is unconfigured |
| `FAILED` | written but the readback did not match |

`commit` **and** an explicit confirmation are both required before Google is
touched. An HTTP 200 is not evidence: the row is read back and compared
before anything reports `SAVED_TO_SHEET`. Every attempt, including every
refusal, is appended to `~/.eod_secrets/department_eod_writes.jsonl`, which
stores no spreadsheet id.

Values are written **by header**, never by position, and a sheet missing any
of the twelve columns is refused rather than filled — writing by position
into a sheet whose columns differ puts values under the wrong headers.
`Task ID`, `BP Ref`, `Sync Status` and `Current Status` are publisher-owned
and refused on input.

### Authorization

Creating a task needs scope `ALL` or `DEPARTMENT`, checked **server-side**;
the button is hidden for anyone else and the POST is refused with 403. The
access model has **no per-team granularity** today: a DEPARTMENT-scoped lead
who can see PH can write to any of the five teams. That is a real limitation,
stated here rather than papered over with a check that does not exist.

> `Scope`'s attribute is `kind`, not `scope`. Reading the wrong one returns
> `None`, which is in no list, so every user silently loses the button while
> the page renders perfectly. That shipped once and was found by rendering
> the form, not by reading the code.

## Testing

```
python -m pytest 06_QA/tests/test_department_eod_ -q      # this module, 184 tests
python -m pytest 06_QA/tests -q                           # whole suite
```

The Django layer is tested for real against Django 6.0.2 — the host's version
— using copies of the host's own `signed_in` and `page_context` in
`06_QA/tests/django_host/`. `test_department_eod_host_parity.py` compares
those copies against a `digitweb-eod` checkout and fails if the host has
changed; with no checkout present it **skips with a reason**, because a skip is
not a pass.

Not tested: a read against the live database. The grant above does not exist,
so it has never run, and no part of this module has ever opened the production
database.
