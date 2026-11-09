# BP-94116 support pack and related notices — closure assessment (06 Nov 2026)

**As of:** 2026-11-06 13:42 Asia/Colombo
**Validator:** Apirame (312) — QA / read-only validation only
**Source:** `order_management_copy` (PostgreSQL 18.6), SELECT only (session READ ONLY + statement screening)
**Sanitised:** no credentials, tokens, sheet-feed keys, DSNs, host addresses or private Sheet URLs

Every notice below was read in full from `staging_ai.person_board_post`
(`text` and `detail`) before any status was proposed. None was judged from its
subject line.

---

## 1. The six confirmations BP-94116 asks for

| # | Claim to confirm | Result | Evidence |
|---|---|---|---|
| 1 | Read-only evidence access is available as stated | **VERIFIED** | Role `apirame_ro` exists, `rolcanlogin = true`, `rolsuper = false`. `has_table_privilege` returns SELECT on **11/11** named evidence tables and `INSERT`/`UPDATE`/`DELETE` **false** on every one. The 7 optional objects are also SELECT-only. |
| 2 | The approved Day-Mark / Sheet validation procedure is documented | **VERIFIED** | Section 11 (CORRECTED) names the live functions and jobs; BP-72419, BP-89467 and BP-94117 set the per-row marks; BP-63089 defines the sheet day-mark acceptance scope and states the Discord DM permit being CLOSED is not a FAIL. |
| 3 | Draft task-to-tool mapping and ready validation queries are present | **PARTIAL** | The read-only queries **are** present and were run: the four BP-63290 queries, and the clone/privilege queries in BP-75540. An explicit **task-to-tool mapping document is not present** in any notice readable on this sheet — BP-94116 asserts "Task-to-tool + RO queries live" but carries no mapping inline and links none. Recorded NOT VERIFIED for the mapping half. |
| 4 | Configurator / Vintage Interior listing-tool integration is explicitly out of scope | **VERIFIED** | Stated three times in the notices themselves: BP-75540 "Do not dig Configurator (**NOT_LINKED**)"; BP-72419 "Do not dig tool-map gaps"; BP-63089 "Do not dig listing-tool map for this PASS". No listing-tool investigation was performed and no employee listing completion was marked PASS. |
| 5 | BP-59559's actual Sheet status and evidence are correct | **FAIL on status, PASS on evidence** | See §3 — the status is **not** correct. |
| 6 | Each related notice has genuinely satisfied its closure requirement | **MIXED** | See §2. |

---

## 2. Per-notice closure readiness

| Notice | Its own closure requirement | Requirement met in substance? | Recorded on the Sheet? | Closure assessment |
|---|---|---|---|---|
| **BP-94116** support pack | Informational; acknowledge as read | Yes — read in full, and its three referenced notices were used | No answer recorded | **Can be acknowledged as read.** Acknowledgement must not claim the task-to-tool mapping was supplied (it was not) or that any integration is complete |
| **BP-72419** validation instructions | "DONE when guide used" | Yes — today's marks followed it | Column A empty; the row's only recorded content is unrelated stray text | **Ready to close** once typed |
| **BP-89467** validation-close notice | "DONE when guide used" | Yes — same guide, used | **No event recorded at all** on this row | **Ready to close** once typed |
| **BP-75540** clone guidance | "DONE when cloned, **or** note Main PG SELECT live — clone optional" | Yes, by the notice's own alternative — no clone performed | No event recorded | **Ready to close on the alternative.** Clone deliberately not performed: optional, and no destination database, ownership or approval was confirmed |
| **BP-94117** team score validation | "Put PASS or FAIL in column A" for today's team score | Yes — team verdict is **PASS**, 10/10 checks | A = `STARTED`, reader returned **`NEEDS_VALIDATION`**, "not applied: validate the task first" | **Verdict ready; write blocked by the validation gate** |
| **BP-94126** BP-59559 follow-up | Close BP-59559 | **No** | Closed by the bot at 12:46:44 | **Closed on a false premise** — see §3 |
| **BP-63290** daily pack | All four checks verified | **No** — checks 3 and 4 not run | A = `STARTED`, not applied (`MYWORK_PROBLEM_CARD_MISSING`) | **Must stay open** |

---

## 3. BP-94126 was closed on a premise that does not hold

`staging_ai.person_board_post` for BP-94126:

```
closed_at  = 2026-11-06 12:46:44.314246+05:30
close_note = SUPERSEDED 06 Nov ~12:40 SL: BP-59559 already DONE PASS
             (Apirame QA). No further action on 94126.
```

That note is **factually wrong** on both counts, as of 13:42 SL:

| Assertion in the close note | Actual record |
|---|---|
| "BP-59559 already DONE" | `person_board_post.post_id = 59559` has **`closed_at = NULL`** — the task is still open |
| "...DONE PASS (Apirame QA)" | The latest sheet answer for BP-59559 is still `progress = DONE`, `action = **NEEDS_VALIDATION**`, timestamped **2026-11-05 15:15** — the mark was never applied, and nothing has been written to that row since |

So BP-94126 was retired as "superseded" while the thing it asked for had not
happened. The QA verdict for BP-59559 *is* correct and *is* published — the
work was done and the evidence exists — but it has never been recorded on the
Sheet, because the row is still behind the `NEEDS_VALIDATION` gate.

**Net effect:** the only notice that was chasing BP-59559 is now closed, so
nothing remains to prompt the fix. Without this being raised, BP-59559 would
sit open and unrecorded with no chaser.

**Owner:** EOD Bot. **Next action:** either reopen BP-94126 or accept
BP-59559's published PASS evidence directly, and clear the
`NEEDS_VALIDATION` gate so the mark can be applied.

---

## 4. The two write gates found on this Sheet

Both are live validation rules, not cosmetic preferences, and both silently
discard a status write:

| Row | Reader action returned | Message |
|---|---|---|
| BP-59559 | `NEEDS_VALIDATION` | "not applied: validate the task first (OK in A, or a lead VALIDATE)" |
| BP-94117 | `NEEDS_VALIDATION` | "not applied: validate the task first (OK in A, or a lead VALIDATE)" |
| BP-63290 | `MYWORK_PROBLEM_CARD_MISSING` | "not applied: write PROBLEM, VALIDATION and HOW on your problem-card row first (what to solve, how you will know it worked, what the LLM should build)" |

The pattern: a status cannot be written to a task row until that row has first
been validated (`OK` in column A, or a lead `VALIDATE`), and BP-63290
additionally requires Apirame's own problem-card row to carry PROBLEM /
VALIDATION / HOW. Rows that were validated first did apply cleanly —
BP-59557 returned `ACCEPTED`, and BP-60417 and BP-63089 returned
`CLOSED_WITH_PROOF` with their evidence URLs intact.

Note also that the EOD Bot's notices instruct `PASS` / `FAIL` in column A,
while the Sheet's own documented vocabulary is `DONE`, `50%`, `STARTED`,
`BLOCKED`, plus `OK` / `VALIDATED` / `CHALLENGE`. `PASS` is not in it. The
working approach has been to type an allowed status in A and carry the explicit
PASS/FAIL verdict in column J, which is free text — that is what the three
applied rows did.

---

## 5. Scope boundaries honoured

- No listing-tool, Configurator or Vintage Interior investigation was performed.
- No employee listing completion was marked PASS.
- No production table, job schedule, scheduler configuration or database
  permission was changed; no database write was issued; no production job was
  triggered manually.
- No other employee's Sheet was modified or read beyond the read-only checks
  the day-mark validation requires.
- BP-75540 cloning was not performed.
