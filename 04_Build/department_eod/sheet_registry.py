"""Which workbook belongs to which group, and whether that is trustworthy.

Why this exists
---------------
`ph_sheet.SHEET_ID` is one hard-coded workbook: Team 18's. The Phase 0 audit
found that seven of the eight groups cannot be read for exactly one reason -
nobody has told the application which workbook is theirs. The reader is
already group-agnostic, so this is configuration, not code.

This module turns that configuration into a checked thing. It does not
supply any id and cannot: the ids are operational facts that have to come
from whoever owns the documents.

The rule that matters most: there is no fallback
-----------------------------------------------
A group with no configured workbook resolves to `NOT_CONFIGURED`. It never
falls back to another group's id, never to Team 18's, and never to a
"default". The only id available to fall back on would be some other team's,
and opening one team's workbook under another team's name is a cross-team
disclosure wearing the costume of a sensible default. The same hazard was
already found once in this codebase, in `issue_task_ids.py`, where a missing
team id could have stamped Team 18 task ids onto Digital Marketing rows.

A duplicate id is an error for the same reason. If two groups name the same
workbook, at least one of them is wrong, and the application cannot tell
which - so it refuses both rather than showing one team the other's work.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

#: Google spreadsheet ids are 44 characters of URL-safe base64. Checking the
#: shape catches a pasted whole URL, a truncated copy and a leftover
#: placeholder - three mistakes that otherwise surface as an opaque Google
#: 404 at the moment someone is relying on the page.
ID_SHAPE = re.compile(r"^[A-Za-z0-9_-]{30,60}$")

#: Values that look configured and are not. A placeholder reaching Google is
#: a confusing failure; caught here it is a clear one.
PLACEHOLDERS = frozenset({
    "paste_id_here", "your_id_here", "todo", "tbd", "none", "null",
    "changeme", "xxx", "replace_me", "sheet_id",
})

CONFIGURED = "CONFIGURED"
NOT_CONFIGURED = "NOT_CONFIGURED"
INVALID = "INVALID"
DUPLICATE = "DUPLICATE"

#: Every group the platform knows, in the order the audit lists them. Keys
#: match `department_eod.groups`, so the two cannot drift apart silently.
GROUP_KEYS = ("team18", "team19", "team20", "team22", "team23",
              "dm", "ebay", "ah")

#: PH teams are also addressable by number, because `config/sheets.example`
#: keys them that way and that file predates the department groups.
TEAM_NUMBER = {"18": "team18", "19": "team19", "20": "team20",
               "22": "team22", "23": "team23"}


#: Where an id came from. Team 18's is pinned in `ph_sheet.SHEET_ID` - it is
#: in the written instruction and predates this file - so reporting it as
#: NOT_CONFIGURED would be a false negative about the one group that
#: demonstrably works. Provenance is recorded instead, because "configured
#: in code" and "configured in a file nobody has written yet" are different
#: facts and only one of them is a task.
FROM_CODE = "code"
FROM_CONFIG = "config"


@dataclass(frozen=True)
class Entry:
    key: str
    status: str
    reason: str
    origin: str = ""
    #: Present only when status is CONFIGURED. Not a secret, but not shown
    #: on any page either: an id is an address, and addresses invite poking.
    sheet_id: str = ""
    worksheet: str = ""

    @property
    def usable(self) -> bool:
        return self.status == CONFIGURED


def config_path() -> Path:
    override = os.environ.get("DEPARTMENT_EOD_SHEETS_FILE")
    if override:
        return Path(override)
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "config" / "sheets.json"
        if candidate.is_file():
            return candidate
    return Path("config") / "sheets.json"


def _raw() -> tuple:
    """(payload, error). Never raises."""
    inline = os.environ.get("DEPARTMENT_EOD_SHEETS_JSON", "").strip()
    if inline:
        try:
            return json.loads(inline), ""
        except Exception as exc:                       # noqa: BLE001
            return None, (f"DEPARTMENT_EOD_SHEETS_JSON is not valid JSON "
                          f"({type(exc).__name__})")
    path = config_path()
    try:
        if not path.is_file():
            return None, (
                "config/sheets.json does not exist, so no group has a "
                "configured workbook. It is git-ignored because it names "
                "operational documents; copy config/sheets.example.json and "
                "fill in the ids.")
        return json.loads(path.read_text(encoding="utf-8")), ""
    except Exception as exc:                           # noqa: BLE001
        return None, f"config/sheets.json is unreadable ({type(exc).__name__})"


def _declared(payload) -> dict:
    """Flatten both shapes into {group_key: {...}} without judging values."""
    out = {}
    if not isinstance(payload, dict):
        return out

    teams = payload.get("teams")
    if isinstance(teams, dict):
        for raw_key, value in teams.items():
            key = TEAM_NUMBER.get(str(raw_key).strip(), str(raw_key).strip())
            if isinstance(value, dict):
                out[key] = value
            elif isinstance(value, str):
                out[key] = {"spreadsheet_id": value}

    # Departments are keyed by name because they have no team number.
    groups = payload.get("groups")
    if isinstance(groups, dict):
        for raw_key, value in groups.items():
            key = str(raw_key).strip()
            if isinstance(value, dict):
                out[key] = value
            elif isinstance(value, str):
                out[key] = {"spreadsheet_id": value}
    return out


def _judge(key: str, declared: dict, default_worksheet: str) -> Entry:
    if key not in declared:
        return Entry(key, NOT_CONFIGURED,
                     "no workbook is configured for this group, and there is "
                     "no default: the only id to fall back on would be "
                     "another group's.")
    block = declared[key]
    sheet_id = str(block.get("spreadsheet_id") or "").strip()
    worksheet = str(block.get("worksheet_name")
                    or default_worksheet or "").strip()

    if not sheet_id:
        return Entry(key, NOT_CONFIGURED,
                     "the group is listed but its spreadsheet_id is empty.")
    if sheet_id.lower() in PLACEHOLDERS:
        return Entry(key, INVALID,
                     f"spreadsheet_id is still the placeholder "
                     f"{sheet_id!r}, which would reach Google as a 404.")
    if "/" in sheet_id or sheet_id.startswith("http"):
        return Entry(key, INVALID,
                     "spreadsheet_id looks like a whole URL. Use only the "
                     "part between /d/ and /edit.")
    if not ID_SHAPE.match(sheet_id):
        return Entry(key, INVALID,
                     f"spreadsheet_id is not the shape of a Google id "
                     f"({len(sheet_id)} characters).")
    return Entry(key, CONFIGURED, "configured in config/sheets.json.",
                 origin=FROM_CONFIG, sheet_id=sheet_id, worksheet=worksheet)


def _with_builtin(entries: dict) -> dict:
    """Credit a group whose id is pinned in code, without overriding a file.

    Only `team18` has one. A file entry wins: if someone has written an id
    for Team 18 they mean it to be used, and silently preferring the
    constant would make that edit do nothing.
    """
    from . import ph_sheet

    current = entries.get("team18")
    if current is not None and current.status != NOT_CONFIGURED:
        return entries
    built_in = str(getattr(ph_sheet, "SHEET_ID", "") or "").strip()
    if not built_in or not ID_SHAPE.match(built_in):
        return entries
    entries["team18"] = Entry(
        "team18", CONFIGURED,
        "configured in code (ph_sheet.SHEET_ID), not in "
        "config/sheets.json. This is the approved workbook from the written "
        "instruction; it is pinned so the one working group cannot be "
        "switched off by an absent config file.",
        origin=FROM_CODE, sheet_id=built_in)
    return entries


def load() -> dict:
    """Every group's workbook status. Always returns all eight keys."""
    payload, error = _raw()
    if error:
        return _with_builtin(
            {key: Entry(key, NOT_CONFIGURED, error) for key in GROUP_KEYS})

    default_worksheet = ""
    if isinstance(payload, dict):
        default_worksheet = str(payload.get("worksheet_name") or "").strip()

    declared = _declared(payload)
    entries = _with_builtin({key: _judge(key, declared, default_worksheet)
                             for key in GROUP_KEYS})

    # A duplicate id means at least one group is pointed at the wrong book
    # and nothing here can tell which, so every group naming it is refused.
    seen = {}
    for key, entry in entries.items():
        if entry.usable:
            seen.setdefault(entry.sheet_id, []).append(key)
    for sheet_id, keys in seen.items():
        if len(keys) > 1:
            for key in keys:
                others = ", ".join(k for k in keys if k != key)
                entries[key] = Entry(
                    key, DUPLICATE,
                    f"this workbook is also configured for {others}. One of "
                    f"them is wrong and nothing here can tell which, so "
                    f"neither is used - showing a team another team's work "
                    f"is worse than showing nothing.")
    return entries


def for_group(key: str) -> Entry:
    return load().get(key, Entry(key, NOT_CONFIGURED, "unknown group"))


def summary() -> dict:
    entries = load()
    return {
        "groups": len(entries),
        "configured": sum(1 for e in entries.values() if e.usable),
        "from_code": sum(1 for e in entries.values()
                         if e.origin == FROM_CODE),
        "not_configured": sum(1 for e in entries.values()
                              if e.status == NOT_CONFIGURED),
        "invalid": sum(1 for e in entries.values() if e.status == INVALID),
        "duplicate": sum(1 for e in entries.values()
                         if e.status == DUPLICATE),
    }
