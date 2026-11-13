# Decisions log

Newest first. One entry per decision: what, why. Add to it; do not rewrite history.

## 2026-11-10

- **Access request to the database owner: schema-wide read on `staging_ai`, plus safety settings,
  with a four-table fallback.** Settings asked for: read-only enforced by the database, no password
  expiry (or a rotation date), all rows visible (row filtering would silently drop people with no
  error), at least 2 connections, queries allowed at least 2 minutes, allowed from the VPN; plus
  questions on how fresh the copy is at 09:30 and 15:30 and on maintenance windows. Why: the aim is
  no "access denied" interruptions. Fallback minimum: the four tables the capture reads
  (`ph_holder_staff_map`, `ph_sheet_link`, `person_board_post`, `person_board_event`), because the
  schema also holds HR-type tables (leave, employment status) and a whole-schema grant may be
  refused. Other databases (PH Dashboard, ledsone) are a separate, later request: they are not used
  by the sheets and sit behind separate firewall rules.
- **Credentials come by Teams direct message and go into `~/.eod_secrets/omc_connection.py`
  (outside the repo).** No `.env` file: the existing code reads that script format and ignores
  environment variables on purpose. `.env` support can be added later if it moves to a server.
- **Run location is the user's own PC on the company network or VPN, for now.** Always-on server and
  failure alerts are later. No deadline stated in the access request.
- **The request goes to the permissions owner only, by Teams;** the PH Dashboard role is listed as
  "later, not urgent" because only the full daily engine needs it. The user reports the My Work
  sheets are accessible now, so that item was dropped from the message.
- **Staff-link fixes are requested, not applied.** Rows stay "not linked" until the owner fixes the
  links; refresh the data afterwards.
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

## 2026-11-13: plain wording for the sheet statuses

- **Labels:** "Review needed" (red), "No update found" (amber), "Nothing to review" (green); sentence
  case. Why: "We couldn't check this" sounded like a tool failure or blamed the person; "No issues
  found" read like a clean bill of health, but proof links are not verified and no pass is issued.
- **Banner note adds "'Nothing to review' is not an approval."** Why: leads might read green as
  approval; management has not approved a scoring policy.
- **Unlinked people keep the amber label** and are told apart by their reason line. A separate label
  is an open question.
- **HR portal daily entry:** one entry per day, filled in the morning with the plan and expected
  benefit ("Not pushed"), updated before 15:00 with commit link and push screenshot. Template in
  `09_Documentation/HR_PORTAL_DAILY_ENTRY.md`. Professional wording, no first person.
