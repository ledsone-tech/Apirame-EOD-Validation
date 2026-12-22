"""The four new tab contracts.

These are not cosmetic assertions. The PH engine addresses queue columns by
HEADER NAME, so a renamed or reordered column silently stops being read, and
a queue row that is not read is a task that never reaches anybody. The point
of pinning the names here is that a future edit has to change a test too.
"""
from __future__ import annotations

import pytest

from collector import queue_tabs as qt


# --- the PH contract is carried verbatim -------------------------------------------------------

def test_the_queue_carries_the_twenty_ph_columns_in_order():
    assert qt.QUEUE_COLUMNS[:20] == qt.PH_QUEUE_COLUMNS
    assert len(qt.PH_QUEUE_COLUMNS) == 20


def test_the_four_ebay_columns_are_appended_to_the_right():
    """Columns 1-20 must keep their PH positions."""
    assert qt.QUEUE_COLUMNS[20:] == ("Account", "Marketplace", "Listing ID", "SKU")
    assert len(qt.QUEUE_COLUMNS) == 24


def test_the_value_per_week_header_keeps_its_pound_sign():
    """`queue_validation.GATE_FIELDS` names it exactly this way; a plain
    'Value /week' would not match the gate's own field name."""
    assert "Value £/week" in qt.PH_QUEUE_COLUMNS


def test_the_bp_ref_column_keeps_phs_own_phase_2_label():
    assert qt.PH_QUEUE_COLUMNS[1] == "BP Ref (Phase 2)"


def test_no_duplicate_header_in_any_tab():
    """A duplicate name makes a by-name lookup ambiguous."""
    for tab, cols in qt.TABS.items():
        assert len(set(cols)) == len(cols), tab


def test_every_tab_has_the_expected_width():
    assert len(qt.PUBLISH_REQUEST_COLUMNS) == 10
    assert len(qt.EOD_SUMMARY_COLUMNS) == 25
    assert len(qt.ESCALATION_COLUMNS) == 22


def test_the_four_tabs_are_exactly_the_ones_the_workbook_lacks():
    assert set(qt.TABS) == {"Central Task Queue", "Publish Requests",
                            "EOD Summary", "Escalation History"}


# --- the two tabs that must NOT be created -----------------------------------------------------

@pytest.mark.parametrize("forbidden", ["17-50 EOD Validation",
                                       "17-55 EOD Validation",
                                       "09-00 Assignment QA"])
def test_the_undecided_and_superseded_tabs_are_not_created(forbidden):
    """17-50 names a superseded cutoff; 09-00 names a checkpoint this system
    does not use and whose change is not approved."""
    assert forbidden not in qt.TABS


# --- the QA columns stay blank until a rule exists ---------------------------------------------

def test_the_summary_still_has_the_qa_columns_it_will_not_fill():
    """The columns exist so the tab matches PH; they are populated only when
    an approved eBay QA rule exists. Dropping them would silently fork the
    contract instead of recording the gap."""
    assert qt.EOD_SUMMARY_COLUMNS[20] == "Evidence Verification"
    assert qt.EOD_SUMMARY_COLUMNS[21] == "Validation Result"


# --- the header block ---------------------------------------------------------------------------

def test_the_header_block_is_four_rows_of_equal_width():
    block = qt.header_block("Central Task Queue", "2026-12-04")
    assert len(block) == 4
    assert {len(r) for r in block} == {24}


def test_row_one_follows_the_workbooks_title_convention():
    block = qt.header_block("Central Task Queue", "2026-12-04")
    assert block[0][0] == "eBay EOD Validation | Central Task Queue"


def test_row_four_is_the_headers_and_row_three_is_empty():
    block = qt.header_block("Escalation History", "2026-12-04")
    assert block[3] == list(qt.ESCALATION_COLUMNS)
    assert set(block[2]) == {""}
    assert qt.HEADER_ROW == 4


def test_the_banner_names_the_date_and_the_three_facts():
    """The three facts a reader must not have to ask about: the namespace,
    who may publish, and whether identities are resolved.

    These are asserted as FIELDS, not as frozen wording. The earlier
    version pinned "PROPOSED", "publishers: NONE" and "UNRESOLVED", so
    when all three stopped being true on 2026-12-04 the test went on
    demanding the false banner - and the live tab carried it."""
    block = qt.header_block("Escalation History", "2026-12-04")
    banner = block[1][0]
    assert "2026-12-04" in banner
    assert "{" not in banner and "}" not in banner
    for field in ("namespace", "publishers", "mapping", "database"):
        assert field in qt.BANNER_STATE
        assert str(qt.BANNER_STATE[field]).strip()
    assert "Task ID namespace TMP-EBAY- is" in banner
    assert "authorised publishers:" in banner
    assert "employee identity mapping:" in banner


def test_an_unfilled_banner_field_refuses_instead_of_printing_a_brace(
        monkeypatch):
    """`{mapping}` printed onto the front row of a workbook people read as
    a record is worse than a crash, so the formatter raises instead."""
    short = {k: v for k, v in qt.BANNER_STATE.items() if k != "mapping"}
    monkeypatch.setattr(qt, "BANNER_STATE", short)
    with pytest.raises(KeyError) as exc:
        qt.banner_text("2026-12-04")
    assert "mapping" in str(exc.value)
    assert "refusing" in str(exc.value)


def test_the_banner_state_carries_the_date_it_was_verified():
    assert qt.BANNER_STATE["verified_on"]


def test_the_banner_does_not_claim_a_publish_has_happened():
    banner = qt.header_block("Central Task Queue", "2026-12-04")[1][0]
    assert "no row has ever been published" in banner


def test_an_unknown_tab_is_refused_rather_than_guessed():
    with pytest.raises(KeyError):
        qt.header_block("Queue Archive", "2026-12-04")


# --- the new tabs must stay out of the reporting writer's reach --------------------------------

def test_the_reporting_writer_does_not_address_the_queue_tabs():
    """`sheets_writer.TABS` is the allowlist of tabs the 11:30 and 17:55 runs
    may write. The queue tabs are typed into by people, so a reporting run
    must never clear or rewrite one - and `sheets_writer` never addresses a
    tab absent from its own list.
    """
    from collector import sheets_writer as sw
    assert set(qt.TABS).isdisjoint(set(sw.TABS))


# ===========================================================================
# Layout: PH does not use one layout for all four tabs
# ===========================================================================

def test_publish_requests_is_an_interface_not_a_report():
    """The defect this catches, in full.

    The Apps Script reads the header from `getRange(1, 1, 1, lastCol)` and
    appends from row 2, and the Python worker writes its heartbeat to L1.
    With the headers on row 4 the script reads the TITLE row as headers,
    finds no `Request ID`, and refuses the tab - "refusing to write a row by
    guessing column positions". The grid must also be wider than the 10
    headers, or L1 is out of bounds.
    """
    spec = qt.SPEC_BY_TITLE["Publish Requests"]
    assert spec.header_row == 1
    assert spec.frozen_rows == 1
    assert spec.has_banner is False
    assert spec.first_data_row == 2
    assert spec.grid_columns >= 12, "L1 heartbeat cell must be in bounds"
    assert qt.header_block("Publish Requests", "2026-12-04") == [
        list(qt.PUBLISH_REQUEST_COLUMNS)]


def test_eod_summary_matches_phs_row_one_layout_and_slate_header():
    spec = qt.SPEC_BY_TITLE["EOD Summary"]
    assert (spec.header_row, spec.frozen_columns) == (1, 4)
    assert spec.header_bg == "#37474F"
    assert spec.has_banner is False


def test_the_two_report_tabs_keep_the_four_row_banner():
    for title in ("Central Task Queue", "Escalation History"):
        spec = qt.SPEC_BY_TITLE[title]
        assert spec.header_row == 4
        assert spec.has_banner is True
        assert spec.header_bg == "#1E3A5F"
        assert len(qt.header_block(title, "2026-12-04")) == 4


def test_escalation_history_freezes_five_columns_like_ph():
    assert qt.SPEC_BY_TITLE["Escalation History"].frozen_columns == 5
    assert qt.SPEC_BY_TITLE["Escalation History"].data_row_height == 42


def test_frozen_rows_always_equals_the_header_row():
    """Freeze the band above the data and nothing else."""
    for spec in qt.SPECS:
        assert spec.frozen_rows == spec.header_row


def test_every_spec_has_a_grid_at_least_as_wide_as_its_headers():
    for spec in qt.SPECS:
        assert spec.grid_columns >= len(spec.headers), spec.title


def test_banding_follows_ph_per_tab_and_not_the_other_tabs():
    """PH bands the queue and `Escalation History`. It does NOT band
    `EOD Summary`: it tints those rows by WORK DATE from a script. A static
    band there would fight that colouring and be a visible difference from
    PH on the one tab people type into."""
    assert qt.SPEC_BY_TITLE["Central Task Queue"].banded is True
    assert qt.SPEC_BY_TITLE["Escalation History"].banded is True
    assert qt.SPEC_BY_TITLE["EOD Summary"].banded is False
    assert qt.SPEC_BY_TITLE["Publish Requests"].banded is False


def test_the_tabs_people_type_into_are_marked_as_input():
    """`EOD Summary` is where eBay staff submit their EOD, and the queue is
    where a lead types a task. No checkpoint may write or clear either."""
    assert qt.SPEC_BY_TITLE["EOD Summary"].is_input is True
    assert qt.SPEC_BY_TITLE["Central Task Queue"].is_input is True


def test_no_input_tab_is_reachable_by_the_reporting_writer():
    from collector import sheets_writer as sw
    for spec in qt.SPECS:
        if spec.is_input:
            assert spec.title not in sw.TABS, spec.title
