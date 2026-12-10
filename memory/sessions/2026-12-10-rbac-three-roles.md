# 2026-12-10 (third session) — three access roles, on a branch of their own

Branch **`feature/rbac-three-roles`**, worktree `C:\Users\LED 222\eod-dev\Apirame-RBAC`,
pushed. Four commits: `b1f973e` the model, `7a55652` the enforcement,
`3911586` the assignment tool, `fb1ab35` the records.
**Not deployed** — deliberately; see below.

Contract: `CONTRACT.md` §1.45. Operating note:
`09_Documentation/RBAC_THREE_ROLES.md`.

## What the requester asked for

Three roles and no others: `MAIN_ADMIN`, `DEPARTMENT_HEAD`,
`TEAM_LEADER`. Employee, QA Validator and Supervisor ruled out by name.
Departments to include PH, eBay, Amazon and Digital Marketing. Enforced
server-side. No one reaches another team's or department's data by
editing a URL, a query parameter or an API request.

## What was actually wrong, and it was live

Two roles existed already as `ALL` and `DEPARTMENT`. The third did not
exist at all, and that was a real gap: **`views.ph_workspace` resolved
its team from `?team=` and checked nothing**, so every signed-in reader
could page through all five PH teams' workbooks one query string at a
time. Worse, `workspace.team_for` answers an unrecognised value with the
*registry's default team*, so typing rubbish handed over Team 18's. The
write path read the team from `POST` first — a second way in.

Two more pages were handed `scope` and used it for the navigation only:
the group overview rendered all eight groups with rosters and the
company's headcount in its header, and the schedule monitor handed over
all 26 Windows jobs across every department.

Digital Marketing had scheduled jobs, a pilot file and a Task ID
namespace but **no entry in `contracts.DEPARTMENTS`**, so an access
assignment naming it was accepted and then silently dropped as unknown.

## Three things worth not relearning

1. **An error path can be the way round a check.** Re-check a fallback,
   not only the happy path.
2. **An unauthorised thing and a nonexistent thing must answer the
   same.** A 403 on `?team=23` confirms team 23 exists and has a
   workbook. Both get `Http404`; a reader holding *nothing* gets a 403
   with the reason, because a dead end gets reported as a bug.
3. **Validate by resolving, not by re-implementing.**
   `automation/manage_access.py` asks `access.resolve_scope` what the
   entry it is about to write would grant, and refuses one the app would
   deny. Two sets of rules about one file is how an admin is told an
   assignment is correct while the dashboard reads it as no access.

Also: `config["users"]` holding a string raised `AttributeError`, and the
access file is read on every request — a 500 on every page for every
user. Never a way in. Found by a new test, not by reading.

## Results

| | collected | passed | failed | skipped |
|---|---|---|---|---|
| baseline `70bb68a` | 5045 | 4994 | 2 | 49 |
| `feature/rbac-three-roles` | 5175 | 5124 | 2 | 49 |

Both reconcile exactly against their collected totals. The two failures
are the documented pre-existing pair. 130 net new tests; no existing
test deleted.

## A pre-existing suite fragility, diagnosed and NOT fixed here

`test_department_eod_views.py` followed directly by
`test_ph_workspace_render.py` fails
`test_the_filter_form_is_a_get_form_with_team_and_tab`: the first
resolves `ph_teams.all_teams()` with no `DEPARTMENT_EOD_SHEETS_JSON`, the
`lru_cache(maxsize=1)` keeps that unconfigured roster, and the second's
`all_five_configured` fixture then sets the variable too late — so
`team.can_open` is False and the filter form is never drawn. **Confirmed
identical at `70bb68a` with and without my test files**, so it is not
mine. It does not bite in full-suite order. The fix is one autouse
fixture in `06_QA/conftest.py` calling `ph_teams.all_teams.cache_clear()`;
left alone because conftest is shared with the branch another session is
actively committing to.

## Why it is not deployed

`DEPARTMENT_EOD_ACCESS_JSON` **is** set in Vercel production, and its
contents were not read — it is a hidden secret naming people. Old
`scope` spellings are preserved and tested, so `ALL` and `DEPARTMENT`
holders are unaffected; a `SELF` holder loses team workspaces they were
never meant to reach. Before deploying, run
`python automation/manage_access.py --check` against the live value and
confirm what each person resolves to.

Still owed: the requester's decision on whether `SELF` is withdrawn;
confirmation of the Digital Marketing mapping against the live source;
D1 (unsatisfied, §7 DM-7), D2 (the developer's, no LLM), and the S-series
records. No BLOS key claimed.
