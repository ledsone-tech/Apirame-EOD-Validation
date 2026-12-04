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
import re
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
from collector import send_permit as sp          # noqa: E402
from collector import task_delivery as td        # noqa: E402
from collector import task_identity as ti        # noqa: E402
from collector import queue_reconcile as qr      # noqa: E402
from collector import task_queue as tq           # noqa: E402
from collector import team_profile as _tp        # noqa: E402
from collector import publish_profile as _pp     # noqa: E402


class NotConfigured(RuntimeError):
    """A blocker that must be cleared before this can run for real."""


# ---------------------------------------------------------------------------
# The three injected dependencies
# ---------------------------------------------------------------------------

class QueueReader:
    """Reads PENDING_SYNC rows from the Central Task Queue."""

    def rows(self) -> list[dict]:
        raise NotImplementedError

    def intake_rows(self) -> list[dict]:
        """Every row on the tab as `{"row_hint": n, "cells": {...}}`.

        `rows()` answers "what may be submitted", and to do that it drops
        every row with no Task ID - which is exactly the shape a row a lead
        has just typed has. That skip is why an urgent task could sit on
        the tab for a day without any schedule naming it. This answers the
        other question, "what is on the tab", and judges nothing: the cells
        come back as read, for `collector.queue_intake` to classify.
        """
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

    def find_by_source_ref(self, source_ref: str) -> list[dict]:
        """Every post this queue row has already created.

        The idempotency key. A writer that cannot answer this must say so
        by raising, never by returning an empty list: `sync_one` reads an
        empty list as "not submitted yet" and goes on to submit.
        """
        raise NotImplementedError

    def feed_version(self, staff_id: int) -> str:
        """Which feed builder serves this employee: "v2" or "v2+v3"."""
        raise NotImplementedError

    def publish_feed(self, staff_id: int) -> str:
        """Rebuild this one employee's feed now. The database's own answer."""
        raise NotImplementedError


class SheetChecker:
    """Reads an employee's own My Work sheet."""

    def sheet_for(self, staff_id: int):
        raise NotImplementedError


class GoogleQueueReader(QueueReader):
    """The real reader. Refuses to construct without a credential."""

    def __init__(self, spreadsheet_id: str | None, cred_file: str | None,
                 *, pilot_path: str | Path | None = None,
                 overlay_path: str | Path | None = None):
        self.pilot_path = pilot_path
        self.overlay_path = overlay_path
        # Resolve the team NOW, not at the first `rows()` call. A reader
        # pointed at a pilot config no team owns is unusable - it cannot
        # say which namespace its rows publish under - and `NotConfigured`
        # at construction is where the publisher already reports that kind
        # of problem, with the reason attached.
        try:
            self.team_key = _tp.key_for_config(pilot_path)
        except _tp.TeamProfileError as exc:
            raise NotConfigured(str(exc)) from exc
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
    COL_STATUS = "Current Status"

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

    def intake_rows(self) -> list[dict]:
        """Every row on the tab, cells as read, nothing dropped."""
        headers, data, first_row = self._grid()
        out = []
        for offset, row in enumerate(data):
            cells = {h: self._cell(row, headers, h) for h in headers if h}
            out.append({"row_hint": first_row + offset, "cells": cells})
        return out

    def write_cell(self, row_no: int, header: str, value: str) -> None:
        """Write one cell of one row, located by a fresh read of the tab.

        Used for the two intake write-backs (a Task ID, a Sync Status).
        The header is resolved from the header row each time rather than
        from a remembered letter, because the gate columns were appended
        to this tab once already.
        """
        headers, _, _ = self._grid()
        if header not in headers:
            raise NotConfigured(f"the {header!r} column is not on the "
                                f"{self.WORKSHEET!r} tab")
        col = headers.index(header) + 1
        self._worksheet().update([[value]], gspread_a1(row_no, col))

    def read_cell(self, row_no: int, header: str) -> str:
        """What that cell holds now - the only proof a write landed."""
        headers, data, first_row = self._grid()
        i = row_no - first_row
        if i < 0 or i >= len(data):
            raise KeyError(f"row {row_no} is no longer on the tab")
        return self._cell(data[i], headers, header)

    def rows(self, *, pending_only: bool = True) -> list[dict]:
        """Every PENDING_SYNC row, shaped for the gate.

        The sheet's own fields are folded into what fn_task_submit needs:
        Instructions plus Deliverable and Acceptance Criteria become
        `detail`, because MD-067 Q1 wants at least 80 characters of real
        reasoning and throwing the other two away would both lose the
        content and risk failing the gate.

        `pending_only=False` returns every identified row instead, which is
        what the 08:30 reconciliation needs: a row whose write-back failed
        reads PENDING_SYNC, but a row that was held or misrouted does not,
        and the morning has to see both.
        """
        headers, data, first_row = self._grid()
        roster = self._assignee_index()
        out = []
        for offset, row in enumerate(data):
            temp_ref = self._cell(row, headers, self.COL_TASK_ID)
            if not temp_ref:
                continue
            sync_status = self._cell(row, headers, self.COL_SYNC)
            if pending_only and sync_status != ti.PENDING_SYNC:
                continue

            assignee = self._cell(row, headers, self.COL_ASSIGNEE)
            publisher = self._cell(row, headers, self.COL_PUBLISHER)
            title = self._cell(row, headers, self.COL_TITLE)
            instructions = self._cell(row, headers, self.COL_INSTRUCTIONS)
            deliverable = self._cell(row, headers, self.COL_DELIVERABLE)
            acceptance = self._cell(row, headers, self.COL_ACCEPTANCE)
            sheet_priority = self._cell(row, headers,
                                        self.COL_PRIORITY).upper()

            # MD-067 Q2 accepts an honest NOT_MEASURED instead of a GBP
            # figure, and `queue_rules` blesses that word in the Value
            # cell - but the gate only ever searches `detail` and `text`
            # (task_delivery.preflight), and `_number` must return None
            # for a word rather than guess a zero. So the token the lead
            # wrote would be thrown away between our validator and the
            # gate, and the task would be accepted and held the same
            # instant. Carry it into the detail, where Q2 can see it.
            # This invents no rule: VALUE_TEXT_RE is the gate's own.
            raw_value = self._cell(row, headers, self.COL_VALUE)
            value_number = self._number(raw_value)
            value_text = (
                raw_value if value_number is None and raw_value
                and td.VALUE_TEXT_RE.search(raw_value) else "")

            detail_parts = [p for p in (
                instructions,
                f"Expected deliverable: {deliverable}" if deliverable else "",
                f"Done when: {acceptance}" if acceptance else "",
                f"Value per week: {value_text}" if value_text else "",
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
                "value_gbp_week": value_number,
                "objective": (
                    self._cell(row, headers, self.COL_OBJECTIVE).upper()
                    or None),
                "objective_how": (
                    self._cell(row, headers, self.COL_OBJECTIVE_HOW)
                    or None),
                # `person_board_post.owner_bot`. THIS TAB'S team, not a
                # literal: as `"TEAM18_QUEUE"` it recorded a Digital
                # Marketing task as having come from Utharsika's queue
                # (BP-589157), because the literal does not care which
                # workbook the reader was pointed at.
                "bot": _pp.get_profile(self.team_key).bot,
                # One definition of the idempotency key, shared with the
                # morning reconciliation. If these drifted apart, the
                # morning would not find the evening's work.
                #
                # `team=` for the same reason as `bot` above. Called without
                # it this returned `TEAM18-QUEUE-<id>` for every team, and
                # the prefix two teams must never share was shared.
                #
                # A MIRRORED row has no such key, and asking for one raises
                # by design. `pending_only=False` reads the whole tab,
                # mirrors included, so this must not ask. None is correct
                # and not a gap: the row is a view of a task that already
                # exists, `eligible_rows` rejects it on identity before
                # anything is submitted, and `queue_reconcile.reconcile`
                # skips it. Asking anyway is what crashed every 08:30 pass
                # from 2026-11-20 to 2026-11-25.
                "source_ref": (None if ti.is_imported_ref(temp_ref)
                               else qr.source_ref_for(temp_ref,
                                                      team=self.team_key)),
                "sync_status": sync_status or ti.PENDING_SYNC,
                # What the sheet holds now, for the reconciliation to
                # compare against the database.
                "bp_ref": self._cell(row, headers, self.COL_BP_REF) or None,
                "queue_status": self._cell(row, headers, self.COL_STATUS),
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

    def _pilot(self):
        """This reader's OWN team configuration.

        `tq.load_pilot_config()` with no argument reads
        `config/team18_pilot.json`. Called that way here it resolved every
        assignee and publisher name against Team 18's roster, so a Digital
        Marketing row came back with `staff_id = None` and the publish pass
        refused it as "not a Team 18 member in the pilot config" - which
        was true, and entirely beside the point.

        `pilot_path` is None for Team 18, so its lookup is byte-identical
        to what it was before this method existed.
        """
        if getattr(self, "_pilot_cache", None) is None:
            path = getattr(self, "pilot_path", None)
            overlay = getattr(self, "overlay_path", None)
            self._pilot_cache = tq.load_pilot_config(
                Path(path) if path else None,
                overlay=Path(overlay) if overlay else None)
        return self._pilot_cache

    def _roster(self) -> dict[int, str]:
        """`{staff_id: name}` for mapping an `Assigned To` cell to a person.

        The pilot config is the base, and for Digital Marketing that is
        **not enough**: CLAUDE.md forbids committing staff names, so
        `config/dm_pilot.json` carries placeholders - `staff 51`, not
        `Dilaksi`. A sheet cell reading `Dilaksi` therefore matched
        nothing, `staff_id` came back None, and the publish pass refused
        the row as "not a Team 18 member in the pilot config".

        So the team's own sources file is overlaid on top where it exists.
        It is git-ignored, which is exactly why it may hold real names, and
        it already carries all sixteen. Team 18's roster has real names in
        the pilot config, so nothing is overlaid and its behaviour is
        unchanged.
        """
        if getattr(self, "_roster_cache", None) is None:
            roster = dict(self._pilot().roster)
            if getattr(self, "pilot_path", None):
                # `self.team_key` rather than a second loop over the
                # profiles: this method used to answer "which team am I?"
                # for itself, and a reader whose rows carry one team's
                # namespace must not resolve names against another's.
                try:
                    prof = _tp.get_profile(self.team_key)
                    if prof.sources_file.is_file():
                        raw = json.loads(
                            prof.sources_file.read_text(encoding="utf-8"))
                        for entry in raw.get("sources", []):
                            sid, name = entry.get("staff_id"), entry.get(
                                "employee")
                            if sid is not None and str(name or "").strip():
                                roster[int(sid)] = str(name).strip()
                except (OSError, ValueError, KeyError, TypeError,
                        _tp.TeamProfileError):
                    # A names overlay that cannot be read leaves the
                    # placeholder roster in place: the row is then refused
                    # for an unmapped assignee, which is the safe
                    # direction. It must never guess an id.
                    pass
            self._roster_cache = roster
        return self._roster_cache

    def _assignee_index(self) -> dict[str, int]:
        """`{the name as the QUEUE spells it: staff_id}`.

        The roster name is canonical and always wins. A team's sheet can
        legitimately offer a different spelling of the same person: Team
        22's `Assigned To` dropdown offers `Illakiya`, while the staff
        directory and the roster both say `Ilakkiya` (staff_id 198).
        The lead picked a valid dropdown value, the name matched nothing,
        and TMP-22-0001 was refused with no staff_id to deliver to.

        This does NOT match names by similarity, which is the thing this
        project must never do - `ph_holder_staff_map` links those two
        spellings by `NAME_NEAR (Illakiya/Ilakkiya)` with `confirmed_at`
        NULL, and an unconfirmed near-match is not a basis for a write.
        An alias is an explicit, human-confirmed statement that one
        spelling denotes one staff_id, recorded per person in the team's
        git-ignored sources file (which is also where the real names
        live, because CLAUDE.md forbids committing them).

        Two things it cannot do, both asserted by the tests:

        * **Invent a person.** An alias whose staff_id is not already on
          the roster is ignored. Configuration may say how a known
          person is spelled; it may never add one.
        * **Shadow a real name.** A canonical roster name is never
          replaced, so an alias can only ever add a way to find someone,
          never redirect an existing name to somebody else.
        """
        index = {name: sid for sid, name in self._roster().items()}
        known = set(self._roster())
        for sid, names in self._queue_name_aliases().items():
            if sid not in known:
                continue
            # `or ()` because the shape is guarded where the file is
            # read, and this must not depend on that: a primed cache
            # carrying None used to raise here, turning a bad alias
            # entry into a traceback that took the whole publish pass
            # down rather than skipping one name.
            for name in (names or ()):
                if str(name or "").strip():
                    index.setdefault(str(name).strip(), sid)
        return index

    def _queue_name_aliases(self) -> dict[int, list[str]]:
        """`{staff_id: [spellings the queue uses]}` from the sources file.

        Unreadable or absent means no aliases, never a guess: the row is
        then refused for an unresolvable assignee, which is the safe
        direction and the behaviour before this existed.
        """
        if getattr(self, "_alias_cache", None) is None:
            out: dict[int, list[str]] = {}
            try:
                prof = _tp.get_profile(self.team_key)
                if prof.sources_file.is_file():
                    raw = json.loads(
                        prof.sources_file.read_text(encoding="utf-8"))
                    for entry in raw.get("sources", []):
                        sid = entry.get("staff_id")
                        names = entry.get("queue_name_aliases") or []
                        if sid is None or not isinstance(names, list):
                            continue
                        clean = [str(n).strip() for n in names
                                 if str(n or "").strip()]
                        if clean:
                            out[int(sid)] = clean
            except (OSError, ValueError, KeyError, TypeError,
                    _tp.TeamProfileError):
                out = {}
            self._alias_cache = out
        return self._alias_cache

    def _publisher_id(self, label: str) -> int | None:
        for p in self._pilot().publishers:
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
    * `submit()` and `publish_feed()` are the **only** statements allowed
      to write, and each is matched against a whitelist rather than
      screened by a blacklist;
    * every read still goes through `assert_read_only`.

    `publish_feed()` was added on 2026-12-02, on written instruction, after
    TMP-23-0001 reached `person_board_post` at 13:31:50 and Prasath's sheet
    at some point after 14:00: the scheduled job PERSON_SHEET_FEED rebuilds
    each person only about every 30 minutes, so a published task waits for
    a job that has no idea it exists. It calls the same
    `fn_job_person_sheet_feed_v2/v3` that job calls, for one `p_only`
    employee and nobody else. It writes `person_sheet_position` and pushes
    that person's CSV to Supabase; it creates no task and changes no task.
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

    #: DOOR 0: what the gate WOULD do, before anything is written.
    #:
    #: `fn_mywork_task_check` runs the real `fn_task_submit` - so the real
    #: Q1-Q19, not a mirror of them - inside a subtransaction and raises
    #: `MYWORK_TASK_CHECK` to roll it back. It returns
    #: `{"would_be": "SENT"|"HELD"|..., "rule":..., "reason":...}` and its
    #: own note says "check only - nothing written".
    #:
    #: WHY THIS IS NOT THE PYTHON PREFLIGHT. `task_delivery.preflight`
    #: mirrors the gate's rules in Python and says so: Q3 and Q20 come
    #: back as `needs_live_check` because they cannot be computed without
    #: the database. Two more are not in the mirror at all, and on
    #: 2026-12-04 both got through it and held a post on arrival:
    #:
    #:   BP-714994  Q18 deadline already passed: due 2026-12-01
    #:   BP-714995  Q8 already done: Ilakkiya finished this task before
    #:
    #: Each of those cost a source_ref. A held post still gets a post_id,
    #: `TEAM<N>-QUEUE-<Task ID>` is spent on it, and `existing_submission`
    #: will afterwards recover that held post instead of submitting - so
    #: the queue row can never be published again under its own Task ID,
    #: even after the lead fixes it. Asking the database first is what
    #: makes "a published task is never closed on arrival" true: no post,
    #: no spent reference, and the SAME Task ID still works once the row
    #: is corrected.
    CHECK_SQL = (
        "SELECT staging_ai.fn_mywork_task_check("
        "p_staff_id => %(staff_id)s, "
        "p_text => %(text)s, "
        "p_detail => %(detail)s, "
        "p_priority => %(priority)s, "
        "p_due_on => %(due_on)s, "
        "p_value_gbp_week => %(value_gbp_week)s, "
        "p_bot => %(bot)s, "
        "p_source_ref => %(source_ref)s, "
        "p_objective => %(objective)s, "
        "p_objective_how => %(objective_how)s) AS result"
    )

    #: The second write-capable statement, one employee at a time. Two
    #: separate constants rather than one with an interpolated version, so
    #: that neither can be turned into the other by a caller.
    FEED_SQL_V2 = ("SELECT staging_ai.fn_job_person_sheet_feed_v2("
                   "p_only => %(staff_id)s) AS result")
    FEED_SQL_V3 = ("SELECT staging_ai.fn_job_person_sheet_feed_v3("
                   "p_only => %(staff_id)s) AS result")

    #: Which employees the v3 feed also serves. Read from the live
    #: configuration, never assumed: on 2026-12-02 it held ten staff ids
    #: and 216 was not one of them.
    V3_IDS_SQL = ("SELECT config_value FROM staging_ai.engine_config "
                  "WHERE config_key = 'mywork_v3_staff_ids'")

    #: The employee's own feed key. It ties the sheet being refreshed to
    #: the employee whose task was published, so a refresh can never be
    #: aimed at the wrong person's sheet. The value is a secret and is
    #: never logged, never written to a file and never put in a fixture.
    FEED_KEY_SQL = ("SELECT feed_key FROM staging_ai.ph_sheet_link "
                    "WHERE kind = 'PERSON' AND ph_staff_id = %(staff_id)s")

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

    # -- DOOR 0: ask before writing ----------------------------------------
    def would_hold(self, sub: td.Submission) -> dict:
        """What the gate would do to this task. Writes nothing.

        Returns `fn_mywork_task_check`'s own answer:
        `{"would_be": "SENT"|"HELD"|..., "rule":..., "reason":...}`.

        It runs on the write-capable connection because the check works by
        performing the real insert and rolling it back - a READ ONLY
        session would refuse it - and it is committed with `rollback()`
        for the same reason: nothing it did should persist.
        """
        sql = self.CHECK_SQL
        if sql is not PostgresBoardWriter.CHECK_SQL:
            raise NotConfigured("the check statement has been tampered with")
        conn = self.connection()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, sub.params())
                row = cur.fetchone()
        finally:
            #: The check rolled its own insert back inside the function.
            #: This throws away the surrounding transaction too, so no
            #: path exists by which asking can write.
            conn.rollback()
        if not row:
            return {}
        value = row[0] if isinstance(row, (list, tuple)) else row
        return json.loads(value) if isinstance(value, str) else dict(value or {})

    # -- the one write -----------------------------------------------------
    def submit(self, sub: td.Submission) -> dict:
        """Call fn_task_submit, but only if the gate would accept the task.

        A held task is not a failed write - it is a SUCCESSFUL write of a
        post the employee will never see, and it spends the queue row's
        `source_ref` on the way. `existing_submission` then finds that
        held post for ever afterwards and recovers it instead of
        submitting, so the row cannot be published again under its own
        Task ID even once the lead has fixed what the gate objected to.

        So the gate is asked first, and a task it would hold is NOT
        submitted. The answer is shaped as `NOT_WRITTEN`, which
        `read_submit_result` already reads as "FAILED, no row written",
        so the queue row ends `SYNC_FAILED` with the gate's own reason and
        its Task ID still usable.
        """
        answer = self.would_hold(sub)
        verdict = str(answer.get("would_be") or "").upper()
        if verdict != "SENT":
            reason = answer.get("reason")
            if isinstance(reason, (dict, list)):
                reason = json.dumps(reason)
            return {
                "outcome": "NOT_WRITTEN",
                "rule": answer.get("rule"),
                "reason": (
                    f"not submitted: the gate would have held this task "
                    f"on arrival ({verdict or 'NO_ANSWER'}). "
                    f"{reason or 'no reason given'} - nothing was written, "
                    f"so {sub.source_ref or 'this row'} is still unspent "
                    f"and can be published once the row is corrected."),
            }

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

    # -- the second write, scoped to one employee --------------------------
    def feed_version(self, staff_id: int) -> str:
        """"v2" or "v2+v3", from `engine_config`, for this employee."""
        rows = self._read(self.V3_IDS_SQL, {})
        raw = str(rows[0]["config_value"]) if rows else ""
        ids = {int(p) for p in re.findall(r"\d+", raw)}
        return "v2+v3" if int(staff_id) in ids else "v2"

    def feed_key_for(self, staff_id: int) -> str:
        """This employee's feed key from `ph_sheet_link`, or ""."""
        rows = self._read(self.FEED_KEY_SQL, {"staff_id": int(staff_id)})
        return str(rows[0]["feed_key"]) if rows else ""

    def publish_feed(self, staff_id: int) -> str:
        """Rebuild one employee's feed now, with the live job's own function.

        Returns what the database said, for the log: the v2 call answers
        "1 person boards pushed". A v3 employee gets both builds, in the
        same order the scheduled job runs them.
        """
        sid = int(staff_id)
        version = self.feed_version(sid)
        statements = [("v2", self.FEED_SQL_V2)]
        if version == "v2+v3":
            statements.append(("v3", self.FEED_SQL_V3))
        if (self.FEED_SQL_V2 is not PostgresBoardWriter.FEED_SQL_V2
                or self.FEED_SQL_V3 is not PostgresBoardWriter.FEED_SQL_V3):
            raise NotConfigured("a feed statement has been tampered with")
        conn = self.connection()
        answers = []
        for label, sql in statements:
            try:
                with conn.cursor() as cur:
                    cur.execute(sql, {"staff_id": sid})
                    row = cur.fetchone()
                conn.commit()
            except Exception as exc:                        # noqa: BLE001
                # v2 is the build every employee needs, and this role is
                # permitted to run it: a failure there is a real failure.
                if label == "v2":
                    raise
                # v3 is not. Measured 2026-12-02 for staff 198:
                # "permission denied for table mywork_feed_slot" -
                # fn_job_person_sheet_feed_v3 is NOT SECURITY DEFINER, so
                # it runs as this role and this role cannot write that
                # table, while v2 (which is) succeeds. Raising here would
                # report DELIVERY_FAILED for a task that is saved and
                # whose v2 feed IS built, so the v3 build is reported as
                # not built and the chain goes on.
                conn.rollback()
                answers.append(
                    f"{label} NOT BUILT: {type(exc).__name__}: "
                    f"{str(exc).strip().splitlines()[0][:120]}")
                continue
            value = row[0] if isinstance(row, (list, tuple)) else row
            answers.append(f"{label}: {str(value).strip()}")
        return f"staff {sid} ({version}) " + "; ".join(answers)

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

    def find_by_source_ref(self, source_ref: str) -> list[dict]:
        """The idempotency lookup, read-only."""
        from collector import sources
        sql = td.FIND_BY_SOURCE_REF_SQL
        sources.assert_read_only(sql)
        conn = self.connection()
        with conn.cursor() as cur:
            cur.execute(sql, {"source_ref": str(source_ref)})
            rows = cur.fetchall()
            cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in rows]

    def _read(self, sql: str, params: dict) -> list[dict]:
        from collector import sources
        sources.assert_read_only(sql)
        conn = self.connection()
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
            cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in rows]

    def task_kinds_for(self, text: str) -> list[str]:
        """Which `task_kind_rule` kinds this title falls in.

        Matched in Postgres on purpose: the rules are POSIX regexes using
        `\\m`/`\\M` word boundaries, which Python's `re` cannot compile,
        and the opinion that counts is the database's anyway.
        """
        rows = self._read(sp.KIND_SQL, {"text": str(text or "")})
        return [str(r["kind"]) for r in rows if r.get("kind")]

    def send_permits(self, scopes: list[str]) -> list[dict]:
        """The permit rows for those scopes, read-only."""
        if not scopes:
            return []
        return self._read(sp.PERMIT_SQL, {"scopes": list(scopes)})


# ---------------------------------------------------------------------------
# The fakes, which make every decision testable
# ---------------------------------------------------------------------------

@dataclass
class FakeQueue(QueueReader):
    _rows: list[dict]
    written: list[dict] = field(default_factory=list)
    #: Raw `{"row_hint": n, "cells": {...}}` rows for the intake pass. Set
    #: it to model a tab exactly, including rows with no Task ID, which
    #: `_rows` cannot express because it is already gate-shaped.
    intake: list[dict] | None = None
    cells_written: list[dict] = field(default_factory=list)

    def rows(self, *, pending_only: bool = True):
        return [dict(r) for r in self._rows
                if not pending_only
                or r.get("sync_status") == ti.PENDING_SYNC]

    def intake_rows(self):
        if self.intake is not None:
            return [{"row_hint": r["row_hint"], "cells": dict(r["cells"])}
                    for r in self.intake]
        return [{"row_hint": 5 + i, "cells": self._as_cells(r)}
                for i, r in enumerate(self._rows)]

    @staticmethod
    def _as_cells(row: dict) -> dict:
        """A gate-shaped fixture row, back in the sheet's own words.

        A gate-shaped row carries staff ids, not the names a lead types,
        so the two identity cells fall back to the id. The fake tab only
        needs them to be *filled*, and a fixture must not carry a real
        person's name.
        """
        value = row.get("value_gbp_week")

        def text(*keys):
            for k in keys:
                v = row.get(k)
                if v not in (None, ""):
                    return str(v)
            return ""

        return {
            "Task ID": text("temp_ref"),
            "BP Ref (Phase 2)": text("bp_ref"),
            "Assigned To": text("assignee_name", "staff_id"),
            "Publisher": text("publisher_label", "publisher_staff_id"),
            "Task Title": text("text"),
            "Instructions": text("detail"),
            "Deliverable": text("deliverable", "detail"),
            "Acceptance Criteria": text("acceptance", "detail"),
            "Priority": text("sheet_priority", "priority"),
            "Assignment Date": text("assigned_on"),
            "Deadline": text("due_on"),
            "Current Status": text("queue_status"),
            "Sync Status": text("sync_status"),
            "Objective": text("objective"),
            "Objective How": text("objective_how"),
            "Value £/week": "" if value in (None, "") else str(value),
        }

    def write_cell(self, row_no: int, header: str, value: str) -> None:
        rows = self.intake if self.intake is not None else None
        if rows is None:
            raise NotConfigured("this fake queue has no intake rows to write")
        for r in rows:
            if r["row_hint"] == row_no:
                r["cells"][header] = value
                self.cells_written.append({"row": row_no, "header": header,
                                           "value": value})
                return
        raise KeyError(f"row {row_no} is not on this fake tab")

    def read_cell(self, row_no: int, header: str) -> str:
        for r in self.intake_rows():
            if r["row_hint"] == row_no:
                return str(r["cells"].get(header, "") or "")
        raise KeyError(f"row {row_no} is not on this fake tab")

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
    #: True makes the idempotency lookup fail, to prove a pass then refuses
    #: to submit instead of guessing that nothing was submitted before.
    search_broken: bool = False
    #: Staff ids the fake answers "v2+v3" for, and every feed build asked
    #: of it, so a test can prove the build was scoped to one employee.
    v3_ids: tuple = ()
    #: staff id -> that employee's feed key, so a test can model the real
    #: tie between a sheet and its owner without using a real key.
    feed_keys: dict = field(default_factory=dict)
    feed_builds: list = field(default_factory=list)
    feed_broken: bool = False
    _tasks: dict = field(default_factory=dict)

    def feed_version(self, staff_id):
        return "v2+v3" if int(staff_id) in self.v3_ids else "v2"

    def feed_key_for(self, staff_id):
        return self.feed_keys.get(int(staff_id), f"key-for-{int(staff_id)}")

    def publish_feed(self, staff_id):
        if self.feed_broken:
            raise RuntimeError("the feed builder is unavailable")
        self.feed_builds.append(int(staff_id))
        return (f"staff {int(staff_id)} ({self.feed_version(staff_id)}) "
                f"v2: 1 person boards pushed")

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
            "source_ref": sub.source_ref,
        }
        return {"post_id": pid, "outcome": "QUALITY_HOLD" if held else "SENT",
                "rule": "MD-067" if held else None}

    def read_task(self, post_id):
        return self._tasks.get(int(post_id))

    def find_by_source_ref(self, source_ref):
        """Same contract as the real writer: what this queue row created."""
        if self.search_broken:
            raise RuntimeError("the idempotency lookup is unavailable")
        return [dict(t) for _, t in sorted(self._tasks.items())
                if t.get("source_ref") == source_ref]

    def seed(self, *, source_ref: str, staff_id: int, held: bool = False,
             still_open: bool = True, post_id: int | None = None) -> int:
        """Pretend an earlier pass already submitted this queue row.

        This is how the "submitted, then the sheet write-back failed" case
        is set up in a test without touching anything real.
        """
        self.next_post_id += 1
        pid = int(post_id or self.next_post_id)
        self._tasks[pid] = {
            "post_id": pid, "staff_id": staff_id,
            "still_open": still_open and not held,
            "close_note": ("QUALITY_HOLD (MD-094) Q20" if held else ""),
            "held": held, "priority": "TASK", "source_ref": source_ref,
        }
        return pid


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

#: What happened to the queue row's own two cells.
WRITEBACK_NONE = "NONE"           # nothing to write (not submitted)
WRITEBACK_OK = "OK"
WRITEBACK_FAILED = "FAILED"       # the database has the task, the sheet does not


@dataclass
class SyncResult:
    temp_ref: str
    staff_id: int | None
    state: str
    reason: str
    bp_ref: str | None = None
    findings: list[dict] = field(default_factory=list)
    #: True when the reference came from an earlier submission this pass
    #: found rather than from one it made. Nothing was inserted.
    recovered: bool = False
    writeback: str = WRITEBACK_NONE

    def as_row(self) -> dict:
        return {"Queue Task ID": self.temp_ref,
                "Staff ID": self.staff_id or "",
                "BP Ref": self.bp_ref or "",
                "Furthest State": self.state,
                "Recovered": "yes" if self.recovered else "",
                "Write-back": self.writeback,
                "Reason": self.reason[:160]}


def _write_back(queue: QueueReader, temp_ref: str, *, bp_ref: str,
                sync_status: str) -> tuple[str, str | None]:
    """Write the reference to the queue row, and survive a failure.

    The dangerous case this exists for: `fn_task_submit` succeeded, so a
    real task now exists for a real person, and then the Google write
    fails. Letting that exception escape would lose the post id from the
    only place a later pass could read it, and leave the row PENDING_SYNC
    so the next pass submits a **second** task.

    So the failure is caught and returned. The caller reports it, the audit
    log records the post id, and the 08:30 reconciliation recovers the
    write-back from `source_ref` - no second submission anywhere.
    """
    try:
        queue.write_back(temp_ref, bp_ref=bp_ref, sync_status=sync_status)
        return WRITEBACK_OK, None
    except Exception as exc:                                  # noqa: BLE001
        return WRITEBACK_FAILED, f"{type(exc).__name__}: {exc}"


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

    # 1a. CROSS-TEAM IDENTITY. Before the gate, because this asks whether
    # the task is ours to send at all, and before `dry_run` returns, so a
    # dry run and a live run give the same verdict on the same row.
    #
    # BP-589157 is why it exists: a Digital Marketing row reached
    # `person_board_post` with `source_ref = TEAM18-QUEUE-TMP-DM-0001` and
    # `owner_bot = TEAM18_QUEUE`. Nothing here was wrong on its own - the
    # publisher was approved, the fields were complete, the gate passed -
    # because no check compared the namespace against the assignee.
    try:
        identity = _pp.assert_identity(source_ref=row.get("source_ref"),
                                       bot=row.get("bot"), staff_id=staff_id)
    except _pp.PublishProfileError as exc:
        return SyncResult(temp_ref, staff_id, td.CREATED,
                          f"not submitted, cross-team identity check: {exc}",
                          findings=[{"code": "CROSS_TEAM_IDENTITY",
                                     "detail": str(exc)}])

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

    sub = pf.submission

    # 3. THE IDEMPOTENCY GATE. Has this queue row already made a task?
    #
    # This runs before every submission, in both scheduled passes, and it
    # is the whole of "never insert the same task twice". The previous
    # version relied on the sheet's own Sync Status column, which is set
    # *after* the insert - so a crash, a dropped connection or a failed
    # Google write in between left the row PENDING_SYNC and the next pass
    # submitted the task again.
    #
    # It asks for EVERY namespace this Task ID could already be under, not
    # just the one we would stamp today. Correcting a prefix must not
    # resubmit the task the old prefix already created: looking up only
    # `DM-QUEUE-TMP-DM-0001` would find nothing, read NOT_SUBMITTED, and
    # hand Dilaksi BP-589157's task a second time. The Task ID is already
    # unique across teams, so a hit under a foreign prefix is this row's
    # own earlier submission and nothing else.
    refs = qr.sibling_source_refs(sub.source_ref)
    found: list[dict] = []
    failed: str | None = None
    for ref in refs:
        try:
            found.extend(board.find_by_source_ref(ref))
        except NotImplementedError:
            failed = "this board writer cannot search by source_ref"
            break
        except Exception as exc:                              # noqa: BLE001
            failed = f"{type(exc).__name__}: {exc}"
            break
    label = (sub.source_ref if len(refs) == 1
             else f"{sub.source_ref} (or {', '.join(refs[1:])})")
    prior = td.existing_submission(None if failed else found,
                                   source_ref=label, lookup_failed=failed)

    if prior.state == td.ALREADY_DUPLICATED:
        return SyncResult(temp_ref, staff_id, td.FAILED, prior.reason,
                          findings=[{"code": "ALREADY_DUPLICATED",
                                     "detail": prior.reason}])
    if prior.state == td.DUPLICATE_UNPROVEN:
        return SyncResult(temp_ref, staff_id, td.CREATED, prior.reason,
                          findings=[{"code": "DUPLICATE_UNPROVEN",
                                     "detail": prior.reason}])

    recovered = prior.state == td.ALREADY_SUBMITTED
    if recovered:
        outcome = td.SubmitOutcome(td.SAVED, prior.post_id, prior.bp_ref,
                                   "RECOVERED", None, prior.reason)
    else:
        # 4. submit - the only path that writes to person_board_post
        outcome = td.read_submit_result(board.submit(sub))
        if outcome.state == td.FAILED:
            return SyncResult(temp_ref, staff_id, td.FAILED,
                              f"fn_task_submit refused it: {outcome.outcome} "
                              f"{outcome.reason or ''}".strip(),
                              findings=[{"code": "SUBMIT_REFUSED"}])

    # 5. saved, but was it held or misrouted?
    check = td.verify_saved(board.read_task(outcome.post_id),
                            intended_staff_id=staff_id,
                            bp_ref=outcome.bp_ref)
    prefix = (f"recovered {outcome.bp_ref} from an earlier submission "
              f"(nothing was inserted). " if recovered else "")
    if check.state == td.FAILED:
        # The row exists, so record the reference rather than losing it.
        wb, wb_err = _write_back(queue, temp_ref, bp_ref=outcome.bp_ref,
                                 sync_status=ti.SYNC_FAILED)
        findings = list(check.findings)
        reason = prefix + check.reason
        if wb == WRITEBACK_FAILED:
            findings.append({"code": "WRITEBACK_FAILED", "detail": wb_err})
            reason += (f" The queue row could not be updated either "
                       f"({wb_err}), so it still reads PENDING_SYNC; the "
                       f"08:30 reconciliation recovers it from source_ref "
                       f"and will not submit it again.")
        return SyncResult(temp_ref, staff_id, td.FAILED, reason,
                          bp_ref=outcome.bp_ref, findings=findings,
                          recovered=recovered, writeback=wb)

    # 6. write the reference back, keyed on the temp id
    wb, wb_err = _write_back(queue, temp_ref, bp_ref=outcome.bp_ref,
                             sync_status=ti.SYNCED)
    findings: list[dict] = []
    suffix = ""
    if wb == WRITEBACK_FAILED:
        findings.append({"code": "WRITEBACK_FAILED", "detail": wb_err})
        suffix = (f" WARNING: the task is saved in the database but the "
                  f"queue row's BP Ref could not be written ({wb_err}). "
                  f"The row still reads PENDING_SYNC. It will NOT be "
                  f"submitted twice: the 08:30 reconciliation finds "
                  f"{outcome.bp_ref} by source_ref and writes the "
                  f"reference back instead.")

    # 7. is it actually on the person's sheet?
    if sheets is None:
        return SyncResult(temp_ref, staff_id, td.SAVED,
                          f"{prefix}{check.reason}. Delivery not checked: "
                          f"no My Work sheet was read.{suffix}",
                          bp_ref=outcome.bp_ref, findings=findings,
                          recovered=recovered, writeback=wb)
    seen = td.verify_sheet_visible(sheets.sheet_for(staff_id),
                                   bp_ref=outcome.bp_ref,
                                   intended_staff_id=staff_id)
    return SyncResult(temp_ref, staff_id, seen.state,
                      f"{prefix}{seen.reason}{suffix}",
                      bp_ref=outcome.bp_ref,
                      findings=list(seen.findings) + findings,
                      recovered=recovered, writeback=wb)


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
        # The gate's word for the priority is TASK; the *sheet's* word is
        # one of the four coloured bands, and a fixture that carried only
        # the gate's would present the fake tab with a label
        # `PRIORITY_MAP` cannot map - which `queue_rules` now refuses, and
        # rightly: on a real tab that label publishes an urgent task as an
        # ordinary one.
        "sheet_priority": "\U0001f7e1 NEEDS TO BE DONE",
        # The sheet has an Assignment Date column and the gate does not,
        # so a gate-shaped fixture row has to carry it for the intake
        # check to see a complete row.
        "assigned_on": "2026-11-16",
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
