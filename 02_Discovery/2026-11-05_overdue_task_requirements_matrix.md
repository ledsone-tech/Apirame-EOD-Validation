# Overdue task requirements matrix — Apirame, due 04 Nov 2026

Built from the **Details & data** page of each task, not from the shortened
Column F text. Pages are Apps Script HTML-service and render client-side, so
each was rendered in headless Chrome and captured to
`07_Evidence/task_details/<ref>.png`.

Scope confirmed by the operator: the **four circled OVERDUE (04 Nov)** rows —
BP-59557, BP-59559, BP-60417, BP-63089. BP-32931 (overdue 03 Nov) is a
sales/SKU clarification outside the EOD validation scope and is **not**
actioned here. BP-63290 is referenced by BP-59559 as the replacement
validation pack.

Validation run: `python 06_QA/validate_overdue_tasks.py`
Machine-readable result: `05_Validation/2026-11-05_overdue_task_validation.json`

**All four tasks are VALIDATE-only.** Every one says "do not code, dig, build
or repair". Nothing in this run wrote to a production table or to any My Work
sheet.

---

## BP-59557 — 5-minute VALIDATE of the drafted problem card

| Field | Content |
|---|---|
| **Full instruction** | "This is VALIDATE only — do not write code, dig, or repair." Confirm the drafted PROBLEM / VALIDATION / HOW / HOWWORK / PROOF lines match what was actually done. If wrong, write the correction on the sheet. |
| **Drafted PROBLEM** | From GitHub work 3 Nov — `Apirame-ASIN-Net-Sales-Target-Recovery-Growth-Advisor`, **5 commits**. Amazon ASIN net-sales vs target: recovery/growth advisor so under-target ASINs are visible without hand-built sheets. |
| **Drafted HOWWORK** | Reads `ph_dashboard.public.analytics_phnetsalesasin`; **47/47 tests and 92/92 output checks pass**. |
| **Drafted PROOF** | GitHub commit `84c2d0d2be90d6fa77456462d7ac46c4d4f13039` |
| **Acceptance criteria** | A drafted PROBLEM counts only after Apirame writes OK or a correction. She must additionally write **REVIEWED + ROI (time freed) + NEXT (one step)** — explicitly human-only. |
| **Also today** | Row/post 51: work email in column J if blank. Optional: post 32931 (not a blocker). COVER: proposed backup Sebamalai Peries (341), awaiting Vithusali confirmation. |
| **Expected** | OK in column A, or the correction written on the sheet. No new problem card. |
| **Evidence** | `07_Evidence/task_details/BP-59557.png` |

### Verification result

| Drafted claim | Checked against | Actual | Verdict |
|---|---|---|---|
| 5 commits on 3 Nov | GitHub API, repo commit list | exactly **5** commits on 2026-11-03 | **PASS** |
| PROOF commit `84c2d0d2…` | GitHub API | exists, 2026-11-03T11:54:16Z, 9 files | **PASS** |
| Reads `analytics_phnetsalesasin` | ph_dashboard (read-only MCP) | table exists, **186,396 rows**, 19,002 ASINs, 25 PH users, 2022-06 → 2026-11 | **PASS** |
| 47/47 tests pass | repo commit `5298aec2` | titled *"Tests to 47/47: de-pin the restated anchor, cover feasibility and November MTD"* | **PASS** |
| **92/92 output checks pass** | `07_Validation/results/ASIN_Data_Validation_Report.md` | report dated **2026-10-27** (v001) records **"90 assertions — 90/90 PASS"**. The figure **92 appears nowhere** in the repository's reports. | **REVIEW** |
| REVIEWED / ROI / NEXT | — | human-only; not drafted here by design | **REVIEW (Apirame)** |

**Blocker:** none. **Open item:** the 90 vs 92 discrepancy is a genuine
correction for Apirame to make or confirm — either the harness grew to 92
after 27 Oct without the report being regenerated, or the drafted number is
wrong.

---

## BP-59559 — EOD validation: prove live team-list + score jobs (PASS/FAIL only)

| Field | Content |
|---|---|
| **Full instruction** | VALIDATE ONLY what is already DONE and live. Do not code, dig or repair. If something fails, write FAIL + proof and escalate to the build owner (Claude Code executes; Suman supervises). |
| **Prove live (read-only)** | (1) team sub-check job enabled mid-afternoon for the pilot lead, (2) morning list-check function and scheduled window with the five list checks, (3) score report jobs mid/late afternoon with score report and score watch functions. |
| **Expected result** | Morning list check (LIST:136) runs and writes **5 results**. **L01 PASS**; **L02, L03, L04, L05 FAIL because Stage 1 is not built yet.** Record list check live = PASS; L02–L05 = known Stage-1 gaps owned by EOD Port. **Do not escalate those four.** |
| **Access correction (t31u)** | **Do NOT get Supabase access — staff never use Supabase.** Main PG read-only (role `apirame_ro`) + GitHub only. Password path on WA box `/home/box/agent-data/secrets/apirame_ro_312.pgpass` — ask WA/Rajiv, never Discord. |
| **Handover access** | Claude.ai artifact 404 in SL. Use **BP-63290** for checks 1–4 instead. Checks 3–4 only after 15:05 / 15:20. |
| **Evidence** | `07_Evidence/task_details/BP-59559.png` |

### What was outstanding on 04 Nov

Apirame's own note (04 Nov 14:40:48) recorded four jobs as **NOT VERIFIED,
NOT FAILED** — "enabled but not due at check time; `last_run_at` NULL/no
output yet" — and flagged a **process conflict: the 15:00 sheet deadline
precedes the required job windows (15:14 / 15:40 / 16:05 / 16:10).**

That conflict is real and is the reason the task could not be closed on the
day. It is now resolvable because those windows have since passed.

### Verification result (run 2026-11-05)

Source: `staging_ai.job_registry` joined to `staging_ai.job_run_log`,
runs counted since 2026-11-04 00:00 SL.

| Job | 04 Nov status | Runs | Failed | Last run (SL) | Verdict |
|---|---|---|---|---|---|
| `EOD_SUBTEAM_CHECK_1514` | not due | 1 | 0 | 04 Nov 15:14:02 | **PASS** |
| `EOD_SCORE_1540` | not due | 1 | 0 | 04 Nov 15:40:02 | **PASS** |
| `MYWORK_SCORE_1605` | not due | 1 | 0 | 04 Nov 16:05:34 | **PASS** |
| `EOD_SCORE_CHECK_1610` | not due | 1 | 0 | 04 Nov 16:10:35 | **PASS** |
| `EOD_LIST_CHECK` | PASS 07:44 | 25 | 0 | 05 Nov 08:59:02 | **PASS** |
| `LEAVE_MIRROR` | PASS 14:40 | 34 | 0 | 05 Nov 09:53:06 | **PASS** |

**All four previously unverifiable jobs are now proven to have run
successfully. No failed run exists for any of the six.**

Morning list check for today, from `staging_ai.eod_bot_audit_result`:

| Check | Scope | Measured | Verdict | Note |
|---|---|---|---|---|
| EOD-L01 | LIST:136 | 0 | **PASS** | as expected |
| EOD-L02 | LIST:136 | 94 | FAIL | known Stage-1 gap (93 on 04 Nov) |
| EOD-L03 | LIST:136 | 0 | **PASS** | improved; the 6 tasks now have an objective |
| EOD-L04 | LIST:136 | 1 | FAIL | known Stage-1 gap (16 on 04 Nov — improved) |
| EOD-L05 | LIST:136 | 8 | FAIL | known Stage-1 gap (4 on 04 Nov — worsened) |

5 results written → **list check live = PASS.** L02/L04/L05 remain known
Stage-1 gaps owned by EOD Port; per the task these are **not** escalated.

`SUBTEAM:136` wrote **13 checks (EOD-S01…S13) on 04 Nov 15:14, all PASS,
zero failures.**

One correction confirmed: Apirame's note said *"L05 FAIL (4; earlier handover
said 7)"*. The audit table records **4** for 04 Nov, so **her reading was
right and the handover's 7 was wrong**.

**Verdict: PASS.** **Blocker:** none remaining.

---

## BP-60417 — Section 11 list: parts 1–3 live (VALIDATE / INFO)

| Field | Content |
|---|---|
| **Full instruction** | "VALIDATE / INFO only — do not dig or build." Audited live items only. |
| **Claims to prove** | parts 1–3 live: `fn_job_leave_mirror`, `fn_eod_subteam_check`, `fn_eod_list_check`; `EOD_LIST_CHECK` ran 07:45 for team 136; `EOD_SUBTEAM_CHECK_1514`, `EOD_SCORE_1540`, `EOD_SCORE_CHECK_1610` enabled for today; score report counts the general ladder only (R-096). |
| **Explicit exclusion** | Stage 1 enforcement (L02–L05) is NOT live — owned by EOD Port. Do not escalate. |
| **Value** | NOT_MEASURED (added by Prime: the bot stated no value) |
| **Evidence** | `07_Evidence/task_details/BP-60417.png` |

### Verification result

| Claim | Actual | Verdict |
|---|---|---|
| `fn_job_leave_mirror` live | present in `staging_ai` | **PASS** |
| `fn_eod_subteam_check` live | present in `staging_ai` | **PASS** |
| `fn_eod_list_check` live | present in `staging_ai` | **PASS** |
| `EOD_LIST_CHECK` ran for team 136 | 25 runs since 04 Nov, 0 failed; LIST:136 audit rows written 05 Nov 07:46 | **PASS** |
| three jobs enabled | all three `enabled = true`, each with a successful 04 Nov run | **PASS** |

**Verdict: PASS.** **Note:** the handover artifact this task points at
(`claude.ai/artifact/RXWZP3oWNA5AhAezU6F6H1`) is the same one BP-59559 reports
as HTTP 404 in Sri Lanka. It was **not** needed — every claim was verifiable
directly against the database.

---

## BP-63089 — EOD day mark private path, Utharsika pilot (VALIDATE / INFO)

| Field | Content |
|---|---|
| **Full instruction** | "VALIDATE / INFO only — do not dig or build." Audited **dry-run** proof of `fn_eod_day_mark_private p_send=false` for 4 Nov 2026. |
| **Claims to prove** | Pilot members 136, 122, 85, 325, 356 from `eod_pilot_lead_staff_id` + `sub_team_member`; each gets a day mark + quality mark; quality mark = not measured until `fn_completion_review_proven()`; job `EOD_DAY_MARK_1510` enabled 15:10–15:55 SL weekdays; **send_permit `JOB:EOD_DAY_MARK_1510` stays CLOSED until the EOD Bot audit opens it**; live = NOTICE on each My Work sheet + one private DM each + lead digest DM. |
| **Compare** | My Work sheets for 136/122/85/325/356 day-mark NOTICE text, private DM pointers, lead 136 team digest. |
| **Evidence** | `07_Evidence/task_details/BP-63089.png` |

### Verification result

| Claim | Actual | Verdict |
|---|---|---|
| Job exists and enabled, 15:10–15:55 SL | `EOD_DAY_MARK_1510` enabled = true, window 15:10:00–15:55:00 | **PASS** |
| Job has executed | **0 runs** in `job_run_log`; `job_registry.last_run_at` is **NULL** — it has never run | **FAIL** |
| send_permit CLOSED | `JOB:EOD_DAY_MARK_1510` = **CLOSED**, reason *"New sender job added 04 Nov 2026 14:20 SL by Grok Bot t50u — not tested yet"* | **REVIEW** (closed is expected per the task text) |
| Live = NOTICE + DM delivered | `eod_day_mark_send_log` holds **0 rows in total**, 0 for 2026-11-04 — nothing has been delivered to any sheet or DM | **FAIL** |

**Verdict: REVIEW — the task title overstates the state.**

The **dry-run** path is genuinely proven: the task quotes a valid
`p_send=false` run covering the five pilot members. But the row is titled
*"EOD day mark private path **live**"*, and the live path is **not** live —
the job has never executed, nothing has been sent, and the send permit is
CLOSED. The permit being closed is expected and by design; the never-having-run
and zero-sends are the substantive findings.

**This is not an employee failure** — it is a build-state question for the
owner (Grok Bot t50u / EOD Port): the job was registered 04 Nov 14:20 and
marked "not tested yet".

### Independent corroboration of the pilot finding

The dry-run excerpt in this task is an **EOD Bot** output and it independently
confirms this project's own Phase-1 conclusion:

| Member | EOD Bot dry run, 4 Nov | This system's finding |
|---|---|---|
| 136 Utharsika | PARTIAL — 6 of 39 updated; **0 done with proof** | only member with any update events |
| 122 Abinayaa | MISSING — 0 of 21; 0 with proof | no event rows at all |
| 85 Arudchelvi | MISSING — 0 of 25; 0 with proof | no event rows at all |
| 325 Jathisha | MISSING — 0 of 6; 0 with proof | no event rows at all |
| 356 Yathushan | MISSING — 0 of 16; 0 with proof | no event rows at all |

Two independent systems agree: **zero completions with proof across the whole
pilot team**, and only the lead has any sheet activity at all.

---

## Access gaps found while reading these tasks

| Gap | Detail | Owner |
|---|---|---|
| Member My Work sheet URLs | BP-63089's data table lists sheet links for all five members, but the rendered page truncates the IDs and the links sit inside a session-bound Apps Script iframe, so the full IDs could not be extracted. **These sheets exist** — this narrows blocker B-01 from "unknown" to "URLs known to exist, access still required". | Suman |
| `apirame_ro` Postgres role | BP-59559 specifies Main PG read-only role `apirame_ro`, password at `/home/box/agent-data/secrets/apirame_ro_312.pgpass` on the WA box, handed over by WA/Rajiv (never Discord). Not yet held. | WA / Rajiv |
| Handover artifact | `claude.ai/artifact/RXWZP3oWNA5AhAezU6F6H1` returns 404 in SL. Not needed for any verdict above. | EOD Port |
