# Digital Marketing publishing: installation, activation, rollback

**Status as at 2026-12-03: LIVE, with one human step outstanding.**

| | |
|---|---|
| DM publishers approved | **Muguntha (24)** since 2026-11-23, **Dilaksi (51)** since 2026-12-03 |
| DM worker | **`DM_Publish_Request_Worker`, registered, running, LIVE**, 60s poll, windowless host |
| Heartbeat on the sheet | `Publish Requests!L1`, stamped `LIVE` |
| Publisher dropdown | Muguntha, Dilaksi, Sathees, BOT — synced to the live tab 2026-12-03 |
| DM tasks submitted to `fn_task_submit` | **one**, `TMP-DM-0001` → `BP-589157`, 2026-11-27 13:48:08 |
| Immediate sheet delivery | **LIVE and measured: 12.6s**, `DELIVERED` on the first read — §10. Covers **15 of the 16** roster; staff 24 has no registry row |
| **Outstanding** | the four `.gs` files in §2 — **nobody has confirmed they are installed**, and the `Publish Requests` tab has never received a row, which is what an installed button would produce |

> **The header of this file used to read "NOT ACTIVE".** It was written
> on 2026-11-23 and was already wrong by 2026-11-27, when a DM task was
> published live. A status line that is not re-read is worse than none:
> it was the reason the 2026-11-27 publish went out under the **Team 18**
> namespace (§8) without anybody expecting a DM publish to be possible
> at all.

The Team 18 pipeline this reuses is proven. On 2026-11-20 `TMP-18-0007`
became `BP-337896`: `fn_task_submit` saved it at 09:39:49, the quality
gate said `SENT`, and `person_sheet_position` showed it on staff 85's My
Work sheet at **10:12:35** — 23 minutes later. `TMP-18-0006` →
`BP-320161` took 7 minutes. Nothing about that logic is rewritten for
DM; five values that name Team 18 are parameterised, and that is all.

---

## 1. What is already done

| Piece | State |
|---|---|
| `Publish Requests` tab in the DM workbook | **present**, tab 10, columns from the Apps Script's own `PRQ_COLUMNS` |
| DM Apps Script source | **generated**, 4 files, 45 functions |
| Team-aware worker (`--team dm`) | **implemented**, `--status` verified |
| DM `source_ref` namespace | `DM-QUEUE-<Task ID>` |
| DM `owner_bot` | `DM_QUEUE` |
| DM worker log / heartbeat | `dm_publish_worker.log` / `dm_publish_worker_heartbeat.json` |
| Roster guard | a Team 18 staff id is refused **by name** for a DM publish |
| Delivery verification | `person_sheet_position`, reported apart from submission |
| Tests | 42 in `test_publish_profile.py`, synthetic records only |

---

## 2. Apps Script installation — exact order

Open the **DM workbook** → Extensions → Apps Script. Add each file as a
**new** script file with the name given, paste the contents, Save.

**Order matters.** Apps Script hoists function declarations across every
file before running any top-level statement, so a `var` that calls a
function defined in another file is safe — but a human pasting them out
of order will see "function not found" while half-done and may conclude
something is broken.

| # | New file name | Source | Why this position |
|---|---|---|---|
| 1 | `dm_checkpoint_config` | `09_Documentation/dm_checkpoint_config.gs` | every other file may call `DM_CHECKPOINT_CONFIG_()` |
| 2 | `dm_queue_validation` | `09_Documentation/dm_queue_validation.gs` | defines `qvValidateRow_`, which file 3 calls |
| 3 | `dm_queue_request` | `09_Documentation/dm_queue_request.gs` | the request flow; needs 1 and 2 |
| 4 | `dm_queue_validation_menu` | `09_Documentation/dm_queue_validation_menu.gs` | `onOpen`/`onEdit`; last, so the menu only appears once the rest exists |

Then:

1. Reload the spreadsheet. A **`Task Queue`** menu should appear.
2. Run `qvCheckMenuWiring()` from the editor. It is the only proof the
   menu is wired — a bound script project is not returned by Drive
   search and this project's token is `spreadsheets` scope only, so
   nothing else can confirm it.
3. Authorise the script when prompted. Scopes it asks for:
   `spreadsheets.currentonly` and `script.container.ui`. **It does not
   ask for external request access**, because it makes no outbound call.

### Do NOT install

* **No `dm_queue_publish.gs`.** It does not exist, deliberately. Its
  Team 18 counterpart calls an HTTPS API whose own header says it "is
  not deployed and should not be": the only database credential
  available is write-capable on every table *including the one storing
  publisher authorisation*, so a bearer token in Script Properties
  would let whoever has it approve themselves and publish.
* **No `PH_PUBLISH_API_URL` or `PH_PUBLISH_API_TOKEN`** in Script
  Properties. The DM sheet holds no secret and calls nothing.
* **No Apps Script time trigger for 09:00 or 15:00.** Those checkpoints
  are the Python engine's. A trigger here would be a second scheduled
  run against the same run key.

---

## 3. Approving a DM publisher

Identity is verified; **publishing rights are a separate grant.**

| Label | staff_id | Identity evidence | Approved |
|---|---|---|---|
| Muguntha | 24 | unique match in `v_staff_directory`; `team_lead` names them DM lead; `sub_team_member` lead confirmed_by MD 2026-10-27; named by the project owner | **yes**, account owner, 2026-11-23 |
| Dilaksi | 51 | see §3.1 | **yes**, account owner, 2026-12-03 |
| Sathees | 153 | Satheesvaran, Operations Manager — and `person_board_post` carries `created_by = "Satheesvaran via fn_task_submit"`, so staff 153 demonstrably already publishes through the live gate | **no** |
| MD | — | **NO_STAFF_RECORD.** Appears only as an authority citation on 996 posts (`MD-064`, `MDI-20261027-37`) and in `confirmed_by: "MD (Mani)"` | **cannot be** |

### 3.1 Dilaksi (staff 51) — what was verified, on 2026-12-03

Joined on `staff_id`, never on the name. The name alone would not have
been enough: the directory holds three people whose name begins
`Dila%` — Dilaksi 51, **Dilani 96** (Portfolio Holders) and
**Dilaikshan 268** (Workflow Automation) — and the staff dashboard holds
six more `%dilaks%` addresses belonging to five other people, all but one
of them deleted accounts.

| Source | What it says about 51 |
|---|---|
| `staging_ai.v_staff_directory` | the **only** Digital Marketing row for the name: Dilaksi, Digital Marketing Executive, team SEO, Senior, joined **2022-11-29** |
| `management_aios.staff_dashboard_records` id 51 | Dilaksi, staff_code **DWL 046**, joined **2022-11-29**, Digital Marketing Executive, Senior, `delete_status` false, `is_approved` 1 — and the requested address, on **exactly one** row of that table |
| `registry.staff_contacts` | staff_name Dilaksi, department Digital Marketing, job `SEO_ORGANIC`, staff_code `DWL046`, `ledsone_staff_id` 51. **`company_email` is NULL** |
| `config/dm_pilot.json` roster | staff 51 is already one of the sixteen |
| the DM workbook's own Drive permissions | the same address holds **writer** access, granted by the workbook's owner |

Two of those deserve a note rather than a tick:

* **`registry.staff_contacts.company_email` is NULL for her**, and
  `staff_record.person` has no row for her at all. That registry is
  simply not populated for her, so it neither confirms nor contradicts
  the address; the dashboard record is the only authoritative holder of
  it. Her colleagues' rows in the same table show the house pattern
  `<name>digitweblanka@gmail.com`, and hers carries a trailing `3`.
* **She is not the DM lead.** The lead is staff 24. This grants
  publishing rights to an SEO Executive, on the requester's authority
  and no other. No MD, Operations Manager or Team Lead sign-off for it
  has been produced, and the overlay records that absence in a
  `management_signoff` field rather than leaving it to be assumed.

### 3.2 Being approved is no longer enough to press the button

`collector.task_queue.authorise_click` is checked **before** anything is
written, and refuses a Publish click five ways:

| State | When |
|---|---|
| `BLANK_SESSION_IDENTITY` | Apps Script returned no address. It does that for an anonymous link-holder — see §9 |
| `UNREGISTERED_SESSION_IDENTITY` | no publisher has that Google account on file |
| `SESSION_IDENTITY_NOT_APPROVED` | the account belongs to a named publisher with no approval |
| `UNCONFIRMED_SESSION_IDENTITY` | the queue row names no `Publisher`, so there is no authority to check the click against |
| `SESSION_IDENTITY_MISMATCHED` | an approved publisher clicked a row published under **somebody else's** name |

The last one is the hole this closed. The workbook is writer-shared, the
`Publisher` column is a typed cell, and until 2026-12-03 the worker
authorised that **cell** while merely logging the address of whoever
actually clicked. Anyone with edit access could therefore send a task to
an employee under an approved publisher's authority.

The addresses live in `~/.eod_secrets/dm_publishers.json`, never in the
repository: CLAUDE.md forbids committing staff names and an address is a
name plus a live credential. An address **grants nothing** —
`Publisher.authorised` does not consult it — so the overlay still cannot
approve anybody by supplying one.

**An approved publisher with no address on file is refused at the
button** and still allowed by the 17:45 / 08:30 scheduled passes, which
have no human in them. `--status --team dm` prints which publishers have
an account registered, so that state is visible before somebody meets it
as a refusal.

MD has no account to publish from, so MD can never be a `Publisher`
value. A task raised on MD's instruction is published **by** a named
person who holds an account, **with** the MD reference in the queue's
`Authority Ref` column — which is how the database already records MD's
authority.

To approve one, a human writes `approved_by` and `approved_at` into the
standing overlay outside the repository (same mechanism as Team 18's
`~/.eod_secrets/team18_publishers.json`, keyed to the DM profile). The
overlay may fill **only** those two fields and only for a publisher the
shipped configuration already names — it cannot invent a `staff_id`,
promote a `candidate_staff_id`, or add a publisher.

**Withdraw** by deleting the overlay file.

---

## 4. Activating the DM worker

```
python automation/publish_request_worker.py --status --team dm
```

Should report `writes permitted False` and `approved publishers NONE`
until step 3 is done. Then:

```
# one pass, no writes, reads the tab and reports what it would do
python automation/publish_request_worker.py --team dm --once

# the real thing, after a publisher is approved
python automation/publish_request_worker.py --team dm --once --live
```

`--live` is refused unless the DM delivery file sets `enabled` true and
a publisher is approved. Every guard the Team 18 worker runs still runs:
the twelve required fields, `queue_rules` value checks, the Prime
quality gate, the publisher check, and the
`source_ref = DM-QUEUE-<Task ID>` lookup in `person_board_post` **before
every submission**. One post found → recover the reference, submit
nothing. Two → report for a human. Lookup unavailable → refuse; an
unknown answer is never read as "nothing exists".

---

## 5. Verifying My Work delivery — the part that is not the submission

**A BP Ref in column B does not mean the employee can see the task.**
`fn_task_submit` writes the database; a separate feed renders the My
Work sheet and writes `person_sheet_position`. Observed lag on the three
Team 18 tasks traced: 7 minutes, 23 minutes, and one that was already
there.

So the worker reports two states, never one:

| State | Means |
|---|---|
| `SUBMITTED` | `fn_task_submit` returned a post_id |
| `DELIVERED_TO_MY_WORK` | found in `person_sheet_position` |
| `SUBMITTED_NOT_YET_ON_SHEET` | in the database, not yet rendered — normal for minutes, a problem after an hour |
| `DELIVERY_NOT_VERIFIABLE` | the lookup could not be made. **Not** "not delivered": a source that did not answer is not a sheet without the task on it |

To verify by hand:

```sql
SELECT p.post_id, p.staff_id, p.source_ref, p.created_at,
       g.verdict, sp.first_shown_at, sp.pos
  FROM staging_ai.person_board_post p
  LEFT JOIN LATERAL (SELECT verdict FROM staging_ai.task_gate_log
                      WHERE post_id = p.post_id
                      ORDER BY decided_at DESC LIMIT 1) g ON true
  LEFT JOIN staging_ai.person_sheet_position sp
         ON sp.staff_id = p.staff_id
        AND sp.item_id = 'BP-' || p.post_id::text
 WHERE p.source_ref = 'DM-QUEUE-<the Task ID>';
```

`first_shown_at` non-null is the only proof of delivery. A `verdict`
other than `SENT` means the gate held it and **the employee never saw
it** — which is how BP-294275 was lost on Team 18, accepted and closed
in the same instant with `QUALITY_HOLD` and nothing failing loudly.

---

## 6. Remaining steps, in order

Steps 2, 3 and 6 are **done**. What is left is the part nothing in this
repository can do.

1. **Paste the four `.gs` files** (§2) and run `qvCheckMenuWiring()`. —
   *human action, DM workbook only.* **STILL OUTSTANDING, and it is the
   only thing between here and the end-to-end test.* This project's
   OAuth token is `auth/spreadsheets` scope only, and a bound Apps
   Script project is not returned by Drive search, so **nothing here
   can install it, and nothing here can tell whether it is already
   installed.** The one observable proxy is that `Publish Requests`
   has never held a row.
2. ~~**Approve a publisher** (§3)~~ — done: Muguntha 2026-11-23,
   Dilaksi 2026-12-03, both with a registered Google account.
3. ~~**Set `enabled: true`** in `~/.eod_secrets/dm_delivery.json`~~ —
   done; `--status --team dm` reports `writes permitted True`, no
   blockers.
4. **The end-to-end test, which only Dilaksi can run.** She signs in as
   her own Google account, adds one **genuine** task to `Central Task
   Queue`, chooses **Dilaksi** in the `Publisher` column, validates the
   row from the `Task Queue` menu, and clicks **Publish Selected
   Task**. The worker picks it up within 60s. Nobody else can run this
   for her: forging a `Requested By` address would be fabricating the
   authorisation event the gate exists to check, and a task invented to
   test with would be a production task nobody asked for.
5. **Confirm delivery** with the §5 query on
   `source_ref = 'DM-QUEUE-<her Task ID>'`. `first_shown_at` non-null
   is the proof. Expect the worker's own log to say `delivery DELIVERED`
   within about **15 seconds** of the submission — see §10. The
   `10m53s` this step used to quote was the old path, before the
   publisher rebuilt the feed itself.
6. ~~**Only then** consider a scheduled DM worker~~ — registered
   2026-12-03 as `DM_Publish_Request_Worker`: at logon, `--team dm
   --interval 60 --live`, windowless host, `MultipleInstances
   IgnoreNew`, restart 3 × 5min.

### 6.1 Why the DM worker polls at 60s and not 20s

The Sheets read quota counts **requests per minute per user** across
every automation on this PC, not per script. On 2026-12-02 four publish
workers polling at `--interval 20` held it at its ceiling all day and
**three DM checkpoint runs died on a 429 before touching a tab**. A
fifth 20s worker would make that worse. The installer's default is now
per team — 20s for Team 18, which is unchanged, and 60s for DM.

**The second half of that reasoning has expired, and the value has not.**
It went on: "the database-to-sheet render takes minutes on its own, so a
poll interval below a minute is invisible beside it." Since §10 that
render is **12.6s**, so the 60s poll is now the single largest delay in
the chain — up to 60s of a roughly 75s worst case. It stays at 60
anyway, because the quota ceiling that cost three checkpoint runs has
not moved, and trading a measured outage for 45 saved seconds is an
operator's decision, not a developer's. Lower it by re-running the
installer with `-IntervalSeconds`; nothing in the code pins it.

---

## 7. Rollback

| To undo | Do this | Effect |
|---|---|---|
| Stop publishing, keep the menu | delete the DM publisher overlay | the menu still validates; every publish is refused |
| Withdraw ONE publisher | delete that person's entry from the overlay | their clicks are refused; the other publisher is unaffected |
| Refuse every click without withdrawing an approval | delete `session_emails` from an entry | the scheduled 17:45 / 08:30 passes still run; the button refuses |
| Stop the worker | `Unregister-ScheduledTask -TaskName DM_Publish_Request_Worker`, or `install_publish_request_worker.ps1 -Team dm -Remove` | requests stay `PUBLISH_REQUESTED` and are picked up whenever it next runs. Team 18's worker is a different task name and is not touched |
| Remove the menu | delete the four script files | validation and the request flow go; **no data is touched** |
| Undo a published task | **you cannot, from here.** `fn_task_submit` is a production write | close the post in the source system; the queue row keeps its BP Ref as the record that it happened |
| Stop DM reporting | delete `live_reporting_enabled` from `~/.eod_secrets/dm_delivery.json` | every checkpoint becomes a dry run |

The Team 18 pipeline is unaffected by all of the above. Its four
scheduled jobs, its worker, its overlay and its workbook are untouched
by anything in this document, and `--team` omitted still means Team 18.

---

## 8. OPEN DEFECT: `TMP-DM-0001` was published under the Team 18 namespace

Found 2026-12-03 while verifying Dilaksi's identity. **Not repaired**, in
either the database or the sheet: both would be production writes, and
one of them would be a write to a source system, which this project does
not do.

`Central Task Queue` row 14 reads `TMP-DM-0001` / `BP-589157` / assigned
to Dilaksi / Publisher Muguntha / `SYNCED`. The post it names is real and
was delivered:

| Field | Value | Expected for a DM publish |
|---|---|---|
| `post_id` | 589157 | — |
| `staff_id` | 51 | 51 ✓ |
| `owner_bot` | **`TEAM18_QUEUE`** | `DM_QUEUE` |
| `source_ref` | **`TEAM18-QUEUE-TMP-DM-0001`** | `DM-QUEUE-TMP-DM-0001` |
| `created_by` | **`TEAM18_QUEUE via fn_task_submit`** | `DM_QUEUE via …` |
| gate verdict | `SENT` at 13:48:08 | ✓ |
| `person_sheet_position.first_shown_at` | 13:59:01, again 2026-11-30 06:01 | ✓ |
| `closed_at` | NULL — the task is open | ✓ |

The audit trail shows how: at 13:46 the run was refused with *"staff 24
is not one of the three permitted publishers"*, which is the **Team 18**
config's wording for a staff id it does not know, and at 13:48 the same
Task ID went through. The run was pointed at the DM workbook and the DM
DSN with the Team 18 publishing profile — exactly the cross-team leak
`collector.publish_profile` exists to prevent, reached by omitting
`--team dm`.

**What it costs, and it is not cosmetic.** The duplicate guard looks up
`source_ref` before every submission. A DM-profile publish looks for
`DM-QUEUE-TMP-DM-0001`, which no post carries, so **`TMP-DM-0001` is not
protected against a second submission** — publishing it again would
create a second live task on Dilaksi's board. The DM reconciliation
already says so in its own words, on 2026-11-27 at 14:52:43:

> the queue row claims BP-589157 but no post carries this row's
> source_ref. The reference on the sheet cannot be confirmed and must
> not be trusted.

A hold placed on the `TEAM18_QUEUE` bot in `task_objective_map` would
also silently stop this DM task, and a DM report filtering on
`owner_bot = 'DM_QUEUE'` does not see it.

**Do not republish `TMP-DM-0001`.** The safe repair is a decision for
whoever owns `person_board_post`: either update that one row's
`source_ref` and `owner_bot` in the source system, or retire the Task ID
and never reuse it. Until then the row is recorded here as the known
exception.

---

## 9. OPEN RISK: the DM workbook is writer-shared with *anyone who has
the link*

Read from Drive on 2026-12-03:

```
anyoneWithLink          role=writer     type=anyone
apiramedigit            role=owner
sumandigitweblanka      role=writer
dilaksidigitweblanka3   role=writer     <- Dilaksi, as expected
mugunthadigitweb        role=writer     <- Muguntha, as expected
```

The two named writers are the two approved publishers, which is right.
`anyoneWithLink: writer` is not: anybody holding the URL can edit every
tab, including the `Central Task Queue` rows and the employee-facing
report tabs.

**What the publishing gates do and do not cover.** A link-holder cannot
publish: Apps Script returns a blank address for an account it cannot
identify, so `authorise_click` refuses with `BLANK_SESSION_IDENTITY`
before anything is written, and typing an approved publisher's name into
the `Publisher` column no longer helps them (§3.2). What the gates do
**not** cover is editing: a link-holder can still alter or delete queue
rows and published report data.

**Not changed from here.** This project's OAuth token is
`auth/spreadsheets` scope only and holds no Drive scope, so it cannot
alter sharing — and a production access change on a workbook four people
rely on is the owner's decision, not an automation's. The owner should
set the link role to **Viewer** (or remove link sharing) in the Drive UI
and keep the named writers.

---

## 10. Immediate delivery: the sheet refreshes itself — LIVE 2026-12-03

A published task used to wait on two things no publisher controlled:
`PERSON_SHEET_FEED` rebuilds each person **round-robin, 20 of 114 v2
sheets every 5 minutes**, and Google refreshes an `IMPORTDATA` result on
its own schedule. Measured on the live table the same morning, the spread
between the oldest and newest `built_at` was **35.0 minutes**, and the job
only runs **06:00-19:00 SL** — so a task published at 19:30 reached its
employee the next morning.

The worker now finishes the job itself, after `fn_task_submit` has
returned a real `post_id`:

```
TASK_SAVED -> FEED_UPDATED -> SHEET_REFRESH_PENDING -> DELIVERED
                                            \-> DELIVERY_FAILED
```

`DELIVERED` means **the BP reference was read back from that employee's
own Google Sheet.** Nothing else earns it, and `SHEET_REFRESH_PENDING`
is not a failure — it is a sheet Google has not re-fetched yet.

### 10.1 What was reused, and what was actually broken

The capability was **not written here**. `collector/sheet_refresh.py`,
`PostgresBoardWriter.publish_feed` and `deliver_now` were built for Team
18 on 2026-12-02 and are taken as they are. What was wrong was one line
of wiring:

> `_MyWorkSheets` read `config/team18_mywork_sources.json` whatever team
> it was serving.

**No DM employee is in that file.** So `source_for` returned `None` for
all sixteen and the refresh could only ever answer *"staff N is not in
this team's My Work registry"*. It failed closed — nothing was written to
a sheet it could not identify — but immediate delivery was impossible for
Digital Marketing while every other part of it looked configured. The
registry is now `WorkerConfig.sources_path`, taken from
`TeamProfile.sources_file`, which was already correct per team. This is
the third instance of the same cross-team leak, after `pilot_path` and
`print_status`.

### 10.2 Measured, on a real task, with no task created

Pilot: **staff 51, `BP-589157`** — "Optimise Wire Connectors Collection
Page", a genuine open DM task. The submission path was **not entered**:
no `fn_task_submit`, no `send_permit` spend, no `source_ref` consumed, no
Task ID spent. Only the delivery half ran.

| | |
|---|---|
| feed version | `v2` |
| feed build | `v2: 1 person boards pushed` (that one employee) |
| B4 stamp | `r` 76054 -> 20261203092802 |
| read-back | `BP-589157` at **row 34**, on the **first** read |
| state | **`DELIVERED`** |
| **elapsed** | **12.6 s** |

Her own work was untouched, confirmed by re-reading the sheet after:
**39** refs, **39** column-A updates, **8** proof links, and
`BP-589157`'s own update still reading `BLOCKED`. `write_refresh_cell`
refuses any address but `B4`, and that is asserted twice — in
`plan_refresh` and again in the method that touches the live sheet.

### 10.3 End-to-end, honestly

| Stage | Time |
|---|---|
| Publish click -> worker claims the request | **≤ 60 s** (the poll; see §6.1) |
| gates + `fn_task_submit` | seconds |
| feed rebuild + B4 refresh + read-back | **12.6 s measured** |
| **total, worst case** | **about 75 s** |

Not zero, and not guaranteed: a Google 429 inside the read-back window
costs up to another 62s of hardened retry, and `SHEET_REFRESH_PENDING`
remains a legitimate outcome that the scheduled feed then finishes. The
**06:00-19:00 window no longer applies** — the publisher calls the feed
function directly, so an evening publish is delivered in the evening.

### 10.4 Who this works for

**15 of the 16 DM roster.** Verified live and read-only on 2026-12-03:
for every one of the fifteen, B3 carries a `ph-sheet-feed` URL whose key
**fingerprint matches that employee's own `feed_key` in
`staging_ai.ph_sheet_link`**, and B4 carries the approved
`=IMPORTDATA(B3&"&r=<stamp>")` shape. All fifteen planned `READY`.

* **Staff 24, the DM lead, has no row in the registry.** He has a
  `feed_key`, so his feed rebuilds; only the sheet lookup is missing, so a
  task assigned to *him* still waits for the scheduled feed. Adding his
  sheet id is a one-line registry entry and is **not done here** — the
  file holds live spreadsheet ids, is git-ignored, and nobody has supplied
  that id.
* **Every DM employee is `v2`**, so the known v3 permission gap does not
  touch this team. `fn_job_person_sheet_feed_v2` is **SECURITY DEFINER**
  owned by `dbhub_mcp`, so `ops_admin` may call it with none of the
  underlying table grants; `..._v3` is **not** security-definer and
  `ops_admin` lacks privileges on four `mcp_dbhub` tables it needs. If a
  DM employee is ever moved to v3, `test_no_dm_employee_is_on_the_v3_layout`
  fails — which is the warning that their immediate delivery has stopped.

### 10.5 What is still not proved

Everything above is the **delivery half**. The one thing still unproved
end-to-end is the **Publish click itself**, for the reasons in §6: the
four `.gs` files have never been confirmed installed in the DM workbook,
and only Dilaksi can produce a genuine `Requested By` row carrying her
own address. Nobody else can run that for her without forging the
authorisation event the gate exists to check.
