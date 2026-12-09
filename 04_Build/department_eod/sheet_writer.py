"""The ONLY place this module writes to Google, and what it refuses to write.

Everything else in `department_eod` is a read. This adapter exists so that
the one write path is small enough to audit in a sitting, and so that the
refusals live in code rather than in a convention.

What it refuses
---------------
* **A team with no configured workbook.** There is no fallback. The only id
  available to fall back on would be another team's, and appending one
  team's task to another team's queue is a cross-team write that no reader
  would ever catch.
* **A row the publisher's own rules reject.** `task_form.validate` runs
  first, every time, including on the server - not only in the browser.
* **A formula column.** `Sync Status`, `Current Status`, `Required Fields`,
  `Missing` and the `Task ID` are written by the sheet or the publisher,
  never by this form. The 12 mandatory columns are the only ones it fills.
* **A duplicate.** Every attempt carries a client-supplied idempotency key;
  a key already present in the audit log returns that attempt's result
  rather than appending a second row.

What it does NOT do
-------------------
It does not issue a Task ID and it does not write to PostgreSQL. Task IDs
belong to `issue_task_ids.py` and the board belongs to the publisher. A
queue row starts with no id and a blank `Sync Status`; the 17:45 publisher
picks it up. Writing the board directly from a web request would bypass the
idempotency key, the quality gates and the audit trail all at once.

Dry run is the default. `commit=True` is required to touch Google, so a
mistake in a caller cannot write.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import ph_teams, sheet_registry, task_form

#: The tab a task queue lives on. Overridable because team workbooks may
#: name it differently; never guessed per team.
DEFAULT_QUEUE_TAB = "Central Task Queue"

#: Columns this adapter must never write: the sheet's own formulas and the
#: publisher's own fields. Writing one would overwrite a live formula or
#: fake a publishing state.
PROTECTED_COLUMNS = (
    "Task ID", "BP Ref", "Sync Status", "Current Status",
    "Required Fields", "Missing", "Result",
)

DRY_RUN = "DRY_RUN"
SAVED = "SAVED_TO_SHEET"
REFUSED = "REFUSED"
FAILED = "FAILED"
DUPLICATE = "DUPLICATE"


def audit_path() -> Path:
    override = os.environ.get("DEPARTMENT_EOD_WRITE_AUDIT")
    if override:
        return Path(override)
    return Path.home() / ".eod_secrets" / "department_eod_writes.jsonl"


@dataclass(frozen=True)
class WriteResult:
    state: str
    reason: str = ""
    row_number: object = None
    sheet_tab: str = ""
    idempotency_key: str = ""
    readback_ok: bool = False
    written: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.state == SAVED

    @property
    def pill(self) -> str:
        return {SAVED: "pill-ok", DRY_RUN: "pill-info",
                DUPLICATE: "pill-warn"}.get(self.state, "pill-bad")


def _audit(entry: dict) -> None:
    """Append an attempt. A failure to audit never hides a write."""
    try:
        path = audit_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:                                  # noqa: BLE001
        pass


def seen_key(key: str) -> dict | None:
    """A previous attempt with this key, if the audit log holds one."""
    if not key:
        return None
    try:
        path = audit_path()
        if not path.is_file():
            return None
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                entry = json.loads(line)
            except Exception:                          # noqa: BLE001
                continue
            if entry.get("idempotency_key") == key and \
                    entry.get("state") == SAVED:
                return entry
    except Exception:                                  # noqa: BLE001
        return None
    return None


def _open_tab(sheet_id: str, tab: str, client=None):
    if client is None:
        import google_credentials as gc

        client = gc.authorize(os.environ.get("EOD_GSHEETS_CRED_FILE") or None)
    book = client.open_by_key(sheet_id)
    return book.worksheet(tab)


def append_task(row: dict, *, team_id, tab: str = DEFAULT_QUEUE_TAB,
                commit: bool = False, client=None, idempotency_key: str = "",
                actor: str = "", assignees=None, publishers=None,
                now=None) -> WriteResult:
    """Validate, then append one queue row. Dry run unless `commit`."""
    stamp = (now or datetime.now(timezone.utc)).isoformat()
    team = ph_teams.team(team_id)

    def refuse(reason):
        _audit({"at": stamp, "actor": actor, "team": str(team_id),
                "state": REFUSED, "reason": reason,
                "idempotency_key": idempotency_key})
        return WriteResult(REFUSED, reason,
                           idempotency_key=idempotency_key)

    if team is None:
        return refuse(f"'{team_id}' is not a PH team.")
    if not team.sheet_configured:
        return refuse(
            f"{team.short_name} (team {team.team_id}) has no configured "
            f"workbook, and there is no default: the only id to fall back "
            f"on would be another team's. {team.reason}")

    entry = sheet_registry.for_group(team.key)
    if not entry.usable:
        return refuse(f"the workbook for {team.short_name} is not usable: "
                      f"{entry.reason}")

    check = task_form.validate(row, assignees=assignees,
                               publishers=publishers)
    if not check.ok:
        detail = "; ".join(p.detail for p in check.blocking) or \
            f"missing: {', '.join(check.missing)}"
        return refuse(f"the publisher's own rules reject this row "
                      f"({check.verdict}). {detail}")

    for column in row:
        if column in PROTECTED_COLUMNS:
            return refuse(f"'{column}' is written by the sheet or the "
                          f"publisher, never by this form.")

    previous = seen_key(idempotency_key)
    if previous:
        return WriteResult(
            DUPLICATE,
            f"this task was already saved at {previous.get('at')} on row "
            f"{previous.get('row_number')}. Nothing was written again.",
            row_number=previous.get("row_number"),
            sheet_tab=previous.get("sheet_tab", tab),
            idempotency_key=idempotency_key, readback_ok=True,
            written=row)

    if not commit:
        return WriteResult(
            DRY_RUN,
            f"Validated against the publisher's rules and NOT written. "
            f"This row would be appended to '{tab}' in {team.short_name}'s "
            f"workbook.",
            sheet_tab=tab, idempotency_key=idempotency_key, written=row)

    try:
        worksheet = _open_tab(entry.sheet_id, tab, client=client)
        headers = worksheet.row_values(1)
        if not headers:
            return refuse(f"'{tab}' has no header row, so there is no "
                          f"column mapping to write against.")

        missing = [f.column for f in task_form.fields()
                   if f.column not in headers]
        if missing:
            return refuse(
                f"'{tab}' is missing the column(s) {', '.join(missing)}. "
                f"Writing by position instead would put values in the "
                f"wrong columns.")

        line = ["" for _ in headers]
        for index, header in enumerate(headers):
            if header in row and header not in PROTECTED_COLUMNS:
                line[index] = row[header]

        worksheet.append_row(line, value_input_option="USER_ENTERED")
        row_number = len(worksheet.col_values(1))

        # Read it back. An HTTP 200 is not evidence that the row is there.
        written_back = worksheet.row_values(row_number)
        got = {h: (written_back[i] if i < len(written_back) else "")
               for i, h in enumerate(headers)}
        mismatched = [f.column for f in task_form.fields()
                      if str(got.get(f.column, "")).strip()
                      != str(row.get(f.column, "")).strip()]
        readback_ok = not mismatched

        state = SAVED if readback_ok else FAILED
        reason = ("" if readback_ok else
                  f"the row was appended but reading it back shows "
                  f"{', '.join(mismatched)} different from what was sent.")
        result = WriteResult(state, reason, row_number=row_number,
                             sheet_tab=tab,
                             idempotency_key=idempotency_key,
                             readback_ok=readback_ok, written=row)
    except Exception as exc:                           # noqa: BLE001
        reason = f"the write failed: {type(exc).__name__}"
        _audit({"at": stamp, "actor": actor, "team": str(team_id),
                "state": FAILED, "reason": reason,
                "idempotency_key": idempotency_key})
        return WriteResult(FAILED, reason,
                           idempotency_key=idempotency_key)

    _audit({"at": stamp, "actor": actor, "team": str(team_id),
            "state": result.state, "sheet_tab": tab,
            "row_number": result.row_number,
            "idempotency_key": idempotency_key,
            "readback_ok": result.readback_ok,
            "title": row.get("Task Title", "")})
    return result
