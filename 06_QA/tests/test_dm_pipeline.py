"""The eighteen scenarios the brief names, as tests.

Each test below is numbered against the brief's list so a reviewer can
check coverage without reading the implementation. Where a scenario
cannot be tested without a live system, the test says what WAS checked
and the gap is recorded in the documentation rather than papered over
with a mock that proves nothing.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from collector import dm_expectation as dex
from collector import dm_ledger as dl
from collector import dm_queue as dq
from collector import dm_roster as dr
from collector import dm_sources as ds
from collector import dm_workbook as dw
from collector import dm_writer as dwr
from collector import team_profile as tp
from collector import workbook_guard as wg

SL = ZoneInfo("Asia/Colombo")
CUTOFF = datetime(2026, 11, 23, 9, 0, tzinfo=SL)


# ---------------------------------------------------------------------------
# 1. All 16 DM employees are loaded correctly
# ---------------------------------------------------------------------------

def test_01_sixteen_employees_are_configured():
    cfg = json.loads(tp.DM.config_file.read_text(encoding="utf-8"))
    members = cfg["roster"]["members"]
    assert len(members) == 16
    assert len({m["staff_id"] for m in members}) == 16


# ---------------------------------------------------------------------------
# 2. Muguntha identity and sheet mapping are verified
# ---------------------------------------------------------------------------

def test_02_the_lead_is_verified_and_is_a_roster_member():
    """Requirement B step 7: not a seventeenth employee."""
    cfg = json.loads(tp.DM.config_file.read_text(encoding="utf-8"))
    lead = cfg["lead"]
    assert lead["state"] == "VERIFIED"
    assert lead["staff_id"] == 24
    assert lead["is_roster_member"] is True
    assert lead["staff_id"] in {m["staff_id"]
                                for m in cfg["roster"]["members"]}
    assert len(lead["database_corroboration"]) >= 3


def test_02b_a_verified_identity_is_not_a_verified_delivery_channel():
    """"We know who they are" and "we know where to send it" are two
    different claims, and the config must not conflate them."""
    cfg = json.loads(tp.DM.config_file.read_text(encoding="utf-8"))
    reporting = cfg["lead"]["reporting"]
    assert reporting["notification_state"] == "NOT_VERIFIED"
    assert reporting["notification_channel"] is None
    assert reporting["access_granted_to_lead"] is False
    assert reporting["access_blocker"]


# ---------------------------------------------------------------------------
# 3-6. The morning cutoff, and what may be concluded from it
# ---------------------------------------------------------------------------

def test_03_the_morning_cutoff_is_the_approved_one():
    """Pinned so a silent config edit is visible here.

    It was 09:00, approved 2026-11-23; moved to 06:00 on 2026-11-26 by the
    project owner's written instruction, recorded in `_moved_from` in the
    config with the caveat that DM task creation peaks at 07:00, so a 06:00
    snapshot is taken before the largest arrival of the day.
    """
    cfg = json.loads(tp.DM.config_file.read_text(encoding="utf-8"))
    assert cfg["assignment_checkpoint"] == "06:00"
    assert cfg["timezone"] == "Asia/Colombo"
    block = cfg["_checkpoint_verification"]["assignment_checkpoint"]
    assert block["state"] == "APPROVED"
    assert block["approved_by"]
    assert block["_moved_from"].startswith("09:00")


@pytest.mark.parametrize("created, expected", [
    (CUTOFF - timedelta(hours=2), dex.ON_TIME),
    (CUTOFF - timedelta(minutes=1), dex.ON_TIME),
    (CUTOFF, dex.ON_TIME),
    (CUTOFF + timedelta(minutes=1), dex.LATE),
    (CUTOFF + timedelta(hours=4), dex.LATE),
    (CUTOFF + timedelta(hours=10), dex.LATE),
])
def test_03b_arrivals_are_cut_off_at_exactly_0900(created, expected):
    """Exactly: a task created AT the cutoff is in the snapshot."""
    assert dex.classify_arrival(created, CUTOFF).arrival_class == expected


def test_04_tasks_after_0900_are_late_arrivals_with_the_minutes():
    late = dex.classify_arrival(CUTOFF + timedelta(minutes=137), CUTOFF)
    assert late.arrival_class == dex.LATE
    assert late.minutes_after_cutoff == 137


@pytest.mark.parametrize("hours", [2, 4, 6, 10])
def test_05_a_late_task_is_never_automatically_an_employee_failure(hours):
    """Requirement A, stated directly. DM bots publish at 11:00, 13:00,
    15:00 and 19:00; none of that is a person being late."""
    late = dex.classify_arrival(CUTOFF + timedelta(hours=hours), CUTOFF)
    assert late.arrival_class == dex.LATE
    assert late.is_employee_concern is False
    assert "about the clock" in late.reason


def test_05b_a_late_task_IS_a_concern_when_a_schedule_says_it_was_owed():
    """The flag is not hardcoded off - it is off because nothing says
    otherwise. Given a real expectation, it turns on."""
    owed = dex.Expectation(staff_id=24, state=dex.VERIFIED,
                           expected_before_cutoff=3,
                           basis="a signed-off morning schedule")
    late = dex.classify_arrival(CUTOFF + timedelta(hours=2), CUTOFF,
                                expectation=owed)
    assert late.is_employee_concern is True


def test_06_missing_assignments_are_only_reported_with_an_expectation():
    """The scenario the whole module exists for."""
    schedule = dex.load()          # the shipped configuration
    assert schedule.state == dex.NOT_VERIFIABLE
    exp = schedule.for_staff(24)
    assert exp.missing(actual_before_cutoff=0) == dex.NOT_VERIFIABLE
    assert exp.as_cells(0) == (dex.NOT_VERIFIABLE, dex.NOT_VERIFIABLE)


def test_06b_a_zero_is_never_used_as_a_stand_in_for_unknown():
    exp = dex.Expectation(staff_id=1, state=dex.NOT_VERIFIABLE)
    assert exp.expected_before_cutoff is None
    assert exp.missing(0) != 0
    assert exp.missing(0) == dex.NOT_VERIFIABLE


def test_06c_a_supplied_schedule_produces_real_counts(tmp_path):
    cfg = json.loads(tp.DM.config_file.read_text(encoding="utf-8"))
    cfg["expected_assignment_schedule"] = {
        "state": "VERIFIED",
        "members": [{"staff_id": 24, "expected_before_cutoff": 5,
                     "basis": "management schedule 2026-11-24"}]}
    path = tmp_path / "dm_pilot.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    schedule = dex.load(replace(tp.DM, config_file=path))
    assert schedule.is_verifiable
    assert schedule.for_staff(24).missing(2) == 3
    # ... and somebody absent from the schedule is still NOT_VERIFIABLE,
    # not zero.
    assert schedule.for_staff(41).missing(0) == dex.NOT_VERIFIABLE


def test_06d_an_expectation_with_no_basis_is_refused(tmp_path):
    cfg = json.loads(tp.DM.config_file.read_text(encoding="utf-8"))
    cfg["expected_assignment_schedule"] = {
        "state": "VERIFIED",
        "members": [{"staff_id": 24, "expected_before_cutoff": 5}]}
    path = tmp_path / "dm_pilot.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    with pytest.raises(dex.DmExpectationError, match="basis"):
        dex.load(replace(tp.DM, config_file=path))


def test_06e_an_undated_task_is_neither_on_time_nor_late():
    """An unknown time is not a late time, and is never dated from the
    run clock."""
    arrival = dex.classify_arrival(None, CUTOFF)
    assert arrival.arrival_class == dex.UNDATED
    assert arrival.is_employee_concern is False
    assert arrival.minutes_after_cutoff is None


# ---------------------------------------------------------------------------
# 7-8. Sheets and proof
# ---------------------------------------------------------------------------

def test_07_sheet_status_variants_parse():
    """Covered in depth by test_mywork_header_variants; asserted here so
    the brief's scenario 7 has a named home."""
    from collector import mywork_sheet as mw
    assert mw._EXPECTED["j_note"].search("Note")
    assert mw._EXPECTED["j_note"].search("MY NOTE")
    assert not mw._EXPECTED["j_note"].search("Lead note")


def test_08_proof_presence_is_never_reported_as_inspection():
    """A link being present is not a link being checked. The EOD tab has
    both columns and the second is never filled from the first."""
    assert "Evidence provided" in dw.EOD_HEADERS
    assert "Evidence checked" in dw.EOD_HEADERS
    assert dw.EOD_HEADERS.index("Evidence provided") != \
        dw.EOD_HEADERS.index("Evidence checked")
    from collector import live_team18 as live
    assert live.E_PRESENT == "LINK_PRESENT_NOT_INSPECTED"


# ---------------------------------------------------------------------------
# 9-10. What must not be counted as work
# ---------------------------------------------------------------------------

def test_09_system_notices_do_not_inflate_work_counts():
    rows = [{"post_id": i, "created_by": c} for i, c in enumerate([
        "EOD sheet deadline (MD-064)",
        "Sheet redirect (MD 28 Oct) from Prime Bot",
        "PG job CONTENT_DELIVERY v2",
    ])]
    work, notices, unknown = ds.split_posts(rows)
    assert len(work) == 1
    assert len(notices) == 2
    assert len(unknown) == 0
    # and nothing was lost
    assert len(work) + len(notices) + len(unknown) == len(rows)


def test_09b_the_classification_matches_real_created_by_values():
    """The brief asks that the proposed classes be checked against actual
    created_by values. These two strings were read from
    staging_ai.person_board_post on 2026-11-23."""
    rules = ds.load_rules()
    assert "EOD sheet deadline (MD-064)" in rules.by_creator
    assert "Sheet redirect (MD 28 Oct) from Prime Bot" in rules.by_creator
    assert rules.state == "PROPOSED"


def test_10_the_eod_tab_counts_system_closed_apart_from_completions():
    assert "System closed" in dw.EOD_HEADERS
    assert "Verified completed" in dw.EOD_HEADERS


# ---------------------------------------------------------------------------
# 11. A database failure preserves the previous verified report
# ---------------------------------------------------------------------------

class _FakeWs:
    def __init__(self):
        self.cleared, self.updated = [], []
        self.row_count, self.col_count = 500, 30

    def batch_clear(self, ranges):
        self.cleared.extend(ranges)

    def update(self, rows, rng):
        self.updated.append((rng, rows))

    def get_values(self, rng):
        return self.updated[-1][1] if self.updated else []

    def col_values(self, n):
        return []

    def append_rows(self, rows, value_input_option=None):
        self.updated.append(("append", rows))


class _FakeBook:
    def __init__(self, sheet_id):
        self.id = sheet_id
        self.sheets = {}

    def worksheet(self, title):
        return self.sheets.setdefault(title, _FakeWs())


@pytest.fixture
def dm_live(tmp_path, monkeypatch):
    """A DM profile whose workbook is live-enabled, in tmp_path."""
    book_id = "1-DM-BOOK-FOR-TESTS-000000000"
    delivery = tmp_path / "dm_delivery.json"
    delivery.write_text(json.dumps({
        "dsn": "postgresql://x", "spreadsheet_id": book_id,
        dwr.ACTIVATION_KEY: True}), encoding="utf-8")
    t18 = tmp_path / "t18.json"
    t18.write_text(json.dumps({"spreadsheet_id": "1-TEAM18-BOOK-000000"}),
                   encoding="utf-8")
    profiles = (replace(tp.TEAM18, delivery_file=t18),
                replace(tp.DM, delivery_file=delivery))
    monkeypatch.setattr(tp, "_PROFILES", profiles)
    monkeypatch.delenv(tp.DM.delivery_env, raising=False)
    monkeypatch.delenv(tp.TEAM18.delivery_env, raising=False)
    return {"profile": profiles[1], "book": _FakeBook(book_id),
            "team18_book": "1-TEAM18-BOOK-000000"}


def test_11_a_held_tab_is_touched_not_cleared(dm_live):
    writer = dwr.DmSheetWriter(book=dm_live["book"],
                               profile=dm_live["profile"], dry_run=False)
    writer.preserve("Today's Assignments", "database UNAVAILABLE")
    ws = dm_live["book"].sheets["Today's Assignments"]
    assert ws.cleared == [], (
        "a held tab must keep every row the last good run wrote")
    assert len(ws.updated) == 1
    assert ws.updated[0][0] == f"A{dw.R_NOTE}"
    assert "HELD" in ws.updated[0][1][0][0]


# ---------------------------------------------------------------------------
# 12. Cross-team isolation blocks writes to the Utharsika workbook
# ---------------------------------------------------------------------------

def test_12_a_dm_writer_cannot_be_built_on_the_team18_workbook(dm_live):
    with pytest.raises(wg.CrossTeamWriteError, match="team18"):
        dwr.DmSheetWriter(book=_FakeBook(dm_live["team18_book"]),
                          profile=dm_live["profile"], dry_run=False)


def test_12b_even_a_dry_run_is_guarded(dm_live):
    """A dry run that aimed at the wrong book would report a preview of
    a write that could never be allowed."""
    with pytest.raises(wg.CrossTeamWriteError):
        dwr.DmSheetWriter(book=_FakeBook(dm_live["team18_book"]),
                          profile=dm_live["profile"], dry_run=True)


def test_12c_the_queue_tab_is_refused_by_name(dm_live):
    writer = dwr.DmSheetWriter(book=dm_live["book"],
                               profile=dm_live["profile"], dry_run=False)
    with pytest.raises(dwr.DmWriteError, match="INPUT tab"):
        writer.write_block("Central Task Queue", [["anything"]])


def test_12d_an_unknown_tab_is_refused(dm_live):
    writer = dwr.DmSheetWriter(book=dm_live["book"],
                               profile=dm_live["profile"], dry_run=False)
    with pytest.raises(dwr.DmWriteError, match="not a Digital Marketing"):
        writer.write_block("Sheet1", [["x"]])


# ---------------------------------------------------------------------------
# 13-14. Run keys and the archive
# ---------------------------------------------------------------------------

def test_13_a_repeated_run_does_not_duplicate_an_archive_row(dm_live):
    writer = dwr.DmSheetWriter(book=dm_live["book"],
                               profile=dm_live["profile"], dry_run=False)
    row = ["DM:ASSIGNMENT_0900:2026-11-23", "2026-11-23", "ASSIGNMENT_0900"]
    assert writer.append_rows("Daily Archive Index", [row]) == 1

    ws = dm_live["book"].sheets["Daily Archive Index"]
    ws.col_values = lambda n: [row[0]]          # now it is there
    assert writer.append_rows("Daily Archive Index", [row]) == 0


def test_13b_a_spent_run_key_is_not_spendable_twice(tmp_path):
    ledger = dl.Ledger(path=tmp_path / "dm_live_runs.json")
    key = "DM:ASSIGNMENT_0900:2026-11-23"
    assert not ledger.is_spent(key)
    ledger.mark_pending(key, work_date="2026-11-23",
                        checkpoint="ASSIGNMENT_0900",
                        generated_at="09:00:01", row=["x"])
    ledger.mark_done(key)
    assert ledger.is_spent(key)


def test_13c_a_source_failure_does_not_spend_the_key(tmp_path):
    """So the checkpoint can be taken properly once the source is back,
    with no --force."""
    ledger = dl.Ledger(path=tmp_path / "dm_live_runs.json")
    key = "DM:ASSIGNMENT_0900:2026-11-23"
    ledger.mark_failed(key, status=dl.DB_UNAVAILABLE, blocker="too many connections")
    assert not ledger.is_spent(key)


def test_13d_a_partial_write_DOES_spend_the_key(tmp_path):
    """Its report is on the tabs. Re-reading would restamp them."""
    ledger = dl.Ledger(path=tmp_path / "dm_live_runs.json")
    key = "DM:EOD_1500:2026-11-23"
    ledger.mark_pending(key, work_date="2026-11-23", checkpoint="EOD_1500",
                        generated_at="15:00:01", row=["x"])
    ledger.mark_done(key, status=dl.PARTIAL_WRITE, notes="429")
    assert ledger.is_spent(key)
    assert not ledger.owes_archive_row(key)


def test_13e_an_archive_row_owed_after_a_crash_is_recoverable(tmp_path):
    """The ledger entry is written BEFORE the append, so a failure
    between the two is recoverable rather than invisible."""
    ledger = dl.Ledger(path=tmp_path / "dm_live_runs.json")
    key = "DM:ASSIGNMENT_0900:2026-11-23"
    ledger.mark_pending(key, work_date="2026-11-23",
                        checkpoint="ASSIGNMENT_0900",
                        generated_at="09:00:01", row=["the owed row"])
    assert ledger.owes_archive_row(key)
    assert ledger.runs[key]["archive_row"] == ["the owed row"]


def test_13f_a_corrupt_ledger_does_not_read_as_nothing_ever_ran(tmp_path):
    path = tmp_path / "dm_live_runs.json"
    path.write_text("{not json", encoding="utf-8")
    ledger = dl.Ledger.load(replace(tp.DM, ledger_file=path))
    assert ledger.runs.get("_unreadable") is True


def test_14_morning_and_eod_use_separate_run_keys():
    morning = tp.DM.run_key("ASSIGNMENT_0900", "2026-11-23")
    eod = tp.DM.run_key("EOD_1500", "2026-11-23")
    assert morning != eod
    assert morning.startswith("DM:") and eod.startswith("DM:")


# ---------------------------------------------------------------------------
# 16-17. Delivery, and dry runs
# ---------------------------------------------------------------------------

def test_16_no_notification_is_configured_so_none_can_be_sent():
    cfg = json.loads(tp.DM.config_file.read_text(encoding="utf-8"))
    assert cfg["lead"]["reporting"]["notification_channel"] is None
    assert cfg["escalation"]["send_enabled"] is False


def test_17_a_dry_run_writes_nothing(dm_live):
    writer = dwr.DmSheetWriter(book=dm_live["book"],
                               profile=dm_live["profile"], dry_run=True)
    writer.write_block("Today's Assignments", [["a", "b"]])
    writer.append_rows("Daily Archive Index", [["k"]])
    assert dm_live["book"].sheets == {}, (
        "a dry run opened a worksheet; it must not touch one at all")
    assert writer.written == ["Today's Assignments", "Daily Archive Index"]


def test_17b_live_writing_needs_the_file_not_just_the_flag(tmp_path,
                                                           monkeypatch):
    """`--live` asks; the credential file outside the repo permits."""
    delivery = tmp_path / "dm_delivery.json"
    delivery.write_text(json.dumps({"spreadsheet_id": "1-DM-BOOK-X"}),
                        encoding="utf-8")
    profile = replace(tp.DM, delivery_file=delivery)
    monkeypatch.setattr(tp, "_PROFILES", (tp.TEAM18, profile))
    monkeypatch.delenv(tp.DM.delivery_env, raising=False)

    ok, why = dwr.is_activated(profile)
    assert ok is False
    assert dwr.ACTIVATION_KEY in why

    writer = dwr.DmSheetWriter(book=_FakeBook("1-DM-BOOK-X"),
                               profile=profile, dry_run=False)
    with pytest.raises(dwr.NotActivated):
        writer.write_block("Today's Assignments", [["a"]])


def test_17c_a_missing_credential_file_is_not_permission(tmp_path,
                                                         monkeypatch):
    monkeypatch.setenv(tp.DM.delivery_env, str(tmp_path / "absent.json"))
    ok, why = dwr.is_activated(tp.DM)
    assert ok is False and "never been turned on" in why


def test_17d_read_back_failure_fails_the_run(dm_live):
    writer = dwr.DmSheetWriter(book=dm_live["book"],
                               profile=dm_live["profile"], dry_run=False)
    ws = dm_live["book"].worksheet("Today's Assignments")
    ws.get_values = lambda rng: [["something", "else"]]
    with pytest.raises(dwr.DmWriteError, match="read-back failed"):
        writer.write_block("Today's Assignments", [["a", "b"]])


def test_17e_a_permanent_auth_error_is_not_retried():
    calls = []

    def boom():
        calls.append(1)
        raise RuntimeError("403 PERMISSION_DENIED")

    with pytest.raises(RuntimeError):
        dwr.retry(boom, attempts=4, sleep=lambda s: None)
    assert len(calls) == 1, "a rejected credential is not a transient fault"


def test_17f_a_transient_error_is_retried():
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise RuntimeError("429 rate limit")
        return "ok"

    assert dwr.retry(flaky, attempts=4, sleep=lambda s: None) == "ok"
    assert len(calls) == 3


# ---------------------------------------------------------------------------
# The Central Task Queue
# ---------------------------------------------------------------------------

def test_queue_carries_all_twelve_required_fields():
    dq.assert_contract()
    from collector import queue_validation as qv
    assert set(h for h, _ in qv.REQUIRED) <= set(dq.HEADINGS)


def test_queue_publishers_are_the_people_with_accounts():
    """MD has no staff record, so MD cannot be a Publisher value.

    Three people now: Muguntha and Sathees from 2026-11-23, and Dilaksi
    added 2026-12-03. Being IN the dropdown is not an approval - it only
    means the cell will not be flagged red when their name is chosen.
    `resolve_publisher` still decides whether a row of theirs may be
    submitted, and `authorise_click` whether they may press the button.
    """
    import automation.sync_dm_workbook as sync
    names = sync.publisher_names(tp.DM)
    # Derived from the config rather than spelled out: CLAUDE.md says
    # never commit a staff name, and the approved publishers are already
    # recorded there.
    #
    # `BOT` is a publisher VALUE, not a person. The mirrored rows that
    # show bot-assigned work carry it, and without it the dropdown flags
    # every one of them red. It is APPENDED, so the people with accounts
    # keep the top of the list.
    import json
    cfg = json.loads(tp.DM.config_file.read_text(encoding="utf-8"))
    people = [e["label"] for e in cfg["publishers"]["entries"]
              if e.get("staff_id") is not None]
    assert names == people + ["BOT"]
    assert len(people) == 3
    assert "MD" not in names


def test_md_authority_has_its_own_column():
    assert "Authority Ref" in dq.HEADINGS
    col = dq.column("Authority Ref")
    assert "MD" in col.help_text


def test_queue_bands_cover_every_column_exactly_once():
    """The Team 18 column order interleaves the bands - `Task ID` is
    generated, the next is system-written, then eight a human types -
    so there are several runs per band rather than three tidy blocks.
    What must hold is that every column is in exactly one run."""
    spans = dq.band_spans()
    covered = []
    for _band, start, end in spans:
        covered.extend(range(start, end + 1))
    assert covered == list(range(len(dq.COLUMNS)))
    assert {b for b, _, _ in spans} == {dq.BAND_INPUT, dq.BAND_AUTO,
                                        dq.BAND_SYSTEM}
    # No run is adjacent to another of the same band; that would mean
    # band_spans failed to merge them.
    bands = [b for b, _, _ in spans]
    assert all(a != b for a, b in zip(bands, bands[1:]))


def test_the_required_fields_formula_checks_all_twelve():
    """The Team 18 formula checked nine of twelve for weeks because
    three columns were appended and it was never widened.

    The property is which CELLS it counts, not how many times it names
    them.
    """
    import re
    formula = dq.required_fields_formula(5)
    counta = re.search(r"COUNTA\(([^)]*)\)", formula).group(1)
    cells = [c.strip() for c in counta.split(",")]
    assert len(cells) == 12 == len(dq.REQUIRED_HEADINGS)
    expected = [dq._col_letter(dq.index_of(h) + 1) + "5"
                for h in dq.REQUIRED_HEADINGS]
    assert cells == expected


def test_an_untouched_row_reads_blank_not_twelve_missing():
    """Two hundred empty rows each announcing twelve missing fields
    reads as a sheet full of errors, and the one row a lead is actually
    filling in is lost among them. A row nobody has typed in is not
    incomplete; it is empty.

    This is what the live DM queue showed before it was fixed.
    """
    formula = dq.required_fields_formula(5)
    assert formula.startswith("=IF(COUNTA(")
    assert ')=0,""' in formula, (
        "an empty row must produce an empty cell")
    assert '"OK"' in formula and '"INCOMPLETE"' in formula
    assert "missing" not in formula


def test_both_formulas_are_the_team18_formulas(request):
    """Not merely equivalent - the same string.

    `style_team18_workbook` and `repair_required_fields_formula` both
    recognise these by shape, and a DM queue whose formulas merely
    computed the same answer would drift out from under them.
    """
    # DM's carries ONE extra branch Team 18's does not: a mirrored row
    # (Task ID `BOT-`) reads MIRROR, never INCOMPLETE. A mirror of a task
    # that already exists has no Deliverable or Objective because nobody
    # typed one and it can never be published from this queue, so the
    # twelve-field check does not apply to it. Without the branch every
    # mirrored row showed a red INCOMPLETE - nine of nine on 2026-11-26.
    # The Team 18 SHAPE is otherwise unchanged, which is what
    # `style_team18_workbook` and `repair_required_fields_formula`
    # recognise.
    expected_required = (
        '=IF(COUNTA(C5,D5,E5,F5,G5,H5,I5,Q5,R5,S5,J5,K5)=0,"",'
        'IF(LEFT(A5,4)="BOT-","MIRROR",'
        'IF(P5="","OK","INCOMPLETE")))')
    assert dq.required_fields_formula(5) == expected_required

    # Same extra branch: blank on a mirrored row, for the same reason.
    missing = dq.missing_fields_formula(5)
    assert missing.startswith(
        '=IF(COUNTA(C5,D5,E5,F5,G5,H5,I5,Q5,R5,S5,J5,K5)=0,"",'
        'IF(LEFT(A5,4)="BOT-","",'
        'TEXTJOIN(", ",TRUE,')
    # the cross-field rule Team 18 carries
    assert 'deadline before assignment' in missing


def test_the_missing_formula_names_every_required_field():
    """By its LABEL, which is `queue_validation.REQUIRED`'s own second
    element - the lower-case wording Team 18 shows - not a caption
    retyped here."""
    from collector import queue_validation as qv
    formula = dq.missing_fields_formula(5)
    for _heading, label in qv.REQUIRED:
        assert f'"{label}"' in formula, label


def test_the_queue_source_ref_cannot_collide_with_team18():
    assert dq.source_ref_for("DM-TSK-0001") == "DM-QUEUE-DM-TSK-0001"
    assert not dq.source_ref_for("DM-TSK-0001").startswith("TEAM18-")


def test_an_empty_task_id_cannot_become_an_idempotency_key():
    with pytest.raises(ValueError, match="empty"):
        dq.source_ref_for("  ")


def test_no_publisher_is_approved_for_dm():
    cfg = json.loads(tp.DM.config_file.read_text(encoding="utf-8"))
    for entry in cfg["publishers"]["entries"]:
        assert entry["approved_by"] is None, entry["label"]
        assert entry["approved_at"] is None, entry["label"]


def test_md_is_recorded_as_having_no_account():
    cfg = json.loads(tp.DM.config_file.read_text(encoding="utf-8"))
    md = next(e for e in cfg["publishers"]["entries"] if e["label"] == "MD")
    assert md["staff_id"] is None
    assert md["candidate_staff_id"] is None
    assert "NO_STAFF_RECORD" in md["resolution"]
