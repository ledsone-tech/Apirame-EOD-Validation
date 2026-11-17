# HR Portal: User Benefit daily entry (template and rules)

Portal menu: User Benefit, then Add daily entry. One entry per working day, **the same entry is
filled in the morning and updated before 15:00 with the GitHub details**. This file records the form
fields and the wording rules so any session can draft the entry the same way. It holds no names,
links or credentials.

## Form fields (as seen on the portal)

| # | Field | Morning | Before 15:00 (same entry, updated) |
|---|---|---|---|
| 1 | Date | today, DD/MM/YYYY | unchanged |
| 2 | Developer | the developer's name | unchanged |
| 3 | Task user (who benefits) | the group that benefits (for example "Other-PH Leads") | unchanged |
| 4 | Task assigner | who assigned the work (for example "HR") | unchanged |
| 5 | Task | what will be done today, plus `Next:` | what was done, plus `Next:` |
| 6 | User benefit | the benefit expected today | the benefit delivered, with a number if measured |
| 7 | Status | `Task Pending` or `Partially Complete` | final status of the day |
| 8 | Status (choose Leave if you were on leave this day) | normally left on the working choice | unchanged |
| 9 | Evidence / link | project tracker or doc link, or blank | commit link or other proof |
| 10 | Pushed to GitHub? | **Not pushed** | **Yes, pushed** |
| 11 | Repository / branch / commit link | blank | the commit link |
| 12 | Screenshot of the GitHub push | blank (required only when pushed) | attach the push screenshot (paste with Ctrl+V) |
| 13 | Part-day leave (optional) | No part-day leave | unchanged |
| 14 | User feedback | blank | feedback from the user, if any |

Status values: Task Completed, Benefit Handover to user, Benefit Handover Pending, Task Pending,
Partially Complete, Exception, Leave. A status other than Task Completed needs a one-line pending
reason: `Pending: <cause>, waiting on <who or what>, expected <date or next step>`.

## Task line format

`<Project>/Steps - <step name>/Phase NN - <phase name>: <what is done>. Next: <next action>.`

## Writing rules

- Professional tone. No first person ("I"). Use the passive or the project as the subject
  ("The data capture is verified", "Team leads receive...").
- Morning entry states the plan and the expected user benefit. Evening update states what was done.
- Plain words, 2 to 4 short sentences, main result first. Numbers exactly as verified.
- No internal codes, file names or credentials. No invented numbers: if a benefit is not measured,
  say it is expected and "to be measured".
- A dry run is written as "test run (nothing written to the sheets)".

## Daily routine

1. **Morning (before 09:00):** create the entry. Task = today's plan, User benefit = expected
   benefit, Pushed to GitHub = Not pushed, no screenshot.
2. **Before 15:00:** commit and push, then edit the same entry: Task = what was done, Pushed = Yes,
   commit link, push screenshot, final Status.
3. Do not create a second entry for the same day.

## Where the sources are

`memory/RESUME.md` (next steps), `memory/sessions/<date>.md` (what was done), `git log` (commit
links). The drafting skill is `hr-task-update`; its Step 2 must read these project files, not only
the latest commit.
