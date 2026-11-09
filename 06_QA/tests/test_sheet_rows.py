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
             system_closed_excluded=4)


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
    assert len(back) == 23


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
    assert len(rows) == 23
    unmapped = [r for r in rows if "no staff_id link" in r["Why (col J)"]]
    assert len(unmapped) == 2
    assert all(r["Validation (col A)"] == NOT_VERIFIED for r in unmapped)
