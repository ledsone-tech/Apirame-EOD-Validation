# Handover — eBay Dashboard snapshot push

**For: Dilaikshan, eBay Dashboard owner**
From: eBay Team EOD Validation · 03 December 2026
Status: **design for review. Nothing is built, nothing is deployed.**

---

## What is being asked, in one paragraph

The eBay Team wants a daily EOD validation report. Rather than give that project an Admin
login to your dashboard, we propose the reverse: **your backend pushes a signed snapshot of
All Tasks to an endpoint we run**, twice a day. No credential of yours leaves your system, no
new public read endpoint is created, and your existing permission model is untouched.

**Nothing is being changed in your repository by us.** If you agree, you write the push task;
we run the receiver.

---

## Why you might want this rather than the alternative

| | Pull (we hold an admin login) | **Push (this proposal)** |
|---|---|---|
| Your admin credential | Lives on another machine | **Never leaves your system** |
| Your API surface | Called by an outside client | Unchanged |
| Rate limits / load | Repeated paginated admin calls | One in-process read, one POST |
| If our side is compromised | Attacker has an admin session | Attacker has a write-only snapshot store |
| Revoking access | Rotate the account password | Revoke one key |

---

## What you would implement

One Celery task in your own repo, roughly 150 lines. It hooks into the **existing
`lod-workday-tick`** — we are explicitly not asking for a new Beat entry.

1. Read your own `LodTask` queryset for the workday, plus the day's `lod_task_exception` rows
   and `aila_marketplace_update_attempt` rows.
2. Build the JSON described in `openapi.yaml`.
3. Sign it with HMAC-SHA256 and POST it.
4. Record the outcome in a small outbox table and retry on 429/5xx with backoff
   (5 attempts, ~40 minutes, then alert).

We can supply a reference implementation of the signing and payload builder as a standalone
file for you to review and adapt. You decide what goes in your repository.

### Scheduling detail worth knowing

Two things from your own code shape the design, and we would rather name them than have you
discover them in review:

- `LOD_WORKDAY_TICK_CRONTAB = {"minute": "*/10"}` fires at :00 through :50 and **never at
  :45**. So a 17:45 checkpoint actually executes at 17:50. We handle this by recording
  `checkpoint_cutoff` (the 17:45 moment) separately from `captured_at` (when you really read),
  and by evaluating the boundary retrospectively against stored timestamps.
- Beat runs **Europe/London**; the team works **Asia/Colombo**, which is a fixed UTC+5:30. The
  cutoff is computed in Colombo, never as a crontab hour, for exactly the reason your own
  comment gives about pinned hours.

---

## What we will not do

- Not modify your repository or your production application.
- Not modify `ebay_dashboard_prod` or `ebay_dashboard_dev`.
- Not modify `order_management_copy`. (We considered a table there, then dropped it: it is the
  read-only commerce source, and your first architectural rule is that app requests never
  query it. A table named `ebay_dashboard` living there could never be read by the dashboard
  without breaking that rule.)
- Not build a second task engine, a second verification engine, or a second deadline.

---

## Three things we found that you should sanity-check

We read the repository at commit `5297d380` to build this. Three conclusions matter enough
that we would like you to confirm or correct them.

**1. There is no end-of-day submission anywhere in the backend.** We searched for `eod`,
`end_of_day`, `daily_submission`, `daily_report`, `day_end`, `shift_end` across all 40
`lod_*` / `aila_*` tables and found nothing. The contract therefore has **no EOD field at
all** — deliberately, so nobody can fill it from `COMPLETED` or `CHANGE_DETECTED`.
*Is that right?*

**2. `deadline_outcome` already answers "did they finish on time."** Computed once at
completion against a frozen `due_at` (default 17:00 from the rule profile), with
`OVERDUE_NO_REASON` swept for the silent ones and `lod_task_exception` holding the explained
ones. We carry your verdict and never recompute it. *Is that the intended reading?*

**3. Evidence is very uneven across task types.** Optimization has real automated
before/after evidence. New Listing has none — `published_listing_id` is worker-typed.
Manual/Other has none at all; your own comment says the note is the only record that exists.
So two of three types route to REVIEW. *Does that match your view?*

---

## What we need from you

| # | Item | Why |
|---|---|---|
| 1 | Agreement in principle to write the push task | The whole design rests on it |
| 2 | Review of `openapi.yaml` | Tell us if a field is wrong, misnamed or unavailable |
| 3 | Confirmation of the three findings above | They shape what the report can honestly say |
| 4 | Your Dashboard egress IP, if stable | A second layer beside the signature, not the primary control |
| 5 | A view on `lod_task.created_at` | Not in `LodTaskSerializer`, but the push reads the ORM directly, so we think no serializer change is needed. Confirm? |

---

## What we are still blocked on, on our side

Not your problem, but so you know this is not waiting on you alone: the receiver has **no
hosting and no database provisioned yet**, the 17:00-versus-17:45 question is unresolved with
the requester, there is no approved expected-task rule and no working-day calendar, and D7 is
FAIL because `blos.threshold_blos` holds zero eBay or LOD keys.

---

## Files

| File | What it is |
|---|---|
| `openapi.yaml` | The full contract — endpoints, schema, every field |
| `RECEIVER_API_SPEC.md` | The complete design: architecture, auth, storage, scheduling, tests |
| This file | The short version for you |

Nothing is deployed. Nothing writes to production. This is a design for approval.
