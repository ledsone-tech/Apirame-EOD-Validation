# Deploying the three-role RBAC, and rolling it back

Prepared 2026-12-10. **Not executed** — the two gates in §1 had not passed
and §2 was not mine to decide. Read §1 and §2 before anything else.

## 1. The two gates that must pass first

### Gate A — the live access configuration

`DEPARTMENT_EOD_ACCESS_JSON` is a Vercel **secret**; `vercel env pull`
writes `[SENSITIVE]` for it and no CLI reads it back. It also names
people. So it is audited where it already lives, and only a redacted
summary ever leaves the shell:

```bash
# paste the value from the Vercel dashboard into this shell only
export DEPARTMENT_EOD_ACCESS_JSON='<the production value>'
export PH_USERS='<the production value>'      # optional, see Gate B

python automation/manage_access.py --from-env --check --redact
python automation/manage_access.py --from-env --migrate --redact
```

`--redact` replaces every username with `user-<6 hex of sha256(name)>`,
in the deny reasons as well as the labels. Nothing is written. `--migrate`
with `--from-env` and no `--file` is **refused**, so the live value cannot
land in the working tree by accident.

Gate A passes when `--check` reports:

* no entry granting nothing (each one is a typo whose owner believes
  otherwise);
* at least one `MAIN_ADMIN`, or a Django superuser;
* and `--migrate` reports the entries it would move, each keeping exactly
  the access it has now.

`--migrate` resolves every entry **before and after** and refuses the
whole migration if any one of them would open a different set of
departments or teams. It changes spelling, not access. `SELF` is left
exactly as it is — see §4.

### Gate B — the Django superuser bypass

A Django superuser is resolved as scope `ALL` **whatever the access file
says**, so `PH_USERS` carries `MAIN_ADMIN` authority that the access file
never mentions. `--check` reports those accounts (redacted) as unaudited
main admins. Gate B passes when every `superuser: true` account is
deliberate; the recommendation is one break-glass account and
`MAIN_ADMIN` entries in the access file for everyone else.

`/admin/` is live and registers User and Group. A bare `staff: true`
account reaches it and finds it **empty**: `restore_accounts` grants no
permission and no group to anybody, so no model is listed and none can be
changed. A test pins that.

## 2. Which tree to deploy — not a unilateral decision

At the time of writing, production ran **`8c6113a`**
(`yarl-eod-validation-preview-810j0fgut`), deployed from
`feature/all-department-eod-dashboard` by another session. That branch had
**four commits beyond production** that it had not deployed: `b4236f3`,
`70bb68a`, `06503f8`, `bb4e11a`.

`feature/rbac-three-roles` is forked from `70bb68a`, which is already
ahead of production. **Deploying it would therefore also ship another
session's undeployed work**, which is the one thing the brief forbids. So
the tree to deploy has to be agreed with whoever owns that branch. Two
sound options:

* **They deploy.** Merge `feature/rbac-three-roles` into their branch when
  they are ready, and the RBAC change ships with their next production
  deploy. Compatibility is already proven — see §3.
* **Deploy the merge deliberately.** Deploy a tree that is their branch
  plus RBAC, with their agreement that their four commits go out too.

## 3. Compatibility, already proven

`feature/rbac-three-roles` merged with
`origin/feature/all-department-eod-dashboard`: **no code conflict at all.**

The only conflict is `CONTRACT.md`, and it is **positional, not
semantic**: both branches append sections to the end of the same file, so
git reports a conflict on every merge even though the content does not
overlap. Resolve it by keeping both sides in order — nothing has to be
reconciled.

Renumbering does not avoid it. This branch renumbered 1.41 → 1.43 to
clear a duplicate; the other branch then added its own 1.43. **The
section numbers on this branch are provisional and are the merger's to
assign.** They currently read 1.45 and 1.46, clear of that branch at
`9912e99`.

Full suite on the merged tree, measured against that branch's head
`9912e99`: **5220 collected = 5169 passed + 2 failed + 49 skipped**, the
two failures being the documented pre-existing pair.

## 4. What changes for whom

| Holder today | After | Effect |
|---|---|---|
| `scope: ALL` | `MAIN_ADMIN` | none |
| `scope: DEPARTMENT` | `DEPARTMENT_HEAD` | none; gains the team pages of its own departments |
| `scope: SELF` | unchanged | **loses the team workspaces of teams it does not belong to** |
| absent | absent | none; denied before and after |
| `superuser: true` | unchanged | none; still bypasses the file |

The `SELF` narrowing is the intended security fix: that holder could
previously open any team in their department and read its roster and
workbook title from the page shell. They keep their own team, where the
approved roster names their `staff_id` — which is Team 18's five people
and nobody else, because `config/teams.json` establishes
`expected_staff_ids` for Team 18 only.

**Nobody is locked out by deploying.** The old `scope` spellings are
preserved and tested, so the migration in Gate A is optional and can be
done later.

## 5. Deploy

```bash
git -C <tree> status --short          # must be clean
python automation/stamp_build.py      # build_stamp must read CLEAN
python -m pytest 06_QA/tests -q       # expect the 2 known failures only
vercel deploy --prod --yes
```

Then, before telling anyone it is live:

```bash
vercel inspect <new-url>              # confirm the deployment id
curl -sS -o /dev/null -w '%{http_code}\n' https://yarl-eod-validation-preview.vercel.app/login/
```

and confirm the build stamp through the cron endpoint, which reports the
deployed commit:

```bash
curl -sS -H "Authorization: Bearer $CRON_SECRET" \
  https://yarl-eod-validation-preview.vercel.app/api/cron/ph-source-health/
```

## 6. Verify with three independent accounts

This cannot be done from a terminal that does not hold their passwords,
and `PH_USERS` is a secret. For each of a `MAIN_ADMIN`, a
`DEPARTMENT_HEAD` and a `TEAM_LEADER` account, signed in separately:

| Check | MAIN_ADMIN | DEPARTMENT_HEAD (PH) | DEPARTMENT_HEAD (eBay) | TEAM_LEADER (team23) |
|---|---|---|---|---|
| `/department-eod/` | all tabs | PH tab only | eBay tab only | no tabs, and a note |
| `/department-eod/ph/` | opens | opens | **403** | opens on **Jasmini** |
| `/department-eod/ph/?team=18` | opens | opens | **404** | **404** |
| `/department-eod/ph/?team=23` | opens | opens | **404** | opens |
| `/department-eod/ebay/` | opens | **404** | opens | **404** |
| `/department-eod/groups/` | 8 groups | 5 PH + note | eBay + note | Jasmini + note |
| `/department-eod/schedules/` | all jobs | PH jobs + note | eBay jobs + note | team23 jobs + note |
| Add Task form | shown | shown | n/a | **not shown**, and POST is 403 |

A 404 where the table says 404 is the pass: an unauthorised team is
answered exactly as a nonexistent one, so trying the parameter teaches
nothing.

### Already proven locally, against the real views

The same matrix, run 2026-12-10 through the actual Django views with real
requests rather than against a deployment. This is the evidence that the
server enforces it; the production run above is the evidence that the
deployed build is the one that does.

```
check                     admin       ph     ebay       dm   lead23   lead19
----------------------------------------------------------------------------
/ph/ (no team)              200      200      403      403      200      200
/ph/?team=18                200      200      404      404      404      404
/ph/?team=19                200      200      404      404      404      200
/ph/?team=23                200      200      404      404      200      404
/ph/?team=bogus             200      200      404      404      404      404
dept ph-utharsika           200      200      404      404      404      404
dept ebay                   200      404      200      404      404      404
dept digital-mktg           200      404      404      200      404      404
POST add-task t23           200      200      404      404      403      404
POST add-task t18           200      200      404      404      404      404
```

`admin` and `ph` answer 200 to `?team=bogus` because the value is not a
team, so it falls to their own default - a team they hold - and the page
says the value was not recognised. For every other role the fallback is
re-checked and refused, which is the hole that used to hand Team 18's
workbook to anyone who typed rubbish.

`lead23` answers 403 rather than 404 to a POST into its **own** team:
the team is theirs to read, and creating work for someone is not reading.


## 7. Rollback

Rollback is a promotion of the previous production deployment. It needs no
revert commit and no rebuild, and the access configuration is read at
runtime so it is unaffected.

```bash
vercel ls --prod                      # note the deployment to go back to
vercel rollback <previous-deployment-url>
```

The deployment to return to, at the time of writing, is
**`yarl-eod-validation-preview-810j0fgut.vercel.app`** — commit
`8c6113a`, which already contains the PH source-health cron. Confirm with
`vercel inspect` before and with the cron endpoint's `deployment_build`
after.

**What rollback does not undo:** nothing, because this change writes
nothing. It adds no migration, no table and no column; it stores no
record; it changes no Google Sheet and no scheduled job. If the access
file was migrated in Gate A, the old `scope` spellings still resolve on
the rolled-back build, so that migration is safe to leave in place. Keep
the pre-migration value to hand all the same.

## 8. If something is wrong and rollback is too blunt

Access is configuration, read per request. A single person can be fixed
without touching the deployment at all:

```bash
python automation/manage_access.py --assign <user> --role DEPARTMENT_HEAD \
    --departments <slug> --file <local copy> --write
```

then set `DEPARTMENT_EOD_ACCESS_JSON` to the new contents. It takes effect
on the next request, with no rebuild.
