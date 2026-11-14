# RESUME: read this first

**Last updated:** 2026-11-13, about 09:50 (Asia/Colombo). Overwrite this file at every checkpoint. A fuller handoff for a new session:
`memory/handoff-2026-11-11.md` (older but still valid for background).

## Update 2026-11-13 late (newest) — F-01 and F-02 fixed on a branch, NOT merged, NOT published

Branch **`fix/f01-f02-verdict-and-event-window`**. Committed locally, **not pushed**, `main` untouched.
Requested by the user (Apirame's account) after an independent QA audit; Suman has **not** approved a
live publish. 199 tests pass (was 191; 8 added).

- **F-01 fixed** — `04_Build/collector/sheet_rows.py` `person_verdict()` read 4 of the 14 counters it
  is handed, so a person with every task unverified published as green. It now also reads
  `not_verified` and `in_progress`. `automation/publish_to_sheets.py` `plain_reason()` needed the same
  two counters, or a REVIEW raised only by those published with an **empty reason line**.
  Verified end to end via `--dry-run`: team 18 for work date 2026-11-12 goes from
  (Review 0, No update 4, Nothing to review 1) to **(Review 1, No update 4, Nothing to review 0)**.
  Utharsika now reads "🔴 Review needed · 42 tasks of 53 with no update to check". On 2026-11-13 the
  same row reads 43 of 43.
- **F-02 / F-11 fixed** — the event LATERAL join had **no date bound at all**, so a report for a past
  date absorbed events created after it and was not reproducible. Measured on work date 2026-11-12,
  staff 136: 20 tasks joined an event, **0 dated the work date**, 18 older (oldest 2026-10-29) and
  **2 dated 2026-11-13**. Now bounded to
  `e.at < (DATE '<WORK_DATE>' + TIME '15:00') AT TIME ZONE 'Asia/Colombo'` in **both** copies
  (`mcp_snapshot_queries.sql` and `capture_snapshot.py`). Chose "at or before the cutoff" over "on the
  work date" so a claim carried forward from an earlier day survives — filtering to the same calendar
  date would have deleted carried-forward claims. **This is still open for Suman to confirm.**
  `test_queries_match_the_documented_sql_file` already guards the duplication; it strips `--` comments
  from the .sql file only, so the Python copy must stay comment-free (noted above `GROUPS_SQL`).
- **Tests added (8).** `test_sheet_rows.py`: `not_verified`/`in_progress` never green, plus
  `test_every_counter_the_engine_emits_is_classified`, which fails if a 15th counter is added and never
  read. `test_scheduled_run.py`: the event bound is present in both copies and keyed on `<WORK_DATE>`,
  never on the clock. Confirmed the three F-01 tests fail with the fix reverted.
- **Fixtures corrected.** `_ZERO` / `_COUNTS` in the two test files lacked `not_verified` and
  `in_progress`; the real engines always emit all 14. Kept direct indexing rather than `.get(..., 0)`
  so a missing counter fails loudly — "missing data is never zero" applies to our own code too.
- **Not done, deliberately:** nothing published to Google, no commit pushed, `03_Data/mcp_snapshot_2026-11-12.json`
  is a local git-ignored capture used only for the dry run. F-10 (two My Work feeds intermittently stuck
  on `Loading…` while `mywork_sheet_state` reports `OK UPDATE@A REF@C`), I-01 (the two assignment views
  use different definitions), B-07 (no identity mapping confirmed) and F-12 (no `post_id` in the
  snapshot, so column A/J/K is anchored to row position) are all still open and need decisions, not code.

## Update 2026-11-13 (earlier)

- **09:30 run verified (checked 09:49):** task result 0, log shows a live publish for all 5 teams with
  work date 2026-11-12. Read back from Google: all 5 sheets (teams 18, 19, 20, 22, 23) show
  "Data as of 2026-11-13 09:30" and row counts equal people plus 4 header rows. So the 09:30 run and
  the teams 18, 22, 23 read-back are done. Still not seen: a run with VPN trouble or a sleeping PC.
- New doc: `09_Documentation/HR_PORTAL_DAILY_ENTRY.md` (HR portal daily entry fields and rules).
- **Sheet status labels renamed (uncommitted, 195 tests pass, dry-run only, not yet in Google):**
  red "Needs a look" is now **Review needed**; amber "We couldn't check this" is now **No update
  found**; green "No issues found" is now **Nothing to review**. The banner note also says "'Nothing to
  review' is not an approval." Changed in `automation/publish_to_sheets.py`, the tests and
  `09_Documentation/LEAD_GUIDE.md`. The 15:30 run publishes the new words if the code is in the
  folder. "Why a row shows No update found": no My Work update on any task in scope (an unlinked
  person gets the same colour, but its reason says "Not linked to a staff record"). Team 18 shows 4
  of 5 in this state in every run so far; cause not investigated (offered a read-only breakdown).
- Open question: whether to give unlinked people their own label.
- Remaining: step 5 (add each lead to their own sheet only, send the lead guide; needs the user's
  go-ahead), step 6 (staff links), delete `.env` later.

## Update 2026-11-12 (read this before the older text below)

- **The read-only task-database login arrived** and is in `~/.eod_secrets/omc_connection.py` (outside
  the repo). `SELECT 1` works. The capture script ran against the real database in dry-run mode
  (work date 2026-11-12: 94 groups, 766 tasks, 21 mapped people). Nothing written to Google.
- `.env` (the issuer's copy, repo root) is now git-ignored. Delete it once the scheduled runs are
  proven; the password should live in one place only.
- **Scheduled task `Yarl_PH_EOD_Sheets` is registered** (Mon to Fri 09:30 and 15:30, runs as the
  user, needs the PC on, logged in, on the VPN). It publishes **live** to all 5 sheets, which only
  the user can see. First run: 2026-11-12 15:30, **not yet verified**.
- So steps 1 to 4 of "Next steps" below are done. Remaining: check the first scheduled run (task
  result, log `%LOCALAPPDATA%\yarl_eod_publish.log`, sheet read-back), then step 5 (add each lead to
  their own sheet only, send the lead guide), then step 6 (staff links).
- **First scheduled run verified 2026-11-12 15:30 (checked 15:41):** task result 0, log shows a live
  publish for all 5 teams, snapshot stamped 15:30 by `capture_snapshot.py` (94 groups, 766 tasks),
  teams 19 and 20 read back from Google show "Data as of 2026-11-12 15:30" with the right row counts.
  Not yet seen: the 09:30 run, a run while the PC is on VPN trouble, teams 18, 22 and 23 read back.
- Details: `memory/sessions/2026-11-12.md`.

## State in one paragraph

All five team sheets (teams 18, 19, 20, 22, 23; 23 people) are **live in Google** in the new layout
(slim main tab + details tab + My Work link column), showing data captured on 2026-11-10 at 15:34,
after the 15:00 deadline. Nothing updates by itself: the sheets change only when someone runs the
capture and publish steps. A fully automatic Monday to Friday run (09:30 and 15:30) is **built,
committed and tested with fakes, but not registered and never run against the real database**. It
will run from the user's own PC. It is waiting for a read-only login to the task database, which has
been **requested in a message to the permissions owner (drafted; check whether it was sent)**.

## Done and verified

- Google Sheets publisher for team leads, one private sheet per team; lead guide and setup docs.
- New layout, 3-way task split, rollback switch (`--layout classic`; tag `sheets-classic-v1`),
  My Work link column (21 of 23 people have a link). Verified by reading the live sheets back.
- Rollback tested on the real pilot sheet (new, classic, new).
- Data refresh by hand for 2026-11-10 (14:52 and again 15:34): 871 tasks, 162 groups, 21 mapped
  people; saved file matched an independent database count.
- Today's counts at 15:34 (needs a look / couldn't check / no issues): team 18: 0/4/1,
  19: 3/2/1, 20: 2/2/0, 22: 3/0/0, 23: 4/1/0; total 12/9/2.
- Scheduled-run code (capture, wrapper, schedule helper, work-date banner) and 191 passing tests
  (fake database, fake Google). All committed and pushed, together with `CLAUDE.md` and `memory/`.
- A credentials template exists **outside the repo**: `~/.eod_secrets/omc_connection.py`, with five
  `PASTE_..._HERE` placeholders. Its shape is checked: the tool parses all five keys. It has no real
  values yet.
- Staff-link investigation done (read-only): of the 2 unlinked people, one has a likely directory
  match; the other has only a doubtful one (that record is already linked to an older PH entry that
  is no longer in the PH list). Details are in the message to the permissions owner, not stored here.
- Progress tracker updated (local, untracked file `claude/task-progress-tracker.md`): 19 of 28 steps
  done (68%). It complements this file: the tracker holds the checklist, this file the narrative.

## Uncommitted work

Modified, not committed (2026-11-13): `automation/publish_to_sheets.py`,
`06_QA/tests/test_publish_to_sheets.py`, `09_Documentation/LEAD_GUIDE.md`, new
`09_Documentation/HR_PORTAL_DAILY_ENTRY.md`, and the files in `memory/`. 195 tests pass. (The 2026-11-11 code was committed 2026-11-12.) Commit only when the
user says so. The old `claude/` and `docs_peries/handoff/` folders are untracked on purpose.

## Next steps, in order

0. **Done 2026-11-11 about 15:45:** hand refresh for work date 2026-11-11 (871 tasks, 119 groups,
   21 mapped people; group counts matched the independent count and a database md5 of the groups),
   dry run, then `--live` with the user's go-ahead: all 5 sheets published (13 need a look / 9 couldn't
   check / 1 no issues). Not read back from Google after publishing. Today's 871 equals yesterday's
   871 with a different group count (162 vs 119); each was checked on its own day.

1. **Send the access request** to the permissions owner (message drafted; it asks for a dedicated
   read-only account on the task database, a four-table minimum as fallback, two staff-link fixes,
   and a later PH Dashboard role). Credentials will arrive by Teams direct message. The final long
   and short wording is saved locally, untracked (it names people), in
   `claude/teams-message-permissions-owner.md`; if that file is missing, ask Claude to redraft it from
   this section and re-run the read-only staff-link search.
2. When the values arrive: paste them into `~/.eod_secrets/omc_connection.py` (five lines; keep the
   double quotes; do not change the shape). Then ask Claude to run a `SELECT 1` check, which prints
   nothing secret.
3. Run `python automation/run_scheduled.py --dry-run`. It captures for real (replacing that day's
   snapshot file) but never writes to Google. Compare with the hand capture; totals can differ a
   little because tasks keep changing.
4. Run `automation/schedule_task.ps1`, read the printed block, run it yourself to register the task.
5. Add each team's lead to **their own sheet only**; send `09_Documentation/LEAD_GUIDE.md`.
6. After the two staff links are fixed, refresh the data and republish so the two rows show real
   results and links.

## Blockers (owners as named in `11_Closure/BLOCKERS.md`, dated 2026-11-05, may be stale)

| Blocker | Owner | Stops |
|---|---|---|
| Read-only login to the task database (requested) | permissions / database owner | Unattended capture |
| 2 people with no staff-record link; all other links "derived, not signed off" | permissions owner | Blank links, "not linked" rows |
| Read-only role on the PH Dashboard database (not urgent) | DBA, via the permissions owner | Full daily engine only, not the sheets |
| Scoring policy not approved | management | Any scores (none shown by design) |

Resolved or changed today: the run goes on the user's own PC (on the company network or VPN) for
now, so an always-on machine is a later improvement, not a blocker. The user reports the My Work
sheets are now accessible (not verified by us).

## Not verified

- The capture script against the real database (queries are identical to ones run through the
  connector, but never run directly).
- Whether leads can open the My Work links.
- The scheduled task registered in Windows, and that the PC is on and on the VPN at 09:30 and 15:30.

## Done 2026-11-11 (uncommitted, 195 tests pass)

- `automation/capture_snapshot.py`: a database "permission denied" now gives its own plain reason.
- Same file: a capture saves nothing if anyone mapped in the previous earlier-dated snapshot (and
  still configured) is missing now. Not yet run against the real database.

## Possible improvements (not done)

- Alerts by email or chat, and an always-on server, when the run leaves the user's PC.

## How to refresh the data by hand (no database login needed)

Only possible in a Claude session with the read-only Postgres connector. Run the four queries in
`04_Build/collector/mcp_snapshot_queries.sql` for the work date and the 23 staff user ids in
`config/teams.json`; save the result as `03_Data/mcp_snapshot_<date>.json` (keys `meta`, `bridge`,
`groups`). Check that the group task counts add up to the independent total (query 3) before saving.
Then dry-run, then (with the user's go-ahead) `--live`. Morning captures show the previous working day.

## Gotchas

- The publisher refuses data older than 36 hours: a `--live` run then turns every sheet's banner red
  and leaves the rows alone. `--date YYYY-MM-DD` skips the age check on purpose.
- Until the credentials file is filled in, a run reports "The task database could not be reached."
  (it cannot tell a placeholder from a bad address).
- Every run rewrites the sheets; anything a lead types there is lost (told in the lead guide).
- Large quoted shell heredocs fail in this environment; create big files with the file tools.
- The older `claude/handoff-2026-11-10.md` and `claude/task-progress-tracker.md` are **superseded**
  by this folder and are out of date (they predate the new layout and scheduled run).
