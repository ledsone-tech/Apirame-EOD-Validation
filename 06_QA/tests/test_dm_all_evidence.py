"""ALL submitted EOD evidence reaches the sheet, not only the URLs.

The defect this file pins
-------------------------
`parse_evidence` is a URL scanner. Everything else an employee submits as
proof was read, classified as "not a URL", and dropped on the floor.
Measured against every row of `eod.daily_reports` on 2026-11-26: 384 of
the 2,874 evidence lines on the pilot dates carry a URL and 2,490 do not -
**87% of submitted evidence was being discarded**.

The loss is not evenly spread, which is what makes it serious. Eight of
the sixteen DM members submit **no URLs at all**: their evidence is
Shopify product ids, Merchant Center ids, variant ids, campaign names and
measured figures. For those people `dashboard_rows` wrote
`NO_EVIDENCE_SUBMITTED` and `Evidence Matches Task = NO_EVIDENCE`.

That is a statement about our parser printed as a finding about a person -
the exact failure `collector.dm_eod_match`'s own docstring warns about:
"A caller that prints `25 unmatched` in that case makes a source
limitation look like a person's failure."

What is asserted here
---------------------
* Nothing a URL scanner used to find is lost (strict superset).
* Non-URL evidence is captured, kept verbatim, and reaches the tab.
* A person who submits ids but no links is NOT reported as having
  submitted nothing, and the match cell says NOT_COMPARABLE rather than
  NO_EVIDENCE.
* A kind is a reading aid and never a verdict: IDENTIFIER never claims
  the identifier was resolved.

Every test here is offline. The live-source measurements quoted above
were taken read-only and are recorded in the commit message.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import dm_dashboard_eod as dd       # noqa: E402
from collector import dm_task_report as tr         # noqa: E402
from collector import dm_workbook as dw            # noqa: E402


# A report in the shape the DM team actually files: an `## Evidence`
# section holding ids and campaign data, and not one link.
IDS_ONLY = """## EOD - 2026-11-25

| # | Task | Time | Tier |
| 1 | Product feed optimisation | 3h 00m | C | Operational Necessity |

## Evidence
- Campaign: PMax UK | Theekshy | Shoptimised | THEE_GEMS | ORDERS>1 | MCV
- Campaign data (9-22 Nov 2026): Cost £287.85, ROAS 2.25, Conversions 19.71
- Shopify product IDs (no sales in 90 days):
- 7617797685498
- 7659907776762
- Note: add variant IDs to my campaign and apply custom label
"""

LINKS_ONLY = """## EOD - 2026-11-25

## Evidence
- https://ledsone.co.uk/products/black-wall-light-fitting-metal
- https://ledsone.co.uk/products/vintage-modern-indoor-wall-sconce
"""


# --------------------------------------------------------------------------
# the parser keeps everything
# --------------------------------------------------------------------------

def test_non_url_evidence_is_captured_at_all():
    """The whole point: a report with no links still has evidence."""
    items = dd.parse_all_evidence(IDS_ONLY)
    assert items, "a report full of product ids yielded no evidence"
    assert not dd.parse_evidence(IDS_ONLY), (
        "fixture is wrong - it must contain no URLs for this to prove "
        "anything")


def test_every_line_is_kept_exactly_as_written():
    items = dd.parse_all_evidence(IDS_ONLY)
    texts = [i.text for i in items]
    assert "7617797685498" in texts
    assert any(t.startswith("Campaign: PMax UK") for t in texts)
    assert any(t.startswith("Note: add variant IDs") for t in texts)


def test_the_order_the_employee_wrote_them_in_survives():
    items = dd.parse_all_evidence(IDS_ONLY)
    assert [i.index for i in items] == list(range(1, len(items) + 1))
    assert items[0].text.startswith("Campaign: PMax UK")


def test_store_identifiers_are_found_but_never_claimed_resolved():
    items = dd.parse_all_evidence(IDS_ONLY)
    ids = [x for i in items for x in i.identifiers]
    assert "7617797685498" in ids and "7659907776762" in ids
    # The kind is a reading aid. Nothing in the module may assert that an
    # identifier was looked up - that lives in `collector.dm_evidence`.
    summary = tr._evidence_summary_cell(items)
    assert "NOT resolved" in summary, summary


def test_a_link_line_is_classified_as_a_link_not_an_identifier():
    """A Google Ads URL carries a 16-digit productId. Order matters."""
    ads = ("- https://ads.google.com/aw/products/view?campaignId=23714290257"
           "&productId=4715461688737818640")
    item = dd.parse_all_evidence("## Evidence\n" + ads)[0]
    assert item.kind == dd.EV_LINK
    assert item.identifiers == (), (
        "digits inside a URL were mistaken for a typed product id")


def test_every_url_on_a_line_is_kept_not_just_the_first():
    """Three measured reports write several links on one line."""
    line = ("**Evidence:** [A](https://ledsone.us/products/a), "
            "[B](https://ledsone.us/products/b)")
    item = dd.parse_all_evidence("## Evidence\n" + line)[0]
    assert len(item.urls) >= 2, item.urls


def test_the_activity_table_is_not_copied_into_the_evidence():
    """Task rows are the activity list; the tab has a column for them."""
    items = dd.parse_all_evidence(IDS_ONLY)
    assert not any("Operational Necessity" in i.text for i in items)


def test_a_table_row_that_carries_a_link_is_still_kept():
    """Twelve measured reports lay their evidence out in a table."""
    doc = ("## Work completed\n"
           "| Page | Link |\n"
           "| Wall light | https://ledsone.co.uk/products/wall-light |\n")
    urls = [u for i in dd.parse_all_evidence(doc) for u in i.urls]
    assert urls, "skipping every table row lost real evidence links"


def test_evidence_outside_an_evidence_section_is_still_found():
    """Only 69 of 2,154 reports have a `## Evidence` section at all."""
    doc = ("## Work completed\n"
           "- Updated https://ledsone.co.uk/products/x\n"
           "- Product IDs: 7982361051386\n")
    items = dd.parse_all_evidence(doc)
    assert len(items) == 2
    assert all(not i.declared for i in items), (
        "lines outside `## Evidence` must not be marked as declared")


def test_a_declared_evidence_section_marks_its_lines():
    items = dd.parse_all_evidence(IDS_ONLY)
    assert all(i.declared for i in items)
    assert all(i.section == "evidence" for i in items)


def test_reflective_prose_is_not_filed_as_evidence():
    """`## Lessons learned` is commentary. Padding the evidence cell with
    it would bury the ids a lead actually has to check."""
    doc = ("## Lessons learned\n"
           "- Engagement without meaningful conversions.\n"
           "- Next time I will start the audit earlier.\n")
    assert dd.parse_all_evidence(doc) == []


def test_a_measurement_needs_an_actual_number():
    assert dd.classify_evidence_line("High-spend, weak-ROAS products.") \
        == dd.EV_NOTE
    assert dd.classify_evidence_line("Cost £287.85, ROAS 2.25") \
        == dd.EV_METRIC


# --------------------------------------------------------------------------
# it reaches the sheet, and says the honest thing
# --------------------------------------------------------------------------

def _day(**kw):
    base = dict(work_date="2026-11-25", employee="MEMBER_X", staff_id=51,
                eod_submitted="YES", eod_submitted_at="2026-11-25T17:47:23")
    base.update(kw)
    return tr.EmployeeDay(**base)


def test_the_tab_has_a_column_for_all_evidence():
    assert "All Evidence Submitted" in dw.DASHBOARD_HEADERS
    assert "Evidence Summary" in dw.DASHBOARD_HEADERS
    assert dw.spec(dw.DASHBOARD_TAB).headers == dw.DASHBOARD_HEADERS


#: The published `dm_dashboard` contract, exactly as it must appear on
#: the live tab. Eleven columns since 2026-11-27: `Evidence URLs`
#: folded into `All Evidence Submitted`, and `Evidence Matches Task`
#: and `Resolves To` taken off at the lead's request - both answered
#: a question about our own link check and both now say it in
#: `Reason` instead.
PUBLISHED_HEADERS = (
    "Work Date", "Employee", "Staff ID", "EOD Submitted",
    "Submitted At", "Activities Reported", "Reported Work",
    "All Evidence Submitted", "Evidence Check", "Reason",
    "Evidence Summary",
)


def test_the_published_header_contract_is_what_the_code_builds():
    """Changing this tuple changes a sheet a lead reads.

    The DM writer writes the DATA block and never the header row, so a
    column added, removed or moved in `DASHBOARD_HEADERS` does NOT
    move on the live tab. The rows change width, the headings stay as
    they were, and the read-back still passes - it checks that the
    cells sent came back, not that they came back under the right
    names.

    That is not hypothetical. On 2026-11-27 two columns were inserted
    mid-table, 16 rows went onto the live tab 14 wide against a
    12-wide heading row, the read-back passed, and the sheet showed
    `Evidence Check` above a cell holding an evidence summary.

    So: if this test fails, the live header row needs migrating too -
    `automation/migrate_dm_dashboard_headers.py --reshape --live` -
    and the data rewriting after it. Update the tuple only together
    with that.
    """
    assert tuple(dw.DASHBOARD_HEADERS) == PUBLISHED_HEADERS


def test_links_and_other_proof_share_ONE_column():
    """The lead's requirement: evidence is one column, not two.

    A link is not a separate kind of proof needing its own cell - it
    is one of the kinds, and the `[LINK]` tag says so on its own line.
    Two columns meant reading one person's proof in two places and
    working out which links the second cell repeated.
    """
    assert "Evidence URLs" not in dw.DASHBOARD_HEADERS
    evidence_cols = [h for h in dw.DASHBOARD_HEADERS
                     if "Evidence" in h and h not in (
                         "Evidence Check", "Evidence Summary")]
    assert evidence_cols == ["All Evidence Submitted"], evidence_cols


def test_the_one_column_carries_the_links_too():
    """Dropping the URL column must not drop the URLs."""
    items = dd.parse_all_evidence(LINKS_ONLY)
    rows = tr.dashboard_rows(dw.DASHBOARD_HEADERS,
                             [_day(evidence_urls=[e.url for e in
                                                  dd.parse_evidence(
                                                      LINKS_ONLY)],
                                   evidence_items=items)])
    cell = dict(zip(dw.DASHBOARD_HEADERS, rows[0]))
    body = cell["All Evidence Submitted"]
    assert body.count("http") >= 2, body
    assert "[LINK]" in body


def test_an_id_only_submission_is_not_reported_as_no_evidence():
    """The defect, stated as a row: she submitted five evidence lines."""
    items = dd.parse_all_evidence(IDS_ONLY)
    rows = tr.dashboard_rows(dw.DASHBOARD_HEADERS,
                             [_day(evidence_items=items)])
    cell = dict(zip(dw.DASHBOARD_HEADERS, rows[0]))
    assert cell["Evidence Check"] != tr.NO_EVIDENCE_SUBMITTED
    assert cell["All Evidence Submitted"], "the evidence cell was empty"
    assert "7617797685498" in cell["All Evidence Submitted"]
    assert cell["Evidence Summary"].startswith("%d item(s)" % len(items))


def test_no_link_to_match_on_is_stated_as_a_limit_not_a_failure():
    """The column went; the finding did not.

    `Evidence Matches Task` used to carry NOT_COMPARABLE here. With
    that column off the tab the same thing must still be said in
    `Reason`, and it must still read as a limit of OUR link check
    rather than as a finding about the employee.
    """
    items = dd.parse_all_evidence(IDS_ONLY)
    acts = [tr.ActivityFacts(index=1, description="Product feed work",
                             duration="3h 00m", tier="C")]
    rows = tr.dashboard_rows(dw.DASHBOARD_HEADERS,
                             [_day(activities=acts, evidence_items=items)])
    cell = dict(zip(dw.DASHBOARD_HEADERS, rows[0]))
    reason = cell["Reason"]
    assert "not a finding about this employee" in reason, reason
    assert "%d evidence item(s)" % len(items) in reason, reason
    assert cell["Evidence Check"] != tr.NO_EVIDENCE_SUBMITTED


def test_a_genuinely_empty_submission_still_says_no_evidence():
    """The fix must not make every row look like evidence was provided."""
    rows = tr.dashboard_rows(dw.DASHBOARD_HEADERS, [_day()])
    cell = dict(zip(dw.DASHBOARD_HEADERS, rows[0]))
    assert cell["Evidence Check"] == tr.NO_EVIDENCE_SUBMITTED
    assert cell["All Evidence Submitted"] == ""
    assert cell["Evidence Summary"] == ""


def test_the_link_path_is_unchanged_for_a_links_only_report():
    """Nothing about the existing URL behaviour may regress."""
    urls = [e.url for e in dd.parse_evidence(LINKS_ONLY)]
    items = dd.parse_all_evidence(LINKS_ONLY)
    rows = tr.dashboard_rows(dw.DASHBOARD_HEADERS,
                             [_day(evidence_urls=urls,
                                   evidence_items=items)])
    cell = dict(zip(dw.DASHBOARD_HEADERS, rows[0]))
    assert cell["All Evidence Submitted"].count("http") >= 2
    assert cell["Evidence Check"] == tr.EVIDENCE_SUBMITTED


def test_an_unreadable_source_still_outranks_everything():
    """A source we could not read must never be reported as evidence."""
    rows = tr.dashboard_rows(
        dw.DASHBOARD_HEADERS,
        [_day(eod_submitted=tr.SOURCE_UNAVAILABLE,
              evidence_items=dd.parse_all_evidence(IDS_ONLY))])
    cell = dict(zip(dw.DASHBOARD_HEADERS, rows[0]))
    assert cell["Evidence Check"] == tr.SOURCE_UNAVAILABLE_EVIDENCE


def test_a_huge_submission_is_capped_and_says_so():
    """One measured report carries 423 evidence lines. A silently cut
    cell would read as the whole submission."""
    big = ["## Evidence"] + ["- Product IDs: %013d" % n for n in range(4000)]
    items = dd.parse_all_evidence("\n".join(big))
    cellv = tr._all_evidence_cell(items)
    assert len(cellv) <= tr.CELL_LIMIT + 300
    assert "further evidence line(s) submitted but not shown" in cellv


@pytest.mark.parametrize("kind", dd.EVIDENCE_KINDS)
def test_no_kind_is_phrased_as_a_verdict(kind):
    """A kind describes the LINE, never the work or the person."""
    assert kind.upper() == kind
    for banned in ("DONE", "COMPLETE", "VERIFIED", "PASS", "FAIL"):
        assert banned not in kind
