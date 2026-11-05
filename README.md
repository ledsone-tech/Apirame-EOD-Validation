# Yarl PH EOD Validation System — Utharsika Team Pilot

Evidence-based end-of-day validation for the Yarl PH Utharsika Team. The
system reads task records, employee claims, listing changes and live listing
state **read-only**, classifies what can actually be evidenced, and publishes
a web dashboard with full provenance.

**Scope:** Utharsika Team only (PH Dashboard team id 18). Timezone
Asia/Colombo. EOD deadline 15:00 on working days.

---

## Mini-AIOS folder structure

| Folder | Contents |
|---|---|
| `01_Requirements/` | Approved technical workflow plan, handover, workflow v1.1 |
| `02_Discovery/` | Phase-1 discovery findings and the source register |
| `03_Data/` | Collected datasets and the PH Dashboard slice |
| `04_Build/` | `collector/` (Python engine) and `webapp/` (Next.js dashboard) |
| `05_Validation/` | Reconciliation records per run |
| `06_QA/` | Test suite, QA runner, QA/error register |
| `07_Evidence/` | Evidence packs supporting each finding |
| `08_Prompts/` | Prompts used for important execution |
| `09_Documentation/` | Data contract, integrations, setup and deployment |
| `10_Capability/` | Reusable capability notes for the parent AIOS |
| `11_Closure/` | Blockers and handover |
| `automation/` | Scheduled daily run (written, not registered) |

---

## Quick start

```bash
# 1. Collect and validate (read-only; writes 03_Data/dataset_<date>.json)
cd 04_Build
python -m collector.extract                 # today, Asia/Colombo
python -m collector.extract --date 2026-11-04

# 2. Run QA (62 rules tests + 15 live invariants -> 06_QA/qa_log.json)
cd ..
python 06_QA/run_qa.py

# 3. Serve the dashboard
cd 04_Build/webapp
npm install          # first time only
npm run build
npm run start -- -p 3977
# open http://localhost:3977
```

Or run everything in one step:

```bash
python automation/run_pilot.py
```

---

## Dashboard pages

| Page | Shows |
|---|---|
| `/` Overview | Date and team selector, totals, coverage, source status |
| `/employees` | One row per member; click a name for their tasks |
| `/tasks` | Every task with filters, the exact failure reason, raw close note |
| `/listings` | Content-change evidence, before/after samples, outcome checks |
| `/quality` | Correction quality — `NOT VERIFIED` with the exact blocker |
| `/reports` | Date-specific EOD report; CSV and PDF export |
| `/qa` | Test IDs, expected vs actual, exact errors, severity, retest status |

Exports: `/api/export/{employees,tasks,listing-outcomes,blockers,dataset}`.

---

## The accounting rules this system enforces

These are not stylistic choices; they are the rules that make the output
defensible.

1. **`closed_at` never proves employee completion.** Every closure is
   classified by cause. System-held, withdrawn, superseded, lead-rejected and
   administrative closures are excluded from achievement and shown separately.
2. **A proof link is not proof.** A DONE claim with a link is
   `COMPLETED_PROOF_UNVERIFIED` until the content is actually checked.
3. **A claim belongs only to its task owner.** An update written by a lead or
   bot on someone else's task is never read as that person's claim.
4. **Pre-existing state is not work.** If a listing already met its target
   before the task was created, that is `OUTCOME_PRE_EXISTING`, not a pass.
5. **Ownership is not action.** Listing changes are attributed to the
   portfolio owner, which does not prove who performed them.
6. **Carried-forward work is never counted as assigned today.**
7. **Missing data is `NOT VERIFIED`, never zero.** No score is emitted until
   management approves a policy.
8. **Timeliness is measured on the work date only**, in Asia/Colombo, and an
   update observed within one poll interval of 15:00 is reported ambiguous
   rather than late.

---

## Safety

- All database sessions are opened `READ ONLY` and every statement is screened
  for mutating keywords before execution (`04_Build/collector/sources.py`).
- Credentials are read from files at runtime and never logged, echoed or
  serialised into any dataset.
- The browser never contacts a database. The dashboard renders a JSON snapshot
  produced on the server.
- Nothing is deployed publicly. The app binds to localhost only.
- QA annotations live in `06_QA/`, separate from source records.

---

## Current state

Phase 1–5 complete; Phase 6 handover in `11_Closure/HANDOVER.md`.

**The headline finding for 2026-11-05 is that zero employee completions can be
verified**, because every pilot-team closure is a system closure and the
employee claim channel is unreadable for four of five members. That is a
source-access finding, not a performance conclusion. See
`11_Closure/BLOCKERS.md`.
