# The three access roles

Confirmed by the requester on 2026-12-10, and these three only.

| Role | Sees | Assigned with |
|---|---|---|
| `MAIN_ADMIN` | every department, every team | nothing else needed |
| `DEPARTMENT_HEAD` | the departments listed, and every team inside them | `departments` |
| `TEAM_LEADER` | the teams listed, and **no department page** | `teams` |

No Employee, QA Validator or Supervisor role exists. The requester ruled
all three out by name, and `test_access_roles.py` fails if one appears.

## Why a team leader gets no department page

This looks like an omission and is not. Every department page is either
department-wide or narrowed to **one** team's roster — `ph-utharsika` is
narrowed to Team 18's five people. Handing that page to the leader of
Team 23 would show them another team's rows. What a team leader gets is
the **PH Workspace** for their own team, which is per-team and reads that
team's own workbook.

## Where access is assigned

`config/department_eod_access.json`, which is git-ignored because it names
people. The tracked template is `config/department_eod_access.example.json`.

```bash
python automation/manage_access.py --check        # validate, show everyone
python automation/manage_access.py --assign jsmith --role DEPARTMENT_HEAD \
    --departments ebay                           # dry run
python automation/manage_access.py --assign jsmith --role TEAM_LEADER \
    --teams team23 --write                       # and save
python automation/manage_access.py --revoke jsmith --write
```

Nothing is written without `--write`. Every entry the tool is about to
write is checked by resolving it through `department_eod.access` itself, so
it cannot save an assignment the application would then deny.

**On a deployment the application reads `DEPARTMENT_EOD_ACCESS_JSON`, not
the file.** Set that variable to the new contents. It is read per request,
so a change takes effect without a rebuild — but it is an environment
change, not a page in the app, and the reason is in the next section.

## What is NOT here, and why

**There is no in-app page for managing accounts or assignments.** A page
would have to write somewhere. The dashboard's database role is
`apirame_ro` and READ ONLY (`CONTRACT.md` §3.1), the deployment's
filesystem is ephemeral, and no approved writable store exists. An in-app
editor would therefore either need a privilege this project does not have,
or would save assignments that vanish on the next restart. Access that
silently reverts is worse than access that has to be typed. So the file is
the record and `manage_access.py` is the editor.

**Django groups and permissions are not used for this.** On 2026-12-08
production's `auth_permission` table held no row for any of the host app's
six labels, so a check on a Django permission would have denied every
non-superuser. `compat.PERMISSION` is therefore `None` by default, and the
access file carries an optional `"permission"` key for the day one exists
and is approved. `access.py` is written so that switching to groups later
changes that one module.

## The slugs and keys that can be assigned

Departments: `ph-utharsika`, `amazon-ah`, `ebay`, `digital-marketing`,
`graphic-designing`. An unrecognised slug is dropped, not honoured.

Teams: `team18`, `team19`, `team20`, `team22`, `team23`. These are the
only teams with a registry to check a name against, so `TEAM_LEADER` can
be assigned in PH only — there is nowhere else a team could be verified,
and inferring one from a job name or a person's name is exactly what the
requester ruled out.

`digital-marketing` was added on 2026-12-10. It was the only one of the
four departments the requester named that had no registry entry, which
meant an assignment naming it was accepted and then silently dropped as
unknown. Its source mapping is `PROVISIONAL` and **its figures have not
been read against the live source** — see `contracts.py` for exactly what
is owed.

## How a wrong entry behaves

Default deny, every time, and never a partial widening:

- no entry → no access
- unknown role → no access
- `DEPARTMENT_HEAD` with no usable department → no access
- `TEAM_LEADER` with no usable team → no access
- a `role` and a `scope` that disagree → **no access.** Not the narrower
  of the two: two answers about one person's access is a question for a
  human, and taking either silently is how the wrong person gets in
- a malformed `users` value → no access, and the page still loads. It used
  to raise `AttributeError`, which is a 500 on every page for every user,
  because the access file is read on each request

## The older `SELF` scope

Still honoured, so that a redeploy cannot lock out whoever holds it today.
It is **not** one of the three roles: `scope.role` is `""` for it, and the
assignment tool labels it "not one of the three roles". It grants one
person's own rows, and only in the teams whose **approved** roster names
their `staff_id` — which is Team 18's five people and nobody else, because
`config/teams.json` establishes `expected_staff_ids` for Team 18 only. A
team whose roster is not established is excluded, never guessed at.

Whether `SELF` should be withdrawn is the requester's decision, not an
engineering one. It is recorded as owed in `CONTRACT.md`.

## What this does not protect

`/admin/` is Django's own admin and is governed by `is_staff` and
`is_superuser`, not by this file. The access file cannot narrow it, and a
user given Django staff rights is outside the three-role model entirely.

The cron endpoint `/api/cron/ph-source-health/` is authorised by
`CRON_SECRET`, not by a role, and reports per-team source health with no
employee data. See `09_Documentation/PH_SOURCE_HEALTH_CRON.md`.
