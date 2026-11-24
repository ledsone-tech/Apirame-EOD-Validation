# PH Dashboard Daily Task Register — is the EOD submission in PostgreSQL?

Read-only investigation, 2026-11-24. No INSERT, UPDATE, DELETE or DDL was
issued; no POST/PUT/PATCH/DELETE was sent to the dashboard. Every claim
below carries the query that produced it.

**No staff name appears in this file.** CLAUDE.md forbids committing
them, so people are identified by the id spaces §3 sets out.

---

## 1. Answer: **YES — verified**

`ph_dashboard.public.daily_task` holds **4,576 rows**, work dates
**2026-04-01 → 2026-11-24**, 22 employees, 5 teams. The most recent
insert at the time of writing was 2026-11-24 09:10 Asia/Colombo.

```sql
SELECT count(*) AS total_rows, min("workDate") AS first_date,
       max("workDate") AS last_date, count(DISTINCT "employeeId") AS employees
  FROM public.daily_task;
-- 4576 | 2026-04-01 | 2026-11-24 | 22
```

---

## 2. Database and schema

| | |
|---|---|
| Database | `ph_dashboard` |
| Schema | `public` |
| Table | `daily_task` |
| Backend app | Django app **`dailytasks`**, migration `0001_initial`, applied **2026-11-20 10:12:48+01** |
| Related | `accounts.0017_seed_daily_tasks_tab`, applied the same second |

```sql
SELECT app, name, applied FROM django_migrations
 WHERE app IN ('dailytasks','accounts') AND name ILIKE '%daily%';
```

**Unresolved:** the table holds rows from April but its migration is
dated 2026-11-20. Either the data was carried into a new table
preserving its original `submittedAt`, or the table pre-existed and the
migration was faked. **NOT VERIFIED which** — it needs the application
source, which is not on this machine. It does not affect the answer in
§1; it affects how much of the history you can attribute to the current
code path (see §10).

---

## 3. The id spaces — read this before writing any join

**There are four, and a naive join silently reports the wrong person.**

| Role | `daily_task.employeeId` | `ph_holder_staff_map.ph_employee_id` | `staffUserId` | `staging_ai` `staff_id` |
|---|---|---|---|---|
| Team 18 lead | **153** | 77 | **109** | 136 |
| member | **152** | 101 | **230** | 325 |
| member | **151** | 86 | **74** | 85 |
| member | **150** | 87 | **94** | 122 |
| member | **166** | 114 | **254** | 356 |

`daily_task.employeeId` is **`ph_allocation_employee.id`** — *not* a
staff id.

### The specific hazard

Of those five `employeeId` values, only **153** exists as a `staff_id`
in `staging_ai` — and there it is a **different person entirely: the
Operations Manager**. So

```sql
-- WRONG. Do not do this.
JOIN staging_ai.person_board_post p ON p.staff_id = dt."employeeId"
```

would drop four of the five employees (150, 151, 152, 166 are not staff
ids at all) and **attribute the team lead's EOD submissions to the
Operations Manager**. It would not error. It would return rows.

```sql
SELECT staff_id, name, designation FROM staging_ai.v_staff_directory
 WHERE staff_id IN (150,151,152,153,166);
-- exactly one row: 153, Operations Manager, Management
```

### The correct bridge

`staffUserId` is the only id present in both systems:

```
daily_task."employeeId"
  → ph_allocation_employee.id
  → ph_allocation_employee."staffUserId"
  → staging_ai.ph_holder_staff_map.ph_staff_user_id
  → .staff_id
  → staging_ai.person_board_post.staff_id
```

A shorter route exists for rows that have a creator:
`daily_task."createdById"` → `accounts_user.id` → `accounts_user."omUserId"`,
which **is** the `staffUserId`. Verified: `createdById = 36` →
`omUserId = 109`, the lead's `staffUserId`.

**Caveat:** all 24 rows of `ph_holder_staff_map` have
`confirmed_at IS NULL`. The mapping is usable for READING and must not
authorise anything (B-07, unchanged).

---

## 4. Table structure

PK `id` (bigint). **No foreign keys at all** — `employeeId` is not
referentially constrained, so an id that matches nobody would be stored
happily.

**Unique:** `("employeeId", "workDate", "taskNo")`.

> This answers "does editing create a new record?" — **it updates.** A
> second submission for the same employee, date and task number cannot
> be inserted. There is no version history: an edit overwrites, and
> `updatedAt` is the only trace.

Columns that matter for validation:

| Column | Type | Note |
|---|---|---|
| `workDate` | `date` | the business day, no zone |
| `employeeId` | `integer` | **alloc id, see §3** |
| `employeeName`, `teamName`, `leadName` | varchar | **denormalised copies**, not joins |
| `taskNo` | smallint | 1..n within the day |
| `category`, `account`, `priority`, `outcome` | varchar | free-ish text |
| `ids`, `outsideIds` | **jsonb array** | product ids; count with `jsonb_array_length` |
| `hours` | numeric | |
| `status` | varchar | |
| `proof` | varchar **NOT NULL** | empty string, never NULL |
| `blocker`, `reviewComment`, `reviewedBy` | varchar NOT NULL | same |
| `submittedAt` | timestamptz | |
| `updatedAt`, `reviewedAt` | timestamptz NULL | |
| `review` | varchar NOT NULL | see §10 |
| `createdById` | integer NULL | `accounts_user.id` |

Every text column is `NOT NULL`, so **"empty" is `''`, not NULL.** A
filter written as `proof IS NULL` finds nothing.

---

## 5. Backend API — **NOT VERIFIED**

The dashboard's source is not on this machine:

```
find ~ -maxdepth 4 -type d -name '*ph-dashboard*'        -> nothing
grep -rl 'daily_task|DailyTask' --include=*.py,*.ts,*.tsx -> nothing
```

So the frontend component, the endpoint paths, the HTTP methods and the
request/response shapes are **NOT VERIFIED**. What *is* verified is that
the persistence target is the table in §2 and the owning Django app is
`dailytasks`.

To answer §1 of the brief properly, one of: read access to the
`ph-dashboard` repository, or `/api/schema` / DRF browsable API on the
deployment. **Not** probed here — a GET against an authenticated app
tells us nothing and a write probe is forbidden.

---

## 6. The 2026-11-23 dashboard observation — **VERIFIED, with two caveats**

Lead, `employeeId` 153, `workDate` 2026-11-23:

| Dashboard showed | Database holds | Verdict |
|---|---|---|
| 4 registered tasks | 4 rows, `taskNo` 1-4 | **match** |
| 8.4 hours | `1.00 + 3.00 + 2.00 + 2.45` = **8.45** | **display rounding**, not a data mismatch |
| 23 product IDs | `6+7+4+6` = **23** | **match** |
| submitted 22:20 | `2026-11-23 22:20:39.65` Asia/Colombo | **match** |
| status Done | `Done` on all four | **stored** |
| proof missing | `proof = ''` on all four | **correct — genuinely absent** |
| review Pending | `review = ''` | **NOT stored — see §10** |
| — | `updatedAt IS NULL` | never edited |

```sql
SELECT "taskNo", category, account, status, hours,
       jsonb_array_length("ids") AS n_ids,
       CASE WHEN proof='' THEN '(EMPTY)' ELSE proof END AS proof,
       CASE WHEN review='' THEN '(EMPTY)' ELSE review END AS review,
       ("submittedAt" AT TIME ZONE 'Asia/Colombo') AS submitted_slt,
       "updatedAt", "createdById"
  FROM public.daily_task
 WHERE "workDate" = DATE '2026-11-23' AND "employeeId" = 153
 ORDER BY "taskNo";
```

**The session timezone is `Europe/Berlin`.** Any query that does not say
`AT TIME ZONE 'Asia/Colombo'` will report a time that is four and a half
hours out and look plausible. The 22:20 figure is only correct because
the conversion is explicit.

---

## 7. All five Team 18 employees, 23 and 24 November

| `employeeId` | `staffUserId` | 23 Nov tasks | hours | ids | with proof | submitted (SLT) | 24 Nov |
|---|---|---|---|---|---|---|---|
| 150 | 94 | **0** | – | – | – | — | **0** |
| 151 | 74 | **0** | – | – | – | — | **0** |
| 152 | 230 | 4 | 4.00 | 12 | **4 of 4** | 17:43:31 | **0** |
| 153 | 109 | 4 | 8.45 | 23 | **0 of 4** | 22:20:39 | **0** |
| 166 | 254 | **0** | – | – | – | — | **0** |

**2 of 5 submitted on 23 November. 0 of 5 on 24 November** — though this
was read at 09:15 SLT, well before any end-of-day deadline, so the 24
November zero is expected rather than a finding.

Unavailable fields, explicitly: there is no *country* column (it is
embedded in `account`, e.g. `Amazon · LEDSone · UK`), no *marketplace*
column (same), and no separate *seller account* column.

---

## 8. Dashboard counts versus database counts

Team totals for 2026-11-23, straight from the table:

| Team | rows | employees | hours |
|---|---|---|---|
| Thuwaraga | 21 | 5 | 33.90 |
| Jasmini | 13 | 4 | 27.00 |
| Renuha | 8 | 3 | 23.00 |
| **Utharsika** | **8** | **2** | **12.45** |
| Jubista | 6 | 2 | 14.75 |

No discrepancy was found between what the dashboard was reported to show
and what is stored, beyond the 8.45→8.4 rounding. **The dashboard is
reading persisted rows, not cached or derived data** — every displayed
figure reconciles to a row.

---

## 9. Product ids are a mixed namespace

`ids` is not a list of ASINs. In the four rows examined it holds Amazon
ASINs (`B0C2KVH4C9`), eBay item numbers (`168138563574`) and Shopify
product ids (`16218726269306`) — determined by the row's own `account`.
`outsideIds` was empty on all four and is 0 across the sample.

Any reconciliation against a SKU or ASIN master must therefore branch on
`account`, and must not assume an `ids` entry is an ASIN.

---

## 10. Proof and status — the two findings that change how this is read

### `review` has never been used

```sql
SELECT CASE WHEN review='' THEN '(EMPTY STRING)' ELSE review END, count(*)
  FROM public.daily_task GROUP BY 1;
-- (EMPTY STRING) | 4576      <- every row, no exceptions
```

**"Pending" is a label the frontend derives from an empty field. It is
not stored.** The review workflow exists in the schema —
`review`, `reviewComment`, `reviewedBy`, `reviewedAt` — and **has never
been exercised on any of 4,576 rows.** An integration must not read
"Pending" as a reviewer's decision; it is the absence of one.

### `proof` works, and these four rows genuinely have none

```sql
SELECT CASE WHEN proof='' THEN '(EMPTY)'
            WHEN proof ILIKE 'http%' THEN 'URL' ELSE 'OTHER TEXT' END, count(*)
  FROM public.daily_task GROUP BY 1;
-- URL 2664 | (EMPTY) 1890 | OTHER TEXT 22
```

**58% of all rows carry a URL**, and `employeeId` 152 attached one to all
four of its 23 November tasks. So the column is not broken and the
frontend is not failing to display it: the lead's four rows have no
proof. The dashboard was right.

22 rows hold text that is not a URL — those need inspecting before any
rule treats `proof <> ''` as "a link exists".

### `status` is almost always `Done`

```sql
SELECT status, count(*) FROM public.daily_task GROUP BY 1;
-- Done 4570 | In Progress 6
```

**99.87% of every row ever submitted says `Done`.** Whatever `Done`
means here, it does not discriminate. Treating it as evidence of
completion would pass essentially every row, which is why the brief's
instruction not to do that is correct — and now has a number behind it.

### Who entered the row

`createdById` is a recent addition: 100% NULL April–October, first
stamped row **2026-11-23 09:25:56** SLT, 59 rows total.

```sql
SELECT count(*) FROM public.daily_task dt
  JOIN accounts_user u ON u.id = dt."createdById"
  JOIN ph_allocation_employee e ON e.id = dt."employeeId"
 WHERE u."omUserId" IS DISTINCT FROM e."staffUserId";
-- 0
```

**Where a creator is recorded, it is always the employee themselves** —
never a lead filing on someone's behalf. But that is only provable for
59 of 4,576 rows. For the rest, who typed it is **NOT VERIFIABLE**.

An earlier reading of mine — that the history had been bulk-imported —
was **wrong**, and the check that corrected it is worth keeping: rows
for 2026-11-11 carry `submittedAt` on 2026-11-11, and so on back through
the months. The register has been collecting submissions daily since
April. `createdById` is simply a new column that only the newest code
path fills.

---

## 11. What these records are — **category A: employee self-reported work**

The comparison that settles it, same person, same day:

| Source | 2026-11-23, lead | What it measures |
|---|---|---|
| `daily_task` | **4 tasks**, 8.45 h, 23 ids | what they say they DID |
| `staging_ai.person_eod_daily` | **29 items**, 0 updated, 0 done_with_proof | what was ASSIGNED on their My Work sheet |

29 against 4. No overlap, no shared identifier, and
`person_eod_daily.basis` names its own source as *"sheet EOD"* — it reads
the My Work sheet, not the dashboard.

### There is no BP mapping

`daily_task` has **no task-reference column** (all 25 are listed in §4),
and across 4,576 rows a `BP-<n>` string appears 1 time in `description`
and 2 times in `proof`.

```sql
SELECT count(*) FILTER (WHERE description ~* 'BP-[0-9]') AS in_desc,
       count(*) FILTER (WHERE proof ~* 'BP-[0-9]')       AS in_proof,
       count(*) AS total FROM public.daily_task;
-- 1 | 2 | 4576
```

So: **not B (assigned tasks), not C (completed-task evidence for a BP
task).** It is A, and functionally also **D — a separate daily work-log
system** that runs alongside the My Work / `person_board_post` pipeline
without touching it.

**Do not invent a mapping.** The honest reconciliation is by
`(staff_id, work_date)` only — "this person logged 4 tasks and 8.45
hours on a day when 29 items were on their sheet and 0 were updated
there" — reported as two independent facts, not as one reconciled
number. Anything finer would be guesswork about which log entry
corresponds to which board item.

---

## 12. Integration feasibility — **feasible, read-only**

| Check the brief asks for | Can it be answered? | From |
|---|---|---|
| Submitted EOD or not | **yes** | row existence for `(employeeId, workDate)` |
| Submission timestamp vs deadline | **yes** | `submittedAt AT TIME ZONE 'Asia/Colombo'` |
| Total registered tasks | **yes** | `count(*)` |
| Hours reported | **yes** | `sum(hours)` — keep 2 dp, do not round to the dashboard's figure |
| Product ids worked on | **yes** | `sum(jsonb_array_length(ids))`, mixed namespace |
| Task descriptions | **yes** | `description` |
| Claimed completion | **yes, as a claim** | `status` — and it is `Done` on 99.87% of rows |
| Proof link availability | **yes** | `proof <> ''`; 22 rows are non-URL text |
| Actual evidence verification | **no** | nothing opens the link. `PROOF_NOT_VERIFIED` |
| Review status | **no** | `review` is empty on every row. `NOT_VERIFIABLE`, never "Pending" |
| Duplicate submissions | **impossible by construction** | the unique key forbids them |
| Last-edit timestamp | **yes** | `updatedAt`, NULL when never edited |
| Staff id reconciliation | **yes, via the §3 bridge only** | never a direct join |
| Assigned vs self-reported | **by date only** | §11 |

### Recommended architecture

A new read-only adapter, `collector/ph_daily_register.py`, alongside the
existing sources rather than inside them:

* its own connection to **`ph_dashboard`**, read-only, through
  `collector.sources.assert_read_only` like every other reader;
* resolves `employeeId` → `staff_id` through the §3 bridge **once per
  run**, and **refuses to report a person whose mapping does not
  resolve** rather than guessing — the alternative is the Operations
  Manager appearing in a Team 18 report;
* emits a per-employee record for the team's roster, with
  `NOT_VERIFIABLE` for every absent field;
* feeds a **new tab**, not the existing `15-00 EOD Validation`. The two
  measure different things (§11) and merging them into one column would
  destroy the distinction that makes either useful.

---

## 13. Blockers and gaps

| # | Blocker | Needed |
|---|---|---|
| 1 | Backend API, frontend component and request shapes **NOT VERIFIED** | read access to the `ph-dashboard` repo |
| 2 | Whether the April–October rows were migrated into this table or predate the migration | same |
| 3 | `ph_holder_staff_map.confirmed_at` NULL on all 24 rows (B-07) | a human confirmation; until then the bridge may READ, not authorise |
| 4 | No FK on `employeeId` — an unmappable id is storable | treat an unresolved id as a reported gap, not a dropped row |
| 5 | `review` never used | management decision on whether it will be; until then no review state exists to read |
| 6 | 22 rows where `proof` is non-URL text | inspect before any `proof <> ''` rule |
| 7 | `createdById` NULL on 4,517 rows | who entered those is permanently NOT VERIFIABLE |
| 8 | No DM equivalent | this register covers the 5 PH teams; Digital Marketing is **not** in it (`teamName` has 5 distinct values, all PH teams) |

---

## 14. Next steps

1. **Nothing is built yet, by instruction.** This is the investigation.
2. Get a decision on §11: should the register be reported *beside* the
   My Work EOD validation (recommended) or reconciled into it?
3. On approval, build `collector/ph_daily_register.py` with the bridge
   of §3 and tests covering: an unresolvable `employeeId`, the
   `Europe/Berlin` session timezone, `proof = ''` versus NULL, `review`
   empty → `NOT_VERIFIABLE`, and the 8.45/8.4 rounding.
4. Add a `PH Daily Register` tab to the Team 18 workbook; do **not**
   widen `15-00 EOD Validation`.
5. Resolve blocker 1 before claiming anything about how a submission
   reaches the database.

---

## 15. Verification queries

All read-only. All use real column names from §4.

```sql
-- (a) does this team's register have anything for a date?
SELECT e.id AS "employeeId", e."staffUserId",
       count(dt.id) AS tasks, round(coalesce(sum(dt.hours),0),2) AS hours,
       coalesce(sum(jsonb_array_length(dt."ids")),0) AS product_ids,
       count(*) FILTER (WHERE dt.proof <> '') AS rows_with_proof,
       min(dt."submittedAt" AT TIME ZONE 'Asia/Colombo') AS first_submit_slt,
       count(*) FILTER (WHERE dt."updatedAt" IS NOT NULL) AS edited_rows
  FROM ph_allocation_employee e
  LEFT JOIN public.daily_task dt
         ON dt."employeeId" = e.id AND dt."workDate" = DATE '2026-11-23'
 WHERE e.team_id = 18
 GROUP BY 1,2 ORDER BY 1;

-- (b) the task-level detail behind a summary
SELECT "taskNo", category, account, status, priority, hours,
       jsonb_array_length("ids") AS n_ids, "ids",
       description, outcome,
       CASE WHEN proof  = '' THEN NULL ELSE proof  END AS proof,
       CASE WHEN review = '' THEN NULL ELSE review END AS review_stored,
       ("submittedAt" AT TIME ZONE 'Asia/Colombo') AS submitted_slt,
       ("updatedAt"   AT TIME ZONE 'Asia/Colombo') AS updated_slt
  FROM public.daily_task
 WHERE "workDate" = DATE '2026-11-23' AND "employeeId" = 153
 ORDER BY "taskNo";

-- (c) the id bridge, run before any cross-database comparison.
--     ph_dashboard side:
SELECT id AS "employeeId", "staffUserId" FROM ph_allocation_employee
 WHERE team_id = 18 ORDER BY id;
--     order_management_copy side:
SELECT ph_staff_user_id, staff_id, match_basis, confirmed_at
  FROM staging_ai.ph_holder_staff_map
 WHERE ph_staff_user_id IN (94,74,230,109,254) ORDER BY staff_id;

-- (d) is the register being used at all, lately?
SELECT "workDate", "teamName", count(*) AS rows,
       count(DISTINCT "employeeId") AS employees, round(sum(hours),2) AS hours
  FROM public.daily_task
 WHERE "workDate" >= CURRENT_DATE - 7
 GROUP BY 1,2 ORDER BY 1 DESC, 2;

-- (e) the three claims worth re-checking before trusting a rule
SELECT CASE WHEN review='' THEN '(EMPTY)' ELSE review END AS review_stored,
       count(*) FROM public.daily_task GROUP BY 1;
SELECT CASE WHEN proof='' THEN '(EMPTY)'
            WHEN proof ILIKE 'http%' THEN 'URL'
            ELSE 'OTHER TEXT' END AS proof_kind,
       count(*) FROM public.daily_task GROUP BY 1;
SELECT status, count(*) FROM public.daily_task GROUP BY 1;
```
