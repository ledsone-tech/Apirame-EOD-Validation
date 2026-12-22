# eBay EOD Validation — Receiver API

**Implementation design for approval. Nothing is deployed and no production write is enabled.**

Work date: 03 December 2026 · Timezone: Asia/Colombo
Requesting team: eBay Team · Sign-off: Suman (to be confirmed)
Dashboard owner: Dilaikshan

---

## 1. The constraint that shapes this design

Two facts, both established from the Dashboard source at commit `5297d380`, decide most of
what follows.

### 1.1 There is no end-of-day submission in the eBay Dashboard

No table, no endpoint, no field, anywhere in the backend. Searched for `eod`, `end_of_day`,
`daily_submission`, `daily_report`, `day_end` and `shift_end` across all 40 `lod_*` / `aila_*`
tables: zero matches.

**This contract therefore carries no `eod_submitted_at` field at all** — not nullable, not
optional, absent. An empty EOD field invites somebody to fill it from `COMPLETED` or
`CHANGE_DETECTED`, and that substitution is precisely what must not happen. If an EOD record
is built later it gets its own schema version and its own approval.

### 1.2 17:00 and 17:45 are different things

| Time  | What it is                                        | Source                                  |
|-------|---------------------------------------------------|-----------------------------------------|
| 16:30 | Task reminder                                     | `task_reminder_at`, rule profile        |
| 17:00 | **The task deadline the Dashboard already enforces** | `task_due_at`, frozen per task as `due_at` |
| 17:45 | **The proposed EOD checkpoint**                   | This project only                       |

The Dashboard already decides, per task, whether the 17:00 deadline was met:
`deadline_outcome` is a stored field, computed once at completion against a frozen `due_at`.

**The receiver carries that verdict and never recomputes it.** The 17:45 checkpoint is only
the moment the evening snapshot is taken. It is not a deadline, and nothing in this design
judges anybody against it.

### 1.3 What this is, and is not

It is a **receiver**. Dilaikshan's backend pushes; this service stores and reports. No
Dashboard admin credential is shared, and the trust direction is reversed — the receiver
authenticates *him*, not the other way round.

It is **not** a second task engine, a second verification engine or a second deadline.
Everything it stores is a copy of a decision the Dashboard already made.

---

## 2. Architecture

```
  ┌────────────────────────────┐
  │  eBay Dashboard backend    │   Dilaikshan's system. Unchanged except for
  │  (ledsone-tech/ebay-       │   one new outbound Celery task.
  │   dashboard)               │
  │                            │
  │  lod-workday-tick  ──┐     │   Already runs every 10 minutes.
  │                      │     │
  │  push_eod_snapshot ◄─┘     │   NEW. Reads its own All Tasks data in-process,
  │                            │   signs, POSTs. Retries with backoff.
  └──────────┬─────────────────┘
             │  HTTPS POST /v1/snapshots
             │  HMAC-SHA256 signed, Idempotency-Key
             ▼
  ┌────────────────────────────┐
  │  Receiver API              │   This project. Small, single purpose.
  │                            │
  │  1. verify signature       │   → 401 on bad key / skew / replay
  │  2. validate schema        │   → 400 / 422
  │  3. completeness guard     │   → 202 FLAGGED if counts disagree
  │  4. idempotency check      │   → 200 DUPLICATE, or 409 CONFLICT
  │  5. store immutably        │   → 201 STORED
  └──────────┬─────────────────┘
             │
             ▼
  ┌────────────────────────────┐
  │  Snapshot store            │   Append-only. A snapshot is never updated
  │  (PostgreSQL — BLOCKED,    │   or deleted; a correction is a new revision
  │   see section 11)          │   that points at what it supersedes.
  └──────────┬─────────────────┘
             │
             ▼
  ┌────────────────────────────┐
  │  Reporting                 │   Employee-wise assigned / submitted /
  │  → five-tab workbook       │   completed / pending / review.
  └────────────────────────────┘
```

**Why push rather than pull.** A pull collector needs a Dashboard admin credential held by
this project, stored on a workstation, and rotated by somebody. A push needs a shared signing
key held by two systems and no human login at all. It also removes this project from the
Dashboard's permission model entirely.

**What the Dashboard gains.** Nothing is exposed publicly, no new read endpoint is created,
and the existing `IsAdminOrSuperadmin` surface is untouched. The push runs in-process with
the ORM, so it does not even go through the API.

---

## 3. The endpoint

Full contract: `docs/openapi.yaml`. Summary:

| Method | Path | Purpose |
|---|---|---|
| POST | `/v1/snapshots` | Push one checkpoint snapshot for one workday |
| GET | `/v1/snapshots/{workday}/{checkpoint}` | Read back stored metadata (not the rows) |
| GET | `/v1/health` | Liveness. Unauthenticated, returns no data |

Versioned in the path (`/v1`). A breaking schema change becomes `/v2`; `/v1` keeps working
until Dilaikshan has moved.

### Response codes and what they mean

| Code | Meaning | What the pusher should do |
|---|---|---|
| 201 | Stored | Done |
| 200 | Byte-identical duplicate | Done. Do not retry |
| 202 | **Stored but flagged INCOMPLETE** | Investigate. The data is kept, but reporting will not treat missing tasks as failures |
| 400 | Malformed JSON or schema violation | Fix the payload. Do not retry unchanged |
| 401 | Bad signature, unknown key, clock skew, replayed nonce | Do not retry. Alert |
| 409 | A *different* payload already exists for this workday + checkpoint | Resend with `supersedes` set |
| 413 | Over 32 MiB | Split or compress |
| 422 | Counts disagree, duplicate task ids, bad timestamps | Fix. Do not retry unchanged |
| 429 | Rate limited | Honour `Retry-After` |
| 5xx | Receiver fault | Retry with backoff, same `Idempotency-Key` |

---

## 4. Authentication

**HMAC-SHA256 request signing over HTTPS.** No OAuth, no user accounts, no login.

### Headers

```
X-EBD-Key-Id:     ebd-prod-2026-12
X-EBD-Timestamp:  2026-12-03T03:30:12Z      RFC3339, UTC
X-EBD-Nonce:      7f3c9a1e4b2d8c05...       unique per request, 16–64 chars
X-EBD-Signature:  sha256=<64 hex chars>
Idempotency-Key:  2026-12-03:MORNING:1
Content-Type:     application/json
```

### The canonical string that gets signed

```
POST\n/v1/snapshots\n<X-EBD-Timestamp>\n<X-EBD-Nonce>\n<hex sha256 of the exact request body bytes>
```

Signed with the shared secret for `X-EBD-Key-Id`. The body hash is over the **raw bytes as
sent** — if the body is gzipped, hash the compressed bytes.

### What the receiver checks, in order

1. `X-EBD-Key-Id` is a known, active key → else `401 unknown_key`
2. `X-EBD-Timestamp` within **±300 seconds** of server time → else `401 clock_skew`
3. `X-EBD-Nonce` not seen in the last 24 hours → else `401 replayed_nonce`
4. Signature matches, compared in **constant time** → else `401 bad_signature`
5. Body ≤ **32 MiB** → else `413`

Nothing in the body is parsed until the signature verifies.

### Key handling

- Two keys are active at a time so rotation never needs a flag day: issue the new key id,
  Dilaikshan switches, the old one is retired a week later.
- Keys are **32 random bytes, base64**, generated by the receiver and handed over once
  through the approved secure channel. Never in chat, never in a commit, never in a ticket.
- Rotation every 90 days, and immediately on any suspected exposure.
- The receiver stores key material in its own secret store, never in the repository.
- A failed signature is logged with the key id and source IP, never with the body.

### Transport

HTTPS only, TLS 1.2 minimum, HSTS. An IP allowlist for the Dashboard's egress address is
**recommended as a second layer**, not as the primary control — egress addresses change.

---

## 5. Payload schema and field mapping

Full JSON Schema in `docs/openapi.yaml` under `components.schemas.Snapshot`.

### Shape

```
Snapshot
├── schema_version        "1.0"
├── source                system, environment, commit, api_version
├── workday               the LOD workday (Asia/Colombo)
├── checkpoint            MORNING | EVENING
├── captured_at           when the Dashboard READ its own data
├── checkpoint_cutoff     09:00 or 17:45 Colombo — NOT a deadline
├── completeness          expected_task_count, task_count, complete, roster_user_ids, omissions
├── supersedes            snapshot_id this corrects, or null
├── tasks[]               35 fields, all from LodTaskSerializer
└── update_logs[]         optional AILA evidence, Optimization work only
```

### Mapping to the verified serializer

Every task field below is one `LodTaskSerializer` actually returns at commit `5297d380`.

| Contract field | Dashboard source | Note |
|---|---|---|
| `task_id` | `id` | |
| `assignee_id` | `assignee_id` | **The join key.** Never join on a name |
| `assignee_name` | `assignee_name` | Display only. Names collide |
| `task_type` | `task_type` | `OPTIMIZATION` / `NEW_LISTING` / `MANUAL` ("Other task") |
| `workday`, `original_workday`, `carry_count` | same | `workday` moves on carry-over |
| `source_item_id` | same | Empty **forever** on a NEW_LISTING task |
| `published_listing_id` | same | **Worker-entered.** Never independently verified |
| `source_sku`, `listing_url` | same | |
| `instruction` | `instruction` | `checklist` is detail-only and not included |
| `assignment_source`, `assigned_by_name`, `priority` | same | |
| `created_at` | `lod_task.created_at` | **The one field not currently serialized** — see 11.2 |
| `state` | `state` | 10 values |
| `started_at`, `work_submitted_at`, `completed_at` | same | |
| `due_at` | `due_at` | Frozen at creation. Default 17:00 |
| `deadline_outcome` | `deadline_outcome` | The Dashboard's own on-time verdict. **Never recomputed** |
| `verification_outcome` | `verification_outcome` | See the two warnings below |
| `verified_at`, `verification_deadline`, `verification_checks`, `verification_observations` | same | |
| `time_spent_minutes`, `no_changes_detected`, `requires_listing_verification` | same | |
| `exception` | `lod_task_exception` | Worker's own words for a missed deadline. Not on the All Tasks API — needs the ORM, which the push has |

### Two mappings that must not be simplified

- **`CHANGE_DETECTED` is not "the assigned work was done."** It means a listing field moved.
  The verification engine never compares the instruction against the activity. Reporting
  renders it as *"a listing change was observed; instruction coverage not checked."*
- **`DATA_UNAVAILABLE` is our outage, not the worker's inactivity.** It maps to a source-error
  state, never to a QA failure. The Dashboard source is explicit that reporting it as "the
  worker changed nothing" turns an outage into somebody's non-compliance.

### Evidence is uneven across the three task types

| | Optimization | New Listing | Manual / Other |
|---|---|---|---|
| Automated evidence | **Yes** — before/after snapshot diff | **None** | **None at all** |
| Independent of the worker's claim? | Yes | Partly — the id can be resolved against `ebay_listing` | No |
| AILA update log? | Only if written through AILA, `title`/`description` only | No | No |
| Reporting verdict | Decidable | REVIEW | **REVIEW always** |

This is why the receiver reports coverage per task type and never issues a single blanket
pass/fail.

---

## 6. Idempotency, retries, completeness

### Idempotency

`Idempotency-Key` is required. The recommended value is `"<workday>:<checkpoint>:<attempt>"`,
e.g. `2026-12-03:MORNING:1`. **A retry of the same logical push must reuse the same key.**

| Situation | Result |
|---|---|
| Same key, byte-identical payload | `200 DUPLICATE`. Nothing written |
| Same key, different payload | `409 snapshot_conflict`. Nothing written |
| New key, workday+checkpoint already stored, `supersedes` absent | `409 snapshot_conflict` |
| New key, `supersedes` set to the stored `snapshot_id` | `201 STORED`, `revision: 2`. **The earlier snapshot is retained** |

Payload identity is a SHA-256 over the canonicalised body, so key ordering and whitespace do
not cause false conflicts.

### Bounded retries, on the pusher

Retry only on `429` and `5xx`, and on connection failure. Never on `4xx` other than `429`.

```
attempt 1   immediately
attempt 2   +30s      ± jitter
attempt 3   +2m       ± jitter
attempt 4   +8m       ± jitter
attempt 5   +30m      ± jitter
then stop and alert — 5 attempts, ~40 minutes
```

Jitter matters because both checkpoints fire for every workday at the same moment.

### The completeness guard — requirement 11

This is the part that keeps a reporting failure from becoming somebody's disciplinary record.

Every push carries `completeness`:

- `expected_task_count` — the server-side count **before pagination**, from the All Tasks
  summary, which is already computed over the filtered set.
- `task_count` — rows actually in the payload.
- `complete` — the pusher's own assertion.
- `roster_user_ids` — every active LOD member for that workday (USER + active
  `lod_worker_membership` + an `AccountHolderAssignment`). This is what lets the receiver tell
  **"this person had no tasks"** from **"this person was not included in the push."** Without
  it the two look identical, and the second silently becomes the first.
- `omissions[]` — anything knowingly left out, with a reason.

Receiver behaviour:

| Condition | Result |
|---|---|
| `task_count == expected_task_count`, `complete: true` | `201 STORED` |
| Counts disagree | `202 INCOMPLETE` — stored, flagged, retained |
| `complete: false` | `202 INCOMPLETE` |
| `roster_user_ids` absent | `202 INCOMPLETE` with a warning |
| Duplicate `task_id` in `tasks[]` | `422 duplicate_task_id` — nothing stored |
| `captured_at` outside the workday ± 36h | `422 bad_timestamp` |
| `captured_at` in the future beyond skew | `422 bad_timestamp` |

**A snapshot flagged INCOMPLETE is never used to mark an employee non-compliant.** The
workbook renders the affected rows as SOURCE ERROR with the reason attached.

---

## 7. Storage

### Model

Three tables, append-only.

```
snapshot
  snapshot_id       uuid primary key
  workday           date, indexed
  checkpoint        text   MORNING | EVENING
  revision          int    1, 2, 3...
  supersedes        uuid   null for revision 1
  status            text   STORED | INCOMPLETE
  captured_at       timestamptz   when the Dashboard read its data
  checkpoint_cutoff timestamptz   09:00 / 17:45 Colombo
  received_at       timestamptz   receiver clock  ← requirement 9: separate
  payload_sha256    text
  source_commit     text
  source_environment text
  expected_task_count int
  task_count          int
  roster_user_ids     int[]
  omissions           jsonb
  idempotency_key     text, unique

snapshot_task        one row per task per snapshot, the 35 contract fields
snapshot_update_log  one row per AILA attempt per snapshot
```

Unique index on `(workday, checkpoint, revision)`. Unique index on `idempotency_key`.

### Immutability — requirement 10

- `UPDATE` and `DELETE` are **not granted** to the application role. It holds `INSERT` and
  `SELECT` only, so immutability is enforced by the database, not by discipline.
- A correction is a new row with `revision = n+1` and `supersedes` pointing at the previous
  `snapshot_id`. Nothing is ever rewritten.
- The raw signed body is also written to object storage keyed by `snapshot_id`, so the exact
  bytes that were signed can be re-verified later.
- Retention: indefinite until the business states otherwise. These are employment records.

### Three timestamps, never conflated — requirement 9

| Field | Whose clock | Means |
|---|---|---|
| `captured_at` | Dashboard | When it read its own data |
| `checkpoint_cutoff` | Business | The 09:00 / 17:45 Colombo moment this represents |
| `received_at` | Receiver | When the bytes arrived |

All stored as `timestamptz` in UTC, rendered in Asia/Colombo for reporting.

---

## 8. Push scheduling

### Three facts that constrain it

1. **Celery Beat on the Dashboard runs Europe/London; the team works Asia/Colombo.** Colombo
   is a fixed UTC+5:30; London shifts between BST and GMT. A crontab hour drifts by an hour
   twice a year.
2. **`lod-workday-tick` runs `{"minute": "*/10"}`** — at :00, :10, :20, :30, :40, :50.
   **It never fires at :45.** A 17:45 push riding this tick actually executes at 17:50.
3. The tick is deliberately frequent *because* the window and deadline are administrator
   settings; every step behind it is idempotent and checks the clock itself.

### The design

Add one step to the existing `lod-workday-tick`. **Do not add a new Beat entry** — the
project's own D07 recovery design and the "avoid duplicate schedulers" requirement point the
same way.

The step:

- computes both cutoffs **in Asia/Colombo** for the current workday, never from a crontab hour;
- fires on the **first tick at or after** the cutoff, and records `checkpoint_cutoff` (the
  09:00 or 17:45 moment) separately from `captured_at` (when it actually read, e.g. 17:50);
- is idempotent per `(workday, checkpoint)` — a second tick sees the push already recorded and
  does nothing;
- holds its own small outbox row so a failed push is retried by a later tick rather than lost
  if the container restarts.

### Exact-boundary behaviour

- A task created at exactly 09:00:00 **is** in the morning snapshot — the comparison is
  `created_at <= cutoff`, matching `outcome_on_completion`, which uses `now <= due_at`.
- Because the tick cannot fire at :45, the 17:45 boundary is evaluated **retrospectively
  against stored timestamps**, never against the moment of execution. That is what makes it
  deterministic and reruns idempotent.

### Missed pushes

If no snapshot for a `(workday, checkpoint)` has arrived by cutoff + 2 hours, the receiver
raises a **missing snapshot** alert. A missing push is a reporting failure, and it is reported
as one — never as an employee's.

---

## 9. Examples

### Successful morning push

```http
POST /v1/snapshots HTTP/1.1
Host: eod-receiver.example
X-EBD-Key-Id: ebd-prod-2026-12
X-EBD-Timestamp: 2026-12-03T03:30:12Z
X-EBD-Nonce: 7f3c9a1e4b2d8c0591ab
X-EBD-Signature: sha256=4a7f...e21c
Idempotency-Key: 2026-12-03:MORNING:1
Content-Type: application/json

{
  "schema_version": "1.0",
  "source": { "system": "ebay-dashboard", "environment": "production",
              "commit": "5297d380", "api_version": "v1" },
  "workday": "2026-12-03",
  "checkpoint": "MORNING",
  "captured_at": "2026-12-03T09:00:04+05:30",
  "checkpoint_cutoff": "2026-12-03T09:00:00+05:30",
  "completeness": {
    "expected_task_count": 25,
    "task_count": 25,
    "complete": true,
    "roster_user_ids": [7, 8, 11, 14, 19]
  },
  "supersedes": null,
  "tasks": [
    {
      "task_id": 48217,
      "assignee_id": 7,
      "assignee_name": "Worker A",
      "task_type": "OPTIMIZATION",
      "workday": "2026-12-03",
      "original_workday": "2026-12-02",
      "carry_count": 1,
      "source_item_id": "405328408223",
      "published_listing_id": null,
      "source_sku": "LED-AC-24W",
      "seller_account": "LEDSone DE",
      "marketplace": "Germany",
      "instruction": "Improve the title and item specifics",
      "assignment_source": "ADMIN_CANDIDATE",
      "created_at": "2026-12-02T17:04:11+05:30",
      "state": "IN_PROGRESS",
      "work_submitted_at": null,
      "due_at": "2026-12-03T17:00:00+05:30",
      "deadline_outcome": "NOT_DUE",
      "verification_outcome": "NOT_APPLICABLE",
      "requires_listing_verification": true,
      "exception": null
    }
  ],
  "update_logs": []
}
```

```http
HTTP/1.1 201 Created

{
  "snapshot_id": "0f3c2a71-9e55-4a1b-9c0e-7d2b4a8e1f30",
  "workday": "2026-12-03",
  "checkpoint": "MORNING",
  "status": "STORED",
  "revision": 1,
  "task_count": 25,
  "captured_at": "2026-12-03T09:00:04+05:30",
  "received_at": "2026-12-03T03:30:13Z",
  "warnings": [],
  "request_id": "rq_01HQ8..."
}
```

### Retry of the same push

```http
HTTP/1.1 200 OK
{ "snapshot_id": "0f3c2a71-...", "status": "DUPLICATE", "revision": 1, "task_count": 25, ... }
```

### Incomplete dataset — flagged, not rejected

```json
"completeness": { "expected_task_count": 25, "task_count": 18, "complete": false,
                  "omissions": [{ "reason": "page_fetch_failed", "detail": "page 2 of 2" }] }
```

```http
HTTP/1.1 202 Accepted

{
  "snapshot_id": "...", "status": "INCOMPLETE", "task_count": 18,
  "warnings": [
    { "code": "count_mismatch", "message": "expected 25 tasks, received 18" },
    { "code": "reporting_suppressed",
      "message": "7 tasks missing. Employee compliance will not be derived from this snapshot." }
  ]
}
```

### Conflict — a different payload for a stored checkpoint

```http
HTTP/1.1 409 Conflict

{ "error": { "code": "snapshot_conflict",
             "message": "A different payload is already stored for 2026-12-03 MORNING.",
             "detail": { "stored_snapshot_id": "0f3c2a71-...", "stored_revision": 1,
                         "resend_with": "supersedes" } },
  "request_id": "rq_01HQ9..." }
```

### Bad signature

```http
HTTP/1.1 401 Unauthorized
{ "error": { "code": "bad_signature", "message": "Signature verification failed." },
  "request_id": "rq_01HQA..." }
```

### Duplicate task id

```http
HTTP/1.1 422 Unprocessable Entity
{ "error": { "code": "duplicate_task_id",
             "message": "task_id 48217 appears 2 times.",
             "detail": { "task_id": 48217, "occurrences": 2 } } }
```

---

## 10. Test plan and acceptance

### Receiver tests

| # | Case | Expected |
|---|---|---|
| R01 | Valid signed push | `201 STORED`, rows persisted |
| R02 | Same key, identical body | `200 DUPLICATE`, no second row |
| R03 | Same key, changed body | `409`, nothing written |
| R04 | New key + `supersedes` | `201`, `revision 2`, **revision 1 still readable** |
| R05 | Signature wrong by one byte | `401 bad_signature` |
| R06 | Unknown key id | `401 unknown_key` |
| R07 | Timestamp 301s old | `401 clock_skew` |
| R08 | Timestamp 299s old | accepted |
| R09 | Replayed nonce | `401 replayed_nonce` |
| R10 | Body 32 MiB + 1 byte | `413`, body never parsed |
| R11 | `task_count` ≠ `expected_task_count` | `202 INCOMPLETE` + both warnings |
| R12 | `roster_user_ids` absent | `202 INCOMPLETE` |
| R13 | Duplicate `task_id` | `422`, nothing written |
| R14 | `captured_at` in the future | `422 bad_timestamp` |
| R15 | `eod_submitted_at` present in body | `400 schema_violation` — the field does not exist |
| R16 | Unknown extra field | `400` (`additionalProperties: false`) |
| R17 | Gzipped body | accepted, signature over compressed bytes |
| R18 | `UPDATE` attempted on `snapshot` by the app role | **permission denied** |
| R19 | No snapshot by cutoff + 2h | missing-snapshot alert raised |
| R20 | 5xx then retry with same key | `201` once, exactly one stored row |

### Reporting tests

| # | Case | Expected |
|---|---|---|
| P01 | Task `COMPLETED` + `CHANGE_DETECTED` | Verified. **EOD columns still empty** |
| P02 | `DATA_UNAVAILABLE` | SOURCE ERROR, never a QA failure |
| P03 | `MANUAL` task with a completion note | REVIEW always |
| P04 | `NEW_LISTING`, id resolves locally | REVIEW with the id noted, never PASS on the claim |
| P05 | Task in evening but not morning snapshot | Flagged as assigned after 09:00 |
| P06 | Roster member with zero tasks | "No tasks assigned", **not** "missing" |
| P07 | Roster member absent from the push | "Not included in snapshot" — never non-compliance |
| P08 | Snapshot flagged INCOMPLETE | Every affected row SOURCE ERROR with the reason |
| P09 | Two employees, same display name | Separated by `assignee_id` |
| P10 | `deadline_outcome = LATE` | Reported as late against **17:00**, not 17:45 |
| P11 | Workbook write | Headers match the template exactly; no column added |

### Acceptance criteria

PASS only when all of the following hold.

1. Both checkpoints land for a full working week with no missing snapshot alert.
2. Stored `task_count` equals the Dashboard's own count for the same workday, checked by
   Dilaikshan against his admin view.
3. A deliberate retry storm produces exactly one stored snapshot per checkpoint.
4. A deliberately truncated push is flagged INCOMPLETE and **no employee appears
   non-compliant** as a result.
5. Every EOD column in the workbook is empty, with the gap stated.
6. Deadline compliance is reported from `deadline_outcome` against 17:00 and is never
   recomputed by the receiver.
7. The application role cannot UPDATE or DELETE a stored snapshot, demonstrated.
8. No Dashboard admin credential exists anywhere in this project.

Any invented threshold, derived EOD, or employee score is an automatic FAIL.

---

## 11. Dependencies and blockers

### 11.1 Blockers — approval needed before any build

| # | Blocker | Owner | Note |
|---|---|---|---|
| B1 | **No hosting for the receiver** | Infrastructure | Needs a TLS endpoint with a stable hostname |
| B2 | **No database provisioned** | Database owner | `order_management_copy` is forbidden (it is the read-only commerce source, and the Dashboard's first architectural rule is that app requests never query it). `ebay_dashboard_prod` / `_dev` are forbidden by the brief. This needs its **own** database |
| B3 | **No object storage** for raw signed bodies | Infrastructure | Optional at first; filesystem is acceptable for a pilot |
| B4 | **Dilaikshan has not agreed to implement the push** | Dilaikshan | This whole design assumes he will |
| B5 | **17:45 vs 17:00 undecided** | Requester / Suman | Section 1.2. Reporting semantics depend on it |
| B6 | **No expected-task rule** | Business owner | Nobody may be marked non-compliant without one |
| B7 | **No working-day calendar** | Business owner | None exists in the Dashboard source |
| B8 | **D7 / BLOS: FAIL** | BLOS owner | `blos.threshold_blos` holds 309 keys, **zero** for eBay or LOD. Report D7 as FAIL / NOT VERIFIED, never PASS |
| B9 | **D1 open, D2 outstanding** | Requester / developer | D2 must be written by the developer without LLM assistance |

Until B1–B3 are resolved, the existing file-based collector snapshots remain the interim
store — already implemented, dated and immutable.

### 11.2 The one change requested to the Dashboard

`lod_task.created_at` (assignment creation time) exists in the database but is **not** in
`LodTaskSerializer`. The push runs in-process with the ORM, so **it can read the field
directly and no serializer change is needed**. Nothing else in this contract requires a
change to Dilaikshan's read API.

### 11.3 What Dilaikshan is being asked to implement

One Celery task, roughly 150 lines, inside his own repository:

1. Read his own `LodTask` queryset for the workday, plus the matching `lod_task_exception`
   rows and the day's `aila_marketplace_update_attempt` rows.
2. Build the JSON in `docs/openapi.yaml`.
3. Sign it (section 4) and POST it.
4. Record the outcome in a small outbox table; retry per section 6.
5. Hook it into the existing `lod-workday-tick` — **no new Beat entry**.

He writes it; this project writes nothing in his repository and changes nothing in his
production application. A reference implementation of the signing and the payload builder can
be supplied as a standalone file for him to review and adapt, if he wants one.

---

## 12. What this design does not claim

**No claim of full EOD validation is made.** The submission source does not exist
(section 1.1), and machine-checkable evidence reaches only one of the three task types
(section 5). What this delivers is a trustworthy pipeline for assignment, activity,
verification and task-deadline timeliness — columns A through D of the Phase 7 separation.

Column E, "employee EOD submitted by 17:45", stays empty until the requester decides between
adopting the existing 17:00 deadline as the day-close and building a genuine submission
record in the Dashboard.
