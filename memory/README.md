# memory/: how to resume this project

This folder is the project's memory. If a session, a terminal or the PC is lost, a new session reads
these files and carries on from the last checkpoint. It is committed to git so it survives losing the
machine.

| File | Purpose | Updated |
|---|---|---|
| `RESUME.md` | One page: where we are, the next step, uncommitted work, blockers. **Read this first.** | Overwritten at every checkpoint |
| `DECISIONS.md` | Dated decisions and the reason for each | Appended when a decision is made |
| `sessions/YYYY-MM-DD.md` | Short summary of that day: done, verified, not verified, learned | During and at the end of the day |
| `handoff-YYYY-MM-DD.md` | A self-contained brief for a brand-new session, with a paste-in start prompt | When a session is closed |

The older `claude/handoff-2026-11-10.md` and `claude/task-progress-tracker.md` are superseded by this
folder. They stay local and untracked (they name people), and are not updated any more.

## When to update

After each finished task or milestone, and before any risky step (a live publish, a schedule
change). Update `RESUME.md` first, then the day's session file. Commit when the user agrees.
The files are only as fresh as the last update, so do not wait until the end of the day.

## What goes in: summaries

State, decisions, numbers that were verified, what was **not** verified, exact next steps, commands
that matter, and gotchas that cost time.

## What must NEVER go in

- Credentials, keys, passwords, connection details, host names.
- Spreadsheet ids or links, My Work sheet ids.
- Staff names or anything that identifies a person. Use team ids and counts.
- Raw transcripts or pasted query results. (Claude Code keeps full local transcripts and can resume
  them on the same PC with `claude --continue` or `claude --resume`.)

Before every commit of this folder, search it for the items above.
