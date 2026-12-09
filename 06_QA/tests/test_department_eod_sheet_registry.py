"""Which workbook belongs to which group, and what the registry refuses.

Seven of the eight groups cannot be read for one reason: nobody has told the
application which workbook is theirs. This module turns that into checked
configuration, and the tests are mostly about the two things it must never
do.

**No fallback.** A group with no configured workbook resolves to
NOT_CONFIGURED. The only id available to fall back on would be another
group's, and opening one team's workbook under another team's name is a
cross-team disclosure wearing the costume of a sensible default. The same
hazard is already recorded in CLAUDE.md: `issue_task_ids.py` took its team
from `team18_pilot.json`, so pointed at the DM workbook it would have stamped
`TMP-18-` ids onto DM rows.

**No invented ids.** The brief is explicit. The registry supplies none and
cannot: the ids are operational facts that come from whoever owns the
documents.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "04_Build"))

from department_eod import ph_sheet, sheet_registry as reg  # noqa: E402

#: Shaped like a Google id and belonging to nothing. Two distinct values so a
#: duplicate can be tested without either being real.
FAKE_A = "A" * 20 + "bcdefghij" + "0123456789_-aaa"
FAKE_B = "B" * 20 + "bcdefghij" + "0123456789_-bbb"


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    """Never read the real config file, and never inherit the real env."""
    monkeypatch.delenv("DEPARTMENT_EOD_SHEETS_JSON", raising=False)
    monkeypatch.setenv("DEPARTMENT_EOD_SHEETS_FILE",
                       str(tmp_path / "absent.json"))


def configure(monkeypatch, payload):
    monkeypatch.setenv("DEPARTMENT_EOD_SHEETS_JSON", json.dumps(payload))


# --- no fallback, ever -------------------------------------------------------

def test_an_unconfigured_group_gets_no_id_at_all():
    assert reg.for_group("team19").sheet_id == ""


def test_an_unconfigured_group_says_there_is_no_default(monkeypatch):
    """With a file present but the group absent, the per-group reason is the
    one that has to state the no-fallback rule.

    When the file itself is missing the reason is the file-level cause
    instead, which is the more useful thing to read - the first version of
    this test asserted the per-group wording for that case and was simply
    looking in the wrong state.
    """
    configure(monkeypatch, {"teams": {"18": {"spreadsheet_id": FAKE_A}}})
    assert "no default" in reg.load()["team19"].reason


def test_a_missing_file_reports_the_file_not_each_group(monkeypatch):
    """Eight copies of 'no default' would bury the one fact that matters."""
    assert "does not exist" in reg.for_group("team19").reason


def test_one_groups_id_never_leaks_into_another(monkeypatch):
    configure(monkeypatch, {"teams": {"19": {"spreadsheet_id": FAKE_A}}})
    entries = reg.load()
    assert entries["team19"].sheet_id == FAKE_A
    for key in ("team20", "team22", "team23", "dm", "ebay"):
        assert entries[key].sheet_id == "", (
            f"{key} picked up another group's workbook")


def test_team18s_builtin_id_is_not_handed_to_any_other_group():
    """The one id present in code must not become everybody's default."""
    entries = reg.load()
    assert entries["team18"].sheet_id == ph_sheet.SHEET_ID
    others = [k for k, e in entries.items()
              if k != "team18" and e.sheet_id == ph_sheet.SHEET_ID]
    assert not others, f"Team 18's workbook leaked to {others}"


def test_a_duplicate_id_refuses_every_group_that_names_it(monkeypatch):
    """One of them is wrong and nothing here can tell which, so showing a
    team another team's work is refused in both directions."""
    configure(monkeypatch, {"teams": {"19": {"spreadsheet_id": FAKE_A},
                                      "20": {"spreadsheet_id": FAKE_A}}})
    entries = reg.load()
    assert entries["team19"].status == reg.DUPLICATE
    assert entries["20" if False else "team20"].status == reg.DUPLICATE
    assert not entries["team19"].usable
    assert not entries["team20"].usable


def test_a_duplicate_names_the_other_group_so_it_can_be_fixed(monkeypatch):
    configure(monkeypatch, {"teams": {"19": {"spreadsheet_id": FAKE_A},
                                      "20": {"spreadsheet_id": FAKE_A}}})
    assert "team20" in reg.load()["team19"].reason


def test_a_duplicate_does_not_punish_an_unrelated_group(monkeypatch):
    configure(monkeypatch, {"teams": {"19": {"spreadsheet_id": FAKE_A},
                                      "20": {"spreadsheet_id": FAKE_A},
                                      "22": {"spreadsheet_id": FAKE_B}}})
    assert reg.load()["team22"].status == reg.CONFIGURED


# --- the registry invents nothing -------------------------------------------

def test_no_sheet_id_is_hard_coded_in_this_module():
    """A literal id here would be an invented integration."""
    text = (Path(reg.__file__)).read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.strip().startswith("#"):
            continue
        for token in line.replace('"', " ").replace("'", " ").split():
            if len(token) < 30 or not reg.ID_SHAPE.match(token):
                continue
            # A real Google id mixes letters and digits. Without this the
            # scanner matched a `# ----` comment divider, which is 47
            # characters of a shape the pattern happily accepts.
            if any(c.isalpha() for c in token) and                     any(c.isdigit() for c in token):
                raise AssertionError(f"a literal id appears here: {token}")


def test_with_nothing_configured_only_the_group_pinned_in_code_is_usable():
    entries = reg.load()
    assert [k for k, e in entries.items() if e.usable] == ["team18"]


def test_all_eight_groups_are_always_reported():
    """A group missing from the answer would read as 'no such group'."""
    assert set(reg.load()) == set(reg.GROUP_KEYS)
    assert len(reg.GROUP_KEYS) == 8


# --- what a bad value does --------------------------------------------------

@pytest.mark.parametrize("bad", ["PASTE_ID_HERE", "paste_id_here", "TODO",
                                 "tbd", "CHANGEME", "replace_me"])
def test_a_placeholder_is_caught_here_not_by_google(monkeypatch, bad):
    """Left to reach Google it is an opaque 404 at the worst moment."""
    configure(monkeypatch, {"teams": {"19": {"spreadsheet_id": bad}}})
    out = reg.load()["team19"]
    assert out.status == reg.INVALID
    assert "placeholder" in out.reason


def test_the_shipped_example_file_is_still_all_placeholders():
    """If a real id is ever committed to the example, this fails loudly."""
    example = Path(reg.__file__).resolve().parents[2] / "config" / \
        "sheets.example.json"
    if not example.is_file():
        pytest.skip("no example file in this checkout")
    payload = json.loads(example.read_text(encoding="utf-8"))
    for key, block in (payload.get("teams") or {}).items():
        value = str(block.get("spreadsheet_id", "")).lower()
        assert value in reg.PLACEHOLDERS, (
            f"team {key} in the EXAMPLE file holds something that is not a "
            f"placeholder; a real id must never be committed")


def test_a_whole_url_is_refused_with_the_fix_named(monkeypatch):
    configure(monkeypatch, {"teams": {"19": {
        "spreadsheet_id": f"https://docs.google.com/spreadsheets/d/{FAKE_A}/edit"}}})
    out = reg.load()["team19"]
    assert out.status == reg.INVALID
    assert "/d/" in out.reason


@pytest.mark.parametrize("bad", ["short", "x" * 200, "has spaces in it",
                                 "has/a/slash"])
def test_a_misshapen_id_is_refused(monkeypatch, bad):
    configure(monkeypatch, {"teams": {"19": {"spreadsheet_id": bad}}})
    assert reg.load()["team19"].status == reg.INVALID


def test_an_empty_id_is_not_configured_rather_than_invalid(monkeypatch):
    """Listed but blank is an unfinished edit, not a wrong value."""
    configure(monkeypatch, {"teams": {"19": {"spreadsheet_id": "  "}}})
    assert reg.load()["team19"].status == reg.NOT_CONFIGURED


def test_an_invalid_entry_is_never_usable(monkeypatch):
    configure(monkeypatch, {"teams": {"19": {"spreadsheet_id": "TODO"}}})
    assert reg.load()["team19"].usable is False


# --- provenance -------------------------------------------------------------

def test_team18_is_credited_to_code_not_reported_unconfigured():
    """Reporting the one working group as unconfigured would be a false
    negative, and 'configured in code' is a different fact from 'configured
    in a file nobody has written' - only one of them is a task."""
    out = reg.for_group("team18")
    assert out.status == reg.CONFIGURED
    assert out.origin == reg.FROM_CODE
    assert "ph_sheet.SHEET_ID" in out.reason


def test_a_configured_file_entry_beats_the_builtin(monkeypatch):
    """If someone writes an id for Team 18 they mean it to be used; silently
    preferring the constant would make that edit do nothing."""
    configure(monkeypatch, {"teams": {"18": {"spreadsheet_id": FAKE_A}}})
    out = reg.load()["team18"]
    assert out.sheet_id == FAKE_A
    assert out.origin == reg.FROM_CONFIG


def test_an_invalid_team18_entry_is_not_rescued_by_the_builtin(monkeypatch):
    """Falling back on a bad edit would hide the mistake."""
    configure(monkeypatch, {"teams": {"18": {"spreadsheet_id": "TODO"}}})
    assert reg.load()["team18"].status == reg.INVALID


def test_the_summary_separates_code_from_file_configuration():
    s = reg.summary()
    assert s["groups"] == 8
    assert s["configured"] == 1
    assert s["from_code"] == 1


# --- both key shapes --------------------------------------------------------

def test_a_ph_team_can_be_keyed_by_number(monkeypatch):
    """config/sheets.example.json keys them that way and predates the
    department groups."""
    configure(monkeypatch, {"teams": {"22": {"spreadsheet_id": FAKE_A}}})
    assert reg.load()["team22"].sheet_id == FAKE_A


def test_a_department_can_be_keyed_by_name(monkeypatch):
    """dm, ebay and ah have no team number at all."""
    configure(monkeypatch, {"groups": {"dm": {"spreadsheet_id": FAKE_A}}})
    assert reg.load()["dm"].sheet_id == FAKE_A


def test_a_bare_string_is_accepted_as_the_id(monkeypatch):
    configure(monkeypatch, {"groups": {"ebay": FAKE_A}})
    assert reg.load()["ebay"].sheet_id == FAKE_A


def test_a_default_worksheet_applies_where_a_group_names_none(monkeypatch):
    configure(monkeypatch, {"worksheet_name": "EOD Validation",
                            "groups": {"dm": {"spreadsheet_id": FAKE_A}}})
    assert reg.load()["dm"].worksheet == "EOD Validation"


def test_a_group_can_override_the_default_worksheet(monkeypatch):
    configure(monkeypatch, {"worksheet_name": "EOD Validation",
                            "groups": {"dm": {"spreadsheet_id": FAKE_A,
                                              "worksheet_name": "Sheet1"}}})
    assert reg.load()["dm"].worksheet == "Sheet1"


# --- robustness: a broken config must not break the site --------------------

def test_a_missing_file_explains_itself_and_names_the_template():
    out = reg.for_group("team19")
    assert "sheets.example.json" in out.reason


def test_unparseable_json_is_an_absence_not_a_crash(monkeypatch):
    monkeypatch.setenv("DEPARTMENT_EOD_SHEETS_JSON", "{not json")
    entries = reg.load()
    assert len(entries) == 8
    assert "not valid JSON" in entries["team19"].reason


@pytest.mark.parametrize("payload", ["[]", '"text"', "7", "null"])
def test_a_config_of_the_wrong_shape_configures_nothing(monkeypatch, payload):
    monkeypatch.setenv("DEPARTMENT_EOD_SHEETS_JSON", payload)
    entries = reg.load()
    assert [k for k, e in entries.items() if e.usable] == ["team18"]


def test_an_unknown_group_in_the_file_is_ignored(monkeypatch):
    """It must not become a ninth group or displace a real one."""
    configure(monkeypatch, {"groups": {"team99": {"spreadsheet_id": FAKE_A}}})
    assert set(reg.load()) == set(reg.GROUP_KEYS)


def test_an_unknown_group_name_resolves_to_not_configured():
    assert reg.for_group("nonsense").status == reg.NOT_CONFIGURED


def test_no_reason_text_contains_an_id(monkeypatch):
    """An id is an address, and a page that prints addresses invites poking.
    It belongs in the entry, not in prose rendered to a reader."""
    configure(monkeypatch, {"teams": {"19": {"spreadsheet_id": FAKE_A}}})
    for entry in reg.load().values():
        assert FAKE_A not in entry.reason
        assert ph_sheet.SHEET_ID not in entry.reason
