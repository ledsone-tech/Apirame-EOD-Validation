# RESUME: read this first

**Last updated:** 2026-11-10, evening (Asia/Colombo). Overwrite this file at every checkpoint.

## State in one paragraph

All five team sheets (teams 18, 19, 20, 22, 23; 23 people) are **live in Google** in the new layout
(slim main tab + details tab + My Work link column), showing data captured on 2026-11-10 at 15:34,
after the 15:00 deadline. Nothing updates by itself: the sheets change only when someone runs the
capture and publish steps. A fully automatic Monday to Friday run (09:30 and 15:30) is **built and
tested with fakes, but not registered and never run against the real database**, because this PC has
no database connection script.

## Done and verified

- Google Sheets publisher for team leads, one private sheet per team; lead guide and setup docs.
  Pushed: commits `656d47a`, `9fd664c`.
- New layout, 3-way task split, rollback switch (`--layout classic`; tag `sheets-classic-v1` pushed),
  My Work link column (21 of 23 people have a link). Verified by reading the live sheets back.
- Rollback tested on the real pilot sheet (new, classic, new).
- Data refresh by hand for 2026-11-10 (14:52 and again 15:34): 871 tasks, 162 groups, 21 mapped
  people; saved file matched an independent database count.
- Today's counts at 15:34 (needs a look / couldn't check / no issues): team 18: 0/4/1,
  19: 3/2/1, 20: 2/2/0, 22: 3/0/0, 23: 4/1/0; total 12/9/2.
- 191 automated tests pass (fake database, fake Google).

## Uncommitted work

None expected. The scheduled-run code (`automation/capture_snapshot.py`,
`automation/run_scheduled.py`, `automation/schedule_task.ps1`, the work-date banner change, the new
tests, queries 3 and 4 in the capture SQL, and the scheduling docs) was committed and pushed on
2026-11-10 after `CLAUDE.md` and `memory/`. Run `git status` to confirm. The old `claude/` and
`docs_peries/handoff/` folders are untracked on purpose.

## Next steps, in order

1. Get the task-database connection script onto the machine that will run the schedule
   (`~/.eod_secrets/omc_connection.py` or `EOD_OMC_CRED_FILE`). **Owner not recorded; ask.**
2. Run `python automation/run_scheduled.py --dry-run` and compare the capture with a manual one.
   Expect the same totals when run for the same date.
3. Run `automation/schedule_task.ps1`, read the printed block, run it yourself to register the task.
4. Add each team's lead to **their own sheet only**; send `09_Documentation/LEAD_GUIDE.md`.

## Blockers (owners as named in `11_Closure/BLOCKERS.md`, dated 2026-11-05, may be stale)

| Blocker | Owner | Stops |
|---|---|---|
| No read-only login for the task database on the scheduled machine | **not recorded; needs a name** | Unattended capture |
| No always-on machine (currently a personal PC) | **not recorded; needs a name** | Reliable 09:30 and 15:30 runs |
| Leads need access to each person's My Work sheet | permissions owner | The link opens for leads |
| Read-only role on the PH Dashboard database | DBA, via the permissions owner | Full daily engine, roster and listing figures (not the sheets) |
| Identity sign-off; 2 people have no staff record | permissions owner | Blank links, "not linked" rows |
| Scoring policy not approved | management | Any scores (none shown by design) |

## Not verified

- The capture script against the real database (queries are identical to ones run through the
  connector, but never run directly).
- Whether leads can open the My Work links.
- How the live sheets render for leads beyond the user's own visual check of the pilot layout.
- The whole scheduled task registered in Windows.

## How to refresh the data by hand (no database login needed)

Only possible in a Claude session with the read-only Postgres connector. Run the four queries in
`04_Build/collector/mcp_snapshot_queries.sql` for the work date and the 23 staff user ids in
`config/teams.json`; save the result as `03_Data/mcp_snapshot_<date>.json` (keys `meta`, `bridge`,
`groups`). Check that the group task counts add up to the independent total (query 3) before saving.
Then dry-run, then (with the user's go-ahead) `--live`. Morning captures show the previous working day.

## Gotchas

- The publisher refuses data older than 36 hours: a `--live` run then turns every sheet's banner red
  and leaves the rows alone. `--date YYYY-MM-DD` skips the age check on purpose.
- Every run rewrites the sheets; anything a lead types there is lost (told in the lead guide).
- Large quoted shell heredocs fail in this environment; create big files with the file tools.
- The older `claude/handoff-2026-11-10.md` and `claude/task-progress-tracker.md` are **superseded**
  by this folder and are out of date (they predate the new layout and scheduled run).
