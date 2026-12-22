# eBay EOD Validation — read-only API collector

Collects daily assigned tasks and task activity from the existing eBay Dashboard API
and maps them onto the five-tab eBay Daily Task & EOD Validation workbook.

It reads. It never writes dashboard data. It is deliberately outside the
`ledsone-tech/ebay-dashboard` repository and changes nothing in it.

## Install

    pip install requests openpyxl pytest

## Credentials

The folder already exists. Copy the example and fill in two values:

    C:\Users\LED 222\.ebay_dashboard_secrets\dashboard.json.example
      -> C:\Users\LED 222\.ebay_dashboard_secrets\dashboard.json

    {"email": "<authorized admin account>", "password": "<supplied out of band>"}

Set `EBD_CREDENTIALS` to override the path.

Note: this is `.ebay_dashboard_secrets`, **not** the existing `.eod_secrets` folder used
by the PH / Team-18 work. They are unrelated.

The account must hold **Admin or Super Admin** — `/lod/admin/tasks` enforces
`IsAdminOrSuperadmin`. Credentials must arrive through the approved secure channel.
Never paste them into a terminal, a commit or a chat. This file is not tracked.

`POST /auth/login` is rate-throttled and every failure is audited, so the collector
makes exactly one attempt. Do not retry in a loop.

## Run

    python -m collector.collect morning           # the 09:00 Asia/Colombo checkpoint
    python -m collector.collect evening           # the 17:45 Asia/Colombo checkpoint
    python -m collector.collect morning --workday 2026-12-03

Snapshots land in `snapshots/<workday>/0900.json` and `1745.json`. They are
immutable: a rerun writes `0900.rerun-2.json` beside the original and never
overwrites evidence.

## Test

    python -m pytest tests/ -q

23 tests, no network and no database. Fixtures are constructed; no production
record is used.

## What it cannot tell you

**The eBay Dashboard records no end-of-day submission.** There is no table, endpoint
or field for one. Every EOD column in the workbook is therefore empty by design, and
`eod_submissions` in each snapshot is `null`.

Do not fill those columns from `CHANGE_DETECTED`, `COMPLETED`, `WORK_SUBMITTED` or an
AILA update. None of them is an employee declaring their day finished.

What the dashboard *does* already decide is whether each task met **its own** deadline:
`deadline_outcome`, computed once at completion against a frozen `due_at` (default
17:00 Asia/Colombo). Read it; never recompute it.

See Parts B and C of the project report for the full reasoning, the evidence available
per task type, and the outstanding business decisions.
