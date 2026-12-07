"""The AH spreadsheet ids, loaded from a git-ignored file.

CLAUDE.md for this repository says: **never commit** credentials,
spreadsheet ids, staff names, snapshots or previews. So the two ids this
project needs live in `config/ah_sheets.json`, which is git-ignored, and the
committed template beside it is `config/ah_sheets.example.json` - the same
pattern the repository already uses for `config/sheets.json`.

There is deliberately no hard-coded fallback id. A missing file raises with
instructions, because a fallback would put the id back in the source and
undo the point of the exercise.
"""

from __future__ import annotations

import json
from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / "config" / "ah_sheets.json"
EXAMPLE = CONFIG.with_name("ah_sheets.example.json")


class SheetConfigError(RuntimeError):
    pass


def _load() -> dict:
    if not CONFIG.is_file():
        raise SheetConfigError(
            f"{CONFIG.name} is missing. It is git-ignored because it holds "
            f"real spreadsheet ids. Copy {EXAMPLE.name} to {CONFIG.name} and "
            f"fill in register_sheet_id and workbook_id.")
    data = json.loads(CONFIG.read_text(encoding="utf-8"))
    for key in ("register_sheet_id", "workbook_id"):
        val = str(data.get(key) or "")
        if not val or val.startswith("PUT_THE_"):
            raise SheetConfigError(
                f"{CONFIG.name} has no real value for {key!r} - it still "
                f"holds the template placeholder.")
    return data


def register_id() -> str:
    """The AH EOD Register spreadsheet."""
    return _load()["register_sheet_id"]


def workbook_id() -> str:
    """The three-tab AH validation workbook."""
    return _load()["workbook_id"]


def firestore_project() -> str:
    """The Firestore project. In the git-ignored file because the id embeds a
    staff member's name, which CLAUDE.md forbids committing."""
    val = str(_load().get("firestore_project") or "")
    if not val or val.startswith("PUT_THE_"):
        raise SheetConfigError(
            f"{CONFIG.name} has no real value for 'firestore_project'.")
    return val


def register_tab() -> str:
    return _load().get("register_tab", "Amazon Team")
