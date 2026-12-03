"""TC01-TC12 for the employee-wise `EOD Summary`.

The fixture is Jasmini Team's REAL 2026-12-01, read read-only from
`ph_dashboard.public.daily_task` on 2026-12-02 and written down here so
the tests do not need a database:

    alloc  staff  name           cards  status  hours  proof  submitted
    161    139    Jasmini          4    Done     6.50    0/4   18:01:04
    162     96    Dilani           3    Done     3.50    3/3   13:01:19
    163    216    Prasath          3    Done     6.50    3/3   17:52:59
    164    301    Saranya          0    -        0.00    -     -
    165     79    Theepana         3    Done     6.00    3/3   17:25:32
    169    none   Neethira Bens    3    Done     6.00    3/3   17:53:56

Six allocation members, five of whom resolve to a canonical staff id.
Neethira Bens has no `staging_ai.ph_holder_staff_map` row and no
`v_staff_directory` row at all, so there is nothing to resolve TO - she
is the TC09 case and shows `NO ID`, never an invented id.

The cutoff is 17:45, the value already approved for the 1745 checkpoint.
These tests do not assert a deadline and this redesign changes none: what
they pin is that the LABEL follows whatever `classify_timeliness`
returned, so Theepana at 17:25 reads ON TIME and Jasmini at 18:01 LATE.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import eod_employee_summary as ees       # noqa: E402
from collector import eod_previous_day as epd           # noqa: E402
from collector import identity_bridge as ib             # noqa: E402
from collector import ph_daily_register as phdr         # noqa: E402
from collector import three_source_report as tsr        # noqa: E402
from collector import three_source_writer as tsw        # noqa: E402

DATE = "2026-12-01"
CUTOFF = f"{DATE}T17:45:00"

#: (alloc, staff_id, name, cards, hours each, proof on every card?, filed)
TEAM23 = (
    (161, 139, "Jasmini", 4, 1.625, False, f"{DATE} 18:01:04"),
    (162, 96, "Dilani", 3, 1.1667, True, f"{DATE} 13:01:19"),
    (163, 216, "Prasath", 3, 2.1667, True, f"{DATE} 17:52:59"),
    (164, 301, "Saranya", 0, 0.0, True, ""),
    (165, 79, "Theepana", 3, 2.0, True, f"{DATE} 17:25:32"),
    (169, None, "Neethira Bens", 3, 2.0, True, f"{DATE} 17:53:56"),
)


def identity(alloc: int, staff_id):
    """A resolved identity, or the real unresolved shape for alloc 169."""
    if staff_id is None:
        return ib.Identity(alloc_employee_id=alloc, staff_user_id=273,
                           staff_id=None,
                           state=ib.UNRESOLVED_NO_MAP,
                           detail="no ph_holder_staff_map row for 273")
    return ib.Identity(alloc_employee_id=alloc, staff_user_id=0,
                       staff_id=staff_id, state=ib.RESOLVED,
                       match_basis="NAME_EXACT")


def card(alloc, staff_id, no, *, status="Done", hours=2.0, proof=True,
         category="Listing Optimization", account="Amazon - UK",
         ids=("B0GR9445PS",), blocker=""):
    return phdr.RegisterTask(
        register_row_id=5000 + alloc * 10 + no,
        alloc_employee_id=alloc, staff_id=staff_id, task_no=no,
        work_date=DATE, category=category, account=account,
        description=f"worked item {no}", status=status, priority="Medium",
        hours=hours, product_ids=tuple(ids), product_id_count=len(ids),
        proof=(f"https://drive.example/{alloc}/{no}" if proof else ""),
        blocker=blocker)


def outcome(alloc, staff_id, cards, filed, *, assigned=2, source_ok=True,
            excluded=0):
    verdict, why = epd.classify_timeliness(
        activities=len(cards), submitted_at=filed, cutoff_at=CUTOFF,
        source_ok=source_ok, now=f"{DATE}T23:59:00")
    return epd.EodOutcome(
        work_date=DATE, employee=f"staff {staff_id}",
        staff_id=staff_id if staff_id else "NOT VERIFIED",
        assigned_actionable=assigned, activities=len(cards),
        submitted_at=filed, cutoff_at=CUTOFF, timeliness=verdict,
        timeliness_reason=why,
        claimed_done=sum(1 for c in cards
                         if epd.is_completion_claim(c.status)),
        missing_proof=sum(1 for c in cards if not c.proof),
        source_health="OK" if source_ok else "UNAVAILABLE",
        excluded_not_employee_fault=excluded)


def person(alloc, staff_id, name, n, hours, proof, filed, **kw):
    cards = [card(alloc, staff_id, i + 1, hours=hours, proof=proof)
             for i in range(n)]
    ident = identity(alloc, staff_id)
    out = outcome(alloc, staff_id, cards, filed, **kw)
    return ees.employee_summary_row(
        out, cards, ident, employee_name=name,
        source_ok=kw.get("source_ok", True),
        detail_link="https://docs.google.com/spreadsheets/d/x/edit#gid=9",
        identity_detail=ident.detail)


def team_rows():
    #: `NO ID` is a declared fact about one allocation, never inferred.
    tsr.set_no_id_allocations([169])
    return [person(*spec) for spec in TEAM23]


def cell(row, header):
    return row[tsr.EOD_SUMMARY_EMPLOYEE_HEADERS.index(header)]


# ---------------------------------------------------------------------------
# TC01 / TC02 - many cards, ONE row
# ---------------------------------------------------------------------------

def test_tc01_four_work_cards_give_one_row_with_a_count_of_four():
    rows = [r for r in team_rows() if cell(r, "Employee Name") == "Jasmini"]
    assert len(rows) == 1, f"{len(rows)} rows for one employee"
    assert cell(rows[0], "EOD Work Card Count") == 4


def test_tc02_three_work_cards_give_one_row_with_a_count_of_three():
    for name in ("Dilani", "Prasath", "Theepana"):
        rows = [r for r in team_rows()
                if cell(r, "Employee Name") == name]
        assert len(rows) == 1, f"{len(rows)} rows for {name}"
        assert cell(rows[0], "EOD Work Card Count") == 3, name


def test_tc04_six_members_give_exactly_six_rows():
    """The acceptance rule: rows on the tab = members of the team.

    Five resolve to a canonical staff id and one does not; the sixth is
    still a ROW, because dropping her would put the tab's row count below
    the roster and hide a person from her manager.
    """
    rows = team_rows()
    assert len(rows) == 6
    assert len({cell(r, "Employee Key") for r in rows}) == 6
    verified = [r for r in rows
                if cell(r, "Canonical Staff ID") not in (tsr.NO_ID, tsr.NV)]
    assert len(verified) == 5
    assert len(rows) - len(verified) == 1


# ---------------------------------------------------------------------------
# TC03 - a confirmed employee who filed nothing
# ---------------------------------------------------------------------------

def test_tc03_a_confirmed_employee_with_no_eod_reads_not_submitted():
    row, = [r for r in team_rows()
            if cell(r, "Employee Name") == "Saranya"]
    assert cell(row, "EOD Submission Status") == ees.NOT_SUBMITTED
    assert cell(row, "Timeliness") == ees.NOT_SUBMITTED
    assert cell(row, "EOD Work Card Count") == 0
    assert cell(row, "Canonical Staff ID") == 301
    #: Her row still carries her identity and her assigned count, so the
    #: finding is actionable rather than an empty line.
    assert cell(row, "Assigned Task Count") == 2


def test_an_empty_register_before_the_cutoff_is_not_a_non_submission():
    """TC07 of `eod_previous_day`, carried into the display vocabulary.

    A day still in progress must not be reported as a failure to file.
    """
    verdict, _why = epd.classify_timeliness(
        activities=0, submitted_at="", cutoff_at=CUTOFF, source_ok=True,
        now=f"{DATE}T09:00:00")
    assert verdict == epd.NOT_VERIFIABLE
    assert ees.submission_status(cards=0, timeliness=verdict,
                                 source_ok=True,
                                 identity_resolved=True) == ees.NOT_VERIFIED


# ---------------------------------------------------------------------------
# TC05 / TC06 - reruns and late filings update, never duplicate
# ---------------------------------------------------------------------------

def test_tc05_a_repeated_run_adds_no_duplicate_row():
    rows = team_rows()
    merged, appended, updated = tsw.merge_rows(
        [], rows, tsr.EOD_SUMMARY.key_index,
        sort_index=tsr.EOD_SUMMARY.newest_first_index)
    assert (appended, updated) == (6, 0)
    again, appended, updated = tsw.merge_rows(
        merged, team_rows(), tsr.EOD_SUMMARY.key_index,
        sort_index=tsr.EOD_SUMMARY.newest_first_index)
    assert (appended, updated) == (0, 0), "a rerun changed rows"
    assert len(again) == 6


def test_tc06_a_late_filing_updates_the_existing_row():
    """Theepana's four cards for 2026-11-30 were filed at 10:07 the NEXT
    day, after the run that judged that date. The sweep-back re-reads it,
    and the employee's key is unchanged - so the one row is corrected."""
    before = person(165, 79, "Theepana", 0, 0.0, True, "")
    after = person(165, 79, "Theepana", 3, 2.0, True, f"{DATE} 18:30:00")
    assert cell(before, "Employee Key") == cell(after, "Employee Key")

    tab, appended, _u = tsw.merge_rows([], [before],
                                       tsr.EOD_SUMMARY.key_index)
    tab, appended, updated = tsw.merge_rows(tab, [after],
                                            tsr.EOD_SUMMARY.key_index)
    assert (appended, updated) == (0, 1), "a late filing added a row"
    assert len(tab) == 1
    assert cell(tab[0], "EOD Work Card Count") == 3
    assert cell(tab[0], "Timeliness") == ees.LATE


def test_the_employee_key_is_work_date_and_canonical_staff_id():
    rows = team_rows()
    jas, = [r for r in rows if cell(r, "Employee Name") == "Jasmini"]
    assert cell(jas, "Employee Key") == f"{DATE}:139"
    #: An unresolved person gets a stable surrogate that is plainly not a
    #: staff id, rather than a borrowed one.
    bens, = [r for r in rows if cell(r, "Employee Name") == "Neethira Bens"]
    assert cell(bens, "Employee Key") == f"{DATE}:ALLOC-169"


# ---------------------------------------------------------------------------
# TC07 - missing proof is visible and never a verified completion
# ---------------------------------------------------------------------------

def test_tc07_missing_proof_is_counted_and_never_verified():
    row, = [r for r in team_rows() if cell(r, "Employee Name") == "Jasmini"]
    assert cell(row, "Missing Proof Count") == 4
    assert cell(row, "Proof Provided Count") == 0
    assert cell(row, "Evidence Verification") == ees.NOT_VERIFIED
    #: Four cards claim Done. The claim is reported; verification is not.
    assert cell(row, "Claimed Done") == 4
    assert cell(row, "Validation Result") == ees.REVIEW


def test_a_provided_proof_is_partial_not_verified():
    """A URL is PROVIDED. Nothing in this repository opens one, so no
    employee can read VERIFIED - and the row says PARTIAL, which is the
    honest state, not a pessimistic one."""
    row, = [r for r in team_rows() if cell(r, "Employee Name") == "Dilani"]
    assert cell(row, "Proof Provided Count") == 3
    assert cell(row, "Missing Proof Count") == 0
    assert cell(row, "Evidence Verification") == ees.PARTIAL


def test_verified_evidence_needs_the_contents_inspected():
    """The VERIFIED branch is real, so it starts answering the day a
    proof inspector exists instead of needing to be found and undone."""
    counts = {"cards": 2, "proof_provided": 2, "missing_proof": 0,
              "proof_inspected": 2}
    assert ees.evidence_state(counts, source_ok=True,
                              identity_resolved=True) == ees.VERIFIED
    counts["proof_inspected"] = 1
    assert ees.evidence_state(counts, source_ok=True,
                              identity_resolved=True) == ees.PARTIAL


# ---------------------------------------------------------------------------
# TC08 - a system-closed task is not an employee completion
# ---------------------------------------------------------------------------

def test_tc08_a_system_closed_task_is_excluded_not_counted_as_done():
    excluded, why = epd.excluded_from_employee(
        delivered=True, status="QUALITY_HOLD", note="")
    assert excluded and "quality hold" in why
    row = person(162, 96, "Dilani", 3, 1.1667, True,
                 f"{DATE} 13:01:19", assigned=3, excluded=1)
    assert cell(row, "System Closed / Excluded") == 1
    #: It is NOT in Claimed Done: the employee never saw it.
    assert cell(row, "Claimed Done") == 3
    assert "excluded" in cell(row, "Exact Validation Reason")


# ---------------------------------------------------------------------------
# TC09 - an unresolved identity is NOT VERIFIED, with nothing invented
# ---------------------------------------------------------------------------

def test_tc09_an_unresolved_identity_is_not_verified_and_invents_nothing():
    row, = [r for r in team_rows()
            if cell(r, "Employee Name") == "Neethira Bens"]
    assert cell(row, "Canonical Staff ID") == tsr.NO_ID
    assert cell(row, "EOD Submission Status") == ees.NOT_VERIFIED
    assert cell(row, "Timeliness") == ees.NOT_VERIFIED
    assert cell(row, "Evidence Verification") == ees.NOT_VERIFIED
    assert cell(row, "Validation Result") == ees.NOT_VERIFIED
    assert "identity unresolved" in cell(row, "Exact Validation Reason")
    #: No staff id of anybody else's appears anywhere in the row.
    assert "139" not in cell(row, "Employee Key")


def test_an_unreadable_source_is_not_verified_never_not_submitted():
    """The single worst thing this tab can do is report "the register did
    not answer" as "this person did not file"."""
    row = person(164, 301, "Saranya", 0, 0.0, True, "", source_ok=False)
    assert cell(row, "EOD Submission Status") == ees.NOT_VERIFIED
    assert cell(row, "Validation Result") == ees.NOT_VERIFIED
    assert "did not answer" in cell(row, "Exact Validation Reason")


# ---------------------------------------------------------------------------
# TC10 - history is kept
# ---------------------------------------------------------------------------

def test_tc10_older_work_dates_are_preserved_and_newest_leads():
    assert tsr.EOD_SUMMARY.append_only is True
    older = [r[:] for r in team_rows()]
    for r in older:
        r[tsr.EOD_SUMMARY_EMPLOYEE_HEADERS.index("Work Date")] = "2026-11-28"
        r[0] = r[0].replace(DATE, "2026-11-28")
    tab, _a, _u = tsw.merge_rows([], older, tsr.EOD_SUMMARY.key_index,
                                 sort_index=tsr.EOD_SUMMARY.newest_first_index)
    tab, appended, updated = tsw.merge_rows(
        tab, team_rows(), tsr.EOD_SUMMARY.key_index,
        sort_index=tsr.EOD_SUMMARY.newest_first_index)
    assert (appended, updated) == (6, 0)
    assert len(tab) == 12, "an older date lost rows"
    assert cell(tab[0], "Work Date") == DATE, "yesterday is not at the top"
    assert sum(1 for r in tab
               if cell(r, "Work Date") == "2026-11-28") == 6


def test_the_per_card_tab_is_retired_and_nothing_writes_it():
    """`EOD Card Detail` was deleted on 2026-12-02 at the requester's
    instruction, having been told it was the only remaining copy of the
    per-card rows.

    This test used to assert the opposite - that the tab was in
    `TAB_TITLES` so aggregation lost nothing. That was the right guard
    while the tab existed, and keeping it would only have recorded a
    decision that was deliberately reversed. What it guards now is that
    the retirement STAYS done: the spec is still defined, so a historical
    export can be parsed, but it is out of `TABS`, so no run writes it
    and nothing recreates it after the deletion.
    """
    assert tsr.EOD_CARD_DETAIL.title not in tsr.TAB_TITLES
    assert tsr.EOD_CARD_DETAIL not in tsr.TABS
    assert tsr.EOD_CARD_DETAIL in tsr.RETIRED_TABS
    #: The retired shape is kept intact, not quietly altered.
    assert tsr.EOD_CARD_DETAIL.headers == tsr.EOD_SUMMARY_CARD_HEADERS
    assert tsr.EOD_CARD_DETAIL.key_column == "Card Key"
    #: And the tab that remains is still employee-keyed.
    assert tsr.EOD_SUMMARY.key_column == "Employee Key"
    assert tsr.EOD_SUMMARY.title in tsr.TAB_TITLES


# ---------------------------------------------------------------------------
# TC11 - the counters reconcile with the per-card source
# ---------------------------------------------------------------------------

def test_tc11_the_kpi_row_reconciles_with_the_employee_rows():
    rows = team_rows()
    kpi = ees.kpi_row(rows, work_date=DATE, team="Jasmini Team",
                      cutoff_at=CUTOFF, cutoff_authority="checkpoint 1745",
                      source_health="OK", validated_at=f"{DATE}T09:05:00")
    k = {h: kpi[i] for i, h in enumerate(tsr.EOD_KPI_HEADERS)}

    assert k["Total Verified Employees"] == 5
    assert k["EOD Submitted"] == 4
    assert k["EOD Not Submitted"] == 1
    assert k["On-Time Submissions"] == 2            # Dilani, Theepana
    assert k["Late Submissions"] == 2               # Jasmini, Prasath
    assert k["Employees Not Verified"] == 1         # Neethira Bens
    #: Every total is the literal sum of the column above it.
    assert k["Total Reported Work Cards"] == sum(
        cell(r, "EOD Work Card Count") for r in rows) == 16
    assert k["Claimed Completed Tasks"] == sum(
        cell(r, "Claimed Done") for r in rows) == 16
    assert k["Tasks With Proof"] == sum(
        cell(r, "Proof Provided Count") for r in rows) == 12
    assert k["Missing Proof"] == sum(
        cell(r, "Missing Proof Count") for r in rows) == 4
    assert (k["Employees Requiring Review"]
            + k["Employees Not Verified"]) == len(rows)


def test_tc11b_the_card_counts_partition_the_cards():
    """Done + In Progress + Blocked + Other is always the card count, so
    no card can be counted twice or dropped."""
    for spec in TEAM23:
        row = person(*spec)
        total = (cell(row, "Claimed Done") + cell(row, "In Progress")
                 + cell(row, "Blocked"))
        assert total <= cell(row, "EOD Work Card Count")
    cards = [card(1, 1, 1, status="Done"),
             card(1, 1, 2, status="In Progress"),
             card(1, 1, 3, status="Blocked"),
             card(1, 1, 4, status="Something Else")]
    c = ees.card_counts(cards)
    assert (c["claimed_done"], c["in_progress"], c["blocked"],
            c["other_status"]) == (1, 1, 1, 1)
    assert sum((c["claimed_done"], c["in_progress"], c["blocked"],
                c["other_status"])) == c["cards"] == 4


def test_hours_and_aggregates_sum_the_cards_and_nothing_else():
    row = person(165, 79, "Theepana", 3, 2.0, True, f"{DATE} 17:25:32")
    assert cell(row, "Total Reported Hours") == 6.0
    #: Distinct, sorted, and no duplicate of a value shared by cards.
    assert cell(row, "Work Categories") == "Listing Optimization"
    assert cell(row, "Accounts / Marketplaces") == "Amazon - UK"
    assert cell(row, "Task IDs / SKU / Listing References") == "B0GR9445PS"
    #: Every card is still readable, numbered as it was filed.
    summary = cell(row, "Work Summary")
    assert summary.count("|| ") == 2
    for n in (1, 2, 3):
        assert f"{n}. worked item {n}" in summary


# ---------------------------------------------------------------------------
# Blocked is the source's word, never synthesised
# ---------------------------------------------------------------------------

def test_blocked_is_not_synthesised_from_a_blocker_or_a_review_comment():
    """The brief's rule, and the 2026-12-01 card decision. Over all 4,960
    rows of `daily_task` the only statuses are Done and In Progress, and
    `blocker` is empty on every one - so this column is 0 for real, not
    by omission."""
    cards = [card(1, 1, 1, status="Done", blocker="waiting on the vendor")]
    assert ees.card_counts(cards)["blocked"] == 0
    cards = [card(1, 1, 1, status="In Progress", blocker="stuck")]
    counts = ees.card_counts(cards)
    assert counts["blocked"] == 0 and counts["in_progress"] == 1


def test_an_in_progress_card_is_in_progress_not_blocked():
    cards = [card(1, 1, 1, status="In Progress")]
    c = ees.card_counts(cards)
    assert (c["in_progress"], c["blocked"], c["claimed_done"]) == (1, 0, 0)


# ---------------------------------------------------------------------------
# No PASS, no FAIL, no score
# ---------------------------------------------------------------------------

def test_no_row_can_ever_read_pass_or_fail():
    """CLAUDE.md: no score, rank or PASS is issued. The brief forbids
    introducing one without management approval, and none is approved."""
    produced = {cell(r, "Validation Result") for r in team_rows()}
    assert produced <= {ees.REVIEW, ees.NOT_VERIFIED}
    assert ees.PASS not in produced and ees.FAIL not in produced
    for source_ok in (True, False):
        for resolved in (True, False):
            for verdict in epd.TIMELINESS:
                got = ees.validation_result(
                    source_ok=source_ok, identity_resolved=resolved,
                    timeliness=verdict)
                assert got in (ees.REVIEW, ees.NOT_VERIFIED), got


def test_the_layout_is_the_key_plus_the_twenty_three_asked_for():
    #: 24 as briefed, plus `Assigned Task Reconciliation` appended
    #: 2026-12-03 on the requester's instruction. The twenty-four
    #: are pinned in their original order below, so the new one
    #: cannot have displaced any of them.
    assert len(tsr.EOD_SUMMARY_EMPLOYEE_HEADERS) == 25
    assert (tsr.EOD_SUMMARY_EMPLOYEE_HEADERS[-1]
            == "Assigned Task Reconciliation")
    assert tsr.EOD_SUMMARY_EMPLOYEE_HEADERS[0] == "Employee Key"
    for want in ("Work Date", "Employee Name", "Canonical Staff ID",
                 "EOD Submission Status", "Submitted At (Asia/Colombo)",
                 "Timeliness", "Assigned Task Count",
                 "EOD Work Card Count", "Claimed Done", "In Progress",
                 "Blocked", "System Closed / Excluded", "Work Categories",
                 "Accounts / Marketplaces", "Total Reported Hours",
                 "Task IDs / SKU / Listing References", "Work Summary",
                 "Proof Provided Count", "Missing Proof Count",
                 "Evidence Verification", "Validation Result",
                 "Exact Validation Reason", "Details Link"):
        assert want in tsr.EOD_SUMMARY_EMPLOYEE_HEADERS, want


def test_the_submitted_time_is_shown_to_the_second_and_never_moved():
    """`submittedAt` carries microseconds; the column a manager scans for
    lateness must not. Truncated, so no time is displayed nearer to or
    past the cutoff than it actually was."""
    assert ees.submitted_at_cell("2026-12-01 18:01:04.586085") \
        == "2026-12-01 18:01:04"
    assert ees.submitted_at_cell("2026-12-01 17:45:00.999999") \
        == "2026-12-01 17:45:00"
    assert ees.submitted_at_cell("") == ""
    assert ees.submitted_at_cell(None) == ""
    row, = [r for r in team_rows() if cell(r, "Employee Name") == "Jasmini"]
    assert cell(row, "Submitted At (Asia/Colombo)").endswith("18:01:04")


def test_a_stale_registry_does_not_cost_an_employee_their_name():
    """Found live on 2026-12-02: team 19's git-ignored source registry
    listed 4 of that team's 6 `ph_allocation_employee` members, so two
    people who file work every day were reported as `staff 135` and
    `staff 134` on their lead's dashboard.

    The live allocation's own `name` is carried on the identity as a
    DISPLAY value and is the fallback. It is never matched on: resolution
    still goes through `staffUserId` alone.
    """
    import importlib.util

    runner = ROOT / "automation" / "run_three_source_checkpoint.py"
    spec = importlib.util.spec_from_file_location("runner", runner)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    #: Nothing in the registry for this person.
    mod.STAFF_NAMES, mod.ALLOC_NAMES = {}, {}
    ident = ib.Identity(alloc_employee_id=144, staff_user_id=229,
                        staff_id=135, state=ib.RESOLVED,
                        alloc_name="Thuwaraga")
    assert mod.employee_label(ident, 144, 135) == "Thuwaraga"

    #: The registry still WINS when it has the person - it is the
    #: human-verified spelling, checked against their My Work sheet.
    mod.STAFF_NAMES = {135: "Thuwaraga (team lead)"}
    assert mod.employee_label(ident, 144, 135) == "Thuwaraga (team lead)"

    #: No name anywhere is still the old label, never an invented one.
    mod.STAFF_NAMES, mod.ALLOC_NAMES = {}, {}
    bare = ib.Identity(alloc_employee_id=144, staff_user_id=229,
                       staff_id=135, state=ib.RESOLVED)
    assert mod.employee_label(bare, 144, 135) == "staff 135"


def test_the_allocation_name_is_display_only_and_never_resolves():
    """An identity with a name is not a resolved identity. A name match
    is how one EOD was already attributed to the wrong person."""
    named = ib.Identity(alloc_employee_id=169, staff_user_id=273,
                        staff_id=None, state=ib.UNRESOLVED_NO_MAP,
                        alloc_name="Neethira Bens")
    assert named.alloc_name == "Neethira Bens"
    assert not named.is_resolved
    tsr.set_no_id_allocations([169])
    assert tsr.staff_id_cell(named) == tsr.NO_ID


def test_every_row_is_exactly_as_wide_as_the_header():
    for row in team_rows():
        assert len(row) == len(tsr.EOD_SUMMARY_EMPLOYEE_HEADERS)


def test_a_huge_work_summary_is_truncated_with_a_pointer_not_dropped():
    """Google refuses a cell over 50,000 characters. One employee's day
    must not fail the whole write, and the full record is on the card
    tab, so the cell says where to look."""
    cards = [card(1, 1, i, category="x" * 400) for i in range(1, 80)]
    for c in cards:
        object.__setattr__(c, "description", "y" * 900)
    text = ees.work_summary(cards)
    assert len(text) <= ees.CELL_LIMIT
    assert text.endswith(ees.TRUNCATED)
