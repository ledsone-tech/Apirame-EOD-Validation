"""`ph_report.build` must judge each team against its own roster.

Three failures, all invisible until a second team is configured
---------------------------------------------------------------
`build` compared every row against Team 18's module-level `ROSTER`:

1. **A crash.** `int(staff_id)` was called on the raw cell. Thuwaraga's
   sheet holds `NOT_VERIFIABLE` and Jasmini's holds `NO ID` in
   `Canonical Staff ID` - sentinels those sheets write on purpose - and
   each raised `ValueError: invalid literal for int()` straight out of
   the view. Two of the five teams' pages were a 500.

2. **An empty page.** Renuha's and Jubista's staff ids are real numbers
   but not Team 18's, so every row was filtered out and the page showed
   nothing, with no error and no explanation. Read as "this team filed
   nothing", which is the one reading this project forbids.

3. **A colleague's name on the wrong team's page.** `roster_absent` was
   built from Team 18's `(id, name)` pairs, so Thuwaraga's page would
   have named Utharsika, Arudchelvi, Abinayaa, Jathisha and Yathushan as
   absent from the Sheet's record.

Only Team 18 has approved ids. `config/teams.json` says so itself:
"expected_staff_ids are only known for team 18 ... For the other teams
they are null until checked against staging_ai". So an empty roster must
mean **do not filter, and say so** - never "filter everything out", and
never a roster invented to fill the gap.
"""

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "04_Build"))

from department_eod import ph_report                      # noqa: E402

SUMMARY_HEADER = ["Employee Key", "Canonical Staff ID",
                  "Employee Name", "Work Date"]
DATE = "2026-12-09"


from department_eod import ph_sheet                        # noqa: E402


def summary(rows):
    return ph_sheet.Reading(
        ph_sheet.FRESH,
        tabs={"EOD Summary": [SUMMARY_HEADER] + rows},
        read_at=0.0, title="a team workbook")


def row(staff_id, name):
    return [f"{DATE}:{staff_id}", staff_id, name, DATE]


# --- 1. a non-numeric staff id is not a crash -------------------------------

@pytest.mark.parametrize("sentinel", ["NOT_VERIFIABLE", "NO ID", "n/a",
                                      "TBC", "-", "unknown"])
def test_a_non_numeric_staff_id_does_not_raise(sentinel):
    """The two real ones are NOT_VERIFIABLE and NO ID."""
    report = ph_report.build(summary([row(sentinel, "Somebody")]),
                             roster=((85, "Arudchelvi"),))
    assert report is not None


@pytest.mark.parametrize("sentinel", ["NOT_VERIFIABLE", "NO ID"])
def test_a_sentinel_id_is_not_on_an_approved_roster(sentinel):
    assert ph_report._on_roster(sentinel, (85, 122)) is False


def test_a_numeric_id_on_the_roster_is_kept():
    assert ph_report._on_roster("85", (85, 122)) is True
    assert ph_report._on_roster("85.0", (85, 122)) is True


def test_a_numeric_id_off_the_roster_is_dropped():
    assert ph_report._on_roster("999", (85, 122)) is False


def test_a_blank_id_is_kept_as_it_always_was():
    assert ph_report._on_roster("", (85, 122)) is True


# --- 2. an empty roster shows the rows rather than hiding them -------------

def test_an_empty_roster_keeps_every_row():
    assert ph_report._on_roster("999", ()) is True


def test_a_team_without_approved_ids_still_sees_its_people():
    rows = [row("401", "Renuha"), row("402", "Shanthini"),
            row("403", "Tharshana")]
    report = ph_report.build(summary(rows), roster=())
    assert len(report.rows) == 3, (
        "an unestablished roster must not empty the page")
    assert sorted(r.name for r in report.rows) == ["Renuha", "Shanthini",
                                                   "Tharshana"]


def test_an_unfiltered_report_says_it_was_not_filtered():
    report = ph_report.build(summary([row("401", "Renuha")]), roster=())
    assert report.roster_filtered is False
    joined = " ".join(report.notes)
    assert "not established" in joined
    assert "staging_ai" in joined, (
        "the note must name why the ids are unknown, not just that they are")


def test_a_filtered_report_says_it_was_filtered():
    report = ph_report.build(summary([row("85", "Arudchelvi")]),
                             roster=((85, "Arudchelvi"),))
    assert report.roster_filtered is True
    assert "not established" not in " ".join(report.notes)


def test_a_known_roster_still_drops_a_stranger():
    rows = [row("85", "Arudchelvi"), row("999", "Not on this team")]
    report = ph_report.build(summary(rows), roster=((85, "Arudchelvi"),))
    assert [r.name for r in report.rows] == ["Arudchelvi"]


# --- 3. nobody is reported absent from another team's roster ---------------

def test_no_name_from_another_roster_appears_on_the_page():
    """The leak: Team 18's five named absent on Thuwaraga's page."""
    report = ph_report.build(summary([row("401", "Renuha")]), roster=())
    assert report.roster_absent == ()
    joined = " ".join(report.notes) + " ".join(
        r.name for r in report.rows)
    for name in ("Arudchelvi", "Abinayaa", "Utharsika", "Jathisha",
                 "Yathushan"):
        assert name not in joined, f"{name} leaked onto another team's page"


def test_absent_is_counted_against_the_given_roster():
    roster = ((85, "Arudchelvi"), (122, "Abinayaa"))
    report = ph_report.build(summary([row("85", "Arudchelvi")]),
                             roster=roster)
    assert [n for _, n in report.roster_absent] == ["Abinayaa"]
    assert "1 of 2 people" in " ".join(report.notes)


# --- roster_for: Team 18 pinned, the rest honest ---------------------------

class FakeMember:
    def __init__(self, staff_id, name):
        self.staff_id, self.name = staff_id, name


class FakeTeam:
    def __init__(self, team_id, members):
        self.team_id, self.members = team_id, tuple(members)


def test_team_eighteen_uses_its_pinned_roster():
    assert ph_report.roster_for(FakeTeam(18, [])) == ph_report.ROSTER


def test_a_team_with_every_id_known_gets_a_roster():
    team = FakeTeam(20, [FakeMember("401", "Renuha"),
                         FakeMember("402", "Shanthini")])
    assert ph_report.roster_for(team) == ((401, "Renuha"), (402, "Shanthini"))


def test_a_team_with_one_id_missing_gets_no_roster_at_all():
    """All or nothing: a partial roster hides the colleague it omits."""
    team = FakeTeam(20, [FakeMember("401", "Renuha"),
                         FakeMember("", "Shanthini")])
    assert ph_report.roster_for(team) == ()


def test_a_team_with_no_ids_gets_no_roster():
    team = FakeTeam(23, [FakeMember("", "Jasmini"), FakeMember("", "Dilani")])
    assert ph_report.roster_for(team) == ()


def test_an_empty_team_gets_no_roster():
    assert ph_report.roster_for(FakeTeam(22, [])) == ()


# --- the real config is what it claims to be ------------------------------

def test_only_team_eighteen_has_approved_staff_ids():
    """If this changes, the note on the other teams' pages must change too."""
    from department_eod import ph_teams
    ph_teams.all_teams.cache_clear()
    try:
        known = {t.team_id: bool(t.expected_staff_ids)
                 for t in ph_teams.all_teams()}
    finally:
        ph_teams.all_teams.cache_clear()
    assert known.get(18) is True, "Team 18's ids are approved and pinned"
    for team_id in (19, 20, 22, 23):
        assert known.get(team_id) is False, (
            f"team {team_id} now has expected_staff_ids; if they were "
            f"checked against staging_ai, give them to ph_report and drop "
            f"the 'not established' note for that team")
