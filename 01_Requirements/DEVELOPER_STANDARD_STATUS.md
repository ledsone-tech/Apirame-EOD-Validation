# Developer Working Standard — status for the AH EOD pilot

Standard: *Developer Working Standard — Daily (D1–D5, D7) & Standing Rules
(S1–S7)*, binding from 2026-11-24.
Date of this record: **2026-12-07**. Nothing below is backdated.

| Item | State | What is missing, and who must supply it |
|---|---|---|
| **D1** — requirement | **NOT SATISFIED** | D1 wants **ONE binary pass/fail rule carrying a number AND a date**, written by the **requesting user** as text on the Developer Dashboard task, plus objective, validation point, benefit, what success looks like, a named requester and a named sign-off person. The request that started this work is a 10-section brief with dozens of criteria — that is a specification, not a D1 rule. **Not drafted here:** a D1 written by the implementer is not a D1. |
| **D2** — developer's own statement | **NOT SATISFIED, AND DELIBERATELY NOT DRAFTED** | D2 must be written by the developer **in their own words with no LLM help**; a generated one is a false compliance record. The facts it has to name are listed below so it can be written quickly and honestly. |
| **D3** — daily entry by 08:30 SL | **LATE** | This work began after 08:30 on 2026-12-07 and no 08:30 plan entry exists for it. Recorded as late; not backdated. |
| **D4** — push to `ledsone-tech` by 15:00 SL | **BLOCKED** | See BLOCKERS B-11: the evidence contains staff names, employee ids, work-account emails and spreadsheet ids. Where it may be committed is an open decision. No repository was initialised. |
| **D5** | **n/a to this pilot** | No deliverable of the kind D5 covers was produced. |
| **D7** — no hard-coded business values | **PARTLY SATISFIED** | The EOD deadline is read at run time from `staging_ai.engine_config.eod_deadline_sl`, not printed into code. The status vocabulary and the timezone offset were moved out of the builder into `03_Data/evidence_pack_*.json` → `status_vocabulary`, where they are declared and sourced. **They are still not BLOS keys.** The nine keys required before any scheduled run are listed at the end of `02_Discovery/SOURCE_TO_FIELD_MAPPING.md`. Three of them (filing deadline, PASS/FAIL rule, priority ladder) have **no value at all** — that is a business gap, not a coding one. |
| **S1–S2** | satisfied | Existing capability was checked before anything was written; see §7 of `02_Discovery/PHASE_A_FINDINGS.md`. No PH or eBay business rule was copied. |
| **S3** — push under 400 code lines / 30 files | satisfied | One new code file (`automation/build_ah_workbook.py`, ~330 lines), one new config file in the Peries repo, and documentation. |
| **S4** — a test that fails when the code is wrong (50+ code lines) | **SATISFIED 2026-12-07 (afternoon)** | `06_QA/test_ah_automation.py`, **28 tests, all passing**. They are not presence checks: five deliberate mutations were applied in memory and **all five were caught by an assertion** — backdated detection forced to False (the B-20 regression), the revision detector silenced, the TARGET gate forced open (which would permit writing to the register), the OPERATIONAL gate forced open (an unapproved live run), and `previous_working_day` reduced to plain yesterday (the weekend bug). The suite also pins the two status vocabularies apart, which is the defect that reported every in-progress task as 0. |
| **S5** | satisfied | Read-only throughout: every database read was a `SELECT` through the read-only MCP; the Google read used the existing credential helper at `auth/spreadsheets` scope and opened a workbook our account cannot edit. |
| **S6** — every tool ships a `SKILL.md` a fresh LLM session can work from | satisfied | `SKILL.md` and `CONTRACT.md` are at the project root. |
| **S7** | satisfied | No credential, no secret and no DSN appears in any file written here; `03_Data/` is git-ignored. |

---

## Facts the developer's D2 must name (supplied as facts, not as prose)

Write D2 in your own words, without an LLM. It has to name:

1. **The existing tool being extended** — *Yarl PH EOD Validation,
   team-configurable* at `C:\Users\LED 222\Peries-EOD-Validation-Team-Configurable`.
   It already serves PH teams 18, 19, 20, 22, 23 plus Digital Marketing and an
   eBay registration, and it is the tool AH is being added to. (Checked — it
   exists; this is not a new system.)
2. **Its `CONTRACT.md`** — `Peries-EOD-Validation-Team-Configurable/CONTRACT.md`.
3. **Its `SKILL.md`** — `Peries-EOD-Validation-Team-Configurable/SKILL.md`.
4. **The code tool you wrote** —
   `Amazon_Team_EOD_Validation/automation/build_ah_workbook.py`, with its own
   `CONTRACT.md` and `SKILL.md` in `Amazon_Team_EOD_Validation/`.
5. **The one thing that is genuinely new**, in one sentence: AH is a
   *department*, not a PH allocation team, so it has no PH team id and its work
   arrives as task rows in a Google register rather than through the PH
   Dashboard.
6. **What you did not do**: no task was published, no trigger installed, no
   Google sheet created or changed, no employee status touched.
