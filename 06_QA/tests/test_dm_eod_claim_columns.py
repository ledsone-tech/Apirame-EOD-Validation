"""The DM Dashboard columns on `15-00 EOD Validation`, and the one matcher.

All fixtures are synthetic - CLAUDE.md forbids committing staff names or
employee content. `MEMBER_X` stands in for a person throughout.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import dm_eod_match as dmm                   # noqa: E402
from collector import dm_workbook as dw                     # noqa: E402

import run_dm_checkpoint as rc                              # noqa: E402

MEMBER_X = "MEMBER_X"


# --------------------------------------------------------------------------
# the header contract - one copy, never reordered
# --------------------------------------------------------------------------

def test_the_team18_columns_keep_their_published_order():
    """A shifted column writes correct cells into wrong meanings.

    Rows were already published against this order, so reordering or
    inserting would silently change what an existing row says.
    """
    assert dw.EOD_HEADERS_TEAM18 == (
        "Work Date", "Cutoff At", "Collected At", "Employee", "Staff ID",
        "Tasks in scope", "On Employee Sheet", "Not On Sheet", "Overdue",
        "Claimed done", "Evidence provided", "Evidence checked",
        "Verified completed", "Partial", "Blocked", "Not done", "No update",
        "Source unavailable", "System closed",
        "Unresolved high-priority (feed band)", "Feed", "Decision", "Reason",
    )


def test_the_dm_columns_are_appended_never_inserted():
    assert dw.EOD_HEADERS[:23] == dw.EOD_HEADERS_TEAM18
    assert dw.EOD_HEADERS[23:] == dw.EOD_HEADERS_DM_DASHBOARD
    assert len(dw.EOD_HEADERS) == 32


def test_the_writer_shares_one_header_contract_with_the_workbook():
    """Two writers, one shape. A second literal list would drift."""
    import write_dm_eod_row as wr

    assert wr.EXPECTED_HEADERS == list(dw.EOD_HEADERS)


# --------------------------------------------------------------------------
# a source that did not answer is never a zero
# --------------------------------------------------------------------------

def test_an_unavailable_dashboard_never_reports_zero_activities():
    """The whole point. A zero here says 'this person filed nothing',
    which would be a finding about them made out of a database outage."""
    cells = rc._eod_claim_cells(51, {}, "SOURCE_UNAVAILABLE", [])
    assert len(cells) == len(dw.EOD_HEADERS_DM_DASHBOARD)
    assert cells[-1] == "SOURCE_UNAVAILABLE"
    assert all(c == "NOT VERIFIED" for c in cells[:-1])
    assert 0 not in cells


def test_an_unresolved_identity_is_reported_not_guessed():
    """Source answered, but this person matched no Dashboard member."""
    cells = rc._eod_claim_cells(51, {99: None}, "OK", [])
    assert cells[-1] == "IDENTITY_UNRESOLVED"
    assert all(c == "NOT VERIFIED" for c in cells[:-1])


def test_identity_resolved_but_nothing_filed_is_not_submitted():
    """A missing KEY and a None VALUE mean different things.

    None means: identity resolved, source answered, no report for the date.
    That is a real NOT_SUBMITTED, not an unresolved identity.
    """
    cells = rc._eod_claim_cells(51, {51: None}, "OK",
                               [(1, "task"), (2, "task")])
    assert cells[0] == "NOT_SUBMITTED"
    assert cells[2] == 0                      # EOD activities
    assert cells[6] == 2                      # both assigned stay unmatched
    assert cells[-1] == "no report for this work date"


# --------------------------------------------------------------------------
# the matcher: identifiers only, never wording
# --------------------------------------------------------------------------

def test_a_shared_identifier_matches():
    r = dmm.match([(1, "Publish ABC12345 on Shopify")],
                  ["Updated ABC12345 meta description"])
    assert r.matched == 1
    assert r.unmatched_assigned == 0
    assert r.pairs == [(1, "ABC12345")]


def test_similar_wording_alone_never_matches():
    """The rule that stops manufactured completions.

    Both sides say 'updated the meta description'. Nothing ties them to the
    same page, so this must NOT be a match.
    """
    r = dmm.match([(1, "Update the meta description")],
                  ["Updated the meta description"])
    assert r.matched == 0
    assert r.unmatched_assigned == 1
    assert r.unmatched_eod == 1


def test_an_all_letter_token_is_not_an_identifier():
    """`SHOPIFY` is the SKU shape but is a platform, not a product."""
    assert dmm.sku_tokens("Publish on SHOPIFY") == set()
    assert dmm.sku_tokens("URGENT STEADY work") == set()


def test_an_identifier_must_carry_a_digit():
    assert dmm.sku_tokens("ABCDEFGH") == set()
    assert dmm.sku_tokens("ABCDEF12") == {"ABCDEF12"}


def test_a_bundle_identifier_survives():
    assert dmm.sku_tokens("ship ABC12345+XY99") == {"ABC12345+XY99"}


def test_matching_is_case_insensitive():
    r = dmm.match([(1, "Publish ABC12345")], ["done abc12345"])
    assert r.matched == 1


def test_no_identifiers_anywhere_is_distinguished_from_found_nothing():
    """'The comparison could not run' is not 'it ran and found nothing'."""
    silent = dmm.match([(1, "write the copy")], ["wrote some copy"])
    assert silent.no_identifiers is True

    ran = dmm.match([(1, "Publish ABC12345")], ["did QR77777"])
    assert ran.no_identifiers is False
    assert ran.matched == 0


def test_the_report_body_counts_for_the_assigned_side():
    """An identifier is often named in the prose or the evidence list
    rather than inside a task row, so the whole body is searched."""
    r = dmm.match([(1, "Publish ABC12345")],
                  ["generic activity with no id"],
                  report_blob="## Evidence\n- https://x/p/ABC12345")
    assert r.matched == 1


def test_an_empty_report_leaves_every_assigned_task_unmatched():
    r = dmm.match([(1, "Publish ABC12345"), (2, "Publish QR77777")], [])
    assert r.matched == 0
    assert r.unmatched_assigned == 2
    assert r.unmatched_eod == 0


def test_the_matcher_mutates_nothing():
    assigned = [(1, "Publish ABC12345")]
    activities = ["Updated ABC12345"]
    dmm.match(assigned, activities)
    assert assigned == [(1, "Publish ABC12345")]
    assert activities == ["Updated ABC12345"]
