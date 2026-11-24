"""
The formatting pass: that it formats, and that it cannot do anything else.

The first test in here is the one that matters. A formatting script that can
reach a cell's value or a dropdown is a formatting script that can destroy a
day's work, so every request it builds is inspected and must confine itself
to `userEnteredFormat` and the sheet-level objects. Nothing here contacts
Google.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import style_team18_workbook as st                      # noqa: E402

HEADERS = ["Work Date", "Employee", "Staff ID", "BP Task ID",
           "Task Title / Description", "Priority", "Verification Result"]


def sheet_meta(title="Today's Assignments", *, gid=7, merges=None,
               cond=None, bands=None, rows=1000, cols=26):
    return {
        "properties": {"title": title, "sheetId": gid,
                       "gridProperties": {"rowCount": rows,
                                          "columnCount": cols}},
        "merges": merges or [],
        "conditionalFormats": cond or [],
        "bandedRanges": bands or [],
    }


def values(n_data=3, headers=None):
    headers = headers or HEADERS
    pad = [""] * len(headers)
    body = [[f"v{i}{j}" for j in range(len(headers))] for i in range(n_data)]
    return [["banner"] + pad[1:], ["note"] + pad[1:], list(pad),
            list(headers)] + body


def plan(**kw):
    meta = kw.pop("meta", None) or sheet_meta(**{
        k: v for k, v in kw.items() if k in
        ("title", "gid", "merges", "cond", "bands", "rows", "cols")})
    vals = kw.get("values") or values()
    return st.plan_tab(meta, vals)


# ---------------------------------------------------------------------------
# The guard that matters
# ---------------------------------------------------------------------------

#: Anything in a request's `fields` mask that is not one of these would let
#: the formatter reach something other than appearance.
ALLOWED_FIELD_PREFIXES = ("userEnteredFormat", "pixelSize",
                          "gridProperties.frozenRowCount",
                          "gridProperties.frozenColumnCount")

FORBIDDEN_KEYS = ("userEnteredValue", "dataValidation", "formulaValue",
                  "stringValue", "numberValue", "note", "pivotTable",
                  "dataSourceTable")


#: The one legitimate home of `userEnteredValue` in a formatting request:
#: a conditional format's comparison value, which the API happens to name
#: the same thing as a cell's contents. Anything else carrying that key
#: would be writing to the grid.
CONDITION_PATH = "booleanRule.condition.values"


def _walk(obj, path=""):
    """Yield (dotted path, key) for every key in a request."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield path, k
            yield from _walk(v, f"{path}.{k}" if path else k)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v, path)


def test_no_request_can_reach_a_value_or_a_dropdown():
    reqs, _ = plan()
    assert reqs
    for req in reqs:
        for path, key in _walk(req):
            if key not in FORBIDDEN_KEYS:
                continue
            assert key == "userEnteredValue" and path.endswith(
                CONDITION_PATH), (
                f"{list(req)[0]} reaches {key!r} at {path!r}")


def test_the_guard_would_catch_a_request_that_wrote_a_value():
    """Proof the guard above is not vacuous."""
    bad = {"repeatCell": {"range": {}, "cell": {
        "userEnteredValue": {"stringValue": "oops"}},
        "fields": "userEnteredValue"}}
    hits = [(p, k) for p, k in _walk(bad) if k in FORBIDDEN_KEYS
            and not (k == "userEnteredValue" and p.endswith(CONDITION_PATH))]
    assert hits, "the guard misses a value write"


def test_every_fields_mask_names_only_formatting():
    reqs, _ = plan()
    for req in reqs:
        for body in req.values():
            mask = body.get("fields") if isinstance(body, dict) else None
            if not mask:
                continue
            for part in mask.split(","):
                part = part.strip()
                assert part.startswith(ALLOWED_FIELD_PREFIXES), \
                    f"fields mask reaches outside formatting: {part}"


def test_it_never_deletes_a_row_column_or_sheet():
    reqs, _ = plan()
    kinds = {list(r)[0] for r in reqs}
    for destructive in ("deleteDimension", "deleteSheet", "deleteRange",
                        "appendCells", "updateCells", "pasteData",
                        "cutPaste", "copyPaste", "setDataValidation"):
        assert destructive not in kinds


def test_the_source_never_calls_a_value_writing_method():
    source = (ROOT / "automation"
              / "style_team18_workbook.py").read_text(encoding="utf-8")
    for name in ("update_cell", "update_acell", "append_row", "append_rows",
                 "insert_row", "delete_rows", "del_worksheet",
                 "add_worksheet", "clear("):
        assert name not in source, f"the styler calls {name}"


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------

def test_the_header_row_is_frozen_on_every_tab():
    for title in ("Central Task Queue", "Daily Archive Index",
                  "Today's Assignments"):
        _, rep = plan(title=title)
        assert rep["frozen"]["rows"] == st.HEADER_ROW == 4


def test_the_approved_four_frozen_columns_survive_on_the_09_00_tab():
    _, rep = plan(title="09-00 Assignment QA")
    assert rep["frozen"]["cols"] == 4


def test_frozen_columns_never_exceed_the_table_width():
    narrow = values(headers=["Work Date", "Employee"])
    _, rep = plan(title="Today's Assignments", values=narrow)
    assert rep["frozen"]["cols"] == 2


def test_a_banner_merge_is_removed_only_when_columns_are_frozen():
    merge = [{"sheetId": 7, "startRowIndex": 0, "endRowIndex": 1,
              "startColumnIndex": 0, "endColumnIndex": 13}]
    _, with_freeze = plan(title="15-00 EOD Validation", merges=merge)
    assert with_freeze["unmerged"] == 1
    _, no_freeze = plan(title="Daily Archive Index", merges=merge)
    assert no_freeze["unmerged"] == 0


def test_the_filter_starts_at_the_header_never_on_the_banner():
    reqs, _ = plan()
    f = [r["setBasicFilter"] for r in reqs if "setBasicFilter" in r][0]
    assert f["filter"]["range"]["startRowIndex"] == st.HEADER_ROW - 1


def test_columns_are_not_all_the_same_width():
    _, rep = plan()
    assert len(set(rep["widths"].values())) > 3
    assert rep["widths"]["Staff ID"] < rep["widths"]["Task Title / Description"]


def test_a_column_nobody_specified_still_gets_a_sensible_width():
    assert st.spec_for("Something Weird At")[0] == 155       # a timestamp
    assert st.spec_for("Evidence Link")[0] == 260            # a link
    assert st.spec_for("Failure Reason")[2] is True          # wraps
    assert st.spec_for("Blocked Tasks")[1] == st.C           # a count
    assert st.spec_for("")[0] == 100


def test_long_text_wraps_and_short_text_does_not():
    assert st.spec_for("Task Title / Description")[2] is True
    assert st.spec_for("Reason")[2] is True
    assert st.spec_for("Staff ID")[2] is False
    assert st.spec_for("Work Date")[2] is False


def _data_row_heights(reqs):
    out = []
    for r in reqs:
        body = r.get("updateDimensionProperties")
        if not body or body["range"]["dimension"] != "ROWS":
            continue
        if body["range"]["startIndex"] >= st.FIRST_DATA_ROW - 1:
            out.append(body["properties"]["pixelSize"])
    return out


def test_a_long_wrapped_cell_gets_the_lines_it_needs():
    """Never auto-resize: the API would not confirm it, so the height is
    computed and can be read back."""
    long_text = "x" * 400
    vals = values(n_data=2)
    vals[4][4] = long_text          # Task Title / Description, 380 px wide
    reqs, rep = plan(values=vals)
    heights = _data_row_heights(reqs)
    assert max(heights) > st.MIN_ROW_PX
    assert max(heights) <= st.MAX_ROW_PX
    assert min(heights) == st.MIN_ROW_PX, "a short row stays ordinary"
    assert rep["row_heights"]["distinct"] == 2


def test_an_ordinary_row_is_about_thirty_pixels():
    reqs, _ = plan()
    heights = _data_row_heights(reqs)
    assert heights and all(30 <= h <= 36 for h in heights)


def test_a_tab_without_long_text_gets_a_fixed_row_height():
    short = values(headers=["Work Date", "Employee", "Staff ID"])
    reqs, _ = plan(title="Daily Archive Index", values=short)
    heights = _data_row_heights(reqs)
    assert heights and set(heights) == {st.MIN_ROW_PX}


def test_runs_of_equal_height_become_one_request():
    reqs, _ = plan(values=values(n_data=40))
    assert len(_data_row_heights(reqs)) == 1, "40 identical rows, 1 request"


def test_the_height_estimate_counts_lines_and_newlines():
    assert st.lines_needed("", 380) == 1
    assert st.lines_needed("short", 380) == 1
    assert st.lines_needed("a" * 400, 380) == 7
    assert st.lines_needed("a\nb\nc", 380) == 3


def test_the_tallest_row_is_capped_and_the_cap_fits_the_worst_cell():
    """The runner truncates a description at 400 characters, so the cap has
    to be tall enough for 400 characters in the widest wrapped column."""
    worst = st.lines_needed("a" * 400, 380) * st.LINE_PX + st.PAD_PX
    assert worst <= st.MAX_ROW_PX, "the cap would clip a full-length cell"
    row = ["", "", "", "", "a" * 400, "", ""]
    assert st.row_height(row, HEADERS) == worst


def test_an_empty_tab_is_banded_and_bordered_not_at_all():
    reqs, rep = plan(values=values(n_data=0))
    assert rep["data_rows"] == 0
    assert not any("addBanding" in r for r in reqs)
    assert not any("updateBorders" in r for r in reqs)


def test_a_tab_with_no_header_is_left_alone():
    reqs, rep = plan(values=[["banner"], ["note"], [""], [""]])
    assert reqs == []
    assert "nothing is styled" in rep["skipped"]


# ---------------------------------------------------------------------------
# Conditional formatting
# ---------------------------------------------------------------------------

def test_one_rule_per_colour_not_one_per_word():
    _, rep = plan()
    # two status columns here: Priority and Verification Result
    assert rep["status_columns"] == ["Priority", "Verification Result"]
    assert rep["added_rules"] == 2 * len(st.COLOUR_BUCKETS)


def test_a_bucket_formula_reads_its_own_cell_only():
    f = st.bucket_formula("bad", "O")
    assert f.startswith('=AND($O5<>""')
    assert '$O5="QUALITY_HOLD"' not in f          # that one is a SEARCH
    assert 'ISNUMBER(SEARCH("QUALITY_HOLD",$O5))' in f
    assert '$O5="FAIL"' in f


def test_every_colour_bucket_produces_a_formula():
    for bucket, _, _ in st.COLOUR_BUCKETS:
        assert st.bucket_formula(bucket, "A"), bucket


def test_a_claim_and_a_verification_are_not_the_same_colour():
    """DONE is dark green and VISIBLE; VERIFIED is still unmistakably stronger.

    DONE used to be the same pale green as everything else healthy, which made an
    employee's claim hard to pick out on a long tab. It is now dark. The invariant
    that matters is unchanged and is what this asserts: a claim and a verification
    must never read as the same thing, so VERIFIED is darker AGAIN and bold while
    DONE is not bold.
    """
    assert st.STATUS_COLOURS["DONE"] == st.GREEN_DONE
    assert st.STATUS_COLOURS["DONE_CLAIMED"] == st.GREEN_DONE
    assert st.STATUS_COLOURS["VERIFIED_COMPLETED"] == st.GREEN_STRONG

    # Three distinct greens: the pale priority band, the claim, the verification.
    assert len({st.GREEN, st.GREEN_DONE, st.GREEN_STRONG}) == 3

    verified = [b for b in st.COLOUR_BUCKETS if b[0] == "verified"][0]
    done = [b for b in st.COLOUR_BUCKETS if b[0] == "done"][0]
    assert verified[2] is True, "verified completion is also bold"
    assert done[2] is False, "a claim is not bold, so it cannot be read as verified"


def _luminance(hex_colour: str) -> float:
    r, g, b = (int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5))

    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def test_done_is_actually_dark_and_verified_is_darker_still():
    """The ordering is the meaning: pale band < claim < verification."""
    assert _luminance(st.GREEN_DONE) < _luminance(st.GREEN)
    assert _luminance(st.GREEN_STRONG) < _luminance(st.GREEN_DONE)


def test_a_dark_status_fill_gets_readable_text():
    """A dark fill with the sheet's default dark text is unreadable.

    This is the failure a dark DONE would have shipped with, and the reason the
    foreground is computed rather than listed.
    """
    assert st.text_on(st.GREEN_DONE) == st.WHITE
    assert st.text_on(st.GREEN_STRONG) == st.WHITE
    # ...and a pale fill keeps the ordinary body colour.
    assert st.text_on(st.GREEN) == st.INK
    assert st.text_on(st.YELLOW) == st.INK


def test_nothing_concluded_is_grey_and_never_red():
    for token in ("NOT_VERIFIABLE", "SOURCE_UNAVAILABLE", "LOADING",
                  "NO_UPDATE_FOUND", "NO_TASK_IN_SCOPE",
                  "UNKNOWN_FEED_UNREADABLE"):
        assert st.STATUS_COLOURS[token] == st.GREY, token
    # a feed fault must never look like an employee failure
    assert st.STATUS_COLOURS["SOURCE_UNAVAILABLE"] != st.RED


def test_a_suppressed_escalation_is_neutral_not_a_failure():
    assert st.STATUS_COLOURS["SUPPRESSED_UNAPPROVED"] == st.GREY_NEUTRAL


def test_constant_columns_are_deliberately_not_coloured():
    assert "Update Time" not in st.STATUS_COLUMNS
    assert "When" not in st.STATUS_COLUMNS


# ---------------------------------------------------------------------------
# Idempotence
# ---------------------------------------------------------------------------

def our_rule(formula='=AND($G5<>"",OR($G5="PASS"))'):
    return {"ranges": [{"sheetId": 7}], "booleanRule": {
        "condition": {"type": "CUSTOM_FORMULA",
                      "values": [{"userEnteredValue": formula}]},
        "format": {}}}


def legacy_rule(token="ASSIGNED"):
    return {"ranges": [{"sheetId": 7}], "booleanRule": {
        "condition": {"type": "NUMBER_EQ",
                      "values": [{"userEnteredValue": token}]},
        "format": {}}}


def business_rule():
    return {"ranges": [{"sheetId": 7}], "booleanRule": {
        "condition": {"type": "CUSTOM_FORMULA", "values": [
            {"userEnteredValue":
             '=AND(K5<>"",K5<NOW(),NOT(OR(L5="VERIFIED_COMPLETED")))'}]},
        "format": {}}}


def test_our_own_rules_are_recognised_and_replaced():
    assert st.managed_rule(our_rule()) is True
    assert st.managed_rule(legacy_rule()) is True


def test_somebody_elses_rule_is_left_exactly_where_it_is():
    """The overdue-deadline and duplicate-Task-ID rules on the queue tab are
    real business logic. The formatter must not sweep them."""
    assert st.managed_rule(business_rule()) is False
    dup = {"ranges": [{"sheetId": 7}], "booleanRule": {
        "condition": {"type": "CUSTOM_FORMULA", "values": [
            {"userEnteredValue": '=AND(A5<>"",COUNTIF(A5:A204,A5)>1)'}]},
        "format": {}}}
    assert st.managed_rule(dup) is False
    assert st.managed_rule({"gradientRule": {}}) is False


def test_a_second_run_removes_its_own_rules_before_adding_them_again():
    cond = [our_rule(), business_rule(), legacy_rule()]
    reqs, rep = plan(cond=cond)
    assert rep["removed_rules"] == 2
    assert rep["kept_foreign_rules"] == 1
    deletes = [r["deleteConditionalFormatRule"] for r in reqs
               if "deleteConditionalFormatRule" in r]
    # highest index first, or the indices shift under the deletions
    assert [d["index"] for d in deletes] == sorted(
        (d["index"] for d in deletes), reverse=True)


def test_a_second_run_removes_its_own_banding_before_adding_it_again():
    bands = [{"bandedRangeId": 11,
              "range": {"sheetId": 7,
                        "startRowIndex": st.FIRST_DATA_ROW - 1}}]
    reqs, rep = plan(bands=bands)
    assert rep["removed_bands"] == 1
    assert any("deleteBanding" in r for r in reqs)
    assert any("addBanding" in r for r in reqs)


def test_banding_somewhere_else_on_the_sheet_is_not_removed():
    bands = [{"bandedRangeId": 11,
              "range": {"sheetId": 7, "startRowIndex": 200}}]
    _, rep = plan(bands=bands)
    assert rep["removed_bands"] == 0


# ---------------------------------------------------------------------------
# Colour plumbing
# ---------------------------------------------------------------------------

def test_hex_to_rgb():
    assert st.rgb("#FFFFFF") == {"red": 1.0, "green": 1.0, "blue": 1.0}
    navy = st.rgb(st.NAVY)
    assert round(navy["red"], 2) == 0.12
    assert round(navy["green"], 2) == 0.23
    assert round(navy["blue"], 2) == 0.37


def test_column_letters():
    assert [st.a1_col(n) for n in (1, 15, 26, 27)] == ["A", "O", "Z", "AA"]


def test_every_status_token_has_a_colour_bucket():
    buckets = {b[0] for b in st.COLOUR_BUCKETS}
    for token in st.STATUS_COLOURS:
        assert st.BUCKET_OF[token] in buckets, token


def test_the_runner_reapplies_the_styling_after_a_live_write():
    source = (ROOT / "automation"
              / "run_live_checkpoint.py").read_text(encoding="utf-8")
    assert "import style_team18_workbook as style" in source
    assert "style.style_workbook(book" in source
    # and a formatting failure must not fail the checkpoint
    after = source.split("style.style_workbook(book")[1][:400]
    assert "except Exception" in after


# ---------------------------------------------------------------------------
# Escalation History: the legend rows and the trigger column
# ---------------------------------------------------------------------------

ESC_HEADERS = ["Escalation ID", "Work Date", "Trigger", "Task ID",
               "Employee", "Tier", "Recipient", "Reason", "State"]


def esc_values(legend=2, records=3):
    rows = []
    for _ in range(legend):
        rows.append([st.LEGEND_MARKER, "1", "Utharsika - Subleader",
                     "SUPPRESSED_UNAPPROVED", "", "", "", "", ""])
    for i in range(records):
        rows.append([f"2026-11-17:NO_UPDATE_1500:T1:{i}", "2026-11-17",
                     "NO_UPDATE_1500", f"BP-{i}", "Jathisha", "1",
                     "Utharsika", "no update by 15:00",
                     "SUPPRESSED_UNAPPROVED"])
    pad = [""] * len(ESC_HEADERS)
    return [["banner"] + pad[1:], ["note"] + pad[1:], list(pad),
            list(ESC_HEADERS)] + rows


def test_the_trigger_column_is_coloured_so_the_tab_is_not_one_flat_grey():
    _, rep = plan(title="Escalation History", values=esc_values())
    assert "Trigger" in rep["status_columns"]
    assert "State" in rep["status_columns"]


def test_an_overdue_escalation_and_a_feed_fault_do_not_look_alike():
    assert st.STATUS_COLOURS["CRITICAL_OVERDUE_P0"] == st.RED
    # a feed fault is never a finding about an employee, so never red
    assert st.STATUS_COLOURS["SOURCE_FAILURE"] == st.GREY
    assert st.STATUS_COLOURS["NO_UPDATE_1500"] == st.AMBER


def test_the_legend_rows_are_marked_as_reference_not_as_records():
    reqs, rep = plan(title="Escalation History", values=esc_values(legend=5))
    assert rep["legend_rows"] == 5
    rules = [r["addConditionalFormatRule"]["rule"] for r in reqs
             if "addConditionalFormatRule" in r]
    legend = [r for r in rules
              if st.LEGEND_MARKER in
              r["booleanRule"]["condition"]["values"][0]["userEnteredValue"]]
    assert len(legend) == 1
    fmt = legend[0]["booleanRule"]["format"]
    assert fmt["textFormat"]["italic"] is True
    # it spans the whole row, which is the point: the row is not a record
    rng = legend[0]["ranges"][0]
    assert rng["startColumnIndex"] == 0
    assert rng["endColumnIndex"] == len(ESC_HEADERS)


def test_a_tab_without_legend_rows_gets_no_legend_rule():
    reqs, rep = plan()
    assert "legend_rows" not in rep
    rules = [r["addConditionalFormatRule"]["rule"] for r in reqs
             if "addConditionalFormatRule" in r]
    assert not [r for r in rules if st.LEGEND_MARKER in
                r["booleanRule"]["condition"]["values"][0]["userEnteredValue"]]


def test_the_legend_rule_is_recognised_as_ours_on_a_second_run():
    rule = {"ranges": [{"sheetId": 7}], "booleanRule": {
        "condition": {"type": "CUSTOM_FORMULA", "values": [
            {"userEnteredValue": f'=AND($A5="{st.LEGEND_MARKER}")'}]},
        "format": {}}}
    assert st.managed_rule(rule) is True


def test_the_status_rules_sit_above_the_legend_rule():
    """Both are added at index 0, so the one added last ends up on top: the
    legend goes first and a status cell keeps its own colour."""
    reqs, _ = plan(title="Escalation History", values=esc_values())
    order = [r["addConditionalFormatRule"]["rule"]["booleanRule"]
             ["condition"]["values"][0]["userEnteredValue"]
             for r in reqs if "addConditionalFormatRule" in r]
    assert st.LEGEND_MARKER in order[0]
    assert all(st.LEGEND_MARKER not in f for f in order[1:])


# ---------------------------------------------------------------------------
# The Central Task Queue priority bands
# ---------------------------------------------------------------------------

def test_the_priority_bands_are_red_amber_yellow_green():
    import set_queue_dropdowns as sd
    red, amber, yellow, green = sd.PRIORITY_OPTIONS
    assert st.STATUS_COLOURS[red] == st.RED
    assert st.STATUS_COLOURS[amber] == st.ORANGE
    assert st.STATUS_COLOURS[yellow] == st.YELLOW
    assert st.STATUS_COLOURS[green] == st.GREEN
    assert len({st.RED, st.ORANGE, st.YELLOW, st.GREEN}) == 4


def test_every_dropdown_option_has_a_colour():
    import set_queue_dropdowns as sd
    for option in sd.PRIORITY_OPTIONS:
        assert option in st.STATUS_COLOURS, option
        assert st.BUCKET_OF[option] in {b[0] for b in st.COLOUR_BUCKETS}


def test_a_legacy_p_code_keeps_the_colour_of_the_band_it_stands_for():
    import set_queue_dropdowns as sd
    for code, band in sd.LEGACY_EQUIVALENT.items():
        assert st.STATUS_COLOURS[code] == st.STATUS_COLOURS[band], code


def test_the_priority_column_is_coloured_on_the_queue_tab():
    headers = ["Task ID", "Assigned To", "Priority", "Deadline"]
    _, rep = plan(title="Central Task Queue",
                  values=values(headers=headers))
    assert "Priority" in rep["status_columns"]
