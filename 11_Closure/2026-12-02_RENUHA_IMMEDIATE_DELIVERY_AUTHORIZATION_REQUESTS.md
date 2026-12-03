# Renuha Team 20 — what immediate 4/4 delivery still needs, and from whom

**Date** 2026-12-02 · **Target** immediate PostgreSQL → Supabase → Google
Sheet delivery for Renuha (114), Shanthini (36), Tharshana (144),
Vaishnavi (324), without waiting for the periodic job.

**Status: NOT MET, and it cannot be met from this machine.** Two owners
outside this project each hold one half. This file is the exact request
for each, so it can be forwarded without further investigation.

---

## The one thing to read first

**Fixing the database half alone cannot deliver the target.** The pipeline
has two external hops:

```
publish → PostgreSQL → [hop 1: dblink → Supabase] → [hop 2: Google-side writer → Sheet]
          works today    blocked: database owner      blocked: Apps Script owner
```

Hop 2 is the **binding constraint**. Even with every database grant
below, a task would reach Supabase immediately and then wait for the
Google-side writer exactly as it does now. So:

> **Do not hand over the Supabase credential expecting 4/4 immediate
> delivery from it.** It is necessary and not sufficient. If only one
> owner can be reached, the Apps Script owner is the one who changes the
> employee-visible outcome.

What already works for all four today is **PostgreSQL submission**
(`fn_task_submit`, SECURITY DEFINER, `PUBLIC` EXECUTE) and **read-back
proof** (`06_QA/verify_v3_delivery.py`, which reports `DELIVERED` only on
an exact BP Ref match on the intended sheet).

---

## REQUEST 1 — to the database owner (holder of `dbhub_mcp`)

### What is wrong

`staging_ai.fn_job_person_sheet_feed_v3(integer, boolean)` pushes the feed
to Supabase through `dblink` on foreign server `supabase_discord`. It is
SECURITY INVOKER, so it runs as the caller — and the publishing role
`ops_admin` has no privilege on the four `mcp_dbhub` tables it reads.

Making it SECURITY DEFINER was tried on 2026-12-02 under recorded
approval. It **failed and was rolled back**: the definer `mcp_dbhub` is
missing *three* separate things, all of which only `dbhub_mcp` can grant.

### The three gaps, each measured

| # | Gap | Evidence |
|---|---|---|
| 1 | `mcp_dbhub` has **no USAGE** on the foreign server | `has_server_privilege('mcp_dbhub','supabase_discord','USAGE')` → **false** |
| 2 | `mcp_dbhub` has **no user mapping** | `pg_user_mappings` for that server lists only `dbhub_mcp`, `llm_claude`, `postgres` |
| 3 | the credential is **not readable** by us | `umoptions` is `NULL` for every mapping; the server is owned by `dbhub_mcp` |

Gap 3 is why this cannot be scripted here: the Supabase password is
deliberately invisible to `mcp_dbhub`, and inventing one is out of the
question.

### What we are asking you to run

As `dbhub_mcp` (or a superuser), with the real Supabase values:

```sql
-- 1. let the definer reach the foreign server at all
GRANT USAGE ON FOREIGN SERVER supabase_discord TO mcp_dbhub;

-- 2. give it a credential. Copy the values from the existing mapping;
--    DO NOT send them back to us and DO NOT commit them anywhere.
CREATE USER MAPPING FOR mcp_dbhub
    SERVER supabase_discord
    OPTIONS (user '<<REDACTED>>', password '<<REDACTED>>');

-- 3. only then, the change that was rolled back
ALTER FUNCTION staging_ai.fn_job_person_sheet_feed_v3(integer, boolean)
    SECURITY DEFINER;
```

### Why this is the least-privilege shape

`ops_admin` — the role our worker connects as — gains **nothing**. It
already holds EXECUTE. Verified after the earlier attempt: `sel/ins/upd/del
= false` on all four tables, **including both employee-answer tables**
(`mywork_note_answer`, `mywork_llm_answer`). The alternative of granting
those tables to `ops_admin` was rejected, and is also now known to be
*insufficient* — `ops_admin` has no mapping either, so it would fail
identically after granting four tables for nothing.

### Please also consider, as separate items

* **Revoke `PUBLIC` EXECUTE** on the v3 function if step 3 is taken.
  `p_only` is a caller-supplied staff id, and the function *returns* the
  feed it builds — content derived from `mywork_note_answer.outcome` and
  from `'Suggested answer: ' || mywork_llm_answer.answer`. One employee
  per call, and only what is already on that employee's own sheet, and
  the suggested-answer branch is gated by `engine_config.mywork_llm_gate_open`
  (read `no` on 2026-12-02) — but under SECURITY DEFINER any role that can
  connect could name any staff id. Suggested:
  `REVOKE EXECUTE … FROM PUBLIC; GRANT EXECUTE … TO ops_admin, sync_ro, mcp_dbhub;`
  Check first for an existing caller relying on `PUBLIC`.

* **`fn_task_submit` and the v2 feed are SECURITY DEFINER owned by
  `dbhub_mcp`, which is a SUPERUSER, with `PUBLIC` EXECUTE.** They
  therefore run as superuser for any caller that can connect. Pre-existing
  and untouched by us. Worth your review on its own.

* **`PERSON_SHEET_FEED` can report `OK` while the v3 push is failing.**
  Its wrapper `fn_job_person_sheet_feed_mw` has an `EXCEPTION` handler and
  does no pushing; the `dblink` call is in the inner function. On
  2026-12-02 the push failed for ~14 minutes and the job logged
  `status = OK`, `error = (none)` twice. A green row there is not evidence
  of a push. Consider surfacing the inner failure.

### Rollback

```sql
ALTER FUNCTION staging_ai.fn_job_person_sheet_feed_v3(integer, boolean)
    SECURITY INVOKER;                      -- do this FIRST
DROP USER MAPPING FOR mcp_dbhub SERVER supabase_discord;
REVOKE USAGE ON FOREIGN SERVER supabase_discord FROM mcp_dbhub;
```

Order matters. Reverting the function while the mapping is gone is fine;
dropping the mapping while the function is still DEFINER breaks the push
silently, which is exactly the failure mode above.

### How we will verify, and what we will not claim

```
python 06_QA/verify_v3_feed_permission.py --team team20 --live
```

Run as `ops_admin`, not as an owner. It refuses to test capability until
the flag, the pinned `search_path` and the no-table-privilege checks all
pass. **A dry run proves nothing about the push** — it never opens dblink,
which is precisely how the earlier attempt looked like a success. We will
not report `V3_FEED_PUBLISHED` on a dry run, on the absence of an error,
or on a green job row.

---

## REQUEST 2 — to the Apps Script owner (the My Work writer)

### Why we are asking

A v3 My Work sheet holds **written values**, not an `IMPORTDATA` formula:
`B4` is the literal header `Ref`, refs run down column `B` from row 6, and
the employee's own columns are `A` (answer), `J` (feedback) and `K`
(leader). Something on the Google side reads the Supabase feed and writes
those rows. That writer is the only thing that can put a task in front of
Shanthini, Tharshana or Vaishnavi, and we cannot reach it.

**We are not asking to change how it writes, and we will not convert these
sheets to v2, replace `B4`, touch a header, or write an employee column.**
We are asking only for a way to say *"run now, for this one staff id"*.

### What we verified we cannot do, so you need not re-check it

| Route | Result |
|---|---|
| Apps Script Execution API (`scripts.run`) | our OAuth token holds **only** `auth/spreadsheets` — no Apps Script scope |
| access to the script project | the My Work project is **not in this account's Drive** (`get_file_metadata` → "Requested entity was not found"); all five visible script projects are `canEdit: false` |
| API-executable deployment | none known; this is a deployment setting only you can change |
| shared GCP project | the Execution API also requires our OAuth client to sit in the script's Cloud project; it does not |
| the one reachable deployment | `engine_config.mywork_page_base_url` → `…/exec` answers an anonymous GET with a 7.7 KB shell titled only "My Work" and exposes no documented refresh operation |

We deliberately **did not guess parameter names** on that production
endpoint, and we are **not** asking for a publicly writable one.

### Any one of these would unblock it

1. **A deployment we may call with a secret** — a Web App with
   `doPost(e)` taking `{staff_id, token}`, deployed "Execute as: me",
   "Who has access: Anyone", with a shared secret we store outside the
   repository in `~/.eod_secrets/` (never committed, never logged). It
   should refresh **one** staff id, be idempotent, and no-op for an
   unknown id. Smallest change, and it stays yours.
2. **Execution API access** — deploy the project as an *API executable*,
   share the project with this account (viewer is enough), and tell us the
   Cloud project so our client can be associated with it. We would then
   request the `script.projects` scope through one browser consent.
3. **A database-driven trigger** — if the writer already polls something,
   point us at the flag it reads and we will set it per staff id instead.
   This needs no new endpoint at all and is our preference if it exists.

### What we would do with it

Call it immediately after a successful feed rebuild, for the one employee
the task belongs to, then prove delivery by exact BP Ref read-back before
reporting `DELIVERED` — never on the strength of the call returning.
Retries would be bounded and a permanent authorization failure would be
reported as `BLOCKED` with its reason, not retried.

---

## Still outstanding on our side, and honestly

**No pilot task exists for any of the four.** Team 20's Task ID namespace
is `MANUAL_ONLY`, and inventing employee work tasks is not something we
will do. So end-to-end Publish-to-Sheet timings are **unmeasured**, and
the figures we can stand behind are narrow:

| Step | Measured |
|---|---|
| PostgreSQL submission | works; `fn_task_submit` is reachable by `ops_admin` |
| feed rebuild, called directly | **~1.0 s** per employee (dry; staff 36, 144, 324) |
| feed rebuild, scheduled | **≤ 5 min** — `PERSON_SHEET_FEED.every_minutes = 5` |
| feed → sheet | **unmeasured**, and the binding constraint |
| end-to-end | **unmeasured** — needs one real queue row per employee |

One authorized queue row for each of the four closes that gap, and we can
report real timings the same day.
