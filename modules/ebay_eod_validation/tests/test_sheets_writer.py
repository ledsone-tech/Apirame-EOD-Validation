"""The Google Sheets writer, tested entirely offline.

No credentials, no network, no spreadsheet. `FakeSheets` records what WOULD be
sent, which is the part that can be wrong; `GoogleSheets` only forwards it.
"""
from __future__ import annotations

import pytest

from collector import sheets_writer as sw


def writer(**kw):
    api = sw.FakeSheets()
    return sw.SheetWriter(api, **kw), api


# --- the one spreadsheet, the allowed tabs ----------------------------------------------------

def test_the_target_is_the_owners_selected_spreadsheet():
    assert sw.SPREADSHEET_ID == "1hpz1ZoQKy6JDmXh4pov9bz-PSadjkxkNMnh46Y9NHrw"


def test_read_me_first_cannot_be_written_so_it_cannot_be_restored():
    """The tab was deleted on purpose; the brief forbids bringing it back."""
    assert "READ ME FIRST" not in sw.TABS
    wr, _ = writer()
    with pytest.raises(sw.WriteRefused, match="not a tab this writer may address"):
        wr.write_tab("READ ME FIRST", [["x"]])


def test_an_unknown_tab_is_refused_rather_than_created():
    wr, _ = writer()
    with pytest.raises(sw.WriteRefused):
        wr.write_tab("Summary", [["x"]])


def test_the_six_live_tabs_match_the_sheet_that_was_read():
    assert sw.TABS == {
        "Daily Overview": 16, "Assigned Tasks": 16, "Activity & EOD": 18,
        "Task Reconciliation": 17, "Rules & Access": 4, "Task Evidence Details": 45,
    }


# --- design preservation ----------------------------------------------------------------------

def test_writing_never_touches_the_header_rows():
    wr, api = writer()
    wr.write_tab("Assigned Tasks", [["a"], ["b"]])
    a1 = api.updates[0][0]
    assert a1.startswith("'Assigned Tasks'!A5"), a1


def test_the_range_stops_at_the_tabs_own_width():
    wr, api = writer()
    wr.write_tab("Task Evidence Details", [["a"]])
    assert api.updates[0][0] == "'Task Evidence Details'!A5:AS5"


def test_a_tab_name_with_an_ampersand_is_quoted():
    wr, api = writer()
    wr.write_tab("Activity & EOD", [["a"]])
    assert api.updates[0][0].startswith("'Activity & EOD'!")


def test_a_row_wider_than_the_tab_is_refused_before_anything_is_sent():
    wr, api = writer()
    with pytest.raises(sw.WriteRefused, match="spill past"):
        wr.write_tab("Rules & Access", [["a", "b", "c", "d", "e"]])
    assert api.updates == [], "nothing may be written after a refusal"


def test_short_rows_are_padded_so_yesterdays_cells_do_not_show_through():
    wr, api = writer()
    wr.write_tab("Rules & Access", [["a"]])
    assert api.updates[0][1] == [["a", "", "", ""]]


def test_a_shorter_day_clears_the_leftover_rows():
    wr, api = writer()
    result = wr.write_tab("Assigned Tasks", [["a"], ["b"]], previous_last_row=41)
    assert api.clears == ["'Assigned Tasks'!A7:P41"]
    assert result["cleared_range"] == "'Assigned Tasks'!A7:P41"


def test_a_longer_day_clears_nothing():
    wr, api = writer()
    wr.write_tab("Assigned Tasks", [["a"]] * 40, previous_last_row=10)
    assert api.clears == []


def test_dry_run_sends_nothing_but_still_reports_the_plan():
    wr, api = writer(dry_run=True)
    out = wr.write_tab("Assigned Tasks", [["a"]])
    assert api.updates == [] and api.clears == []
    assert out["dry_run"] is True
    assert wr.planned == [("Assigned Tasks", "'Assigned Tasks'!A5:P5", 1)]


# --- dropdown rules ---------------------------------------------------------------------------

def test_task_type_display_labels_become_the_permitted_values():
    """Scenario 17. 'Optimize' and 'New listing' are what the live sheet holds."""
    assert sw.canonical_task_type("Optimize") == "OPTIMIZATION"
    assert sw.canonical_task_type("New listing") == "NEW_LISTING"
    assert sw.canonical_task_type("OPTIMIZE") == "OPTIMIZATION"
    assert sw.canonical_task_type("ADMIN_MANUAL_SKU") == "MANUAL"
    assert sw.canonical_task_type("") == ""


def test_an_unmappable_task_type_is_refused_not_written_as_an_error_cell():
    with pytest.raises(sw.WriteRefused, match="no permitted dropdown value"):
        sw.canonical_task_type("Bulk relist")


def test_a_value_outside_the_task_type_dropdown_blocks_the_whole_write():
    wr, api = writer()
    rows = [[""] * 3 + ["OPTIMIZATION"], [""] * 3 + ["Optimize"]]
    with pytest.raises(sw.WriteRefused, match="outside its dropdown"):
        wr.write_tab("Assigned Tasks", rows)
    assert api.updates == []


def test_a_value_outside_the_qa_dropdown_blocks_the_whole_write():
    wr, api = writer()
    rows = [[""] * 14 + ["NOT_ASSESSED"]]
    with pytest.raises(sw.WriteRefused, match="outside its dropdown"):
        wr.write_tab("Task Reconciliation", rows)
    assert api.updates == []


def test_a_blank_qa_decision_is_always_allowed():
    """An unfinished task has no decision yet; blank is the honest cell."""
    wr, api = writer()
    wr.write_tab("Task Reconciliation", [[""] * 17])
    assert len(api.updates) == 1


def test_the_four_permitted_qa_words_all_pass():
    wr, _ = writer()
    for word in ("PASS", "FAIL", "REVIEW", "SOURCE ERROR"):
        wr.write_tab("Task Reconciliation", [[""] * 14 + [word]])


# --- A1 helpers -------------------------------------------------------------------------------

@pytest.mark.parametrize("index,letter", [(1, "A"), (16, "P"), (17, "Q"),
                                          (26, "Z"), (27, "AA"), (45, "AS")])
def test_column_letters(index, letter):
    assert sw.column_letter(index) == letter


def test_column_index_must_be_one_based():
    with pytest.raises(ValueError):
        sw.column_letter(0)


# --- subtype preservation ---------------------------------------------------------------------

def test_re_optimize_maps_to_optimization():
    """A third live work type. The dropdown has no word for it."""
    assert sw.canonical_task_type("RE_OPTIMIZE") == "OPTIMIZATION"
    assert sw.canonical_task_type("Re-optimize") == "OPTIMIZATION"


def test_the_re_optimization_subtype_is_not_lost_when_the_type_is_flattened():
    task = {"work_type": "RE_OPTIMIZE",
            "work_type_label": "Re-optimize - Attempt 2",
            "optimization_attempt_number": 2}
    note = sw.subtype(task)
    assert "Re-optimize - Attempt 2" in note
    assert "attempt 2" in note


def test_a_first_pass_optimization_adds_no_noise_to_the_notes():
    assert sw.subtype({"work_type": "OPTIMIZE", "work_type_label": "Optimize",
                       "optimization_attempt_number": 1}) == ""
    assert sw.subtype({}) == ""


# --- the gspread adapter (offline) ------------------------------------------------------------

class FakeBook:
    """Enough of a gspread Spreadsheet to exercise the adapter."""

    def __init__(self):
        self.updates, self.clears = [], []

    def values_update(self, a1_range, params=None, body=None):
        self.updates.append((a1_range, params, body))
        return {"updatedRange": a1_range}

    def values_clear(self, a1_range):
        self.clears.append(a1_range)
        return {"clearedRange": a1_range}


class FakeClient:
    def __init__(self):
        self.opened = []
        self.book = FakeBook()

    def open_by_key(self, key):
        self.opened.append(key)
        return self.book


def test_the_adapter_opens_only_the_pinned_spreadsheet():
    client = FakeClient()
    sw.GspreadSheets(client)
    assert client.opened == [sw.SPREADSHEET_ID]


def test_the_adapter_writes_raw_values_through_gspread():
    client = FakeClient()
    api = sw.GspreadSheets(client)
    sw.SheetWriter(api).write_tab("Rules & Access", [["a"]], previous_last_row=33)
    a1_range, params, body = client.book.updates[0]
    assert a1_range == "'Rules & Access'!A5:D5"
    assert params == {"valueInputOption": "RAW"}
    assert body == {"values": [["a", "", "", ""]]}
    assert client.book.clears == ["'Rules & Access'!A6:D33"]


def test_a_dedicated_key_is_preferred_over_the_shared_credential(tmp_path, monkeypatch):
    """Dropping a key in later migrates this project with no code change."""
    key = tmp_path / "sa.json"
    key.write_text("{}", encoding="utf-8")
    taken = {}
    monkeypatch.setattr(sw, "GoogleSheets",
                        lambda k, sid=sw.SPREADSHEET_ID: taken.setdefault("key", k))
    sw.open_api(key)
    assert taken["key"] == key


def test_a_missing_key_falls_through_to_the_shared_credential(tmp_path, monkeypatch):
    """An absent dedicated key must not be passed to the service-account path."""
    monkeypatch.setattr(sw, "GoogleSheets",
                        lambda *a, **k: pytest.fail("must not use the dedicated path"))
    monkeypatch.setattr(sw, "GspreadSheets",
                        lambda client, sid=None, **kw: "shared")
    import sys as _sys, types
    stub = types.ModuleType("google_credentials")
    stub.authorize = lambda: FakeClient()
    monkeypatch.setitem(_sys.modules, "google_credentials", stub)
    assert sw.open_api(tmp_path / "absent.json") == "shared"


def test_no_key_at_all_also_uses_the_shared_credential(monkeypatch):
    monkeypatch.setattr(sw, "GoogleSheets",
                        lambda *a, **k: pytest.fail("must not use the dedicated path"))
    monkeypatch.setattr(sw, "GspreadSheets",
                        lambda client, sid=None, **kw: "shared")
    import sys as _sys, types
    stub = types.ModuleType("google_credentials")
    stub.authorize = lambda: FakeClient()
    monkeypatch.setitem(_sys.modules, "google_credentials", stub)
    assert sw.open_api(None) == "shared"
