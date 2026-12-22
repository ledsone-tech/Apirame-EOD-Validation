"""The PH design, as copied.

Every assertion here pins a value that was READ from the live PH workbook, so
an edit that drifts away from the source has to change a test and say why.
"""
from __future__ import annotations

import pytest

from collector import queue_tabs as qt
from collector import sheet_design as sd


# --- colour handling ----------------------------------------------------------------------------

def test_hex_converts_to_the_sheets_colour_object():
    assert sd.rgb("#FFFFFF") == {"red": 1.0, "green": 1.0, "blue": 1.0}
    c = sd.rgb("#1E3A5F")
    assert round(c["red"], 4) == round(30 / 255, 4)
    assert round(c["green"], 4) == round(58 / 255, 4)
    assert round(c["blue"], 4) == round(95 / 255, 4)


def test_the_palette_is_the_one_read_from_ph():
    assert sd.NAVY == "#1E3A5F"       # queue + escalation header, title row
    assert sd.SLATE == "#37474F"      # EOD Summary header only
    assert sd.NOTE_GREY == "#5B6B7C"  # banner note text
    assert sd.INK == "#1F2933"        # every data cell
    assert (sd.BAND_FIRST, sd.BAND_SECOND) == ("#FFFFFF", "#F5F8FC")


# --- the nine state rules -----------------------------------------------------------------------

def test_there_are_exactly_nine_state_rules():
    assert len(sd.STATE_RULES) == 9


def test_only_the_verified_state_is_bold():
    bold = [r for r in sd.STATE_RULES if r[2]]
    assert len(bold) == 1
    assert "VERIFIED_COMPLETED" in bold[0][3]
    assert bold[0][0] == "#0B5A26"


def test_no_state_value_appears_in_two_rules():
    """Two rules matching one word would make the colour depend on rule
    order, which is how a status silently changes meaning."""
    seen: dict[str, int] = {}
    for i, (_bg, _fg, _bold, values, _s) in enumerate(sd.STATE_RULES):
        for v in values:
            assert v not in seen, "%r in rules %d and %d" % (v, seen[v], i)
            seen[v] = i


def test_a_source_failure_is_grey_and_never_red():
    """A source that did not answer is not a finding about an employee."""
    for bg, _fg, _bold, values, searches in sd.STATE_RULES:
        if "SOURCE_FAILURE" in values:
            assert bg == "#EFF1F3"
            assert "SOURCE_UNAVAILABLE" in searches
            break
    else:
        pytest.fail("no rule covers SOURCE_FAILURE")


def test_a_held_task_is_red_because_it_reached_nobody():
    for bg, _fg, _bold, values, _s in sd.STATE_RULES:
        if "HELD_BY_GATE_NOT_DELIVERED" in values:
            assert bg == "#FCE8E6"
            break
    else:
        pytest.fail("no rule covers HELD_BY_GATE_NOT_DELIVERED")


def test_the_formula_matches_phs_own_shape():
    f = sd.state_formula("O", 5, ("DONE",), ())
    assert f == '=AND($O5<>"",OR($O5="DONE"))'


def test_the_formula_keeps_phs_search_form_for_substrings():
    f = sd.state_formula("L", 5, ("P0",), ("QUALITY_HOLD",))
    assert f == '=AND($L5<>"",OR($L5="P0",ISNUMBER(SEARCH("QUALITY_HOLD",$L5))))'


def test_the_formula_uses_an_absolute_column_so_a_row_rule_still_reads_it():
    assert "$O5" in sd.state_formula("O", 5, ("X",), ())


# --- dropdowns ----------------------------------------------------------------------------------

def test_no_dropdown_contains_a_person():
    """PH's `Assigned To` and `Publisher` lists are PH staff names. Copying
    them would put PH people in the eBay workbook, and a name one character
    wrong routes a task to nobody."""
    for tab in sd.DROPDOWNS:
        for col in sd.PEOPLE_COLUMNS:
            assert col not in sd.DROPDOWNS[tab], (tab, col)


def test_the_system_vocabularies_are_copied_verbatim():
    q = "Central Task Queue"
    assert sd.dropdown_for(q, "Sync Status") == (
        "PENDING_SYNC", "SYNCED", "SYNC_FAILED", "SUPERSEDED")
    assert sd.dropdown_for(q, "Objective") == ("OBJ-1", "OBJ-2", "BOTH")
    assert len(sd.dropdown_for(q, "Current Status")) == 12
    assert len(sd.dropdown_for("Escalation History", "Tier")) == 5


def test_the_state_column_gets_a_different_list_on_each_tab():
    """A LIVE BUG this pins. `State` is a column on both
    `Escalation History` and `Publish Requests`. Keyed by header name alone,
    the escalation vocabulary landed on the publish ledger, whose real
    states are PUBLISH_REQUESTED / PROCESSING / SUBMITTED / FAILED /
    REJECTED - so every row the worker wrote would have been flagged
    invalid, on a tab PH gives no validation at all.
    """
    assert sd.dropdown_for("Publish Requests", "State") is None
    assert sd.dropdown_for("Escalation History", "State") is not None
    assert "State" in qt.PUBLISH_REQUEST_COLUMNS
    assert "State" in qt.ESCALATION_COLUMNS


def test_the_two_tabs_ph_leaves_unconstrained_stay_unconstrained():
    assert sd.DROPDOWNS["Publish Requests"] == {}
    assert sd.DROPDOWNS["EOD Summary"] == {}


def test_the_priority_dropdown_is_the_approved_ladder_not_phs_sheet():
    """The resolved conflict, pinned.

    PH's SHEET offers `URGENT`, `TASK`, `NOTICE`, `INFO`.
    `GoogleQueueReader.PRIORITY_MAP` knows none of them, and
    `PRIORITY_MAP.get(label, "TASK")` means a task marked `URGENT` from
    that list publishes as an ordinary TASK. `P0`-`P3`, which ARE
    mappable, are missing from it. So this workbook carries the eight
    approved labels and not the sheet's.
    """
    pr = sd.dropdown_for("Central Task Queue", "Priority")
    assert len(pr) == 8
    for mappable in ("P0", "P1", "P2", "P3"):
        assert mappable in pr, mappable
    for unmappable in ("URGENT", "TASK", "NOTICE", "INFO"):
        assert unmappable not in pr, unmappable
    assert pr[0].endswith("URGENT") and pr[0] != "URGENT"


def test_the_coloured_bands_keep_their_emoji_because_the_map_keys_do():
    """`🔴 URGENT` is a PRIORITY_MAP key; plain `URGENT` is not.
    Stripping the emoji would silently downgrade every urgent task."""
    pr = sd.dropdown_for("Central Task Queue", "Priority")
    assert pr[:4] == ("🔴 URGENT", "🟠 DUE SOON",
                      "🟡 NEEDS TO BE DONE", "🟢 LATER")


def test_every_dropdown_column_exists_on_the_tab_it_is_declared_for():
    for tab, cols in sd.DROPDOWNS.items():
        headers = qt.SPEC_BY_TITLE[tab].headers
        for col in cols:
            assert col in headers, (tab, col)


def test_a_validation_request_is_strict_and_shows_the_arrow():
    r = sd.validation_request(7, 8, 5, 500, ("A", "B"))
    rule = r["setDataValidation"]["rule"]
    assert rule["strict"] is True and rule["showCustomUi"] is True
    assert rule["condition"]["values"] == [{"userEnteredValue": "A"},
                                           {"userEnteredValue": "B"}]
    rng = r["setDataValidation"]["range"]
    assert (rng["startRowIndex"], rng["endRowIndex"]) == (4, 500)
    assert (rng["startColumnIndex"], rng["endColumnIndex"]) == (8, 9)


# --- widths and cell styles ---------------------------------------------------------------------

def test_a_width_is_per_tab_because_the_same_header_differs():
    assert sd.width_for("EOD Summary", "Work Date")[0] == 95
    assert sd.width_for("Escalation History", "Work Date")[0] == 105


def test_every_header_of_every_tab_has_a_recorded_width():
    for spec in qt.SPECS:
        for h in spec.headers:
            px, from_ph = sd.width_for(spec.title, h)
            assert px > 0


def test_the_four_ebay_columns_are_marked_as_chosen_not_copied():
    for h in ("Account", "Marketplace", "Listing ID", "SKU"):
        px, from_ph = sd.width_for("Central Task Queue", h)
        assert from_ph is False, h
        assert "CHOSEN" in sd.EBAY_WIDTHS[h][1]


def test_a_ph_width_is_reported_as_read_from_ph():
    px, from_ph = sd.width_for("Central Task Queue", "Instructions")
    assert (px, from_ph) == (400, True)


def test_an_unknown_header_raises_rather_than_getting_a_default_width():
    with pytest.raises(KeyError):
        sd.width_for("Central Task Queue", "Not A Column")
    with pytest.raises(KeyError):
        sd.width_for("No Such Tab", "Task ID")


def test_prose_columns_wrap_and_identifiers_clip():
    assert sd.cell_style_for("Central Task Queue", "Instructions")[0] == ("LEFT", "WRAP")
    assert sd.cell_style_for("Central Task Queue", "Task ID")[0] == ("CENTER", "CLIP")
    assert sd.cell_style_for("Central Task Queue", "Value £/week")[0] == ("RIGHT", "CLIP")


def test_a_column_ph_leaves_unstyled_is_left_unstyled():
    style, from_ph = sd.cell_style_for("Central Task Queue", "Task Source")
    assert style is None and from_ph is True


def test_publish_requests_has_no_cell_styling_at_all():
    """PH's is entirely unformatted; matching it means applying nothing."""
    assert sd.CELL_STYLE["Publish Requests"] == {}
    for h in qt.PUBLISH_REQUEST_COLUMNS:
        assert sd.cell_style_for("Publish Requests", h)[0] is None


# --- the conditional-format request -------------------------------------------------------------

def test_a_boolean_rule_targets_one_column_by_default():
    r = sd.boolean_rule(3, 14, 5, 500, "=TRUE()", "#FFFFFF")
    rng = r["addConditionalFormatRule"]["rule"]["ranges"][0]
    assert (rng["startColumnIndex"], rng["endColumnIndex"]) == (14, 15)
    assert (rng["startRowIndex"], rng["endRowIndex"]) == (4, 500)


def test_a_boolean_rule_can_span_a_whole_row_for_the_provenance_tints():
    r = sd.boolean_rule(3, 0, 5, 500, "=TRUE()", sd.TINT_GREEN,
                        end_col_index=24)
    rng = r["addConditionalFormatRule"]["rule"]["ranges"][0]
    assert (rng["startColumnIndex"], rng["endColumnIndex"]) == (0, 24)


def test_bold_and_colour_reach_the_text_format():
    r = sd.boolean_rule(3, 14, 5, 500, "=TRUE()", "#0B5A26", fg="#FFFFFF",
                        bold=True)
    fmt = r["addConditionalFormatRule"]["rule"]["booleanRule"]["format"]
    assert fmt["textFormat"]["bold"] is True
    assert fmt["textFormat"]["foregroundColor"] == sd.rgb("#FFFFFF")


def test_no_text_format_is_sent_when_none_was_asked_for():
    r = sd.boolean_rule(3, 10, 5, 500, "=TRUE()", sd.WARN_PINK)
    fmt = r["addConditionalFormatRule"]["rule"]["booleanRule"]["format"]
    assert "textFormat" not in fmt


def test_every_rule_request_is_a_single_keyed_request():
    """`index` belongs INSIDE `addConditionalFormatRule`. Put one level up it
    becomes a sibling key and the whole batch is refused with
    'Unknown name "index"' - which takes the rest of the batch down with it.
    """
    for r in (sd.simple_rule(1, 4, 2, 500, "TEXT_EQ", "LATE", "#FFF8E1"),
              sd.boolean_rule(1, 4, 5, 500, "=TRUE()", "#FFFFFF")):
        assert set(r) == {"addConditionalFormatRule"}
        assert r["addConditionalFormatRule"]["index"] == 0
        assert "rule" in r["addConditionalFormatRule"]


def test_the_summary_palette_is_phs_softer_one_not_the_queues():
    """PH gives `EOD Summary` 13 plain rules in its own palette. Reusing the
    queue's nine-state set put 36 rules on it in the wrong colours."""
    assert len(sd.SUMMARY_RULES) == 13
    backgrounds = {bg for _h, _c, _v, bg in sd.SUMMARY_RULES}
    assert backgrounds == {"#ECEFF1", "#FFEBEE", "#FFF8E1", "#E8F5E9"}
    queue_palette = {bg for bg, _f, _b, _v, _s in sd.STATE_RULES}
    assert backgrounds.isdisjoint(queue_palette)


def test_the_summary_rules_are_text_or_number_comparisons():
    for _h, cond, _v, _bg in sd.SUMMARY_RULES:
        assert cond in ("TEXT_EQ", "NUMBER_GREATER")


def test_every_summary_rule_names_a_real_summary_column():
    for header, _c, _v, _bg in sd.SUMMARY_RULES:
        assert header in qt.EOD_SUMMARY_COLUMNS, header


def test_the_escalation_source_tints_are_phs_three():
    assert len(sd.ESCALATION_SOURCE_TINTS) == 3
    assert dict(sd.ESCALATION_SOURCE_TINTS)["CENTRAL_TASK_QUEUE"] == "#E3F2FD"
