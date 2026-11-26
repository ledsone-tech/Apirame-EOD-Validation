"""The DM documentation must not drift from the DM code.

Why this exists
---------------
`SKILL.md` §7b now carries a table of every DM workbook tab with its
column count, its write mode and its dedupe key, and `CONTRACT.md` §6.1
carries the output contract. Both were written by reading
`collector.dm_workbook` rather than from memory - and that is exactly the
kind of accuracy that lasts until the next column is appended.

The repository already works this way for the Apps Script
(`test_queue_rules_gs_parity.py`, `test_gs_checkpoint_config.py`): where a
fact is written down twice, a test fails when the two copies disagree.
These are those tests for the DM docs. Change the CODE first, then the
document, and this file tells you if you forgot the second half.

What it does NOT check
----------------------
Prose. Nothing here can tell whether a paragraph is honest, whether a
stated date is the date something was really read, or whether a claim
tagged VERIFIED was verified. Those stay a human's job. This file checks
only the facts that exist in both places in a machine-checkable form:
tab names, column counts, write-mode membership and dedupe keys.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from collector import dm_workbook as dw

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "SKILL.md"
CONTRACT = ROOT / "CONTRACT.md"
SOURCE_DOC = ROOT / "09_Documentation" / "DM_DASHBOARD_EOD_SOURCE.md"

#: The heading whose table is the tab mapping.
MAPPING_HEADING = "### Google Sheet output mapping"


def _text(path: Path) -> str:
    assert path.is_file(), f"missing: {path}"
    return path.read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    """Everything from `heading` to the next heading of the same depth."""
    start = text.index(heading)
    depth = len(heading) - len(heading.lstrip("#"))
    rest = text[start + len(heading):]
    nxt = re.search(rf"^#{{1,{depth}}} ", rest, re.M)
    return rest[: nxt.start()] if nxt else rest


def _mapping_rows() -> list[list[str]]:
    """The data rows of the FIRST table under the mapping heading.

    The section carries a second table (`Live execution status`), so
    collecting stops at the blank line that ends the first one.
    """
    out: list[list[str]] = []
    started = False
    for line in _section(_text(SKILL), MAPPING_HEADING).splitlines():
        line = line.strip()
        if not line.startswith("|"):
            if started:
                break
            continue
        started = True
        if set(line) <= set("|- "):                       # separator row
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if cells and cells[0].startswith("Tab"):          # header row
            continue
        out.append(cells)
    return out


def _tab_name(cell: str) -> str:
    """The tab title out of a first cell, which may carry a `[D1]` mark."""
    m = re.search(r"`([^`]+)`", cell)
    assert m, f"no tab name in {cell!r}"
    return m.group(1)


# --------------------------------------------------------------------------
# the tab mapping table against collector.dm_workbook
# --------------------------------------------------------------------------

def test_the_mapping_table_lists_every_tab_and_invents_none():
    documented = [_tab_name(r[0]) for r in _mapping_rows()]
    assert documented, "the mapping table was not found or is empty"
    assert sorted(documented) == sorted(dw.TAB_TITLES), (
        "SKILL.md's output mapping and dm_workbook.TABS disagree about "
        "which tabs exist")
    assert len(documented) == len(set(documented)), "a tab is listed twice"


def test_the_mapping_table_has_the_real_column_counts():
    for row in _mapping_rows():
        title = _tab_name(row[0])
        assert row[1] == str(len(dw.spec(title).headers)), (
            f"{title}: SKILL.md says {row[1]} columns, dm_workbook has "
            f"{len(dw.spec(title).headers)}")


def test_the_mapping_table_names_the_real_dedupe_key():
    """Every append-only tab's key column headings must appear in its row."""
    rows = {_tab_name(r[0]): r for r in _mapping_rows()}
    for title in dw.APPEND_ONLY_TABS:
        assert title in rows, f"the mapping table has no row for {title!r}"
        headers = dw.spec(title).headers
        cell = rows[title][-1]
        for col in dw.dedupe_key(title):
            assert headers[col - 1] in cell, (
                f"{title}: the key includes {headers[col - 1]!r} and the "
                f"SKILL.md row does not name it")


def test_the_mapping_table_marks_the_input_tabs_as_written_by_nobody():
    rows = {_tab_name(r[0]): r for r in _mapping_rows()}
    for title in dw.INPUT_TABS:
        assert title in rows, f"the mapping table has no row for {title!r}"
        assert "nobody" in rows[title][3].lower(), (
            f"{title} is an INPUT tab and the mapping must not name a "
            f"writer for it")


# --------------------------------------------------------------------------
# the counts the prose states in several places
# --------------------------------------------------------------------------

@pytest.mark.parametrize("path", [SKILL, CONTRACT])
def test_the_docs_agree_that_there_are_fourteen_tabs(path):
    assert len(dw.TAB_TITLES) == 14
    assert "fourteen tab" in _text(path), (
        f"{path.name} states a tab count that is not fourteen, or none")


@pytest.mark.parametrize("path", [SKILL, CONTRACT])
def test_the_docs_agree_on_the_eod_schema_width(path):
    """23 = the approved My Work columns, and nothing else.

    It was 32 until 2026-11-26 - Team 18's 23 plus nine DM Dashboard
    columns on the right - and the project owner asked for this tab to
    match the Team 18 sheet exactly. The nine moved to `DM EOD Summary`
    and `dm_dashboard`, which exist for the Dashboard side.
    """
    assert len(dw.EOD_HEADERS_TEAM18) == 23
    assert len(dw.EOD_HEADERS_DM_DASHBOARD) == 9
    assert len(dw.spec("15-00 EOD Validation").headers) == 23
    body = _text(path)
    assert "23 column" in body, f"{path.name} does not state 23 columns"
    assert "23 My Work" in body or "23 approved My Work" in body


def test_the_dm_dashboard_columns_live_on_their_own_tabs_now():
    """They were appended to `15-00 EOD Validation`; they are not on
    it at all now. The constant stays because the two Dashboard tabs
    still report the same nine facts - what changed is where a reader
    finds them."""
    assert dw.EOD_HEADERS == dw.EOD_HEADERS_TEAM18
    assert len(dw.EOD_HEADERS_DM_DASHBOARD) == 9
    assert dw.spec(dw.DASHBOARD_TAB).headers == dw.DASHBOARD_HEADERS


# --------------------------------------------------------------------------
# the rules the docs state as absolute
# --------------------------------------------------------------------------

def test_the_claim_source_rule_the_docs_state_is_the_one_in_force():
    from collector import dm_dashboard_eod as dd

    assert dd.CONTRIBUTES_ASSIGNED_COUNT is False
    for path in (SKILL, CONTRACT, SOURCE_DOC):
        assert "CONTRIBUTES_ASSIGNED_COUNT" in _text(path), (
            f"{path.name} relies on this flag and does not name it")


def test_every_snapshot_tab_accumulates_but_not_every_history_tab_is_pinned():
    """These two lists were identical until 2026-11-26 and are no longer.

    `SNAPSHOT_TABS` is "pinned to a checkpoint cutoff"; `HISTORY_TABS` is
    "accumulates one block per work date". The readable task-wise report is
    the second without being the first: it keeps a block per date, but no
    checkpoint writes it - it has its own runner so a PAST business date
    can be rebuilt - so it is not pinned to any cutoff.

    Every pinned tab must still accumulate, which is the direction that
    matters: a cutoff reading that cannot be reproduced must not be
    destroyed by the next day's run.
    """
    import importlib.util

    runner = ROOT / "automation" / "run_dm_checkpoint.py"
    spec = importlib.util.spec_from_file_location("_rdc", runner)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # SNAPSHOT_TABS is now what `--only` must REFUSE to rewrite, which is
    # every accumulating tab: the three a checkpoint pins plus the any-date
    # report. The 30-minute refresh points `--only` at the three live tabs
    # and this list is what stops it ever being pointed at a snapshot.
    assert set(mod.SNAPSHOT_TABS) == set(dw.HISTORY_TABS)
    assert tuple(mod.SNAPSHOT_TABS) == ("09-00 Assignment QA",
                                        "15-00 EOD Validation",
                                        dw.DASHBOARD_TAB, dw.REPORT_TAB)
    assert set(dw.HISTORY_TABS) == {"09-00 Assignment QA",
                                    "15-00 EOD Validation",
                                    dw.REPORT_TAB, dw.DASHBOARD_TAB}
    # `DM EOD Summary` is append-only and keyed instead, as Team 18's
    # own EOD Summary is: appending cannot destroy a pinned reading.
    assert dw.EOD_SUMMARY_TAB not in dw.HISTORY_TABS
    assert dw.spec(dw.EOD_SUMMARY_TAB).append_only


def test_a_history_tab_carries_the_work_date_in_column_a():
    """`history_block.merge` groups on column A. A history tab whose first
    column is not the work date would group on the wrong value."""
    for title in dw.HISTORY_TABS:
        assert dw.spec(title).headers[0] == "Work Date", title


def test_the_forbidden_roles_the_contract_names_are_the_ones_refused():
    from collector import ph_reader as pr

    assert set(pr.FORBIDDEN_USERS) == {"ops_admin", "postgres", "ph_pgsql"}
    body = _text(CONTRACT)
    for role in pr.FORBIDDEN_USERS:
        assert f"`{role}`" in body, f"CONTRACT.md does not name {role}"


def test_the_roster_size_the_docs_state_is_the_one_the_code_expects():
    from collector import dm_roster as dr

    assert dr.EXPECTED_HEADCOUNT == 16
    assert "16 DM member" in _text(SKILL) or "16 member" in _text(SKILL)


def test_no_doc_carries_a_dsn_or_a_spreadsheet_id():
    """D5. These files are committed; a credential in one is a leak.

    A Google spreadsheet id is EXACTLY 44 characters of `[A-Za-z0-9_-]`,
    which is what is matched. Longer tokens are not ids - the requirement
    filename is 68 characters - and matching "40 or more" flagged it.
    """
    for path in (SKILL, CONTRACT, SOURCE_DOC):
        body = _text(path)
        assert "postgresql://" not in body, path.name
        assert "PGPASSWORD" not in body, path.name
        for token in re.findall(r"(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{44}"
                                r"(?![A-Za-z0-9_-])", body):
            assert not (any(c.isdigit() for c in token)
                        and any(c.isupper() for c in token)
                        and any(c.islower() for c in token)), (
                f"{path.name} carries what looks like an id: {token[:12]}…")
