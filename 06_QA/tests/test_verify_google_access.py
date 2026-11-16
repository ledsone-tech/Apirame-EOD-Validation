"""`06_QA/verify_google_access.py` must stay read-only, and mask ids.

No network here: these are static and unit checks on the script itself.
"""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "06_QA" / "verify_google_access.py"

_spec = importlib.util.spec_from_file_location("verify_google_access", SCRIPT)
vga = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vga)

#: gspread calls that change a spreadsheet. None may appear in the script.
WRITE_CALLS = {
    "update", "update_cell", "update_cells", "update_acell", "batch_update",
    "append_row", "append_rows", "insert_row", "insert_rows", "clear",
    "add_worksheet", "del_worksheet", "delete_rows", "delete_columns",
    "resize", "format", "set_basic_filter", "sort", "share", "add_protected_range",
}


def _called_attrs(path: Path) -> set[str]:
    """Every `x.y(...)` method name called in the file."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            out.add(node.func.attr)
    return out


def test_the_verifier_calls_no_write_method():
    offending = _called_attrs(SCRIPT) & WRITE_CALLS
    assert not offending, f"read-only script calls write methods: {offending}"


def test_the_verifier_reads_something():
    """Guard against the check above passing because nothing happens."""
    assert {"get", "open_by_key", "worksheets"} <= _called_attrs(SCRIPT)


def test_all_nine_operational_tabs_are_expected():
    assert len(vga.EXPECTED_TABS) == 9
    assert vga.EXPECTED_TABS[0] == "Central Task Queue"
    assert "09-00 Task Trace" in vga.EXPECTED_TABS
    assert "15-00 EOD Validation" in vga.EXPECTED_TABS


def test_ids_are_masked_not_printed_whole():
    # A fake id of the real shape (44 chars). Real spreadsheet ids are never
    # committed to this repository.
    sid = "1AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAbcde"
    masked = vga.mask(sid)
    assert sid not in masked
    assert masked.startswith("1AAAAA")
    assert masked.endswith("bcde")
    assert len(masked) < len(sid)


def test_mask_handles_short_and_empty_values():
    assert vga.mask("") == "(empty)"
    assert vga.mask("abc").endswith("...")


def test_api_errors_are_explained_by_status_code():
    class Resp:
        status_code = 403

    class Boom(Exception):
        response = Resp()

    text = vga.describe_api_error(Boom("no access"))
    assert "403" in text
    assert "spreadsheets scope" in text


def test_an_expired_refresh_token_is_named_as_such():
    text = vga.describe_api_error(Exception("invalid_grant: bad"))
    assert "--authorize" in text


def test_a_plain_error_still_reports_its_type():
    text = vga.describe_api_error(ValueError("odd"))
    assert "ValueError" in text
