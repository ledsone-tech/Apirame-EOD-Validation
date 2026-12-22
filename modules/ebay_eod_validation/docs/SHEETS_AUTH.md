# Google Sheets authentication — what you must configure

The writer is built and tested. It cannot reach the spreadsheet until a key
exists. This is the only outstanding configuration, and all of it is yours to do:
none of it can be done from this session.

## Why a service account, and not the Drive connector

The 11:30 and 17:45 jobs run unattended under Windows Task Scheduler. The MCP
connectors in this chat exist only inside a chat session, so a scheduled task can
never call them. A service account is a non-human identity that works at 11:30
whether or not anybody is signed in — which is exactly what an unattended job
needs.

Separately: no MCP connector here can write spreadsheet **cells** at all. The
Docs connector writes documents, and the Drive connector writes only file
metadata (title, parent, starred). So this is not a shortcut around a connector —
it is the only write path that exists.

## Steps

1. **Google Cloud console** → create or pick a project.
2. **APIs & Services → Library** → enable **Google Sheets API**.
   *(The Drive API is not needed: the writer never creates, moves or lists files.)*
3. **APIs & Services → Credentials → Create credentials → Service account.**
   Name it something like `ebay-eod-writer`. No project role is required — it
   gets its access from the sheet itself, not from the project.
4. On that service account → **Keys → Add key → Create new key → JSON**. Download it.
5. Put the file at **`~/.ebay_dashboard_secrets/sheets_service_account.json`**
   (the same folder the Dashboard credentials already use).
   **Not in the repository.** `.gitignore` already excludes that folder, and the
   file is a live credential.
6. Open the JSON and copy the **`client_email`** value. It looks like
   `ebay-eod-writer@<project>.iam.gserviceaccount.com`.
7. Open the spreadsheet → **Share** → paste that address → **Editor** → Send.
   A service account has no inbox; the share takes effect immediately.

## Install the two libraries

```
pip install google-api-python-client google-auth
```

Only `GoogleSheets` imports them, and it imports them inside `__init__`, so the
rest of the collector and the whole test suite run without them installed.

## Verify, without writing anything

```
python -m collector.publish --workday 2026-12-03 --dry-run
```

A dry run builds every row, runs all the dropdown and width checks, prints the
exact A1 ranges it would write, and sends nothing. Run this first.

## What the writer will and will not touch

| | |
|---|---|
| Writes | cell **values** in rows 5 and below, in six named tabs |
| Never writes | rows 1–4 (title, banner, group bar, headers) |
| Never writes | colours, fonts, widths, merges, frozen panes, filters, dropdown rules |
| Never creates | a spreadsheet, a tab, or a copy — including on failure |
| Never restores | `READ ME FIRST`; it is absent from `TABS`, so no run can bring it back |

`spreadsheets.values.update` only sets values. Formatting lives elsewhere in the
grid and is not read or written by it. This is the whole reason the writer uses
`values` rather than uploading a rebuilt `.xlsx`, which would replace the
document and destroy the design.

## The spreadsheet id is pinned

`collector/sheets_writer.py` holds

```
SPREADSheet_ID = "1hpz1ZoQKy6JDmXh4pov9bz-PSadjkxkNMnh46Y9NHrw"
```

(spelled `SPREADSHEET_ID` in the code). A test asserts this exact value, so a
run can never drift onto a different workbook, and nothing in the project
creates a spreadsheet as a fallback.

## If a write is refused

The writer validates **before** sending, so a refusal leaves the sheet exactly as
it was rather than half-written:

- a row wider than the tab's column count
- a Task Type outside `OPTIMIZATION / NEW_LISTING / MANUAL`
- a Final QA Decision outside `PASS / FAIL / REVIEW / SOURCE ERROR` (blank is fine)
- a tab name the writer does not know

Each refusal names the tab, the cell and the permitted values.

## Not yet scheduled, deliberately

Neither Windows job is registered. Per your instruction they stay off until the
full workflow has been tested and approved. When that happens the two jobs are
11:30 and 17:45 Asia/Colombo — and note that the machine must be awake, since a
missed 11:30 baseline cannot be reconstructed afterwards.

---

## Update, 2026-12-03: no new Google Cloud setup was needed

The steps above still work and remain the cleanest option, but they are no
longer required. This PC already held an OAuth 2.0 installed-app credential
scoped to `https://www.googleapis.com/auth/spreadsheets` (the one the Team 18
automation uses), and the account behind it can already open this spreadsheet.
The owner chose on 2026-12-03 to reuse it.

`collector.sheets_writer.open_api()` therefore resolves a credential in this
order:

1. `~/.ebay_dashboard_secrets/sheets_service_account.json` - a key dedicated to
   this project, if one is ever created;
2. otherwise the shared credential, via
   `Peries-EOD-Validation-Team-Configurable/automation/google_credentials.py`.

### What reusing it costs

Both automations now write under ONE Google identity, so the spreadsheet's
revision history attributes their edits to the same account. If per-project
attribution is ever wanted, follow the original steps above and drop the key at
path 1: `open_api()` prefers it, so the switch needs NO code change. There is a
test for that preference.

### What it does not grant

The scope is `spreadsheets`, not `drive`. It can read and write spreadsheets
that account can already open, and nothing else in Drive. `SheetWriter` is
pinned to one spreadsheet id as well, and `allow_browser` stays False so an
unattended 11:30 job can never stall on a consent screen.
