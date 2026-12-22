# `modules/` — EOD tools consolidated from the developer PC

Until 2026-12-22 four EOD code bases ran from one Windows PC
(`C:\Users\LED 222\`). Two were already in this repository; two were not.
This directory holds the two that were not, so that **all EOD source now
lives in `ledsone-tech/Apirame-EOD-Validation` and nowhere else**.

## Where each EOD code base lives

| EOD code base | Scheduled jobs | Was | Now |
|---|---|---|---|
| PH EOD Validation | 19 | this repo (`automation/`, `collector/`, `06_QA/`) | unchanged |
| DM EOD | 4 | this repo, via the `dm-eod-d1` git worktree on `feature/dm-eod-dilaksi-pilot` | unchanged |
| Amazon Team (AH) EOD Validation | 2 | **personal** GitHub `apiramedigit-Web/Amazon_Team_EOD_Validation` | `modules/amazon_team_eod/` |
| eBay EOD Validation | 2 | **no git remote at all** — local only | `modules/ebay_eod_validation/` |

26 unique scheduled tasks; 27 scheduler actions. The extra action is
`Team18_Daily_0900_Validation`, one task that runs **two** scripts: the PH
09:00 validation *and* the Amazon AH sheet-PG 09:00 run. The AH morning run
therefore has no scheduler entry of its own — it is carried by a PH task.
Any migration must keep that pairing or give AH its own trigger.

## Source mapping

`modules/amazon_team_eod/` is a copy of `C:\Users\LED 222\Amazon_Team_EOD_Validation`
at the live working-tree state of 2026-12-22 (its last commit `402da5f`
plus 27 uncommitted modifications, all included here).

`modules/ebay_eod_validation/` is a copy of `C:\Users\LED 222\ebay_eod_validation`
at the live working-tree state of 2026-12-22 (its last commit `02c3ac1`
plus 3 modified and ~24 untracked files, all included here).

## Relationship to the AH files already in `automation/`

This repository already carried an **older, diverged** copy of the Amazon AH
scripts (`automation/collect_ah_1750.py`, `automation/run_ah_sheetpg.py`,
`automation/build_ah_workbook.py`, `automation/sheet_pg_source.py`,
`automation/publish_ah_workbook.py`, `automation/firestore_reader.py`,
`config/ah_morning_run.json` and others). **Every one of them differs from
the copy the scheduler actually runs.** Nothing in `automation/` was changed
by this consolidation: the live copies were added under
`modules/amazon_team_eod/` instead, so no PH or DM behaviour moved.

De-duplicating the two AH copies is a deliberate follow-up, not part of this
change, because it needs the AH owner to say which copy is authoritative.

## Scheduler paths are unchanged

No Windows scheduled task was created, edited, disabled or redirected. Every
job still runs from its original `C:\Users\LED 222\...` directory. This
directory is source of record only; it is not yet an execution target.

## Configuration

Real configuration is never committed. Each module keeps its own
`.gitignore`, and the repository root `.gitignore` additionally blocks the
files that hold spreadsheet ids or staff names. Copy the `*.example.json`
templates beside them and fill in the real values:

| Template | Real file (git-ignored) |
|---|---|
| `amazon_team_eod/config/ah_sheets.example.json` | `config/ah_sheets.json` |
| `amazon_team_eod/config/ah_mywork_sources.example.json` | `config/ah_mywork_sources.json` |
| `amazon_team_eod/config/ah_queue_workbook.example.json` | `config/ah_queue_workbook.json` |
| `amazon_team_eod/config/ah_publishers.example.json` | `~/.eod_secrets/ah_publishers.json` |

Credentials stay outside the repository, in `~/.eod_secrets/`, exactly as
`CLAUDE.md` requires.
