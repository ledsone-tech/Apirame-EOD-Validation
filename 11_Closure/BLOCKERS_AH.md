# Blockers — Amazon Team (AH) EOD pilot, as at 2026-12-07

Each one says what is blocked, what exactly unblocks it, and who can give it.
Nothing here was worked around.

> **B-13 … B-19 are in `BLOCKERS_B13_B19.md`**, raised the same afternoon once
> the real source was identified as Firestore rather than the Google Sheet.
> **B-03 and B-05 below carry dated updates** from that round. The architecture
> evidence is `02_Discovery/PHASE_A2_WEBSITE_FINDINGS.md`.

---

## A. Information this pilot could not obtain

### B-01 · The screenshot was never supplied
**Blocks:** confirming that the UI the requirement describes (profile
selection, progress indicators, a *saved-to-database* indicator) is the “EOD
Register” sheet itself rather than a web form writing into it.
**Why it still matters:** a web form would be a second place a refresh could be
triggered from, and a second place a validation rule could live.
**Unblocked by:** the screenshot, or one sentence from the AH Team Lead saying
whether the team types into the sheet or into an app.
**Who:** the requester, or staff 27 (staff 27).

### B-02 · No per-employee confirmation of `person_id` → `staff_id`
**Blocks:** publishing any Central Queue task to any AH employee.
**State:** all five resolve unambiguously against two independent registries,
and `registry.team_eod` already carries the same `staff_id` on all 283 rows — so
this is *evidenced*, not guessed. It is still not a sign-off, and a wrong
`staff_id` puts one employee's task on another's My Work sheet and spends the
Task ID permanently.
**Unblocked by:** a written confirmation, one line per employee, of the pair
(register `person_id` → canonical `staff_id`), recorded with who confirmed it
and when.
**Who:** the AH Team Lead or the Operations Manager.

### B-03 · No assignment source for AH
**Blocks:** TAB 01 columns 9 (Assigned Date) and 10 (Due Date / Deadline), and
TAB 03 columns 5 (Assigned Tasks) and 6 (Carried-Over Tasks).
**Evidence:** `registry.team_assigned_tasks` holds 15 rows, all `team = 'CPPC'`.
Nothing else in any reachable database records an AH assignment.
**And the obvious workaround does not work:** the register's `Task ID` is a
per-person, per-day, per-category counter, so the same id denotes different
work on different days. Id reuse is not carry-over evidence.
**Unblocked by:** either (a) a stable per-task identity in the register — one id
that stays with a task until it closes — or (b) an AH assignment record the
pilot may read. Both are business decisions.

**UPDATE 2026-12-07, afternoon — (a) exists, in the real source.** Each task row
in Firestore carries a stable unique `id` (e.g. `mxcp7h9i5mf`) alongside the
counter-style `tid`. The Google Sheet export drops it, which is why the morning
pilot could not see it. **Carry-over therefore becomes computable** — the same
`id` present on an earlier date and not yet `done` — so this blocker is reduced
from "impossible" to "needs an approved rule". *Assigned Date* and *Due Date*
remain fully blocked: the application records no assignment event of any kind.
**Who:** the AH Team Lead, with the register's owner.

### B-04 · No approved filing deadline for the AH register
**Blocks:** TAB 03 column 14 (On-Time / Late).
**What exists:** `staging_ai.engine_config.eod_deadline_sl = 15:00`
Asia/Colombo under MD-064, and `eod_deadline_departments` contains `Amazon`.
That is the deadline for updating **My Work sheet items** — *not* for filing a
row in the AH register.
**Explicitly not applied:** the Team 23 / eBay 17:50–17:55 reporting cutoff.
**Unblocked by:** a written, dated statement of the time by which an AH register
row must be filed, recorded as a BLOS key.
**Who:** management (the 15:00 value carries an MD authority; a register
deadline needs the same).

### B-05 · The register cannot evidence when a row was filed
**Blocks:** any lateness verdict, even once B-04 is answered.
**Evidence:** `Last saved` is overwritten by later edits — staff 176's 2026-12-04
rows read `2026-12-05 20:17`, staff 27's read `2026-12-07 10:09`. `Added at`
holds a time of day with no date and its meaning is undocumented.
**Unblocked by:** an append-only entry timestamp (date **and** time) written
once when the row is created and never overwritten.
**Who:** whoever owns the register / the form that writes it.

**UPDATE 2026-12-07, afternoon — explained, not cleared.** The real source has
**no EOD submission event at all**: the website has no submit button and records
no submission. It autosaves on a debounce and shows *"Saved to database"*. The
clocks that do exist are the per-task `at` (`HH:MM`, client clock) and the
Firestore document `_updateTime` (a genuine server timestamp, but of the **last**
write, so it moves every time the day is edited). A lateness verdict therefore
cannot be *read* from any layer — it can only be **defined** by management as a
rule over those clocks, on top of B-04.

---

## B. Gates that must open before any task is published

### B-06 · No approved AH Task ID namespace
`TMP-AH-` is **PROPOSED** in
`Peries-EOD-Validation-Team-Configurable/config/ah_pilot.json`.
`collector.task_id_namespace` refuses a PROPOSED state, by design.
**Unblocked by:** one written instruction naming the prefix *and* the issuing
mode, recorded as `approved_by` / `approved_at`. (The eBay namespace was
approved in exactly this form on 2026-12-04.)
**Collision check already done:** declared prefixes are `TMP-18-`, `TMP-19-`,
`TMP-20-`, `TMP-22-`, `TMP-23-`, `TMP-DM-`, `TMP-EBAY-`. `TMP-AH-` duplicates
none and is not a prefix of any other.

### B-07 · No authorised AH publisher
No `~/.eod_secrets/ah_publishers.json` exists, and the pilot did not create one
— **creating it is the approval**. An identity never authorises anything:
`collector.task_queue.Publisher.authorised` requires `staff_id` **and**
`approved_by` **and** `approved_at`.
**Unblocked by:** the account owner stating in writing that a named person may
publish AH tasks.

### B-08 · AH is not registered in `collector.publish_profile`
The profile list is an explicit tuple in code, so `config/ah_pilot.json` alone
is inert — nothing in the engine addresses AH yet. Registering it means giving
AH its **own** `source_ref` prefix (`AH-QUEUE-`), its own `owner_bot`, and its
own worker log and heartbeat. Sharing Team 18's would make two teams
indistinguishable in `person_board_post`, which is the one table the duplicate
guard reads.
**Unblocked by:** B-06 and B-07 first, then a small reviewed code change with
the regression test that proves isolation.

### B-09 · No production-write authorisation, and no approved PASS/FAIL rule
Two separate things, both absent:
* **Production write.** Publishing creates rows in `person_board_post` and puts
  work on an employee's sheet. That needs its own authorisation, separate from
  everything above.
* **Scoring.** No management-approved AH verification, scoring or PASS/FAIL rule
  exists, so every verdict column in TAB 03 stays `NOT VERIFIED`. A PASS must
  never be issued because a dashboard shows 100% done.

---

## C. Standard and housekeeping gaps

### B-10 · D1 and D2 are not satisfied
See `01_Requirements/DEVELOPER_STANDARD_STATUS.md`. D1 must be written by the
**requesting user** as one dated, binary pass/fail rule with a number; D2 must
be written by the **developer**, in their own words, with no LLM help. Neither
was drafted here, deliberately.

### B-11 · The evidence is not yet in company Git
`03_Data/` holds staff names, employee ids, work-account emails, spreadsheet
ids and employees' own task text, and is git-ignored for that reason. The
documents in `02_Discovery/` and `05_Validation/` name staff and spreadsheet
ids too, so they cannot simply be pushed to a company-readable repository
either. **No repository was initialised and nothing was committed.**
**Unblocked by:** a decision on where AH evidence containing staff names may
live — the Peries repo forbids committing names at all, so either a redacted
copy goes to `ledsone-tech` or a private location is nominated.

### B-12 · The loader is an unknown dependency
`TEAM_EOD_AMAZON` runs somewhere off this PC (`added_by = tharsika`). Its
observed cadence is 16:00 daily plus 20:00 from 2026-12-04, but that is run
history, not a documented schedule, and its five-row drop between 2026-12-05
and 2026-12-06 is unexplained. **Do not build a scheduled AH run on top of it
until its owner, schedule and failure behaviour are known** — a silent loader
failure would otherwise look like an empty EOD day.
