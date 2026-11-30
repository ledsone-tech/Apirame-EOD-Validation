# Security review — `team18_manual_publish.gs`

**Date:** 2026-11-30
**Subject:** a file in the live Team 18 bound Apps Script project with no
copy, generator, test or documentation in this repository.
**Source read:** via `automation/inspect_apps_script.py` (read-only).
Saved outside the repo at `~/.eod_secrets/apps_script_live/`.
**Verdict:** **dormant, unreachable, and must not stay as it is.**
Not an active incident. Not safe to leave indefinitely.

---

## 1 — What it does

| Step | Code |
|---|---|
| 1 | reads `PH_PUBLISH_API_URL` and `PH_PUBLISH_API_TOKEN` from `PropertiesService.getScriptProperties()` |
| 2 | `UrlFetchApp.fetch(endpoint, {headers: {Authorization: "Bearer " + token}, ...})` |
| 3 | on an accepted answer, **writes three cells**: Task ID (col A), BP Ref (col B), `Sync Status = "SYNCED"` (col N) |

Two functions: `publishSelectedTask`, `columnToLetter_`.

---

## 2 — Findings

### F1 — It writes the three protected columns (HIGH)

`Task ID`, `BP Ref` and `Sync Status` are precisely the columns
`qvAssertWritable_` exists to keep the validator out of, so that the
Python reconciliation owns them.

**`CLAUDE.md` and `SKILL.md` both state that the Apps Script "writes no
cell value". For the live project that is false.** The documented
invariant and the deployed code disagree, and the documentation is what
every later decision has been based on.

*Fix:* correct both documents regardless of what happens to the file.

### F2 — A bearer token is reachable from a spreadsheet (HIGH)

A token in script properties is readable by **anyone who can open the
script editor**, which is anyone with edit access to the workbook. They
can print it with one line in the editor.

This is the exact risk the request/worker split was built to remove, and
the risk `test_the_request_script_holds_no_credential` asserts against
for every file this repository generates — a test this file has never
been subject to.

*Compounding:* `team18_queue_publish.gs`'s own header records why that
API is not deployed — the only database credential available is
write-capable on every table, **including the one storing publisher
authorisation**. A token that reaches such an endpoint is a path to
self-approval.

*Fix:* no credential in a spreadsheet-bound script. The worker holds it.

### F3 — A second, divergent rule set (MEDIUM)

| Rule | This file | The system |
|---|---|---|
| Objective | `OBJ-1`, `OBJ-2`, `BOTH` only | `collector.queue_rules`, policed by `test_queue_rules_gs_parity.py` |
| Mandatory fields | hard-coded indices `[3,4,5,6,7,8,9,10,11,17,18,19]` | `collector.queue_validation.REQUIRED`, 12 named fields |

Neither is derived from Python, so nothing fails when they drift. This is
the BP-294275 failure shape: a row reads `OK` locally, reaches
`fn_task_submit`, and is closed instantly by a gate.

*Fix:* if kept, generate it from `queue_rules` like everything else.

### F4 — Team 18 hard-coded (LOW, but blocks reuse)

`/^TMP-18-\d+$/`. Copied to another team it would reject that team's own
ids. It is the reason this file is not ported to teams 19/22/23 even if
the other findings were resolved.

### F5 — It bypasses the approval gate by design (HIGH if ever armed)

It publishes synchronously from the sheet. It does not consult
`publishers.entries`, `collector.publish_profile`, or
`task_queue.resolve_publisher`. Whoever can click it can publish, subject
only to the backend's own checks.

---

## 3 — Why it is not an active incident

Every mitigation below is **measured**, not assumed:

| Mitigation | Evidence |
|---|---|
| **Never executed** | 0 runs for `publishSelectedTask` across 69 recorded executions (~30-day retention) |
| **Unreachable from the UI** | the live menu's "Publish Selected Task" targets **`prqRequestSelected`** — the safe request path. No menu item targets `publishSelectedTask`, and `Code.gs`'s `onOpen` only calls `qvAddMenu` |
| **Inert unless configured** | throws `"Secure publishing API is not configured."` unless BOTH script properties are set and the URL is `https://` |
| **No endpoint published** | the project's one deployment has **0 entry points**; nothing is HTTP-reachable |

So today it can only be run by someone opening the editor and pressing
Run — which is also someone who could paste the same code in themselves.
**It widens no privilege that an editor does not already have.** That is
what makes this a review and not an incident.

---

## 4 — The one thing still unknown (OPEN)

**Are `PH_PUBLISH_API_URL` and `PH_PUBLISH_API_TOKEN` set?**

**Not verifiable through any API** — Apps Script exposes no endpoint for
script properties. This cannot be closed from here, and it is the single
fact that separates "dormant" from "armed".

**Someone must look:** open the workbook → Extensions → Apps Script →
**Project Settings** (gear) → **Script Properties**.

| If | Then |
|---|---|
| both absent | the file is inert. Proceed at leisure with §5 |
| either present | **treat the token as exposed.** Revoke/rotate it at the endpoint, then delete the properties, then §5 |

Also worth checking while in there: the credit for the endpoint. If
`PH_PUBLISH_API_URL` points at something still running, that service
accepts a Bearer token that has been sitting in a spreadsheet.

---

## 5 — Recommendation

**Preferred — delete the file.** Nothing is lost: it has never run, no
menu reaches it, and the request/worker split already does the job
through an approval gate. One action, all five findings closed.

**If it must be kept**, it is a change, not a preservation:

1. Remove the credential path. No `PropertiesService`, no
   `UrlFetchApp`, no Bearer token.
2. Stop writing `Task ID` / `BP Ref` / `Sync Status`; let the Python
   reconciliation own them.
3. Generate the rules from `collector.queue_rules`.
4. Bring it under a generator and a test, like every other `.gs`.
5. Make it consult the publisher gate.

By step 2 it is `prqRequestSelected`, which already exists. **That is the
argument for deleting it.**

**Either way, and independently:** correct the "writes no cell value"
claim in `CLAUDE.md` and `SKILL.md` (F1).

---

## 6 — Not done, and why

**No change was made to the live Team 18 project.** The brief says not
to, and `automation/install_team_apps_script.py` refuses `team18` at
guard 1 so no tool here can do it by accident. Deleting the file, and
any decision in §5, needs the owner's approval.

The credential used to read this is read-only
(`script.projects.readonly`, `script.processes`,
`script.deployments.readonly`). The write-scoped credential exists only
for installing teams 19/22/23 and cannot reach Team 18.
