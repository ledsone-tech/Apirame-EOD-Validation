# Identity mapping — approval request

**Date:** 2026-11-30 · **For:** Suman, or the authorised PH data owner
**Raised by:** the multi-team EOD expansion (teams 19, 22, 23)
**Nothing in this document has been written to any database.** All reads
were read-only. No mapping was inserted, altered or confirmed.

---

## Why this is needed

`collector.identity_bridge` resolves a PH allocation employee to a
`staging_ai` staff id on **`ph_staff_user_id` alone** — there is no name
fallback, by design, because one EOD in this project was already attributed
to the wrong person by a near-name match.

Six people across the three new teams cannot be resolved, or are resolved
only on a near name. Until each is confirmed they are reported
**REVIEW / IDENTITY_UNRESOLVED** and excluded from employee-level
conclusions. They are **not** silently dropped: every team's registry
carries an `unresolved_members` block naming them and the reason.

Current coverage: **Thuwaraga 3/6 · Jubista 3/3 · Jasmini 5/6.**

---

## Root cause — found 2026-11-30, and it changes the fix

For **two** of the four unresolved people the bridge row **already exists**.
It carries an **old `ph_staff_user_id`**, and the PH allocation has since
been reassigned:

| Person | `ph_holder_staff_map` has | live `ph_allocation_employee` has |
|---|---|---|
| Thuwaraga | `ph_staff_user_id` **122** → staff_id 135 | **229** |
| Paul Roshan | `ph_staff_user_id` **49** → staff_id 134 | **123** |

So the required action for these two is an **UPDATE of an existing row's
`ph_staff_user_id`**, not the creation of a new mapping. This also explains
why `config/teams.json` looked stale: it mirrors the same old values. Note
that Thuwaraga's stale value, **122, is a Team 18 `staff_id`** (Abinayaa) —
anything that treats it as a staff id crosses teams.

---

## Case 1 — team 19 LEAD · **IDENTITY CONFIRMED 2026-11-30 by the requester**

> **CONFIRMATION RECORDED.** The requester (Apirame) confirmed in
> writing on 2026-11-30 that this lead's **canonical `staff_id` is
> 135**, together with current `ph_staff_user_id` **229**, previous
> **122**, and her Google account. (Paraphrased rather than quoted: the
> original wording named her, and CLAUDE.md line 24 says not to add
> staff names. The `staff_id` is the identity; the name adds nothing
> this document does not already carry.)
>
> | What this settles | What it does NOT settle |
> |---|---|
> | The canonical identity: **`staff_id` 135** is this lead. The `confidence limitation` below is answered — the reassignment is genuine. | The **production database write** to `staging_ai.ph_holder_staff_map` (122 → 229). The requester stated explicitly that this confirmation "does not by itself override Suman's management-signoff or database-write approval requirements". |
>
> So `IDENTITY_MIGRATION_2026-11-30.sql` stays **NOT EXECUTED**. Its
> statement 1 is now confirmed as *correct*, and still unauthorised to
> *run*. It changes no `staff_id`; only the PH-side reference moves.
>
> **The confirmation is usable without that write.** The bridge row under
> the superseded `122` already maps to `staff_id` 135, and the publisher
> check consumes an email → `staff_id` registry, not a
> `ph_staff_user_id`. So authorisation does not wait on the migration;
> only PH-side reporting that keys on `229` does.

### Original request, retained as the record

| | |
|---|---|
| PH `alloc_employee_id` | 144 |
| live `ph_staff_user_id` | **229** |
| proposed `staff_id` | **135** |
| team | 19 (Thuwaraga) |
| directory | staff 135 `Thuwaraga`, Portfolio Holders / Sales team A, joined 2022-10-11 |
| My Work sheet title | **"My Work - Thuwaraga"** — agrees |
| existing bridge row | yes, under the superseded `ph_staff_user_id` 122 |
| **proposed action** | **UPDATE** that row's `ph_staff_user_id` 122 → 229 |
| confidence limitation | the name is unique in the directory and the sheet title agrees, but the `staff_user_id` change itself is **unexplained**: nothing read says when or why 122 became 229. Confirm the reassignment is genuine before applying |

## Case 2 — Paul Roshan (team 19) · PROPOSED, needs confirmation

| | |
|---|---|
| PH `alloc_employee_id` | 148 |
| live `ph_staff_user_id` | **123** |
| proposed `staff_id` | **134** |
| directory | staff 134 `Paul Roshan`, Portfolio Holders / Sales team A, joined 2023-09-08 |
| My Work sheet title | **"My Work - Paul Roshan"** — agrees |
| existing bridge row | yes, under the superseded `ph_staff_user_id` 49 |
| **proposed action** | **UPDATE** that row's `ph_staff_user_id` 49 → 123 |
| confidence limitation | as Case 1 — the reassignment is unexplained by any source read |

## Case 3 — Mathumathy (team 19) · PROPOSED with a real question

| | |
|---|---|
| PH `alloc_employee_id` | 168 |
| live `ph_staff_user_id` | **271** |
| candidate `staff_id` | **364** |
| directory | staff 364 `Mathumathy Velupillai`, **department Merchandising**, team **None**, joined **2026-10-12** |
| My Work sheet title | **"My Work - Mathumathy Velupillai"** — agrees |
| existing bridge row | **none at all** |
| **proposed action** | **INSERT** a new row: `ph_staff_user_id` 271 → `staff_id` 364 |
| **question that must be answered first** | the directory puts this person in **Merchandising**, not in Thuwaraga's team, and they joined 2026-10-12. The PH allocation says team 19. **Which is correct?** If the directory is right, they may not belong on team 19's report at all |

## Case 4 — Neethira Bens (team 23) · CANNOT BE PROPOSED

| | |
|---|---|
| PH `alloc_employee_id` | 169 |
| live `ph_staff_user_id` | **273** |
| candidate `staff_id` | **none** |
| directory | **no row for this name anywhere in `v_staff_directory`** |
| My Work sheet | none — no `v_person_links` row to find |
| existing bridge row | none |
| **proposed action** | **none available.** A bridge row cannot be created without a `staff_id`, and no `staff_id` exists for this person |
| **what is needed** | this employee must first appear in `staging_ai.v_staff_directory`. That is an HR / directory action, upstream of this system. They are also absent from `config/teams.json` entirely, so they are new |

**This is the hardest of the four and the only one that cannot be fixed by
a mapping decision alone.**

---

## Cases 5 and 6 — NAME_NEAR mappings already in use

Both were created by **PH Bot**, both have `confirmed_by = NULL` and
`confirmed_at = NULL`, and both are currently **used for reading** a sheet
while being reported REVIEW.

### Case 5 — Tharsika (team 19)

| | |
|---|---|
| `ph_staff_user_id` | 79 → `staff_id` **163** |
| allocation name | `Tharsika Jaffna` |
| bridge / directory name | `Tharsika (Jaf)` |
| `match_basis` | `NAME_NEAR (Jaffna/Jaf)` |
| My Work sheet title | "My Work - Tharsika (Jaf)" — agrees |
| **why confirmation matters** | three directory rows have a similar name: **136 `Utharsika`** (the Team 18 LEAD), 163 `Tharsika (Jaf)`, 296 `K.Tharsika` (Workflow Automation Team). A loose match here reaches another team's lead |
| proposed action | **CONFIRM** the existing row (set `confirmed_by`/`confirmed_at`) |

### Case 6 — Ilakkiya (team 22)

| | |
|---|---|
| `ph_staff_user_id` | 171 → `staff_id` **198** |
| allocation name | `Illakiya` |
| bridge / directory name | `Ilakkiya` |
| `match_basis` | `NAME_NEAR (Illakiya/Ilakkiya)` |
| My Work sheet title | "My Work - Ilakkiya" — agrees |
| **why confirmation matters** | a spelling difference only, and no other similar directory name was found. Lowest risk of the six |
| proposed action | **CONFIRM** the existing row |

---

## What is being asked

| # | Person | Action | Blocked on |
|---|---|---|---|
| 1 | Thuwaraga | UPDATE `ph_staff_user_id` 122 → 229 | confirm the reassignment is genuine |
| 2 | Paul Roshan | UPDATE `ph_staff_user_id` 49 → 123 | same |
| 3 | Mathumathy | INSERT 271 → 364 | **answer the Merchandising vs team-19 question first** |
| 4 | Neethira Bens | none possible | an HR/directory row must exist first |
| 5 | Tharsika (Jaf) | CONFIRM existing row | a human decision |
| 6 | Ilakkiya | CONFIRM existing row | a human decision |

Separately, and worth recording: **every row in
`staging_ai.ph_holder_staff_map` has `confirmed_by NULL`** — including all
14 mappings that *do* resolve. So no mapping in this system is
management-confirmed today, for any team. `mapping_confirmed` is `false` on
every registry row and a test enforces it.

Approving cases 1, 2, 3, 5 and 6 would take coverage to **5/6 Thuwaraga ·
3/3 Jubista · 5/6 Jasmini**. The 6/6 targets are unreachable until
Neethira Bens exists in the directory.
