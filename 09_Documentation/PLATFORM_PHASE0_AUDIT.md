# Central Work Management Platform — Phase 0 audit

**Date:** 2026-12-09 · **Commit at audit:** `444cd8e` · **Auditor:** Claude (Opus 5)

Phase 0 of the platform brief: repository audit, source-of-truth mapping,
feature parity matrix, access verification. No staff names appear here —
`CLAUDE.md` forbids committing them — so people are identified by staff id.

Everything below was read from a live source today. Where a thing could not
be verified it says so; nothing here is inferred from the brief's own
description of the system.

---

## 1. Deployment provenance — a gap to close first

| | |
|---|---|
| Production URL | `https://yarl-eod-validation-preview.vercel.app` |
| Serving deployment | `yarl-eod-validation-preview-jeopi0ugq` (production target) |
| Deployed by | Vercel CLI upload of the working directory |
| Git commit recorded on the deployment | **none** |

The brief says not to assume the reported commit still matches the
deployment. It is worse than a mismatch risk: a CLI deploy uploads a
directory, so **no commit is recorded at all**. Nothing ties the running code
to `444cd8e` except this document.

`vercel git connect` would make every future deployment carry its commit.
Until then, rollback and incident review have no provenance, and Section 15's
"logging and monitoring" requirement is not met.

Project is on the Vercel **hobby** plan — see §6.

---

## 2. Source-of-truth mapping, all eight groups

Read from the existing registry (`department_eod.groups`), which derives
status from the pilot configuration files rather than from any claim.

| Group | Kind | Team id | People | Source | Readiness |
|---|---|---|---|---|---|
| team18 | PH | 18 | 5 | Google Sheet | **DASHBOARD_READY** |
| team19 | PH | 19 | 3 | Google Sheet (assumed) | CONFIG_ONLY |
| team20 | PH | 20 | 4 | Google Sheet (assumed) | CONFIG_ONLY |
| team22 | PH | 22 | 3 | Google Sheet (assumed) | CONFIG_ONLY |
| team23 | PH | 23 | 5 | Google Sheet (assumed) | CONFIG_ONLY |
| dm | Department | — | 16 | Google Sheet (assumed) | CONFIG_ONLY |
| ebay | Department | — | 8 | Google Sheet (assumed) | CONFIG_ONLY |
| ah | Department | — | 5 | **Google Firestore** | **SOURCE_BLOCKED** |

Totals: 8 groups, 49 people configured, **1 dashboard built**, 6
configuration-only, 1 source-blocked, 1 roster disagreement.

### Why seven of eight cannot be read today

`config/sheets.json` **does not exist on this machine**. It is the file that
maps a group to a spreadsheet id, and without it no group has a readable
Sheet except Team 18, whose pointer lives outside the repo at
`~/.eod_secrets/team18_delivery.json`.

So Phase 1 ("multi-team read integration") is blocked on configuration, not
on code: the reader already handles any group. Supplying verified spreadsheet
ids is the whole task.

"Google Sheet (assumed)" is the registry's own wording and is honest — the
source kind is inferred from the group being a PH team, not confirmed against
a document anyone has opened.

### Amazon stays disabled

`ah` is Firestore-backed with no service credential present. The brief says
to confirm Firestore before treating a downstream Sheet as authoritative.
Confirmed: it is Firestore, and there is no credential, no BLOCKED-status
source and no submission-time source. It must not be marked enabled.

### Roster disagreement, unresolved

team19 is configured with 3 people in its pilot file and 6 in
`config/teams.json`. Both numbers are kept and reported; neither is
authoritative until someone decides. `config/teams.json` also carries
`staff_id: null` for all 23 people in it, so it cannot be used as an identity
source.

---

## 3. Scheduled automation — claimed versus live

Read from Windows Task Scheduler on this machine (245 tasks, 29 matching).
The brief listed these as "historical reported configurations" to verify.
Two do not match.

| Claimed | Live task | Cadence seen | Last run | Verdict |
|---|---|---|---|---|
| DM 06:06 / 15 min | `PH_Auto_Publish_Gate_Recovery_dm` | 15 min (:06/:21/:36/:51) | today 10:36 | **matches** |
| Team 22 09:03 / 15 min | `..._team22` | 15 min (:03/:18/:33/:48) | today 10:33 | **matches** |
| Team 23 09:00 / 15 min | `..._team23` | 15 min (:00/:15/:30/:45) | today 10:30 | **matches** |
| Team 18 17:45 / 15 min | `..._team18` | next run 17:45 | today 10:17 | matches, window closed for today |
| Team 19 17:48 / 15 min | `..._team19` | next run 17:48 | **30/11/1999** | **NEVER EXECUTED** |
| Team 20 17:51 / 15 min | `..._team20` | next run 17:51 | **30/11/1999** | **NEVER EXECUTED** |

A last-run of 30/11/1999 is the Windows sentinel for "has not run". Gate
recovery for teams 19 and 20 is registered and has never fired. Any claim
that those teams have working gate recovery is false.

### Other live automation found

Ready and running: `DM_Assignment_QA_0600`, `DM_Dashboard_EOD_1755`,
`DM_EOD_Validation_1500`, `eBay_EOD_Baseline_1130`,
`eBay_EOD_Validation_1745`, `Team18_All_Teams_EOD_1755`,
`Team18_Central_Queue_Publisher_0830` / `_1745`,
`Team18_Daily_0900_Validation`, `SCWTS_V2`/`V3` refreshes, `QueueReporting`.

**Disabled:** `Team18_Assignment_QA_0900`, `Team18_EOD_Validation_1500`,
`Team18_EOD_Reconciliation`, `BGCT Hub Auto Publish`. The 09:00 and 15:00
Team 18 jobs named in older documentation are **off**;
`Team18_Daily_0900_Validation` is the one that ran today.

**Six `*_Publish_Request_Worker` tasks are in state Running** (team18-23 and
dm). These are the short-poll workers associated with Google Sheets
read-quota pressure. They are a live dependency of any publishing work and a
known 429 risk.

### Section 15 dependency, stated plainly

Every one of these runs on **this desktop**. The platform's publishing,
validation and gate recovery stop when this machine is off. The brief asks
that such a dependency be explicitly accepted and monitored; today it is
neither documented nor monitored.

---

## 4. Escalation — no approved 09:00 rule exists

The brief asks for "approved 09:00 escalation workflows". Searched
`staging_ai.engine_config` for escalation keys and for any value of the shape
`09:0*`:

* Escalation keys present: `lce_validation_escalate_days = 2`,
  `postage_escalate_days = 7`. Neither is an EOD escalation time.
* Keys or values naming 09:00 as an escalation threshold: **none**.

`staging_ai.eod_escalation_log` exists (`eod_date`, `level`,
`recipient_staff_id`, `silent_staff_ids`, `message`, `http_status`,
`sent_at`, `created_at`) and holds **12 rows, newest 2026-10-26**. The
mechanism exists and has been dormant for about six weeks.

**Conclusion: REQUIRES APPROVAL.** There is no stored 09:00 escalation rule
to implement. Building one would mean inventing a management rule, which the
brief forbids. The deadline that *is* approved and stored is
`eod_deadline_sl = 15:00` (CONTRACT.md §6.2).

---

## 5. Gate and audit infrastructure that already exists

Reuse candidates found in `staging_ai` — none of this needs building:

| Concern | Existing objects |
|---|---|
| Task gates | `task_gate_log`, `task_gate_rule`, `task_gate_shadow`, `v_quality_gate_today` |
| Publishing permit | `send_permit` |
| Publish queue | `content_publish_request`, `v_listing_publish_queue`, `listing_publish_result` |
| Escalation | `eod_escalation_log`, `eod_persist_escalation`, `eod_sheet_escalation_log`, `eod_streak_escalation_log`, `v_aios_escalation_queue_v1` |
| Audit trail | `staff_work_audit`, `llm_write_audit`, `claude_audit`, `v_claude_audit_pending` |
| Caps | `board_open_task_cap = 25` |

Section 12's Audit Logs page and Section 9's gate monitor should read these,
not introduce parallel tables.

---

## 6. Access, credentials and platform constraints

| Item | Verified state |
|---|---|
| PostgreSQL | `order_management_copy` @ `178.18.248.100:5435`, SSL require. Reads work. |
| DB account | `ops_admin` — **write-capable on 1,126 tables**, and its password was exposed in a transcript on 2026-12-09. Not rotated as of this audit. |
| Read-only enforcement | Three levels, server-verified: statement guard, `default_transaction_read_only=on` at connect, `set_session(readonly=True)`. A bypassing write is refused by the server. |
| `apirame_ro` | Role exists and can log in. **No credential available.** |
| Google | OAuth installed-app client, scope `auth/spreadsheets` (**read and write**), personal grant. Headless refresh proven. Not least-privilege. |
| Shared cache | **None provisioned.** `vercel integration ls` → no resources. `DjangoCacheStore` exists and is tested against a shared fake only. |
| Hosting plan | **hobby**. Vercel Terms §4 limits Hobby to personal or non-commercial use and permits shutdown without notice. Not suitable for organizational production; Pro is the minimum. |

---

## 7. Feature parity matrix

Classification per the brief. "Existing implementation" names what is
verified to exist today, not what is planned.

| Feature | Source | Dept | Role | Existing implementation | Web implementation | Status |
|---|---|---|---|---|---|---|
| Read EOD Summary / assignments / updates | Google Sheet | team18 | lead, manager | `department_eod.ph_sheet` | Live in production | **IMPLEMENTED IN WEB** |
| Employee-wise EOD report | Google Sheet | team18 | lead, manager | `ph_report` | Live in production | **IMPLEMENTED IN WEB** |
| Sheet↔board reconciliation | Sheet + `eod_task_alignment_daily` | team18 | lead, manager | `ph_reconcile` | Live in production | **IMPLEMENTED IN WEB** |
| Closure classification (QUALITY_HOLD, PRIME_GATE, SUPERSEDED, REMOVED, WITHDRAWN, REGENERATED, FRESH_START, PENDING, UNCLASSIFIED) | `person_board_post.close_note` | all | lead, QA | `department_eod.completion` | module only, **not yet on a page** | **PARTIALLY IMPLEMENTED** |
| Proof verification (5 conditions + inspected) | `completion_review` | all | QA | `completion.verify` | module only, not yet on a page | **PARTIALLY IMPLEMENTED** |
| Role-based access (ALL / DEPARTMENT / SELF / NONE) | `DEPARTMENT_EOD_ACCESS_JSON` | all | all | `department_eod.access` | Live in production | **IMPLEMENTED IN WEB** |
| Durable Sheet cache | — | all | — | `cache_store.DjangoCacheStore` | code ready, **no backend** | **PARTIALLY IMPLEMENTED** |
| Group registry / readiness | pilot JSON | all | manager | `department_eod.groups` | `/department-eod/groups/` | **IMPLEMENTED IN WEB** |
| Read other 7 groups' Sheets | Google Sheet | 7 groups | lead | reader is group-agnostic | blocked: no `config/sheets.json` | **SOURCE BLOCKED** |
| Amazon source | Firestore | ah | lead | none | blocked: no credential | **SOURCE BLOCKED** |
| Task creation / edit / assign | `person_board_post` via `fn_task_submit` | all | lead | `collector.task_delivery`, Apps Script menu | **not started** | **REQUIRES APPROVAL** |
| Queue validation (12 required fields) | Sheet tab | team18 | lead | `collector.queue_validation`, `queue_rules`, Apps Script `QV_RULES` | not on web | **VERIFIED EXISTING** |
| Task ID issuance | Sheet | team18, dm | lead | `collector.task_id_namespace` | not on web | **VERIFIED EXISTING** |
| Scheduled publishing | Windows Task Scheduler | 6 groups | system | 29 live tasks | not on web | **VERIFIED EXISTING** |
| Gate recovery | `task_gate_*`, `send_permit` | 6 groups | system | `PH_Auto_Publish_Gate_Recovery_*` | not on web | **VERIFIED EXISTING** (teams 19/20 never ran) |
| Escalation lifecycle | `eod_escalation_log` | all | lead, supervisor | table + dormant mechanism | not started | **REQUIRES APPROVAL** |
| Employee scores / PASS thresholds | — | — | — | **none approved** | must not be built | **NOT VERIFIED** |
| Audit trail of web writes | `staff_work_audit`, `llm_write_audit` | all | admin | tables exist | not started | **REQUIRES APPROVAL** |
| Bidirectional Sheet sync | Sheet | all | all | none | not started | **REQUIRES APPROVAL** |

Nothing in this table is marked migrated on the strength of code existing.
Three features are live in production and smoke-tested; two exist as tested
modules with no page yet; the rest are blocked, unapproved, or unbuilt.

---

## 8. What blocks each phase

| Phase | Blocker | Who clears it |
|---|---|---|
| 0 Discovery | **D1 approval and developer-written D2 do not exist.** Neither may be generated. | Apirame (D1), a developer without an LLM (D2) |
| 1 Multi-team read | `config/sheets.json` absent — no spreadsheet ids for 7 groups; Amazon needs a Firestore credential | Apirame / admin |
| 2 Enterprise UI | Not blocked. Largest single piece of remaining work. | — |
| 3 Task management | No approved write contract; writing to an employee Sheet on viewer access is forbidden; `fn_task_submit` path and caps must be honoured | Supervisor |
| 4 Escalation + scheduling | No approved 09:00 rule; teams 19/20 gate recovery never executed; desktop dependency unaccepted | Supervisor |
| 5 EOD + reports | Not blocked for team18; blocked for the rest by Phase 1 | — |
| 6 Migration QA | Needs 1–5, plus Vercel Pro, a rotated credential, `apirame_ro`, and a shared cache | Apirame / admin |

---

## 9. Acceptance criteria not met

Against the brief's own 19 criteria, these fail today and must not be
reported as passing:

1. Only **1 of 8** groups has a verified readable source.
2. Roster disagreement on team19 unresolved; `teams.json` has no staff ids.
3. Task creation, escalation and bidirectional sync are unbuilt and unapproved.
4. Teams 19/20 gate recovery has never executed.
5. No shared cache, so Google quota reliability is unproven.
6. Hosting plan unsuitable for organizational production.
7. A compromised, write-capable DB credential is still valid.
8. No D1 or D2 governance record exists.
9. UI responsive/accessibility checks not performed.
10. No supervisor or QA acceptance recorded.

What **is** verified: Team 18 live read, live reconciliation, role-based
access, closure classification, proof verification, three-level read-only
enforcement, and a production deployment serving real data.
