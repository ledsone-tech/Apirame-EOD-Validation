"""
The bridge: Central Task Queue -> fn_task_submit -> the employee's My Work sheet.

    python automation/sync_queue_to_board.py --fixture            # dry run
    python automation/sync_queue_to_board.py --fixture --verbose
    python automation/sync_queue_to_board.py --live               # refused

This is the piece that was missing. Typing a task into the Central Task
Queue did nothing on its own: the queue is a Google Sheet, the employee's My
Work sheet is fed from `person_board_post`, and nothing joined the two.

What it does, per queue row whose Sync Status is PENDING_SYNC:

  1. pre-flight it against the live Prime gate's own rules
     (`task_delivery.preflight`), so a task that would be silently held
     never gets submitted;
  2. check the publisher is authorised (`task_queue.resolve_publisher`);
  3. call `staging_ai.fn_task_submit` - the only sanctioned door;
  4. read the answer (`read_submit_result`) and, with a post_id, confirm the
     row is open, unheld and routed to the intended employee
     (`verify_saved`);
  5. write `BP-<post_id>` and `SYNCED` back to the queue row, keyed on its
     TMP id and never on its row number;
  6. after the next PERSON_SHEET_FEED run, confirm the task is readable in
     that employee's own sheet (`verify_sheet_visible`) and only then record
     a delivery acknowledgement.

Why it cannot run yet - three separate blockers, all real:

  * **no Google Sheets credential.** `EOD_GSHEETS_CRED_FILE` is unset and
    gspread is not installed, so nothing here can read the queue or write
    the BP reference back.
  * **no approved publisher.** All three are refused today (B-07, Q2, Q3).
  * **no approval to write production.** `fn_task_submit` inserts into
    `person_board_post` and a passing task reaches a real person's sheet
    within about 40 minutes.

So the readers and the executor are injected. `--fixture` runs the whole
pipeline against an in-memory queue and a fake database, which exercises
every decision without touching anything. `--live` refuses and prints what
is missing. Nothing in this file writes until all three blockers are
cleared and `--live` is deliberately re-enabled.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SL = ZoneInfo("Asia/Colombo")

sys.path.insert(0, str(ROOT / "04_Build"))
# This file is also loaded by path in the tests, so make its own directory
# importable for `google_credentials`.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from collector import task_delivery as td        # noqa: E402
from collector import task_identity as ti        # noqa: E402
from collector import task_queue as tq           # noqa: E402


class NotConfigured(RuntimeError):
    """A blocker that must be cleared before this can run for real."""


# ---------------------------------------------------------------------------
# The three injected dependencies
# ---------------------------------------------------------------------------

class QueueReader:
    """Reads PENDING_SYNC rows from the Central Task Queue."""

    def rows(self) -> list[dict]:
        raise NotImplementedError

    def write_back(self, temp_ref: str, *, bp_ref: str,
                   sync_status: str) -> None:
        raise NotImplementedError


class BoardWriter:
    """Calls fn_task_submit and reads a task row back."""

    def submit(self, sub: td.Submission) -> dict:
        raise NotImplementedError

    def read_task(self, post_id: int) -> dict | None:
        raise NotImplementedError


class SheetChecker:
    """Reads an employee's own My Work sheet."""

    def sheet_for(self, staff_id: int):
        raise NotImplementedError


class GoogleQueueReader(QueueReader):
    """The real reader. Refuses to construct without a credential."""

    def __init__(self, spreadsheet_id: str | None, cred_file: str | None):
        missing = []
        if not cred_file:
            missing.append("EOD_GSHEETS_CRED_FILE is not set")
        if not spreadsheet_id:
            missing.append("the Team 18 spreadsheet id is not configured")
        try:
            import gspread                                   # noqa: F401
        except ImportError:
            missing.append("gspread is not installed")
        if cred_file:
            # A credential path is not the same as a usable credential: an
            # OAuth client is unusable until someone has consented once.
            try:
                import google_credentials as gc
                kind = gc.classify(gc.load_payload(Path(cred_file)))
                if kind == gc.OAUTH_CLIENT and not gc.token_path().exists():
                    missing.append(
                        "the credential is an OAuth client and has no stored "
                        "token yet (run: python automation/"
                        "google_credentials.py --authorize)")
                elif kind == gc.UNKNOWN:
                    missing.append(
                        "the credential file is neither a service-account key "
                        "nor an OAuth client config")
            except Exception as exc:          # unreadable, missing or malformed
                missing.append(f"the credential file could not be read ({exc})")
        if missing:
            raise NotConfigured("; ".join(missing))
        self.spreadsheet_id = spreadsheet_id
        self.cred_file = cred_file

    # --- the live sheet ---------------------------------------------------
    #: The tab a task is published into, and where its header sits.
    WORKSHEET = "Central Task Queue"
    HEADER_ROW = 4

    #: Sheet column -> what the submission needs. The sheet speaks to
    #: humans; fn_task_submit speaks to the gate.
    COL_TASK_ID = "Task ID"
    COL_BP_REF = "BP Ref (Phase 2)"
    COL_ASSIGNEE = "Assigned To"
    COL_PUBLISHER = "Publisher"
    COL_TITLE = "Task Title"
    COL_INSTRUCTIONS = "Instructions"
    COL_DELIVERABLE = "Deliverable"
    COL_ACCEPTANCE = "Acceptance Criteria"
    COL_PRIORITY = "Priority"
    #: The three the live Prime gate demands (MD-094 Q19, MD-067 Q2).
    COL_OBJECTIVE = "Objective"
    COL_OBJECTIVE_HOW = "Objective How"
    COL_VALUE = "Value £/week"
    COL_DEADLINE = "Deadline"
    COL_SYNC = "Sync Status"

    #: The sheet's own ladder does not exist in production. The gate only
    #: knows URGENT / TASK / NOTICE / INFO, so the ladder is folded onto
    #: it: the red band is the only level that becomes URGENT. This is a
    #: documented mapping, not an approved policy - Phase 0 Q5 is open.
    #:
    #: Both vocabularies are listed. The dropdown now offers the coloured
    #: bands the employee actually sees on their My Work sheet (set by
    #: `set_queue_dropdowns.py`), and the old P0-P3 codes stay valid so a
    #: row typed before that change still maps the way it always did.
    #:
    #: Every label the dropdown can produce MUST appear here. `rows()` reads
    #: this with `.get(sheet_priority, "TASK")`, so an unknown label does
    #: not fail - it quietly publishes as an ordinary task. A red band
    #: missing from this table would mean urgent work delivered as routine,
    #: with nothing in any log to say so. `test_sync_queue_to_board.py`
    #: asserts the two stay in step.
    PRIORITY_MAP = {
        # the coloured bands, as the dropdown writes them
        "\U0001f534 URGENT": "URGENT",
        "\U0001f7e0 DUE SOON": "TASK",
        "\U0001f7e1 NEEDS TO BE DONE": "TASK",
        "\U0001f7e2 LATER": "TASK",
        # the legacy ladder, still accepted
        "P0": "URGENT", "P1": "TASK", "P2": "TASK", "P3": "TASK",
    }

    def _client(self):
        if getattr(self, "_gc_client", None) is None:
            import google_credentials as gc
            self._gc_client = gc.authorize(self.cred_file)
        return self._gc_client

    def _worksheet(self):
        if getattr(self, "_ws", None) is None:
            sh = self._client().open_by_key(self.spreadsheet_id)
            self._ws = sh.worksheet(self.WORKSHEET)
        return self._ws

    def _grid(self) -> tuple[list[str], list[list[str]], int]:
        """(headers, data rows, the sheet row number of the first data row).

        The header is located by its own text, not by a fixed offset, so a
        banner row added above it does not silently shift every field.
        """
        values = self._worksheet().get_all_values()
        hdr_i = None
        for i, row in enumerate(values[:12]):
            if any(str(c).strip() == self.COL_TASK_ID for c in row):
                hdr_i = i
                break
        if hdr_i is None:
            raise NotConfigured(
                f"no {self.COL_TASK_ID!r} header found on the "
                f"{self.WORKSHEET!r} tab; refusing to guess the columns")
        headers = [str(c).strip() for c in values[hdr_i]]
        return headers, values[hdr_i + 1:], hdr_i + 2

    def _cell(self, row: list[str], headers: list[str], name: str) -> str:
        if name not in headers:
            return ""
        i = headers.index(name)
        return str(row[i]).strip() if i < len(row) else ""

    def rows(self) -> list[dict]:
        """Every PENDING_SYNC row, shaped for the gate.

        The sheet's own fields are folded into what fn_task_submit needs:
        Instructions plus Deliverable and Acceptance Criteria become
        `detail`, because MD-067 Q1 wants at least 80 characters of real
        reasoning and throwing the other two away would both lose the
        content and risk failing the gate.
        """
        headers, data, first_row = self._grid()
        roster = {name: sid for sid, name in self._roster().items()}
        out = []
        for offset, row in enumerate(data):
            temp_ref = self._cell(row, headers, self.COL_TASK_ID)
            if not temp_ref:
                continue
            if self._cell(row, headers, self.COL_SYNC) != ti.PENDING_SYNC:
                continue

            assignee = self._cell(row, headers, self.COL_ASSIGNEE)
            publisher = self._cell(row, headers, self.COL_PUBLISHER)
            title = self._cell(row, headers, self.COL_TITLE)
            instructions = self._cell(row, headers, self.COL_INSTRUCTIONS)
            deliverable = self._cell(row, headers, self.COL_DELIVERABLE)
            acceptance = self._cell(row, headers, self.COL_ACCEPTANCE)
            sheet_priority = self._cell(row, headers,
                                        self.COL_PRIORITY).upper()

            detail_parts = [p for p in (
                instructions,
                f"Expected deliverable: {deliverable}" if deliverable else "",
                f"Done when: {acceptance}" if acceptance else "",
            ) if p]

            out.append({
                "temp_ref": temp_ref,
                "sheet_row": first_row + offset,   # a hint, never an id
                "staff_id": roster.get(assignee),
                "assignee_name": assignee,
                "publisher_staff_id": self._publisher_id(publisher),
                "publisher_label": publisher,
                "text": title,
                "detail": " ".join(detail_parts),
                "priority": self.PRIORITY_MAP.get(sheet_priority, "TASK"),
                "sheet_priority": sheet_priority,
                "due_on": (self._cell(row, headers, self.COL_DEADLINE)
                           or None),
                "value_gbp_week": self._number(
                    self._cell(row, headers, self.COL_VALUE)),
                "objective": (
                    self._cell(row, headers, self.COL_OBJECTIVE).upper()
                    or None),
                "objective_how": (
                    self._cell(row, headers, self.COL_OBJECTIVE_HOW)
                    or None),
                "bot": "TEAM18_QUEUE",
                "source_ref": f"TEAM18-QUEUE-{temp_ref}",
                "sync_status": ti.PENDING_SYNC,
            })
        return out

    @staticmethod
    def _number(text: str) -> float | None:
        """A money cell, or None. Never a guessed zero: Q2 treats 0 as no
        value at all, so an unparseable cell must stay unset."""
        raw = (text or "").strip().replace("£", "").replace(",", "")
        if not raw:
            return None
        try:
            return float(raw)
        except ValueError:
            return None

    def _roster(self) -> dict[int, str]:
        if getattr(self, "_roster_cache", None) is None:
            self._roster_cache = tq.load_pilot_config().roster
        return self._roster_cache

    def _publisher_id(self, label: str) -> int | None:
        for p in tq.load_pilot_config().publishers:
            if p.label == label:
                return p.staff_id
        return None

    def write_back(self, temp_ref, *, bp_ref, sync_status):
        """Write the BP reference against the row holding this temp id.

        The row is found by re-reading the Task ID column, never by the
        position recorded when the row was read: somebody may have sorted
        or inserted in between. Zero matches or more than one and nothing
        is written at all.
        """
        headers, data, first_row = self._grid()
        if self.COL_TASK_ID not in headers:
            raise NotConfigured("the Task ID column has disappeared")
        matches = [first_row + i for i, row in enumerate(data)
                   if self._cell(row, headers, self.COL_TASK_ID) == temp_ref]
        if not matches:
            raise KeyError(f"{temp_ref} is no longer on the queue tab")
        if len(matches) > 1:
            raise KeyError(
                f"{temp_ref} appears on {len(matches)} rows "
                f"({matches}); refusing to write to an ambiguous id")

        row_no = matches[0]
        ws = self._worksheet()
        updates = []
        if self.COL_BP_REF in headers:
            col = headers.index(self.COL_BP_REF) + 1
            updates.append({"range": gspread_a1(row_no, col),
                            "values": [[bp_ref]]})
        if self.COL_SYNC in headers:
            col = headers.index(self.COL_SYNC) + 1
            updates.append({"range": gspread_a1(row_no, col),
                            "values": [[sync_status]]})
        if not updates:
            raise NotConfigured("neither the BP Ref nor the Sync Status "
                                "column exists to write into")
        # Two single cells on one row. Nothing else on the sheet is touched.
        ws.batch_update(updates)
        return row_no


def gspread_a1(row: int, col: int) -> str:
    letters = ""
    n = col
    while n > 0:
        n, r = divmod(n - 1, 26)
        letters = chr(65 + r) + letters
    return f"{letters}{row}"


class PostgresBoardWriter(BoardWriter):
    """The real writer. Refuses to construct without an explicit go-ahead.

    One deliberate exception to the project's read-only rule lives here, and
    it is worth stating plainly: `collector.sources.assert_read_only` only
    checks that a statement *starts* with SELECT or WITH, so
    ``SELECT staging_ai.fn_task_submit(...)`` sails straight through it even
    though the function inserts a row. The guard cannot help here.

    So this class carries its own gate instead:

    * `approved_by` must name whoever authorised production writes;
    * `enable_writes` must be explicitly true;
    * `submit()` is the **only** statement allowed to write, and it is
      matched against a whitelist rather than screened by a blacklist;
    * every read still goes through `assert_read_only`.
    """

    #: The one write-capable statement this class may ever run.
    SUBMIT_SQL = (
        "SELECT staging_ai.fn_task_submit("
        "p_staff_id => %(staff_id)s, "
        "p_text => %(text)s, "
        "p_detail => %(detail)s, "
        "p_priority => %(priority)s, "
        "p_due_on => %(due_on)s, "
        "p_value_gbp_week => %(value_gbp_week)s, "
        "p_bot => %(bot)s, "
        "p_author_llm => %(author_llm)s, "
        "p_source_ref => %(source_ref)s, "
        "p_objective => %(objective)s, "
        "p_objective_how => %(objective_how)s) AS result"
    )

    def __init__(self, dsn: str | None, *, approved_by: str | None,
                 enable_writes: bool = False, connect=None):
        if not approved_by:
            raise NotConfigured(
                "no recorded approval to write production "
                "person_board_post through fn_task_submit")
        if not enable_writes:
            raise NotConfigured(
                "writes are disabled. Pass enable_writes=True only when "
                "the approval in config is real and current.")
        if not dsn:
            raise NotConfigured("no task-database connection configured")
        self.dsn = dsn
        self.approved_by = approved_by
        self._connect = connect
        self._conn = None

    # -- connection --------------------------------------------------------
    def connection(self):
        if self._conn is None:
            if self._connect is not None:
                self._conn = self._connect(self.dsn)
            else:
                import psycopg                   # lazy: live path only
                self._conn = psycopg.connect(self.dsn)
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            finally:
                self._conn = None

    # -- the one write -----------------------------------------------------
    def submit(self, sub: td.Submission) -> dict:
        """Call fn_task_submit. The only write in this project."""
        params = sub.params()
        sql = self.SUBMIT_SQL
        if sql is not PostgresBoardWriter.SUBMIT_SQL:
            raise NotConfigured("the submit statement has been tampered with")
        conn = self.connection()
        with conn.cursor() as cur:
            cur.execute(sql, params)
            row = cur.fetchone()
        conn.commit()
        if not row:
            return {}
        value = row[0] if isinstance(row, (list, tuple)) else row
        if isinstance(value, str):
            return json.loads(value)
        return dict(value or {})

    # -- reads, still guarded ---------------------------------------------
    def read_task(self, post_id: int) -> dict | None:
        from collector import sources
        sql = td.VERIFY_SAVED_SQL
        sources.assert_read_only(sql)
        conn = self.connection()
        with conn.cursor() as cur:
            cur.execute(sql, {"post_id": int(post_id)})
            row = cur.fetchone()
            if row is None:
                return None
            cols = [d[0] for d in cur.description]
        return dict(zip(cols, row))


# ---------------------------------------------------------------------------
# The fakes, which make every decision testable
# ---------------------------------------------------------------------------

@dataclass
class FakeQueue(QueueReader):
    _rows: list[dict]
    written: list[dict] = field(default_factory=list)

    def rows(self):
        return [dict(r) for r in self._rows
                if r.get("sync_status") == ti.PENDING_SYNC]

    def write_back(self, temp_ref, *, bp_ref, sync_status):
        for r in self._rows:
            if r.get("temp_ref") == temp_ref:
                r["bp_ref"] = bp_ref
                r["sync_status"] = sync_status
                self.written.append({"temp_ref": temp_ref,
                                     "bp_ref": bp_ref,
                                     "sync_status": sync_status})
                return
        raise KeyError(f"no queue row with temp ref {temp_ref}")


@dataclass
class FakeBoard(BoardWriter):
    """A fake gate. `behaviour` maps a temp ref to what should happen."""

    behaviour: dict = field(default_factory=dict)
    next_post_id: int = 17000
    submitted: list[td.Submission] = field(default_factory=list)
    _tasks: dict = field(default_factory=dict)

    def submit(self, sub):
        self.submitted.append(sub)
        mode = self.behaviour.get(sub.source_ref, "accept")
        if mode == "refused":
            return {"outcome": "REFUSED",
                    "reason": "staff_id is not in v_person_canonical"}
        if mode == "not_written":
            return {"outcome": "NOT_WRITTEN",
                    "reason": "a guard trigger refused the row"}
        self.next_post_id += 1
        pid = self.next_post_id
        held = mode == "held"
        wrong = mode == "wrong_employee"
        self._tasks[pid] = {
            "post_id": pid,
            "staff_id": (sub.staff_id + 1) if wrong else sub.staff_id,
            "still_open": not held,
            "close_note": ("QUALITY_HOLD (MD-067): Q1 no real WHY"
                           if held else ""),
            "held": held, "priority": sub.priority,
        }
        return {"post_id": pid, "outcome": "QUALITY_HOLD" if held else "SENT",
                "rule": "MD-067" if held else None}

    def read_task(self, post_id):
        return self._tasks.get(int(post_id))


@dataclass
class FakeSheets(SheetChecker):
    """A fake feed.

    With a `board`, it simulates PERSON_SHEET_FEED having run: a task the
    gate accepted and did not hold now appears on its assignee's sheet. A
    held task never does, which is the behaviour that matters.

    `down` lists staff ids whose feed is unreadable, so the
    "source fault, not a failed delivery" path can be exercised too.
    """

    visible: dict = field(default_factory=dict)
    board: "FakeBoard | None" = None
    down: tuple = ()

    def sheet_for(self, staff_id):
        if staff_id in self.down:
            from collector import mywork_sheet as mw
            return mw.parse_csv("✏️ MY UPDATE,Loading...,",
                                staff_id=staff_id, employee=f"staff "
                                f"{staff_id}", source_sheet_id="FAKE")
        if staff_id in self.visible:
            return self.visible[staff_id]
        if self.board is None:
            return None
        from collector import mywork_sheet as mw
        refs = [f"BP-{pid}" for pid, t in self.board._tasks.items()
                if t["staff_id"] == staff_id and not t["held"]
                and t["still_open"]]
        header = ("✏️ MY UPDATE,Updated,Ref,Colour,No,What to do,"
                  "🔗 Details,When,Status,✏️ MY NOTE,🔗 PROOF LINK,,,,,")
        body = [f",09:22 · 16 Nov,{r},YELLOW 🟡 NEEDS TO BE DONE,"
                f"from the PH bot,Do it,l,❗ TODAY,👉 YOUR TURN,,,,,,,"
                for r in refs]
        if not body:
            body = [""]
        text = "\n".join(["pre,,,,,,,,,,,,,,,"] * 3 + [header] + body)
        return mw.parse_csv(text, staff_id=staff_id,
                            employee=f"staff {staff_id}",
                            source_sheet_id="FAKE")


# ---------------------------------------------------------------------------
# The sync
# ---------------------------------------------------------------------------

@dataclass
class SyncResult:
    temp_ref: str
    staff_id: int | None
    state: str
    reason: str
    bp_ref: str | None = None
    findings: list[dict] = field(default_factory=list)

    def as_row(self) -> dict:
        return {"Queue Task ID": self.temp_ref,
                "Staff ID": self.staff_id or "",
                "BP Ref": self.bp_ref or "",
                "Furthest State": self.state,
                "Reason": self.reason[:160]}


def sync_one(row: dict, *, cfg: tq.PilotConfig, board: BoardWriter,
             queue: QueueReader, sheets: SheetChecker | None,
             dry_run: bool, now: datetime) -> SyncResult:
    """Take one queue row as far down the chain as it can honestly go."""
    temp_ref = str(row.get("temp_ref") or "")
    staff_id = row.get("staff_id")

    if not ti.is_temp_ref(temp_ref):
        return SyncResult(temp_ref or "(no id)", staff_id, td.FAILED,
                          "the queue row has no usable temporary task id",
                          findings=[{"code": "MISSING_TEMP_REF"}])

    # 1. the publisher
    auth = tq.resolve_publisher(cfg, row.get("publisher_staff_id"))
    if not auth.allowed:
        return SyncResult(temp_ref, staff_id, td.CREATED,
                          f"not submitted: {auth.reason}",
                          findings=[{"code": "PUBLISHER_NOT_AUTHORISED"}])

    # 2. the gate, before we touch it
    draft = {k: row.get(k) for k in
             ("staff_id", "text", "detail", "priority", "due_on",
              "value_gbp_week", "objective", "objective_how", "bot",
              "source_ref")}
    pf = td.preflight(draft, roster=cfg.roster)
    if not pf.ok:
        return SyncResult(
            temp_ref, staff_id, td.CREATED,
            f"not submitted, the Prime gate would hold it: {pf.message()}",
            findings=[f.as_dict() for f in pf.blocking()])

    if dry_run:
        return SyncResult(
            temp_ref, staff_id, td.CREATED,
            "would be submitted: passes the publisher check and the gate "
            "pre-flight. Dry run, so nothing was sent.")

    # 3. submit
    sub = pf.submission
    outcome = td.read_submit_result(board.submit(sub))
    if outcome.state == td.FAILED:
        return SyncResult(temp_ref, staff_id, td.FAILED,
                          f"fn_task_submit refused it: {outcome.outcome} "
                          f"{outcome.reason or ''}".strip(),
                          findings=[{"code": "SUBMIT_REFUSED"}])

    # 4. saved, but was it held or misrouted?
    check = td.verify_saved(board.read_task(outcome.post_id),
                            intended_staff_id=staff_id,
                            bp_ref=outcome.bp_ref)
    if check.state == td.FAILED:
        # The row exists, so record the reference rather than losing it.
        queue.write_back(temp_ref, bp_ref=outcome.bp_ref,
                         sync_status=ti.SYNC_FAILED)
        return SyncResult(temp_ref, staff_id, td.FAILED, check.reason,
                          bp_ref=outcome.bp_ref, findings=check.findings)

    # 5. write the reference back, keyed on the temp id
    queue.write_back(temp_ref, bp_ref=outcome.bp_ref,
                     sync_status=ti.SYNCED)

    # 6. is it actually on the person's sheet?
    if sheets is None:
        return SyncResult(temp_ref, staff_id, td.SAVED,
                          f"{check.reason}. Delivery not checked: no My "
                          f"Work sheet was read.", bp_ref=outcome.bp_ref)
    seen = td.verify_sheet_visible(sheets.sheet_for(staff_id),
                                   bp_ref=outcome.bp_ref,
                                   intended_staff_id=staff_id)
    return SyncResult(temp_ref, staff_id, seen.state, seen.reason,
                      bp_ref=outcome.bp_ref, findings=seen.findings)


def sync_all(rows, *, cfg, board, queue, sheets=None, dry_run=True,
             now=None) -> list[SyncResult]:
    now = now or datetime.now(SL)
    return [sync_one(r, cfg=cfg, board=board, queue=queue, sheets=sheets,
                     dry_run=dry_run, now=now) for r in rows]


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------

def fixture_rows() -> list[dict]:
    """Four queue rows: one clean, one unstructured, one held, one stranger."""
    good_detail = (
        "Five SKUs in your portfolio have titles that do not match the "
        "current product data, so shoppers see the wrong wattage. Fixing "
        "them should recover the clicks those listings lose.")
    base = {
        "publisher_staff_id": 136, "priority": "TASK",
        "due_on": "2026-11-17", "value_gbp_week": 45,
        "objective": "OBJ-2",
        "objective_how": "Correct titles raise conversion on traffic we "
                         "already pay for",
        "bot": "TEAM18_QUEUE", "sync_status": ti.PENDING_SYNC,
    }
    return [
        {**base, "temp_ref": "TMP-18-0001", "staff_id": 325,
         "text": "Check the five flagged SKU titles and correct wrong ones",
         "detail": good_detail, "source_ref": "TEAM18-QUEUE-0001"},
        {**base, "temp_ref": "TMP-18-0002", "staff_id": 85,
         "text": "Look at the returns", "detail": "too short",
         "source_ref": "TEAM18-QUEUE-0002"},
        {**base, "temp_ref": "TMP-18-0003", "staff_id": 122,
         "text": "Re-check the flagged SKU list and record each outcome",
         "detail": good_detail, "source_ref": "TEAM18-QUEUE-0003"},
        {**base, "temp_ref": "TMP-18-0004", "staff_id": 999,
         "text": "Update the titles and confirm each one",
         "detail": good_detail, "source_ref": "TEAM18-QUEUE-0004"},
    ]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fixture", action="store_true",
                    help="run against the in-memory queue and fake gate")
    ap.add_argument("--submit", action="store_true",
                    help="with --fixture, actually run the submit path "
                         "against the FAKE gate")
    ap.add_argument("--live", action="store_true",
                    help="refused; present so the refusal is explicit")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args(argv)

    cfg = tq.load_pilot_config()
    now = datetime.now(SL)

    if args.live:
        print("REFUSED. Three separate blockers, all real:\n")
        import os
        import importlib.util
        print("  1. Google Sheets credential")
        print(f"       EOD_GSHEETS_CRED_FILE set: "
              f"{bool(os.environ.get('EOD_GSHEETS_CRED_FILE'))}")
        print(f"       gspread installed        : "
              f"{importlib.util.find_spec('gspread') is not None}")
        print("     Without it nothing can read the queue or write the BP "
              "reference back.")
        print("  2. An approved publisher")
        print(f"       authorised publishers: "
              f"{[p.label for p in tq.authorised_publishers(cfg)] or 'none'}")
        print("  3. Approval to write production person_board_post through "
              "fn_task_submit")
        print("       not recorded anywhere in config/team18_pilot.json")
        print("\nRun --fixture to exercise the whole pipeline safely.")
        return 3

    if not args.fixture:
        ap.print_help()
        return 2

    rows = fixture_rows()
    queue = FakeQueue(_rows=rows)
    board = FakeBoard(behaviour={"TEAM18-QUEUE-0003": "held"})
    # staff 85's feed is down, to exercise the source-fault path.
    sheets = FakeSheets(board=board, down=(85,))

    approved = None
    if args.submit:
        # Approve one publisher inside the fixture only, so the submit path
        # can be exercised. The real config is untouched.
        sys.path.insert(0, str(ROOT / "04_Build"))
        from collector import dev_fixture as fx
        approved = fx.approved_config(cfg)

    results = sync_all(queue.rows(), cfg=approved or cfg, board=board,
                       queue=queue, sheets=sheets if args.submit else None,
                       dry_run=not args.submit, now=now)

    print("QUEUE -> BOARD SYNC"
          + ("  (fake gate, submit path exercised)" if args.submit
             else "  (dry run)"))
    print()
    cols = ["Queue Task ID", "Staff ID", "BP Ref", "Furthest State"]
    widths = [14, 9, 12, 16]
    print("  " + " ".join(c.ljust(w) for c, w in zip(cols, widths))
          + "Reason")
    print("  " + " ".join("-" * w for w in widths) + "-" * 60)
    for r in results:
        row = r.as_row()
        print("  " + " ".join(str(row[c])[:w].ljust(w)
                              for c, w in zip(cols, widths))
              + row["Reason"][:60])
    print()
    counts: dict[str, int] = {}
    for r in results:
        counts[r.state] = counts.get(r.state, 0) + 1
    print(f"  states: {counts}")
    print(f"  written back to the queue: {queue.written or 'nothing'}")
    print(f"  submitted to the gate: {len(board.submitted)}")
    if args.verbose:
        print()
        for r in results:
            print(f"  {r.temp_ref}: {r.reason}")
            for f in r.findings:
                print(f"      {f}")
    print()
    print("Nothing real was touched: no Google Sheet, no database, no "
          "employee My Work sheet.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
