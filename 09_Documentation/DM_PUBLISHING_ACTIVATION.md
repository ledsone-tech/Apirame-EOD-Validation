# Digital Marketing publishing: installation, activation, rollback

**Status: NOT ACTIVE.** No Apps Script is installed in the DM workbook,
no DM publisher is approved, the DM worker has never run live, and no DM
task has reached `fn_task_submit`. Everything below is the procedure.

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
| Muguntha | 24 | unique match in `v_staff_directory`; `team_lead` names them DM lead; `sub_team_member` lead confirmed_by MD 2026-10-27; named by the project owner | **no** |
| Sathees | 153 | Satheesvaran, Operations Manager — and `person_board_post` carries `created_by = "Satheesvaran via fn_task_submit"`, so staff 153 demonstrably already publishes through the live gate | **no** |
| MD | — | **NO_STAFF_RECORD.** Appears only as an authority citation on 996 posts (`MD-064`, `MDI-20261027-37`) and in `confirmed_by: "MD (Mani)"` | **cannot be** |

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

1. **Paste the four `.gs` files** (§2) and run `qvCheckMenuWiring()`. —
   *human action, DM workbook only*
2. **Approve a publisher** (§3). — *human action, file outside the repo*
3. **Set `enabled: true`** in `~/.eod_secrets/dm_delivery.json`. —
   *human action*
4. **Dry pass:** `--team dm --once` with a synthetic Task ID in the
   queue. Confirm it reaches `PUBLISH_REQUESTED` and the worker reports
   what it would do without submitting.
5. **First real publish:** one task, to one employee, `--team dm --once
   --live`. Then run the §5 query and confirm `first_shown_at`.
6. **Only then** consider a scheduled DM worker.

---

## 7. Rollback

| To undo | Do this | Effect |
|---|---|---|
| Stop publishing, keep the menu | delete the DM publisher overlay | the menu still validates; every publish is refused |
| Stop the worker | stop the process; there is no scheduled DM worker to unregister | requests stay `PUBLISH_REQUESTED` and are picked up whenever it next runs |
| Remove the menu | delete the four script files | validation and the request flow go; **no data is touched** |
| Undo a published task | **you cannot, from here.** `fn_task_submit` is a production write | close the post in the source system; the queue row keeps its BP Ref as the record that it happened |
| Stop DM reporting | delete `live_reporting_enabled` from `~/.eod_secrets/dm_delivery.json` | every checkpoint becomes a dry run |

The Team 18 pipeline is unaffected by all of the above. Its four
scheduled jobs, its worker, its overlay and its workbook are untouched
by anything in this document, and `--team` omitted still means Team 18.
