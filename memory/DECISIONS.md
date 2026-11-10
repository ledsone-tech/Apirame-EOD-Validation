# Decisions log

Newest first. One entry per decision: what, why. Add to it; do not rewrite history.

## 2026-11-10

- **Memory in the repo, summaries only, committed to git (once the repo is confirmed private).**
  Why: survives losing the PC. No credentials, sheet ids, staff names or transcripts. `claude/`
  handoff and tracker files are superseded by `memory/`.
- **Sheet layout `new` for all teams; `classic` kept as the rollback.** Switch with `--layout`, or
  `"layout"` per team or at the top of `config/sheets.json`. Original code is tagged
  `sheets-classic-v1`. Why: readability for leads, with a safe way back. The pilot layout was
  visually approved by the user.
- **"Tasks in scope" means one work date:** created that day, closed that day, or created earlier and
  still open. Not a week or month total. Shown as Total, New today, Carried over, Closed today. A
  task created and closed the same day appears in both New and Closed. Why: the old name was
  ambiguous.
- **Auto-closed counts moved from Reason to the Details tab.** Why: a lead cannot act on it, and it
  made rows look alarming.
- **My Work link: a link on every row, fifth column of the main tab,** ids from a local git-ignored
  file built from the sheet-link table via the staff bridge; blank when none. Lead access is not
  verified and "Request access" is accepted. Why: the Reason text already tells leads to check My
  Work.
- **History tab deferred.** Why: only one day of data, no scheduled runs yet, and it needs a
  retention rule because it keeps people's results over time.
- **Schedule rules:** Monday to Friday only; 09:30 shows the previous working day's closing picture,
  15:30 shows today; banner adds "work date" when it differs from the capture date. No holiday
  calendar. Why: at 09:30 today has barely started; the 15:30 run is the one to trust.
- **Run location:** the user's own PC for now (task set to run when next available if it was off),
  an always-on server later.
- **Failure alerts:** the red banner plus a local log file only (counts and plain reasons, no
  names). Email or chat alerts later, when it moves to a server.
- **Capture without Claude:** direct read-only SQL through the existing read-only guard, saved only
  if people, groups and an independent task total agree; a failed capture leaves the last good
  file. Does not need the PH Dashboard database, so that blocker does not hold up the sheets.
- **Owners of blockers come from the project's blocker list; none are invented.** Two new
  blockers (database login, always-on machine) have no recorded owner yet.
