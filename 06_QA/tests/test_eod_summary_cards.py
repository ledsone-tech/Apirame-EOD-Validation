"""The per-work-card EOD Summary layout (approved 2026-12-01).

Phase 8 of the brief. Every test here is written against a way the tab
could lie about an employee rather than against arithmetic, because the
expensive failures in this system have all been confident wrong rows:
a false NOT SUBMITTED, a card attributed to the wrong person, a status
the source never said.

The card shapes below are taken from REAL rows read read-only out of
`ph_dashboard.public.daily_task` on 2026-12-01 (register row ids and
wording shortened), so the vocabularies tested are the ones that exist:
`status` is only "Done" or "In Progress" across 4,839 rows, and
`outcome` is a PLATFORM label, which is why no Result column exists.
"""

from __future__ import annotations

from collector import three_source_report as tsr


class Card:
    """A stand-in for `ph_daily_register.RegisterTask`."""

    def __init__(self, register_row_id, task_no, **kw):
        self.register_row_id = register_row_id
        self.task_no = task_no
        self.category = kw.get("category", "Listing Optimization")
        self.account = kw.get("account", "Amazon · LEDSone · UK")
        self.description = kw.get("description", "did the thing")
        self.product_ids = kw.get("product_ids", ())
        self.hours = kw.get("hours", 2.0)
        self.status = kw.get("status", "Done")
        self.priority = kw.get("priority", "Medium")
        self.proof = kw.get("proof", "")
        self.blocker = kw.get("blocker", "")
        self.review_comment = kw.get("review_comment", "")


class Outcome:
    def __init__(self, **kw):
        self.work_date = kw.get("work_date", "2026-11-30")
        self.employee = kw.get("employee", "Theepana")
        self.staff_id = kw.get("staff_id", 79)
        self.submitted_at = kw.get("submitted_at", "2026-12-01 10:07:56")
        self.timeliness = kw.get("timeliness", "LATE")
        self.result = kw.get("result", "REVIEW")
        self.reason = kw.get("reason", "because")


def _rows(cards, **kw):
    return tsr.eod_card_rows(Outcome(**kw.pop("outcome", {})), cards,
                             validated_at="2026-12-01T11:00:00+05:30", **kw)


def _cell(row, header):
    return row[tsr.EOD_SUMMARY_CARD_HEADERS.index(header)]


# -- shape ---------------------------------------------------------------

def test_the_layout_is_the_approved_one():
    """Work Result is ABSENT, not blank: the source has no result field."""
    h = tsr.EOD_SUMMARY_CARD_HEADERS
    assert "Work Result" not in h
    for removed in ("Assigned Actionable", "Delivered", "EOD Activities",
                    "Assigned vs Reported", "Claimed Done", "Verified Done",
                    "Pending / Blocked", "Missing Proof",
                    "Excluded Not Employee Fault", "Source Health"):
        assert removed not in h, removed
    assert h[0] == "Card Key"
    assert len(h) == len(set(h)), "a duplicated header breaks index lookup"


def test_every_row_is_exactly_as_wide_as_the_header():
    """A short row silently shifts every later column one to the left."""
    width = len(tsr.EOD_SUMMARY_CARD_HEADERS)
    for rows in (_rows([]),
                 _rows([Card(5101, 1)]),
                 _rows([Card(5101, 1), Card(5102, 2)])):
        for r in rows:
            assert len(r) == width, (len(r), width, r)


# -- one row per card ----------------------------------------------------

def test_one_card_gives_one_row_with_the_employees_own_words():
    card = Card(5131, 1, category="Reporting / Data",
                account="B&Q · bq_ledsone · UK",
                description="Document Creation - Pipe Light Listing QA",
                hours=1.0, priority="High")
    row, = _rows([card])
    assert _cell(row, "Work Details") == card.description
    assert _cell(row, "Work Category") == "Reporting / Data"
    assert _cell(row, "Account") == "B&Q · bq_ledsone · UK"
    assert _cell(row, "Hours") == 1.0
    assert _cell(row, "Priority") == "High"
    assert _cell(row, "EOD Work Count") == 1


def test_four_cards_give_four_separate_inspectable_rows():
    """Theepana's real 2026-11-30 submission: four cards, one row each."""
    cards = [Card(5131, 1, description="Reviewed net-minus ASINs"),
             Card(5132, 2, description="Document Creation - Pipe Light"),
             Card(5133, 3, description="Optimised eBay zero-sales"),
             Card(5134, 4, description="Optimised Shopify zero-sales")]
    rows = _rows(cards)
    assert len(rows) == 4
    assert [_cell(r, "Work Details") for r in rows] == [
        c.description for c in cards]
    assert {_cell(r, "EOD Work Count") for r in rows} == {4}
    assert len({_cell(r, "Card Key") for r in rows}) == 4


def test_cards_are_ordered_by_the_registers_own_task_no():
    """Stable ordering, Phase 7. Not by row id and not by dict order."""
    rows = _rows([Card(9999, 3), Card(1111, 1), Card(5555, 2)])
    assert [_cell(r, "Card Key").rsplit(":", 1)[1] for r in rows] == [
        "1111", "5555", "9999"]


def test_the_card_key_is_the_registers_row_id_not_an_invented_one():
    """Phase 3's audit link, and the upsert key that stops a rerun
    appending a second copy of the same card."""
    row, = _rows([Card(5131, 1)])
    assert _cell(row, "Card Key") == "2026-11-30:79:5131"


def test_a_rerun_produces_the_same_keys():
    a = [_cell(r, "Card Key") for r in _rows([Card(5131, 1), Card(5132, 2)])]
    b = [_cell(r, "Card Key") for r in _rows([Card(5131, 1), Card(5132, 2)])]
    assert a == b


# -- Phase 4 semantics ---------------------------------------------------

def test_an_employee_who_filed_nothing_still_gets_exactly_one_row():
    """Dropping them would hide the finding a supervisor most needs."""
    rows = _rows([])
    assert len(rows) == 1
    assert _cell(rows[0], "EOD Submitted") == tsr.NOT_SUBMITTED
    assert _cell(rows[0], "EOD Work Count") == 0
    assert _cell(rows[0], "Card Key") == "2026-11-30:79:NONE"
    assert _cell(rows[0], "Work Details") == ""
    assert _cell(rows[0], "Proof Link") == "", \
        "no card means no proof to be missing, so not NO PROOF either"


def test_an_unavailable_source_is_never_reported_as_not_submitted():
    """THE rule in Phase 4. The old `submitted` property returned "NO"
    for both "filed nothing" and "the register did not answer"."""
    rows = _rows([], source_ok=False)
    assert _cell(rows[0], "EOD Submitted") == tsr.SUBMISSION_UNKNOWN
    assert _cell(rows[0], "EOD Submitted") != tsr.NOT_SUBMITTED


def test_submission_state_is_three_valued():
    assert tsr.submission_state(activities=2, source_ok=True) == tsr.SUBMITTED
    assert tsr.submission_state(activities=0,
                                source_ok=True) == tsr.NOT_SUBMITTED
    assert tsr.submission_state(
        activities=0, source_ok=False) == tsr.SUBMISSION_UNKNOWN
    assert tsr.submission_state(
        activities=5, source_ok=False) == tsr.SUBMISSION_UNKNOWN


def test_work_status_is_the_sources_own_word_and_blocked_is_not_invented():
    """Decision 2. `status` holds only Done and In Progress in 4,839 rows;
    a BLOCKED status would be this code's opinion, not the employee's."""
    row, = _rows([Card(1, 1, status="In Progress",
                       blocker="waiting on eBay login")])
    assert _cell(row, "Work Status") == "In Progress"
    assert "BLOCKED" not in str(_cell(row, "Work Status"))
    assert "BLOCKER: waiting on eBay login" in _cell(row, "Validation Notes")


def test_eod_status_is_never_pass():
    """No scoring policy is approved, so the tab issues no PASS."""
    for verdict in ("REVIEW", "BLOCKED"):
        row, = _rows([Card(1, 1)], outcome={"result": verdict})
        assert _cell(row, "EOD Status") == verdict
        assert _cell(row, "EOD Status") != "PASS"


# -- decisions 2 and 3 ---------------------------------------------------

def test_an_empty_proof_reads_no_proof():
    row, = _rows([Card(1, 1, proof="")])
    assert _cell(row, "Proof Link") == tsr.NO_PROOF


def test_a_real_proof_link_is_passed_through_untouched():
    link = "https://docs.google.com/spreadsheets/d/abc/edit#gid=0"
    row, = _rows([Card(1, 1, proof=" " + link + " ")])
    assert _cell(row, "Proof Link") == link


def test_ids_worked_on_are_preserved():
    ids = ("5056756367992", "5056756355593", "5056756388683")
    row, = _rows([Card(1, 1, product_ids=ids)])
    for i in ids:
        assert i in _cell(row, "IDs Worked On")


def test_nothing_the_employee_typed_is_rewritten_for_presentation():
    """Phase 5: do not change submitted text or status to make it tidy."""
    messy = "  did A;\n then B  "
    row, = _rows([Card(1, 1, description=messy, status="Done")])
    assert _cell(row, "Work Details") == messy


def test_the_identity_on_every_row_is_the_resolved_staff_id():
    """Phase 6: no card may be attributed to another employee. The
    Thuwaraga / Tharsika (Jaf) pair is why this is tested at all."""
    rows = _rows([Card(1, 1), Card(2, 2)],
                 outcome={"employee": "Thuwaraga", "staff_id": 229})
    for r in rows:
        assert _cell(r, "Employee") == "Thuwaraga"
        assert _cell(r, "Staff ID") == 229
        assert _cell(r, "Card Key").startswith("2026-11-30:229:")


# -- a placeholder must not outlive the thing it stood for ---------------
#
# Seen live on 2026-12-01: 2026-11-30:96:NONE (NOT SUBMITTED, 0 cards,
# validated 11:35:48) sat on the tab above 2026-11-30:96:5144 (SUBMITTED,
# 5 cards, validated 11:47:28), and the same for staff 216 and allocation
# 169. The cards arrived at 11:45, after the morning read; they come in
# under their own keys, so the upsert could not match the placeholder and
# it survived. One person, one date, two contradictory answers.

def _keyed(*keys):
    rows = []
    for k in keys:
        r = [""] * len(tsr.EOD_SUMMARY_CARD_HEADERS)
        r[0] = k
        rows.append(r)
    return rows


def _drop(rows):
    #: `EOD_CARD_DETAIL` since 2026-12-02: the `:NONE` placeholder is a
    #: property of the PER-CARD tab, and that is now the card tab's spec.
    #: `EOD Summary` is employee-wise and declares no placeholder suffix,
    #: because an employee's key does not change when their cards arrive.
    return [r[0] for r in
            tsr.drop_superseded_placeholders(rows, tsr.EOD_CARD_DETAIL)]


def test_a_placeholder_is_dropped_once_a_real_card_exists():
    out = _drop(_keyed("2026-11-30:96:NONE", "2026-11-30:96:5144",
                       "2026-11-30:96:5145"))
    assert out == ["2026-11-30:96:5144", "2026-11-30:96:5145"]


def test_a_placeholder_survives_while_nothing_was_filed():
    """It is the finding. Dropping it would hide the employee entirely."""
    keys = ("2026-11-30:139:NONE", "2026-11-30:96:5144")
    assert "2026-11-30:139:NONE" in _drop(_keyed(*keys))


def test_only_the_same_person_and_date_supersedes():
    """A card for another date, or another person, proves nothing about
    this one."""
    out = _drop(_keyed("2026-11-30:96:NONE", "2026-11-27:96:5078",
                       "2026-11-30:79:5135"))
    assert "2026-11-30:96:NONE" in out


def test_an_unverified_identity_is_handled_like_any_other():
    """Allocation 169 has no staff id, so its key carries NOT VERIFIED -
    which contains no colon problem only because the prefix is matched as
    a whole."""
    out = _drop(_keyed("2026-11-30:NOT VERIFIED:NONE",
                       "2026-11-30:NOT VERIFIED:5141"))
    assert out == ["2026-11-30:NOT VERIFIED:5141"]


def test_a_tab_with_no_placeholder_suffix_is_untouched():
    spec = tsr.QA_0900
    assert spec.placeholder_key_suffix is None
    rows = _keyed("a:NONE", "a:1")
    assert tsr.drop_superseded_placeholders(rows, spec) == rows


def test_nothing_is_dropped_when_there_is_nothing_to_supersede():
    rows = _keyed("2026-11-30:96:NONE", "2026-11-30:139:NONE")
    assert len(_drop(rows)) == 2
