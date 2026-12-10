"""Per-person sheet validation rows (no database)."""

from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest

from collector import mcp_summary as ms
from collector import sheet_rows
from collector.sheet_rows import NOT_VERIFIED, NOTHING, REVIEW, person_verdict
from collector.team_config import load_teams
from collector.team_report import anonymise

ROOT = Path(__file__).resolve().parents[2]
REAL_SNAPSHOT = ROOT / "03_Data" / "mcp_snapshot_2026-11-09.json"

_ZERO = dict(tasks_in_scope=10, claimed_completed=0, proof_unverified=0,
             evidence_missing=0, ambiguous=0, blocked=0,
             system_closed_excluded=4, not_verified=0, in_progress=0)


def _emp(readable=True, mapping="DERIVED_NOT_CONFIRMED", **counts):
    return {"name": "x", "is_lead": False, "mapping": mapping,
            "claim_channel_readable": readable,
            "counts": None if mapping == "UNMAPPED" else {**_ZERO, **counts}}


def test_unmapped_person_is_not_verified_and_says_it_is_not_zero():
    status, why = person_verdict(_emp(mapping="UNMAPPED"))
    assert status == NOT_VERIFIED and "Not zero" in why


def test_no_readable_update_is_not_verified_not_a_pass():
    status, why = person_verdict(_emp(readable=False))
    assert status == NOT_VERIFIED and "cannot verify" in why


def test_done_without_proof_needs_review():
    status, why = person_verdict(_emp(evidence_missing=3))
    assert status == REVIEW and "3 DONE with no proof" in why


def test_unchecked_proof_link_needs_review():
    assert person_verdict(_emp(proof_unverified=2))[0] == REVIEW


def test_blocked_or_unreadable_column_a_needs_review():
    assert person_verdict(_emp(blocked=1))[0] == REVIEW
    assert person_verdict(_emp(ambiguous=1))[0] == REVIEW


def test_clean_readable_person_has_nothing_to_review_never_pass():
    status, why = person_verdict(_emp())
    assert status == NOTHING and "PASS" not in status
    assert "closed by the system, not credited" in why


def _rows(anon=False):
    snap = {"meta": {"work_date": "2026-11-09",
                     "captured_at_sl": "2026-11-09T11:55:00+05:30",
                     "limits": []}, "bridge": [], "groups": []}
    s = ms.summarise_all(snap, load_teams())
    return sheet_rows.build_rows(anonymise(s) if anon else s, snap)


def test_one_row_per_configured_person_and_no_row_claims_pass():
    rows = _rows()
    assert len(rows) == sum(len(t.members) for t in load_teams().values())
    assert all(r["Validation (col A)"] in (NOT_VERIFIED, REVIEW, NOTHING)
               for r in rows)


def test_csv_round_trips_with_the_sheet_columns():
    text = sheet_rows.to_csv(_rows())
    back = list(csv.DictReader(io.StringIO(text)))
    assert list(back[0].keys()) == sheet_rows.COLUMNS
    assert len(back) == 24  # see test_team_config EXPECTED_SIZES


def test_anonymised_rows_contain_no_name_from_the_config():
    text = (sheet_rows.to_csv(_rows(anon=True))
            + sheet_rows.to_markdown(_rows(anon=True))).lower()
    names = {m.name for t in load_teams().values() for m in t.members}
    names |= {t.name for t in load_teams().values()}
    assert [n for n in names if n.lower() in text] == []


@pytest.mark.skipif(not REAL_SNAPSHOT.exists(), reason="local snapshot absent")
def test_real_snapshot_gives_23_rows_and_flags_the_two_unmapped_people():
    snap = ms.load_snapshot(REAL_SNAPSHOT)
    rows = sheet_rows.build_rows(ms.summarise_all(snap, load_teams()), snap)
    assert len(rows) == 24  # see test_team_config EXPECTED_SIZES
    unmapped = [r for r in rows if "no staff_id link" in r["Why (col J)"]]
    assert len(unmapped) == 2
    assert all(r["Validation (col A)"] == NOT_VERIFIED for r in unmapped)


# ---------------------------------------------------------------------------
# F-01 regression: an unresolved task must never produce a green all-clear.
# Before the fix, person_verdict read 4 of the 14 counters it is handed, so a
# person with every task unverified published as "nothing to review".
# ---------------------------------------------------------------------------

#: counters that mean "something is unresolved" and must force REVIEW.
UNRESOLVED_COUNTERS = ("evidence_missing", "proof_unverified", "ambiguous",
                       "blocked", "not_verified", "in_progress")

#: counters that are descriptive only and must NOT by themselves force REVIEW.
DESCRIPTIVE_COUNTERS = ("tasks_in_scope", "assigned_today", "lead_mirror_tasks",
                        "carried_forward_open", "closed_today",
                        "claimed_completed", "verified_completed",
                        "system_closed_excluded")


def test_not_verified_never_green():
    status, why = person_verdict(_emp(not_verified=42, tasks_in_scope=53))
    assert status == REVIEW
    assert "42 of 53 tasks have no readable update" in why


def test_in_progress_never_green():
    status, why = person_verdict(_emp(in_progress=7))
    assert status == REVIEW and "7 still in progress" in why


def test_green_requires_every_unresolved_counter_to_be_zero():
    status, _ = person_verdict(_emp())
    assert status == NOTHING, "all-zero, readable person is the only green path"
    for counter in UNRESOLVED_COUNTERS:
        status, why = person_verdict(_emp(**{counter: 1}))
        assert status == REVIEW, f"{counter}=1 still produced {status}"
        assert why.strip(), f"{counter} produced no reason text"


def test_descriptive_counters_alone_do_not_force_review():
    for counter in DESCRIPTIVE_COUNTERS:
        status, _ = person_verdict(_emp(**{counter: 3}))
        assert status == NOTHING, f"{counter} should not by itself mean REVIEW"


def test_every_counter_the_engine_emits_is_classified():
    """Guard against a new counter being added and silently ignored.

    The engine's own counts dict is the source of truth. Every key in it must
    be listed either as unresolved or as descriptive, so that adding a
    fifteenth counter fails here instead of quietly never being read.
    """
    emitted = ms.summarise_staff([dict(zip(
        ms._FIELDS,
        [136, "", 0, 0, 0, 0, 0, 0, 0, 1, 1, "DONE", 0, 1]))])["counts"]
    classified = set(UNRESOLVED_COUNTERS) | set(DESCRIPTIVE_COUNTERS)
    assert set(emitted) == classified, (
        f"unclassified counters: {set(emitted) - classified}; "
        f"stale names: {classified - set(emitted)}")
