"""Writing a previous day's EOD into `15-00 EOD Validation`.

The tab keeps its name and now carries two kinds of row: the 15:00 My
Work deadline rows it always had, and the 17:45 register rows the next
morning's validation adds. The risk is not the mapping - it is losing
the five historical date blocks already on it, or writing a `Decision`
token that no conditional format colours, so one row reads as plain text
beside coloured neighbours.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for sub in ("04_Build", "automation"):
    if str(ROOT / sub) not in sys.path:
        sys.path.insert(0, str(ROOT / sub))

from collector import history_block as hb                # noqa: E402
from collector import three_source_report as tsr         # noqa: E402
import write_eod_to_1500_tab as w                        # noqa: E402


def _summary(**over) -> dict:
    base = {h: "" for h in tsr.EOD_SUMMARY_HEADERS}
    base.update({
        "Work Date": "2026-11-25", "Employee": "staff 356", "Staff ID": 356,
        "Assigned Actionable": 15, "Delivered": 15, "EOD Activities": 4,
        "EOD Submitted": "YES",
        "Submitted At": "2026-11-25 18:18:41.729751",
        "EOD Cutoff At": "2026-11-25T17:45:00+05:30", "Timeliness": "LATE",
        "Claimed Done": 4, "Verified Done": 0, "Pending / Blocked": 0,
        "Missing Proof": 4, "Excluded Not Employee Fault": 30,
        "Source Health": "OK", "Validated At": "2026-11-26T09:00:00+05:30",
        "Snapshot Basis": "RETROSPECTIVE_NOT_A_CHECKPOINT_SNAPSHOT",
        "Match State": "PARTIAL", "Match Result": "BP-479516: reported 2",
        "Result": "REVIEW", "Reason": "submitted 33 min late",
    })
    base.update(over)
    return base


# --- the 23-column mapping ------------------------------------------------

def test_the_row_is_exactly_the_tabs_width():
    assert len(w.row_from_summary(_summary())) == w.N_COLS == 23


def test_the_cutoff_column_carries_the_eod_cutoff_not_1500():
    """This is how a reader tells the two kinds of row apart."""
    r = w.row_from_summary(_summary())
    assert r[1] == "2026-11-25T17:45:00+05:30"
    assert "15:00" not in r[1]


def test_the_collected_column_is_when_the_validation_ran():
    r = w.row_from_summary(_summary())
    assert r[2].startswith("2026-11-26"), "validated the NEXT morning"
    assert r[0] == "2026-11-25", "about the PREVIOUS day"


def test_unmeasured_columns_are_empty_and_never_zero():
    """`0 Overdue` would be a measurement nobody took. This repository's
    first rule is that missing data is NOT VERIFIED, never zero."""
    r = w.row_from_summary(_summary())
    for i, name in ((8, "Overdue"), (13, "Partial"), (15, "Not done"),
                    (19, "Unresolved high-priority")):
        assert r[i] == "", f"{name} must be blank, not 0"


def test_evidence_checked_is_zero_because_it_is_measured_and_is_zero():
    """Unlike the blanks above, this one IS known: proof links are never
    fetched, so nothing is ever inspected."""
    assert w.row_from_summary(_summary())[11] == 0


def test_counts_come_straight_from_the_summary():
    r = w.row_from_summary(_summary())
    assert r[5] == 15 and r[6] == 15 and r[7] == 0
    assert r[9] == 4
    assert r[10] == 0
    assert r[12] == 0
    assert r[18] == 30


def test_evidence_provided_is_activities_minus_missing_proof():
    r = w.row_from_summary(_summary(**{"EOD Activities": 2,
                                       "Missing Proof": 0}))
    assert r[10] == 2


def test_the_reason_states_the_basis_first():
    r = w.row_from_summary(_summary())
    assert r[22].startswith("EOD 17:45 register basis")
    assert "LATE" in r[22]
    assert "RETROSPECTIVE_NOT_A_CHECKPOINT_SNAPSHOT" in r[22]


def test_a_name_is_used_when_one_is_known():
    """A placeholder stands in for the real name on purpose: CLAUDE.md
    forbids committing staff names, and the mapping does not care what
    the string is."""
    r = w.row_from_summary(_summary(), {356: "A PERSON"})
    assert r[3] == "A PERSON"


def test_the_staff_id_label_survives_when_no_name_is_known():
    """Names are fetched live and are a nicety; losing them must not
    lose the row."""
    assert w.row_from_summary(_summary(), {})[3] == "staff 356"


# --- the Decision vocabulary the tab already colours ---------------------

KNOWN = {"SOURCE_UNAVAILABLE", "NO_UPDATE_FOUND", "DONE_WITHOUT_PROOF",
         "LINK_PRESENT_NOT_INSPECTED", "REVIEW_NEEDED"}


def test_every_decision_token_is_one_the_tab_colours():
    """18 conditional formats on this tab key on an exact vocabulary.
    A token outside it reads as plain text beside coloured neighbours."""
    for acts in (0, 4):
        for proof in (0, acts):
            for verified in (0, 1):
                tok = w.decision(health="OK", activities=acts,
                                 verified=verified, missing_proof=proof)
                assert tok in KNOWN, f"acts={acts}: {tok}"
    assert w.decision(health="DOWN", activities=0, verified=0,
                      missing_proof=0) in KNOWN


def test_nothing_filed_reads_as_no_update_found():
    assert w.decision(health="OK", activities=0, verified=0,
                      missing_proof=0) == "NO_UPDATE_FOUND"


def test_claims_with_no_proof_at_all_read_as_done_without_proof():
    assert w.decision(health="OK", activities=4, verified=0,
                      missing_proof=4) == "DONE_WITHOUT_PROOF"


def test_some_proof_but_none_inspected_says_so():
    assert w.decision(health="OK", activities=2, verified=0,
                      missing_proof=0) == "LINK_PRESENT_NOT_INSPECTED"


def test_a_dead_source_outranks_everything():
    assert w.decision(health="SOURCE_UNAVAILABLE", activities=4, verified=0,
                      missing_proof=0) == "SOURCE_UNAVAILABLE"


# --- history preservation, which is the real risk ------------------------

def _block(date, n=5):
    return [[date, "", "p%d" % i] for i in range(n)]


def test_the_written_date_replaces_its_own_block_only():
    existing = _block("2026-11-24") + [[]] + _block("2026-11-20")
    merged = hb.merge(existing, _block("2026-11-25"), "2026-11-25")
    counts = {d: len(r) for d, r in hb.group_by_date(merged)}
    assert counts == {"2026-11-25": 5, "2026-11-24": 5, "2026-11-20": 5}


def test_a_rerun_corrects_rather_than_duplicates():
    existing = _block("2026-11-25", 5) + [[]] + _block("2026-11-24")
    merged = hb.merge(existing, _block("2026-11-25", 5), "2026-11-25")
    counts = {d: len(r) for d, r in hb.group_by_date(merged)}
    assert counts["2026-11-25"] == 5, "not 10"
    assert counts["2026-11-24"] == 5


def test_the_newest_date_is_first():
    existing = _block("2026-11-24") + [[]] + _block("2026-11-17")
    merged = hb.merge(existing, _block("2026-11-25"), "2026-11-25")
    assert hb.dates_on(merged)[0] == "2026-11-25"


def test_the_census_helper_counts_rows_per_date():
    rows = _block("2026-11-25", 5) + [[]] + _block("2026-11-24", 3)
    assert w.census(rows) == {"2026-11-25": 5, "2026-11-24": 3}


def test_only_columns_a_to_w_are_written():
    """The tab is 40 columns wide; nothing to the right of W is ours."""
    src = (ROOT / "automation" / "write_eod_to_1500_tab.py").read_text(
        encoding="utf-8")
    assert 'f"A{R_DATA}:W{last}"' in src


# --- the 09:00 launcher's third step -------------------------------------

LAUNCHER = ROOT / "automation" / "run_daily_0900_validation.cmd"


def test_the_launcher_also_writes_the_1500_tab():
    src = LAUNCHER.read_text(encoding="utf-8")
    assert "write_eod_to_1500_tab.py" in src
    assert "--live" in src


def test_it_is_skipped_when_the_collection_failed():
    """Its rows are derived from A's read. A block built from a failed
    read would put a confident row on the tab a lead reads."""
    src = LAUNCHER.read_text(encoding="utf-8")
    assert 'if "%RC_A%"=="0" (' in src
    assert "A2 SKIPPED" in src


def test_the_launcher_uses_delayed_expansion_for_block_exit_codes():
    """%ERRORLEVEL% inside a parenthesised block expands at PARSE time,
    so it would record the code from before the block ever ran."""
    src = LAUNCHER.read_text(encoding="utf-8")
    assert "setlocal EnableDelayedExpansion" in src
    assert "set \"RC_A2=!ERRORLEVEL!\"" in src


def test_the_first_failure_wins_and_is_never_masked():
    src = LAUNCHER.read_text(encoding="utf-8")
    assert 'if "%RC_B%"=="0" if "%RC_A%"=="0" set "RC=!RC_A2!"' in src
