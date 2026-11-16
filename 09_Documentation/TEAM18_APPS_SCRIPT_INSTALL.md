# Team 18 — Apps Script installation runbook

Everything in this file needs a signed-in Google browser session. **It cannot
be automated from this machine**, and no part of it has been run. The three
scripts are syntactically valid (`node --check`, 2026-11-16) and the
Script Properties keys below are read straight out of their source.

| What | Where |
|---|---|
| Target spreadsheet | "Yarl PH — Utharsika Team Central Task Queue & EOD (OPERATIONAL v2, real data)" |
| Spreadsheet id | the operational id in `config/team18_pilot.json` (git-ignored) |
| Owner | `technicaldigitweb@gmail.com` |
| Scripts | `09_Documentation/team18_sheet_setup.gs`, `team18_0900_checkpoint.gs`, `team18_1500_eod.gs` |
| Time zone | `Asia/Colombo` |

**Install in the order below.** `team18_1500_eod.gs` reuses readers defined in
`team18_0900_checkpoint.gs` (`sources_`, `readMyWork_`, `classifyKind_`,
`classifyUpdate_`, `writeBlock_`, `appendRow_`, `isWorkingDay_`, `cutoffFor_`),
so the 09:00 file must be present first or the 15:00 run throws.

---

## Step 1 — create the bound script project

1. Open the operational spreadsheet.
2. **Extensions → Apps Script.** This creates a script bound to this file.
3. Rename the project to `Team 18 EOD`.

There is no API shortcut here. The Apps Script API cannot be used from this PC:
it needs the `script.projects` scope plus "Google Apps Script API" switched on
at <https://script.google.com/home/usersettings>, and the only credential on
this machine is an OAuth **client** with no consent granted yet.

## Step 2 — paste the three files

| Apps Script file | Paste from | Lines |
|---|---|---|
| `Code.gs` (replace all) | `09_Documentation/team18_sheet_setup.gs` | 359 |
| new file `Checkpoint0900.gs` | `09_Documentation/team18_0900_checkpoint.gs` | 818 |
| new file `Eod1500.gs` | `09_Documentation/team18_1500_eod.gs` | 422 |

Add a file with **+ → Script**. Keep the names; nothing depends on them, but
the handover refers to them.

Save (Ctrl+S) after each paste.

## Step 3 — structure, time zone and protections

Run **`setupTeam18Sheet`** once (Run menu → `setupTeam18Sheet`) and approve the
authorisation prompt.

> **Measured 2026-11-16 by `06_QA/verify_sheet_structure.py` against the live
> workbook — this is not a prediction:**
>
> | Property | Live value | Wanted |
> |---|---|---|
> | time zone | **`America/Los_Angeles`** | `Asia/Colombo` |
> | locale | `en_US` | — |
> | named ranges | **0** | the script's set |
> | protected ranges | **0** across all 9 tabs | the generated columns |
> | frozen header rows | 4 on every tab | 4 ✓ |
>
> `setupTeam18Sheet` has definitively **not** run. The workbook is ~13.5 hours
> behind Colombo, so every `TODAY()` formula is on the wrong date. Re-run that
> script to confirm the fix; it exits non-zero while the time zone is wrong.
>
> Dropdowns are **not** checked by that script (data validation needs grid
> data, which it does not request). Their absence from its report is not
> evidence they are missing — check the Task ID dropdown by eye.

This is the step that fixes the time zone. Until it runs, `TODAY()` is a day
behind Colombo and the Work Date column shows the wrong date. It also applies
the named ranges, the protected generated columns, the report-tab and archive
protections, and the Task ID dropdown — none of which an uploaded `.xlsx` can
carry.

Leave the `EDITORS` list empty for now: with it empty the protections stay in
warning-only mode, so nobody is locked out while the pilot settles.

## Step 4 — store the five My Work sheet ids

The scripts never hold a sheet id in their body. They read Script Properties
under the key `mywork.<staffId>`:

| Key | Employee | Staff id |
|---|---|---|
| `mywork.85` | Arudchelvi | 85 |
| `mywork.122` | Abinayaa | 122 |
| `mywork.136` | Utharsika | 136 |
| `mywork.325` | Jathisha | 325 |
| `mywork.356` | Sathiyasivam Yathushan | 356 |

The five live ids are in the git-ignored `config/team18_mywork_sources.json`.
They are deliberately not written here.

Two ways to set them:

* **Preferred — no secret left in the script.** Project Settings → *Script
  Properties* → add the five rows by hand.
* **Or** fill the blanks in `setSources_()` in `Checkpoint0900.gs`, run it once,
  then blank them again and save. Its own return message tells you to.

Verify with Run → `sources_`. It throws and names every employee whose id is
missing, so a silent partial setup is not possible.

## Step 5 — dry runs, before anything is scheduled

| Run | Function | What it must show |
|---|---|---|
| 09:00 | `runAssignmentCheckDryRun` | 5 employees; `SOURCE_UNAVAILABLE` for any feed still showing `Loading…`; no write to the Employee Task Updates tab |
| 15:00 | `runEodCheckDryRun` | every row `AS_OF_TIME_NOT_VERIFIABLE`; DONE claims reported as claims, never as verified; no score, no PASS/FAIL |

**Compare the 09:00 dry run against the verified figures for 2026-11-16**
(measured from the real feeds on this machine, Python side):

| Employee | In scope | Overdue | Note |
|---|---|---|---|
| Arudchelvi | 35 | 22 | |
| Abinayaa | — | — | `SOURCE_UNAVAILABLE`, feed stuck on `Loading…` |
| Utharsika | 34 | 14 | plus 12 team-oversight rows, excluded from her own work |
| Jathisha | 8 | 6 | |
| Yathushan | 4 | 2 | |
| **Total** | **81** | **44** | 0 unstructured; 0 updates verifiable by 09:00 |

### The live 09-00 tab is stale — do not reconcile against it

The tab currently in the workbook was written at **10:46 on 2026-11-16**, before
two fixes landed. Read it as history, not as the expected output:

| Column | Live tab | After the fixes |
|---|---|---|
| `Snapshot At` | header present | renamed **`Cutoff At`** — the value was always the 09:00 cutoff, never the moment the feeds were read. The read time is in the A1 banner. |
| `New Assignments Today` | `0` for all five | `NOT_VERIFIABLE` when no database facts were supplied; the real counts for 2026-11-16 are 0 / 1 / 1 / 1 / 0 |
| `Blocked Before Delivery` | column absent | present — would have shown **34** gate-held posts |
| `Assignment Evidence` | column absent | present — `VERIFIED` or `NOT_VERIFIABLE` |

Today's 09:00 moment has passed, so **nothing was rewritten**: any write now
would be a reconstruction presented as a 09:00 observation, which the brief
forbids. The first honest run is tomorrow's trigger, or a same-day run before
09:00.

A mismatch means the Apps Script and the Python engine disagree and must be
reconciled **before** either is trusted. The likeliest cause is column E: it
carries the row's *source* ("your team's tasks to check" marks a sub-team
lead's oversight rows), and counting those as the lead's own work inflates
Utharsika to 46/26 and invents a P0 that belongs to someone else.

## Step 6 — triggers: NOT YET

Do not create the time-based triggers. They need separate approval.

Both installers are intentionally private (`installTrigger_`,
`installEodTrigger_` — the trailing underscore keeps them out of the Run
dropdown, so neither can be started by a mis-click). When approval exists, run
them from the editor:

| Function | Fires | Calls |
|---|---|---|
| `installTrigger_` | ~09:05 `Asia/Colombo`, daily | `runAssignmentCheck` |
| `installEodTrigger_` | ~15:10 `Asia/Colombo`, daily | `runEodCheck` |

Apps Script triggers are bound to the time zone, not to a clock offset, so they
need no daylight-saving handling. Colombo has no DST in any case.

Each file also has a matching delete helper that removes every trigger it owns,
which is the rollback.

## Known gap — the holiday calendar

`HOLIDAYS` in `team18_0900_checkpoint.gs` is an **empty array**. Both jobs
therefore treat every Monday–Friday as a working day, including public
holidays. No approved holiday calendar has been supplied, so none has been
invented. Add the real dates as ISO `yyyy-MM-dd` strings before the triggers go
live, or accept that a public holiday will be reported as a day with no
updates.

## Who runs what, once live

| Job | Mechanism | Runs as | Needs the PC on? |
|---|---|---|---|
| 09:00 Assignment QA | Apps Script trigger, Google's servers | the account that authorised the script | no |
| 15:00 EOD Validation | Apps Script trigger, Google's servers | same | no |

That is why Apps Script is the right mechanism for these two and Windows Task
Scheduler is not: the existing `Yarl_PH_EOD_Sheets` style task only runs while
this PC is on, awake and on the VPN. **Do not register a Windows task for the
09:00/15:00 Team 18 jobs as well** — two schedulers writing the same tabs would
double-write the archive.

Failures surface in the Apps Script execution log
(Apps Script editor → *Executions*) and in the `Validation Errors` tab, which
every run appends to.
