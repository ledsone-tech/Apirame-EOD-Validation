"""
`team18_queue_request.gs` mirrors constants from `collector.publish_requests`.
This test fails if they drift.

The same discipline as `test_queue_rules_gs_parity.py`, for the same
reason: two copies of a contract, in two languages, with nothing checking
them, is a defect waiting for a quiet afternoon. If the tab name, a column
name, a state word or the heartbeat cell differs, the Apps Script writes a
row the worker cannot read - and the lead sees `PUBLISH_REQUESTED` forever
with no error anywhere.

**Change the Python first.** It is the side the worker and the schedules
read.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import publish_requests as pr     # noqa: E402

GS = ROOT / "09_Documentation" / "team18_queue_request.gs"
SRC = GS.read_text(encoding="utf-8")


def _var(name: str) -> str:
    m = re.search(rf"var {name} = '([^']*)';", SRC)
    assert m, f"{name} is not declared in {GS.name}"
    return m.group(1)


def _num(name: str) -> int:
    m = re.search(rf"var {name} = (\d+);", SRC)
    assert m, f"{name} is not declared in {GS.name}"
    return int(m.group(1))


def _list(name: str) -> tuple[str, ...]:
    m = re.search(rf"var {name} = \[(.*?)\];", SRC, re.S)
    assert m, f"{name} is not declared in {GS.name}"
    return tuple(x.strip().strip("'")
                 for x in m.group(1).replace("\n", " ").split(",")
                 if x.strip())


def test_the_gs_file_exists_and_is_not_empty():
    assert SRC.strip(), f"{GS.name} is empty"


def test_the_tab_name_matches():
    assert _var("PRQ_TAB") == pr.TAB


def test_every_column_matches_in_order():
    """Order matters: the worker asserts the header and refuses to guess."""
    assert _list("PRQ_COLUMNS") == pr.COLUMNS


def test_the_requested_state_matches():
    assert _var("PRQ_REQUESTED") == pr.PUBLISH_REQUESTED
    assert _var("PRQ_PROCESSING") == pr.PROCESSING
    assert _var("PRQ_FAILED") == pr.FAILED


def test_the_open_set_matches():
    """A mismatch here is a duplicate-request hole.

    The .gs blocks a second click while a request is OPEN. If its idea of
    OPEN were narrower than Python's, two requests could queue for one
    task - caught downstream by the source_ref lookup, but the lead would
    see two rows and no explanation.
    """
    names = {"PRQ_REQUESTED": pr.PUBLISH_REQUESTED,
             "PRQ_PROCESSING": pr.PROCESSING,
             "PRQ_FAILED": pr.FAILED}
    gs_open = tuple(names[n] for n in _list("PRQ_OPEN"))
    assert gs_open == pr.OPEN


def test_the_heartbeat_contract_matches():
    assert _var("PRQ_HEARTBEAT_CELL") == pr.HEARTBEAT_CELL
    assert _num("PRQ_HEARTBEAT_STALE_SECONDS") == pr.HEARTBEAT_STALE_SECONDS


def test_the_request_id_format_matches():
    """Both sides build `<work date>:REQ:<Task ID>:<n>`."""
    assert ":REQ:" in SRC, "the .gs does not build a REQ-shaped id"
    m = re.search(r"return workDate \+ ':REQ:' \+ taskId \+ ':' \+ seq;", SRC)
    assert m, "prqRequestId_ does not match collector.publish_requests"
    expected = pr.request_id("2026-11-19", "TMP-18-0009", 3)
    assert expected == "2026-11-19:REQ:TMP-18-0009:3"


def _code_only(src: str) -> str:
    """`src` with comments removed.

    These checks are about what the script DOES, not what it explains.
    The file's own header legitimately names `fn_task_submit`, the DSN and
    the queue's columns while describing what it deliberately avoids
    touching - scanning raw text would fail on its own documentation and
    teach the next person to delete the comment rather than fix the code.
    """
    out = re.sub(r"/\*.*?\*/", " ", src, flags=re.S)       # block comments
    out = re.sub(r"^\s*//.*$", " ", out, flags=re.M)       # whole-line //
    return out


CODE = _code_only(SRC)


def test_the_gs_writes_no_queue_column():
    """It may touch the request tab only.

    The validator file guarantees Task ID, BP Ref, Sync Status and the
    O/P formulas are out of Apps Script's reach. This file must not be
    the exception that quietly reintroduces the risk.
    """
    # A name may legitimately appear in a dialog - the lead is told that
    # "BP Ref and Sync Status will change". What must never appear is one
    # of those names used as a COLUMN KEY, which is how a write is
    # addressed in this file (`index[name]`, `rec[name]`, `['name']`).
    # Only columns that belong to the QUEUE tab. "Task ID" and "BP Ref"
    # are columns of the request tab itself, so addressing those is the
    # file's job, not a violation.
    assert "Task ID" in pr.COLUMNS and "BP Ref" in pr.COLUMNS
    for name in ("Sync Status", "BP Ref (Phase 2)", "Current Status"):
        for pattern in (f"['{name}']", f'["{name}"]',
                        f"index['{name}']", f"index[\"{name}\"]"):
            assert pattern not in CODE, (
                f"{pattern} appears in executable code in {GS.name}; this "
                f"file must address columns only on the {pr.TAB!r} tab")


def test_the_gs_only_ever_appends_to_the_request_tab():
    """Every write must go through the request tab's own sheet handle."""
    writes = re.findall(r"\.(appendRow|setValue|setValues|update)\s*\(", CODE)
    assert writes, "no write at all - prqRequestSelected cannot queue"
    assert set(writes) == {"appendRow"}, (
        f"unexpected write methods in {GS.name}: {sorted(set(writes))}. "
        f"A request is one appended row, nothing else.")
    assert CODE.count("appendRow") == 1, \
        "exactly one append site, so there is one place to audit"


def test_the_gs_holds_no_credential_or_dsn():
    """No secret and no database surface in executable code."""
    for leak in ("postgres", "postgresql://", "password", "dsn",
                 "fn_task_submit", "staging_ai", "Bearer"):
        assert leak not in CODE.lower(), \
            f"{leak!r} must not appear in executable code in {GS.name}"


def test_the_gs_never_claims_the_task_was_published():
    """A request is not a publication. The dialog must say so."""
    assert "NOT PUBLISHED YET" in SRC
    assert pr.PUBLISH_REQUESTED in SRC


def test_the_gs_declares_no_second_onopen():
    """A duplicate simple trigger silently replaces the first."""
    assert not re.search(r"^function onOpen\s*\(", SRC, re.M)
    assert not re.search(r"^function onEdit\s*\(", SRC, re.M)
