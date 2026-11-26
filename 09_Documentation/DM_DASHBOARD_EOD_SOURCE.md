# Source D — the DM Dashboard EOD report

Digital Marketing employees do not file their EOD on a My Work sheet. They
file it in the DM Dashboard, whose database is a **separate server**. This
document records what that source actually is, verified by read-only
connection on **2026-11-25**, and how the validation uses it.

**§3b and the corrections dated 2026-11-26** were read that day from live
`information_schema` / `pg_constraint` against `order_management_copy`, and
from `Get-ScheduledTask`. `dm_dashboard` itself was **not** re-read on
2026-11-26 — it has no MCP bridge and its only credential is the one awaiting
rotation (§11 item 1) — so everything about the `eod` schema still carries its
2026-11-25 date.

No credential, password, spreadsheet id or employee content appears here.

---

## 1. Why a fourth source was needed

| Candidate | Why it does not answer "what did this employee say they did today" |
|---|---|
| `registry.dm_eod_reports` (order_management_copy) | **Name, date and status only.** `registry.data_location` row 84: *"the report text is NOT copied (by design)"*. |
| `registry.eod_task_log` | Has tier, hours and evidence columns, but its **last Digital Marketing row is 30 October 2026**. Stale for any November validation. |
| `staging_ai.eod_deadline_result` | This is the **My Work** EOD system. It measures sheet activity, not a Dashboard submission — see §6. |

So the report body exists only at the source.

## 2. Connection — verified, not assumed

* Database `dm_dashboard`, PostgreSQL **16.15**, port 5432, on its own host.
* Role **`dev_reader`**. Read-only was **checked, not inferred from the name**:
  192 SELECT grants; `rolsuper`, `rolcreatedb`, `rolcreaterole`,
  `rolbypassrls` all false; no `CREATE` on the database; its only UPDATE is
  `pg_catalog.pg_settings` granted to `PUBLIC`, a PostgreSQL default.
* `sslmode=require` works (TLSv1.3). The stored URL carries **no** sslmode,
  so a default connect silently lands on `prefer` — the reader passes
  `require` explicitly.
* USAGE on schemas `eod` and `public` only. The other nine schemas are
  denied, and `public.users` / `public.access_grants` refuse SELECT.
* Every session is opened `readonly=True`.

**The stored URL is not parseable as a URL.** The password contains `@`,
`#`, `$`, `&` and `!` un-encoded, so libpq resolves the host as
`…@<host>` and fails with *"could not translate host name"*. Any consumer
treating the value as a DSN string will break. `dm_dashboard_eod.load_params`
matches greedily to the **last** `@` and passes keyword parameters.
Percent-encode it, or store key/value fields, at the next rotation.

## 3. Schema — `eod` is a schema, not a table

### `eod.daily_reports`
`id` PK · `member_name` FK → `eod.members` · `staff_key` · `report_date` ·
`status` **CHECK IN ('submitted','leave')** · **`content` TEXT NOT NULL** ·
`word_count` · `content_hash` · `source` **CHECK IN ('dashboard',
'admin_on_behalf','github_import')** · `submitted_by` · `github_path` ·
`github_sha` · **`created_at` — the real submission timestamp** ·
`updated_at`
**UNIQUE (member_name, report_date)** — one report per person per day is
enforced at source, so no de-duplication is needed downstream.

### `eod.members`
`member_name` PK · `staff_key` UNIQUE · `display_name` · `team`
(`ads` = Google Ads, `seo` = SEO) · `active` · `first_report_date` ·
`last_report_date`

### `eod.report_versions`
`report_id` FK · `status` · `content` · `changed_by` · `changed_at` ·
`reason` — the edit history. Barely used in practice, but it exists, so an
edited report is detectable.

### `eod.import_runs`
Batch log for `source='github_import'`, with a `problems` jsonb.

**There is no task table.** Task descriptions, per-task durations, tiers,
the employee's own reported total and the evidence links are all inside
`content` and are therefore **parsed, never read from a column**.
`EodReport` keeps stored columns and parsed values as separate attributes so
no caller can confuse the two.

**Which of those columns the code actually binds.** The schema above is what
the source holds; this is what is read, so the list cannot be mistaken for an
integration it is not:

| Object | Bound by | Columns in the query |
|---|---|---|
| `eod.daily_reports` | `Q_REPORT` | `id`, `member_name`, `staff_key`, `report_date`, `status`, `content`, `word_count`, `content_hash`, `source`, `submitted_by`, `created_at`, `updated_at` |
| `eod.daily_reports` | `submission_times` | `report_date`, `created_at`, `status` |
| `eod.members` | `Q_MEMBER`, `Q_MEMBERS_ACTIVE` | `member_name`, `staff_key`, `display_name`, `team`, `active`, `first_report_date`, `last_report_date` |
| `eod.report_versions` | `Q_VERSIONS` | **`report_id` only, and only as `count(*)`.** `status`, `content`, `changed_by`, `changed_at` and `reason` are documented above and bound by nothing. So an edited report is **detectable** — the count is non-zero — and the edit itself is **not readable** by any current code |
| `eod.import_runs` | nothing | documented only |
| `github_path`, `github_sha` | nothing | documented only |

## 3b. The assignment side — `order_management_copy`

Source D answers *what the employee said they did*. It cannot answer *what
they were given*, and must never be asked to: `CONTRIBUTES_ASSIGNED_COUNT` is
`False` (§5). The assignment side is a different database on a different
server, and these are its fields. Column names, types, nullability and keys
were read from live `information_schema.columns` and `pg_constraint` on
**2026-11-26**, read-only.

| Object | Columns the DM queries bind | Keys |
|---|---|---|
| `staging_ai.person_board_post` — **the only assignment authority** | `post_id` bigint · `staff_id` int · `priority` · `text` · `detail` · `due_on` date · `created_at` timestamptz · `created_by` · `closed_at` · `close_note` · `author_llm` · `owner_bot` · `source_ref`. Also present and unbound: `capture_field`, `value_gbp_week`, `result_gbp_week`, `value_kind`, `objective`, `objective_how` — 19 columns in all | PK `(post_id)`. **No foreign key to staff**: `staff_id` matches `v_staff_directory.staff_id` by convention only |
| `staging_ai.task_gate_log` — the gate verdict | `post_id` bigint · `verdict` · `rule` · `reason` · `decided_at`. Also present: `staff_id`, `bot`, `author_llm`, `created_by`, `source_ref` | PK `(post_id)` — **one row per post.** The `DISTINCT ON (post_id) … ORDER BY decided_at DESC` in the queries is therefore defensive, not required |
| `staging_ai.person_sheet_position` — delivery corroboration (§7b) | `staff_id` int · `week_start` date · `item_id` text · `pos` int · `first_shown_at` timestamptz — 5 columns | PK `(staff_id, week_start, item_id)` |
| `staging_ai.completion_review` — the only proof verdict (§9) | `item_id` · `item_text` · `claimed_at` · `claim_action` · `proof_present` · `proof_is_link` · `proof_matches_task` · `proof_reachable` · `on_time` · `score` int · `verdict`. 29 columns in all; the rest, including `human_verdict` and `result_verdict`, are unbound | PK `(review_id)`, UNIQUE `(staff_id, item_id, claimed_at)` |
| `staging_ai.v_staff_directory` — identity | `staff_id` int · `name` · `department` · `team`. Also present: `designation`, `staff_type`, `staff_level`, `joined_date` (**text**, not a date) | a **VIEW**: no PK, no constraints, every column nullable |

**The join is a constructed string, not a key.** Nothing in
`person_board_post` carries an `item_id`. `person_sheet_position`,
`completion_review` and `person_board_event` all identify a task as
`'BP-' || post_id::text`, and every DM query joins on exactly that:

```sql
LEFT JOIN staging_ai.person_sheet_position sp
       ON sp.staff_id = p.staff_id
      AND sp.item_id  = 'BP-' || p.post_id::text
```

Two consequences worth stating. A `BP-` prefix typo produces **zero rows, not
an error** — there is no constraint to violate — so a delivery check that
silently matched nothing would look identical to a task that was never
delivered. And because `person_sheet_position` is keyed on `week_start` too,
one post can hold several position rows across weeks; the queries take the row
for the employee and the ref without pinning the week, which is right for
"did this ever render" and wrong for "which week did it render in".

**Who reads what, and what nothing reads.** Listing an object is not evidence
that the runtime opens it:

| Object | Read by |
|---|---|
| `person_board_post`, `task_gate_log`, `person_sheet_position` | `collector.live_team18` (`POSTS_IN_SCOPE_SQL`, `POSTS_CREATED_SQL`) via `run_dm_checkpoint.py`; `run_dm_eod_validation.Q_TASKS` |
| `completion_review` | **`run_dm_eod_validation.Q_REVIEWS` only.** `run_dm_checkpoint.py`, the runner that publishes the tabs, does not read it — so **no published tab carries a `completion_review` verdict** |
| `v_staff_directory` | **`run_dm_eod_validation.Q_DIRECTORY` only**, one staff id at a time. `collector.dm_roster` does **not** query it at runtime; it reads the reviewed snapshot in `config/dm_pilot.json`, taken read-only on 2026-11-23 and still matching live (16 rows for `department = 'Digital Marketing'`, re-counted 2026-11-26) |
| `staging_ai.person_board_event` | **nothing in the DM path.** `collector.extract` reads it on the PH side; `collector.dm_escalation` only names it in a refusal message |
| `registry.dm_eod_reports` | **nothing** — see §1 for why it cannot substitute |

**Access is not symmetric with `dm_dashboard`.** Source D has a verified
read-only role (`dev_reader`, §2). This side does **not**: the configured
credential is the `postgres` one changed server-side on 2026-11-18, and
`postgres` / `ops_admin` / `ph_pgsql` are refused by name by
`collector.ph_reader.FORBIDDEN_USERS`. The schema above was read through the
hosted Database MCP bridge as `mcp_dbhub`, which holds **INSERT / UPDATE /
DELETE / TRUNCATE** as well as SELECT — read-only by discipline, not by grant.
It is not a substitute for the least-privilege role, and it must never appear
in a scheduled job. `CONTRACT.md` §3.7 and open item **DM-1** carry this.

## 4. The report format, and two traps in it

The body is Markdown: a table headed `# | Task | Time | Tier`, then
`**Total time:** Xh YYm`, then a flat `## Evidence` list.

1. **Rows carry five cells against a four-column header**, because the tier
   is written `C | Operational Necessity`. A parser that trusts the header
   count loses either the duration or the tier description. The parser
   handles both the 5-cell and the inline `C — Operational Necessity`
   shapes, and **warns** on the mismatch rather than resolving it quietly.
2. **Evidence is a flat list, not a per-task column.** Proof cannot be
   attributed to an individual task without a heuristic, and none is
   invented. `missing_evidence` is a count, never an attribution.

An unreadable duration returns `None`, never `0` — a zero would shrink the
calculated total and make an inconsistent report look consistent.
`totals_agree` returns `None` when no total was stated, because "cannot be
checked" is not "disagrees".

Content is clean UTF-8 (em and en dashes present). A `?` in terminal output
is a console encoding artefact, not corrupt data.

## 5. Source class — a claim, never an assignment

Source D sits in the same class as source C (`PH_DAILY_REGISTER`) in
`collector.source_reconcile`: **work an employee says they did.**
`CONTRIBUTES_ASSIGNED_COUNT` is `False`, and a test fails if that flips.
The only assignment authority remains source A,
`staging_ai.person_board_post`. The DM Dashboard must never raise an
assigned-task count.

Matching an EOD line to an assigned task is **identifier-based only** — a
shared SKU token or URL path. Wording similarity is not evidence that two
descriptions are the same task; unmatched items are reported as
`UNMATCHED_ASSIGNED` / `UNMATCHED_EOD_ACTIVITY` for a lead to investigate.

## 6. The separation rule, and the evidence for it

**A DM Dashboard submission is never inferred from My Work, in either
direction.**

Measured on 2026-11-24: the DM Dashboard held **10 submitted** reports and
one `leave`. For the same date `staging_ai.eod_deadline_result` rated four
of those people **MISSING** and did not evaluate six of them at all — its
`eod_text` read *"No EOD: nothing written on the My Work sheet"*, which is
true about the sheet and false about the EOD. Folding the two into one
status would have reported ten compliant people as delinquent.

So the two statuses travel as separate columns, and
`registry.data_location` row 84 says the same in its own words.

## 7. Delivery is checked, not assumed

A post counts as assigned work only when it is **not** a process notice,
**not** held by a task gate, and **not** closed in the same instant it was
created without ever rendering to the employee's sheet
(`staging_ai.person_sheet_position`).

This is not hypothetical. On 2026-11-24 and 25 one employee's board took
**131 posts**: 130 were held at insert by MD-094 and one by the MD-067 send
permit, `closed_at = created_at` on every one, and **none appeared in
`person_sheet_position`**. Counting them would have reported someone as
failing 131 tasks they were never shown. They are reported separately under
`System closed`.

Process notices (`EOD sheet deadline (MD-064)`, the Prime Bot sheet-redirect
notice) are classified by **`created_by`, a source field — never by task
wording**. An unknown creator defaults to WORK, because silently
reclassifying real work as a notice hides an assignment.

### A SQL trap worth naming
`coalesce(close_note,'')` is required. An open post has a NULL
`close_note`, and in SQL `NOT (NULL LIKE 'QUALITY_HOLD%')` is NULL, so a
filter built on the bare column **silently drops every genuinely open
task**. A first run reported 367 actionable tasks and 0 overdue for an
employee who had 9 and 8. Covered by
`test_null_close_note_does_not_drop_open_posts`.

"In scope on a work date" means the post existed by that date and had not
already been closed before it — not "created in the last N days", which
sweeps in hundreds of long-closed posts.

## 7b. `person_sheet_position` is corroboration; the sheet is proof

Verified for one employee on 2026-11-25 by reading her own My Work sheet
read-only (tab `Untitled`, header row 4, `Ref` in column C):

* All **9** tasks reported as "Tasks in scope" for 2026-11-24 were on the
  sheet. **0 missing, 0 unexplained.**
* The sheet also carried the MD-064 notice (on the sheet, not counted as
  work), **3** tasks closed before the work date (out of scope for it), and
  a `BP-MSG` UI row that is not a task. The sheet is **weekly**
  (`week_start`), so it shows more rows than any single day's scope - 14 BP
  refs against 9 in scope. That difference is expected, not a discrepancy.

**Column B "Updated" is the feed's BUILD stamp, not the employee's edit
time.** Every row read `13:43 · 25 Nov` while the newest ingested
`person_board_event` was **23 Nov 13:43 SL**. So the column-A updates
visible on a sheet (for this employee, 9 of 9 tasks: 7 DONE, 2 Blocked,
with 6 proof links and 4 notes) **cannot be dated**. They are therefore
neither credited to nor withheld from the work date, and
`Claimed done` / `Partial` / `Blocked` / `Not done` / `No update` read
`NOT VERIFIED` rather than a number. Crediting them would invent
timeliness; counting them as absent would punish a stale ingestion.

**Update, 2026-11-26: `person_board_event` ingestion has resumed.** Read
read-only today, `max(at)` is **2026-11-26 07:52:01 SL**, with events on every
day since — including **50 on 24 Nov and 114 on 25 Nov**. The paragraph above
is a correct record of 2026-11-25 and must not be read as the current state of
the table. Two things follow, and only one is good news. The ingestion gap is
closed going forward. But the finding above **stands unchanged**: column B is
still the feed's build stamp, and a now-populated event table does not
retroactively date an edit that was read off a sheet on 25 Nov. Whether these
rows can date the pilot's 24 Nov column-A updates is a question to settle
**against the rows**, not to assume either way — and since nothing in the DM
path reads the table (§3b), no published figure changes either way today.

**A known drift to expect:** one post read `CLOSED · quality 4/5` on the
sheet while `person_board_post.closed_at` was still NULL. The sheet render
and the post row can disagree, so neither alone settles completion.

## 8. No score, no PASS

CLAUDE.md: *"No score, rank or PASS is issued: management has not approved a
scoring policy."* `Decision` therefore carries **`REVIEW`** or
**`NOT VERIFIED`** with a reason, and `write_dm_eod_row.py` **refuses** a
payload containing `PASS`.

`FAIL` is unavailable for the same reason, and would be wrong anyway on a
day when the gates delivered nothing.

A source that did not answer gives `NOT VERIFIED` and draws no conclusion
about the employee — never zero work.

## 9. Evidence inspection

Proof URLs are fetched with pacing and retries. The storefront throttles
bursts, so an **HTTP 429 is `SOURCE_THROTTLED` — a source fault, reported
separately from a genuine 404.**

A reachable page showing a meta description or complete image alt text means
the attribute **exists now**. It does not show who changed it or when, and
these pages carry no revision history, so **no task is marked
`VERIFIED_COMPLETED` from a page fetch alone**. The only source with a real
proof verdict is `staging_ai.completion_review` (`proof_present`,
`proof_is_link`, `proof_matches_task`, `proof_reachable`, `verdict`).

## 10. Files

| File | What |
|---|---|
| `04_Build/collector/dm_dashboard_eod.py` | the reader, the parser, `EodReport` |
| `automation/run_dm_eod_validation.py` | per-employee validation, dry run by default |
| `automation/write_dm_eod_row.py` | writes one row to the DM workbook, then reads every cell back |
| `automation/run_dm_checkpoint.py` | the runner that publishes the tabs; reads the assignment side of §3b |
| `04_Build/collector/dm_writer.py` | the Google writer: write, hold, append, and read every written cell back |
| `04_Build/collector/history_block.py` | keeps every previous business date on the two pinned tabs |
| `06_QA/tests/test_dm_dashboard_eod.py` | parser shapes, credential handling, read-only contract |
| `06_QA/tests/test_dm_eod_validation.py` | classification, matching, the decision |
| `06_QA/tests/test_dm_history_preservation.py` | a previous business date survives today's run |
| `06_QA/tests/test_dm_append_dedupe_keys.py` | the dedupe key each append-only tab is identified by |

**DM tests on 2026-11-26.** `python -m pytest 06_QA/tests -q -k dm` →
**434 passed, 5 failed**; the 13 `test_dm_*.py` files alone → **344 passed,
5 failed**. The five failures are **pre-existing and not DM**:
`test_dm_apps_script.py` needs `09_Documentation/team18_queue_request.gs`, a
Team 18 Apps Script source that lives on the `feature/team18-*` branch and is
not in this tree. All fixtures are synthetic: no staff name, credential,
spreadsheet id or employee content is committed.

Run:

```
python automation/run_dm_eod_validation.py --member <name> --staff-id <id> --date YYYY-MM-DD
python automation/write_dm_eod_row.py --payload <json> --expect-id <workbook id>          # dry run
python automation/write_dm_eod_row.py --payload <json> --expect-id <workbook id> --live   # needs go-ahead
```

## 11. Open items

1. **The credential's password was exposed in a session transcript on
   2026-11-25 and must be rotated.** Percent-encode it at the same time.
2. **`run_dm_eod_validation.py` cannot reach `order_management_copy`
   unattended.** `dm_delivery.json` carries the `postgres` credential that
   was changed server-side on 2026-11-18. It needs a read-only role —
   `apirame_ro` or another least-privilege account. `ops_admin`, `postgres`
   and `ph_pgsql` are refused by name (`collector.ph_reader.FORBIDDEN_USERS`).
   Until then the assigned-task figures must come from the authorized
   read-only connection and be passed in as a payload.
3. **No approved pass rule**, so every result is `REVIEW` (§8).
4. **`mapping_confirmed` is false for every DM member.** The
   `member_name` → `staff_id` map is usable for reading only. 8 of 13 active
   members do not match on name, and one EOD id already resolves to two
   different people in the older EOD app, so **fuzzy matching must not be
   used** — the map belongs in reviewed config.
5. **The My Work summary endpoint is unavailable** (no access key on this
   machine), reported as `SOURCE_UNAVAILABLE`. The database and
   `person_sheet_position` are used instead and are stronger delivery
   evidence.
6. **Two DM jobs ARE installed, preview-only** — corrected 2026-11-26. This
   item read "No DM scheduler is installed" and that was wrong.
   `DM_Assignment_QA_0900` and `DM_EOD_Validation_1500` are registered Mon–Fri
   at 09:00 and 15:00 SL, principal `Interactive` / `Limited`, both `Ready`.
   **Neither publishes anything**: their arguments are
   `run_dm_checkpoint.py --checkpoint <n> --preview` with no `--live`. What is
   still true, and is what the approval gate is about, is that **no execution
   time or access policy for a LIVE run is approved**. `CONTRACT.md` §1.6 has
   the task table and the run results.
7. **`eod.report_versions` is read only as a count** (§3). An edited report is
   detectable; the edit itself is not readable by any current code.

---

## 12. Where the rest of this is written down

Deliberately not repeated here. Each of these is the authority for its own
part, and a second copy of a field list is a second thing to go stale:

| For | Go to |
|---|---|
| The requirement this source serves, with its §12 database mapping, §13 tab mapping and §14 live-write gate | `01_Requirements/DM_Team_EOD_D1_User_Requirement_Muguntha_2026-11-26_v3_Source_Mapping.docx`, with v1 and v2 beside it |
| The full nine-object mapping across both databases, the end-to-end pipeline, and the Google Sheet output mapping for all eleven tabs | `SKILL.md` §7b |
| What may be read and what is refused, and the three access paths with a verdict each | `CONTRACT.md` §3.7 |
| The output contract: validation schema, historical-preservation rules, source-health states | `CONTRACT.md` §6.1 |
| The DM `blos_keys` list, each key's state, and the BLOS integration status | `CONTRACT.md` §1.5 |
| The 15:00 trigger problem, and the scheduled tasks actually installed | `CONTRACT.md` §1.6 |
| The DM open items with owners (P1–P5 and DM-6 to DM-9) | `CONTRACT.md` §7 |
| The read-only investigation this document was first written from | `09_Documentation/DM_SOURCE_INVESTIGATION.md` |

**One thing no document here establishes.** The D1 requirement records itself
as `AWAITING REQUESTER CONFIRMATION`: neither Muguntha's requester
confirmation nor Suman's sign-off has been posted. Nothing in this repository
may be read as an approval that has not been given.
