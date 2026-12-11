# Deployment record — Yarl Central Work Management Platform

Production: <https://yarl-eod-validation-preview.vercel.app>

## Why this file exists

A Vercel CLI deploy uploads a directory, not a Git ref, so the platform
records **no commit** against the deployment. Phase 0 made that finding
number one: without it, rollback and incident review have nothing to anchor
on. Two things close the gap, and both are needed:

1. `automation/stamp_build.py` writes `build_stamp.json` into the bundle
   immediately before each upload.
2. The schedule monitor page renders it, so the live deployment states its
   own commit instead of someone asserting it.

`build_stamp.json` is **git-ignored** (it describes one upload, and CLAUDE.md
forbids committing snapshots) and is **deliberately absent from
`.vercelignore`**, because it must reach the bundle. Those two files have
opposite requirements for the same filename; each is pinned by its own test.

## Deploying

```
python -m pytest 06_QA/tests -q          # expect 2 pre-existing failures
python automation/stamp_build.py         # refuses if git is unavailable
npx vercel deploy --prod --yes
```

`stamp_build.py` prints `DIRTY (n uncommitted files)` when the working tree
is not clean. **A dirty deployment cannot be reproduced from its commit** —
rolling back to that commit will not give you what was running. The page
says so too, in amber.

## Rolling back

The deployed commit is on the schedule monitor under *What is running here*,
or:

```
curl -s <production>/department-eod/schedules/ | grep -A2 "Deployed commit"
```

Then either:

**A — redeploy a known commit** (preferred; leaves a correct stamp):

```
git checkout <commit>
python automation/stamp_build.py
npx vercel deploy --prod --yes
git checkout feature/all-department-eod-dashboard
```

**B — promote a previous Vercel deployment** (faster, no rebuild):

```
npx vercel ls yarl-eod-validation-preview
npx vercel promote <deployment-url>
```

Option B carries that deployment's **original** stamp, which stays correct —
the stamp travels with the bundle, not with the alias.

## Deployments

| When (UTC) | Commit | Tree | Deployment | What changed |
|---|---|---|---|---|
| 2026-12-09 05:58 | `6db7545` | clean | `…-133rz8pzb` | Enterprise shell, schedule monitor, sheet registry, build stamp |
| 2026-12-09 06:3x | `1cadc4b` | clean | `…-gwak6z8vn` | Theme toggle reported the wrong state to assistive technology |
| 2026-12-09 06:5x | `8864b41` | clean | `…-nul6msyso` | Overview lands on a day that has figures, not on an empty today |
| 2026-12-11 06:06 | `b06c1f9` | clean | `…-dfhnz5hv2` | PH tab renamed, Graphic Designing hidden, DM reads its own workbook |
| 2026-12-11 10:0x | `3517b73` | clean | `…-few53ln7p` | Per-column value breakdown removed from every PH tab; a two-line `{# #}` that was rendering as text |

Four production deploys between 2026-12-09 and 2026-12-11 are absent
above (`810j0fgut`, `o8pp4esqt`, `asbaq00jr`, `qr1dw3agq`). Their
commits were not recorded at the time and a CLI deploy stores no Git
ref, so they cannot be reconstructed now - which is the whole reason
this table exists. Rolling back to one of them would put an unknown
commit in production.

## Verified against the live deployment

Checked on `1cadc4b`, signed in, not inferred from the build:

- `/`, `/department-eod/`, `/department-eod/ph-utharsika/`,
  `/department-eod/schedules/`, `/department-eod/groups/` — all HTTP 200.
- The PH team page serves **97,803 bytes of real data**: five employees,
  source `FRESH`, the Sheet's own cutoff, and live Sheet-to-board
  reconciliation rendering `AGREES`/`DIFFERS`.
- `app.css` and `app.js` serve from the CDN carrying every new rule
  (`prefers-color-scheme`, `[data-theme]`, `.table-scroll`, `.theme-toggle`,
  `.sr-only`, `.kpi-value.is-absent`, `prefers-reduced-motion`).
- Runtime logs: **0 application errors**. The only warning is Django's
  `No directory at: /var/task/staticfiles/`, which is expected — Vercel
  serves static from the CDN and the function never reads that directory.
- Browser-measured, not assumed: 9 of 9 tables wrapped for horizontal
  scrolling, 5 filter bars (tables over 8 rows), 76 sortable headers,
  filtering 16 → 0 on a no-match and 16 → 2 on a real term, descending sort
  reversing correctly with `aria-sort` tracking, and the theme toggle
  agreeing with the theme in all three states.

## Known limitation, stated rather than worked around

**The schedule monitor shows no job state in production.** The snapshot is
written by `automation/export_schedule_snapshot.py` on the workstation that
owns the 34 scheduled jobs, and it is not committed — CLAUDE.md forbids
committing snapshots, and it would be stale the moment it was built. The
deployed page therefore reports the absence and names the command that fixes
it. Run locally, the monitor works on real data.

Giving it live production data needs a decision nobody has made yet: a
shared store the workstation can write and the function can read. That is a
source contract, not a code change, so it is not invented here.
