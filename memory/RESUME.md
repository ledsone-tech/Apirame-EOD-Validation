# RESUME: read this first

**Last updated:** 2026-11-10, 18:10 (Asia/Colombo), when the session was closed. Overwrite this file at
every checkpoint. A fuller handoff for a new session: `memory/handoff-2026-11-10.md`.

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

None expected apart from this file if it was edited after the last push. Run `git status`. The old
`claude/` and `docs_peries/handoff/` folders are untracked on purpose.

## Next steps, in order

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

## Possible improvements (not done)

- Map a database "permission denied" error to its own plain reason in the log (today it says only
  "A database query failed; nothing was saved.").
- Add a sanity check against the previous snapshot (for example, the number of mapped people must
  not drop). A role that silently sees fewer rows would not raise any error.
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
