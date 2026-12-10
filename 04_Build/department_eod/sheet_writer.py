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

import re

import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import google_client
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


#: Anything that looks like a secret, whatever key it arrived under.
#: Matched by VALUE, not by name: an exception message does not label
#: its parts, so a key-based filter would miss a bare token entirely.
_SECRET_SHAPES = (
    re.compile(r"(?i)\b(?:AIza|ya29\.|1//)[\w\-./+]{10,}"),
    re.compile(r"(?i)-----BEGIN[^-]{0,40}PRIVATE KEY-----.*?-----END[^-]{0,40}-----",
               re.DOTALL),
    re.compile(r"(?i)\b[\w.+-]+@[\w-]+\.iam\.gserviceaccount\.com\b"),
    re.compile(r"(?i)(?:password|passwd|secret|token|api[_-]?key)"
               r"\s*[=:]\s*\S+"),
    re.compile(r"(?i)postgres(?:ql)?://\S+"),
)


def safe_error(exc: BaseException, *, limit: int = 300) -> str:
    """The exception's type AND its message, with secrets masked.

    The type alone was all this reported, which is safe and
    undiagnosable: "ModuleNotFoundError" does not say which module, so a
    real production failure could not be acted on. The message is the
    useful half.

    Masking is by value rather than by key, because an exception message
    does not label its parts - a filter looking for a `password` key
    would sail straight past a DSN or a bare OAuth token that some
    library pasted into a message.
    """
    text = str(exc).strip()
    for shape in _SECRET_SHAPES:
        text = shape.sub("[redacted]", text)
    if len(text) > limit:
        text = text[:limit] + "..."
    name = type(exc).__name__
    return f"{name}: {text}" if text else name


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


#: How far down to look for the header row. The PH team workbooks put a
#: title banner on row 1, the NOT VERIFIED notice on row 2, a blank row 3
#: and the real header on row 4 - and the layout is not the same on every
#: tab, so the row is found rather than assumed.
HEADER_SCAN_ROWS = 10


def _find_header(worksheet) -> tuple:
    """(row number, header cells) for the row that carries the columns.

    Reading row 1 and calling it the header is what made this writer
    refuse every real Team 18 queue: row 1 holds
    'Yarl PH - Utharsika Team Central Task Queue & EOD | Tab 1 of 8 ...'
    and the twelve columns live on row 4.

    One `get_values` for the whole scan, because the Sheets quota counts
    requests and six publish workers already share it.
    """
    wanted = [f.column for f in task_form.fields()]
    try:
        block = worksheet.get_values(f"A1:ZZ{HEADER_SCAN_ROWS}")
    except Exception:                                  # noqa: BLE001
        block = []

    best, best_row, best_score = [], 0, -1
    for index, cells in enumerate(block, start=1):
        trimmed = [c.strip() for c in cells]
        score = sum(1 for column in wanted if column in trimmed)
        if score > best_score:
            best, best_row, best_score = trimmed, index, score
        if score == len(wanted):
            break
    return best_row, best


#: The three cells that identify a task for the duplicate guard.
TWIN_KEYS = ("Task Title", "Assigned To", "Assignment Date")


def _existing_row(worksheet, header_row: int, headers: list, row: dict) -> int:
    """Row number of an identical task already on the tab, or 0.

    The **durable** half of the duplicate guard. `seen_key` consults the
    audit log, and on a serverless host `audit_path()` is per-invocation
    (see its docstring), so in production it finds nothing: the key then
    protects only against a retry inside one request. The Sheet is the
    record that actually survives, so it is what gets asked.

    Same title, same person, same assignment date is the duplicate this
    is meant to stop, whatever the key says. It cannot refuse legitimate
    repeat work either: `queue_rules` already refuses a repeat task whose
    wording is identical to an earlier one - the text has to name the
    round or the ids - so a genuine second round never produces this
    triple in the first place.

    One `get_values` for the whole block, because the quota counts
    requests and six publish workers already share it. A read that fails
    returns 0: this guard may not be the thing that blocks a write, and
    the append's own read-back still has to agree before anything is
    reported as saved.
    """
    if any(key not in headers for key in TWIN_KEYS):
        return 0
    want = tuple(str(row.get(key, "")).strip().casefold()
                 for key in TWIN_KEYS)
    if not want[0]:                       # no title: nothing to match on
        return 0
    try:
        block = worksheet.get_values(f"A{header_row}:ZZ")
    except Exception:                                  # noqa: BLE001
        return 0
    where = [headers.index(key) for key in TWIN_KEYS]
    for offset, cells in enumerate(block[1:], start=1):
        got = tuple(str(cells[i]).strip().casefold() if i < len(cells) else ""
                    for i in where)
        if got == want:
            return header_row + offset
    return 0


def _appended_row_number(response, fallback_worksheet=None):
    """Which row the append actually landed on.

    Taken from Sheets' own `updatedRange` rather than counting column A.
    Column A of the queue is `Task ID`, which a new row leaves **blank**
    by design - the publisher issues it - so counting that column returns
    the last row that already had an id and the read-back then verifies
    somebody else's task.
    """
    try:
        rng = response["updates"]["updatedRange"]       # "'Tab'!A61:T61"
        cell = rng.split("!")[-1].split(":")[0]
        return int("".join(ch for ch in cell if ch.isdigit()))
    except Exception:                                  # noqa: BLE001
        return None


def _open_tab(sheet_id: str, tab: str, client=None):
    # Via `google_client`, not a bare import: `automation` is not on
    # sys.path, and a bare import here only worked when some other
    # module had already walked the tree in the same process. A cold
    # instance handling only this POST had not, so a valid task
    # reported a failed save.
    client = google_client.authorize(client)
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
        header_row, headers = _find_header(worksheet)
        if not headers:
            return refuse(f"'{tab}' has no header row, so there is no "
                          f"column mapping to write against.")

        missing = [f.column for f in task_form.fields()
                   if f.column not in headers]
        if missing:
            return refuse(
                f"'{tab}' is missing the column(s) {', '.join(missing)} "
                f"on its header row (row {header_row}). Writing by "
                f"position instead would put values in the wrong columns.")

        # Ask the Sheet, not just the audit log. On production the log
        # does not outlive the request, so this is the guard that holds.
        twin = _existing_row(worksheet, header_row, headers, row)
        if twin:
            reason = (f"'{tab}' already holds this task on row {twin}: the "
                      f"same title, for the same person, on the same "
                      f"assignment date. Nothing was written again.")
            _audit({"at": stamp, "actor": actor, "team": str(team_id),
                    "state": DUPLICATE, "sheet_tab": tab,
                    "row_number": twin, "idempotency_key": idempotency_key,
                    "title": row.get("Task Title", "")})
            return WriteResult(DUPLICATE, reason, row_number=twin,
                               sheet_tab=tab,
                               idempotency_key=idempotency_key,
                               readback_ok=True, written=row)

        line = ["" for _ in headers]
        for index, header in enumerate(headers):
            if header in row and header not in PROTECTED_COLUMNS:
                line[index] = row[header]

        # `table_range` anchors the append to the header's own table, so
        # the banner rows above it cannot be mistaken for the data block.
        response = worksheet.append_row(
            line, value_input_option="USER_ENTERED",
            table_range=f"A{header_row}")
        row_number = _appended_row_number(response)
        if row_number is None:
            # NOT a refusal: the append already happened. Saying REFUSED
            # here would tell the operator nothing was written and invite
            # a second attempt, which is how a duplicate gets made.
            reason = ("the row was sent and Sheets did not say which row "
                      "it landed on, so it could not be read back. A row "
                      "may exist: check the tab before sending it again.")
            _audit({"at": stamp, "actor": actor, "team": str(team_id),
                    "state": FAILED, "reason": reason,
                    "idempotency_key": idempotency_key})
            return WriteResult(FAILED, reason, sheet_tab=tab,
                               idempotency_key=idempotency_key, written=row)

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
        reason = f"the write failed: {safe_error(exc)}"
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
