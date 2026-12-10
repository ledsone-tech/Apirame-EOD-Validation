"""Dashboard Add Task -> Publish Request, and every refusal.

No Google and no database: the worksheet is a fake that records what it
was asked to append. What matters here is not that a row can be written
but that the wrong row cannot - a request for a cancelled task, for a
task with no id, for a team whose publisher is unverified, or a second
request for one already in flight.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "04_Build"))

from collector import publish_requests as pr                    # noqa: E402
from department_eod import publish_departments as pdept
from department_eod import publish_enroll as pe                  # noqa: E402

DAY = "2026-12-10"


@pytest.fixture
def armed(monkeypatch):
    """Arm the write switch for the tests that are about writing.

    It is a fixture, not a default, so a test that writes has to say so.
    Any test that forgets gets the production default - a dry run - and
    its assertion about `ws.appended` fails loudly rather than passing
    because the switch happened to be on.
    """
    monkeypatch.setenv(pe.ENROL_SWITCH, "1")


@pytest.fixture(autouse=True)
def disarmed_by_default(monkeypatch):
    monkeypatch.delenv(pe.ENROL_SWITCH, raising=False)


class FakeWorksheet:
    """The `Publish Requests` tab, with its real header."""

    def __init__(self, rows=(), *, read_fails=False, append_fails=False,
                 swallow_append=False):
        self.title = pr.TAB
        self.rows = [list(pr.COLUMNS)] + [list(r) for r in rows]
        self.appended = []
        self.read_fails = read_fails
        self.append_fails = append_fails
        self.swallow_append = swallow_append

    def get_all_values(self):
        if self.read_fails:
            raise RuntimeError("429")
        return [list(r) for r in self.rows]

    def append_row(self, values, **_kw):
        if self.append_fails:
            raise RuntimeError("503")
        self.appended.append(list(values))
        if not self.swallow_append:
            self.rows.append(list(values))


class FakeBook:
    def __init__(self, worksheet):
        self._ws = worksheet

    def worksheet(self, title):
        if title != pr.TAB:
            raise RuntimeError(f"no tab named {title}")
        return self._ws


class FakeClient:
    def __init__(self, worksheet):
        self.book = FakeBook(worksheet)
        self.opened = []

    def open_by_key(self, key):
        self.opened.append(key)
        return self.book


def request_row(temp_ref="TMP-18-0001", state=pr.PUBLISH_REQUESTED,
                seq=1, day=DAY):
    return pr.Request(request_id=pr.request_id(day, temp_ref, seq),
                      temp_ref=temp_ref, state=state,
                      requested_at=f"{day}T09:00:00").as_row()


def enrol(worksheet, **kw):
    base = dict(team_id=18, temp_ref="TMP-18-0001", work_date=DAY,
                requested_by="mgmt", commit=True,
                client=FakeClient(worksheet))
    base.update(kw)
    return pe.enrol(**base)


# --- the happy path ----------------------------------------------------------

def test_one_save_creates_exactly_one_request(armed):
    ws = FakeWorksheet()
    got = enrol(ws)
    assert got.state == pe.ENROLLED
    assert len(ws.appended) == 1
    assert got.request_id == f"{DAY}:REQ:TMP-18-0001:1"


def test_the_request_uses_the_existing_column_order(armed):
    """Not a guessed layout: `publish_requests.COLUMNS` decides it."""
    ws = FakeWorksheet()
    enrol(ws)
    written = dict(zip(pr.COLUMNS, ws.appended[0]))
    assert written["Request ID"] == f"{DAY}:REQ:TMP-18-0001:1"
    assert written["Task ID"] == "TMP-18-0001"
    assert written["State"] == pr.PUBLISH_REQUESTED
    assert written["Attempts"] == 0
    assert len(ws.appended[0]) == len(pr.COLUMNS)


def test_it_never_writes_a_bp_reference(armed):
    """Requirement 7: never invent a reference."""
    ws = FakeWorksheet()
    enrol(ws)
    written = dict(zip(pr.COLUMNS, ws.appended[0]))
    assert written["BP Ref"] == ""
    assert written["Processed At"] == ""
    assert written["Worker Run"] == ""


def test_it_does_not_claim_anything_was_published(armed):
    ws = FakeWorksheet()
    got = enrol(ws)
    assert "Nothing has been published" in got.reason
    assert got.ok is True          # a request exists ...
    assert "worker" in got.reason  # ... and the worker does the rest


def test_a_dry_run_writes_nothing():
    ws = FakeWorksheet()
    got = enrol(ws, commit=False)
    assert got.state == pe.DRY_RUN
    assert ws.appended == []
    assert got.written          # but it shows what it would have written


# --- duplicate and concurrency safety ----------------------------------------

def test_the_request_id_is_deterministic_so_a_retry_collides():
    """Two executions of the same save compute the same id."""
    a = pe.enrol(team_id=18, temp_ref="TMP-18-0001", work_date=DAY,
                 requested_by="a", commit=False,
                 client=FakeClient(FakeWorksheet()))
    b = pe.enrol(team_id=18, temp_ref="TMP-18-0001", work_date=DAY,
                 requested_by="b", commit=False,
                 client=FakeClient(FakeWorksheet()))
    assert a.request_id == b.request_id


def test_a_second_save_of_the_same_task_writes_nothing():
    ws = FakeWorksheet([request_row()])
    got = enrol(ws)
    assert got.state == pe.ALREADY_OPEN
    assert ws.appended == []


def test_a_double_click_queues_once(armed):
    ws = FakeWorksheet()
    first = enrol(ws)
    second = enrol(ws)
    assert first.state == pe.ENROLLED
    assert second.state == pe.ALREADY_OPEN
    assert len(ws.appended) == 1


def test_an_open_request_under_a_different_sequence_still_blocks():
    """A lead's retry via Apps Script legitimately uses :2. That is
    still an open request, and the dashboard must not add a third."""
    ws = FakeWorksheet([request_row(seq=2)])
    got = enrol(ws)
    assert got.state == pe.ALREADY_OPEN
    assert got.request_id == f"{DAY}:REQ:TMP-18-0001:2"
    assert ws.appended == []


@pytest.mark.parametrize("state", [pr.SUBMITTED, pr.RECOVERED,
                                   pr.WRITEBACK_PENDING, pr.REJECTED])
def test_a_terminal_request_does_not_block_a_new_work_date(armed, state):
    """Terminal means finished. A later day may legitimately re-request,
    and the id carries the date, so it is a different request."""
    ws = FakeWorksheet([request_row(state=state, day="2026-12-01")])
    got = enrol(ws)
    assert got.state == pe.ENROLLED


def test_two_concurrent_appends_leave_exactly_one_claimable(armed):
    """The resolution layer, not a lock: the ids are identical, so the
    duplicate is visible and only one row may be worked."""
    ws = FakeWorksheet()
    enrol(ws)
    # A second execution that raced past the read and appended anyway.
    ws.append_row(ws.appended[0])
    rows = [pr.from_cells(dict(zip(pr.COLUMNS, r)), row_hint=i)
            for i, r in enumerate(ws.rows[1:], start=2)]
    assert len(pr.claimable(rows)) == 2
    assert len(pr.dedupe_claimable(rows)) == 1
    assert len(pr.superseded_duplicates(rows)) == 1
    assert len(pr.duplicate_request_ids(rows)) == 1


# --- the refusals ------------------------------------------------------------

def test_no_task_id_requests_nothing_and_says_why():
    ws = FakeWorksheet()
    got = enrol(ws, temp_ref="")
    assert got.state == pe.AWAITING_TASK_ID
    assert ws.appended == []
    assert "keyed on the Task ID" in got.reason
    # The form still cannot write that column. What changed with
    # database-first publishing is that the APPROVED ISSUER can, and is
    # now called in the same request, so this state means the issuer
    # declined - not that nothing was able to try.
    assert "form itself cannot write" in got.reason
    assert "approved" in got.reason


def test_a_malformed_task_id_is_refused_not_requested():
    ws = FakeWorksheet()
    got = enrol(ws, temp_ref="BOT-BP-12")
    assert got.state == pe.REFUSED
    assert ws.appended == []


def test_a_cancelled_row_is_never_enrolled():
    """Requirement 8: TMP-18-0010 is CANCELLED and stays unpublished."""
    ws = FakeWorksheet()
    got = enrol(ws, temp_ref="TMP-18-0010", current_status="CANCELLED")
    assert got.state == pe.ROW_CLOSED
    assert ws.appended == []
    assert "withdrew" in got.reason


@pytest.mark.parametrize("status", pe.SYSTEM_CLOSED)
def test_every_closed_status_refuses_enrolment(status):
    ws = FakeWorksheet()
    got = enrol(ws, current_status=status)
    assert got.state == pe.ROW_CLOSED
    assert ws.appended == []


def test_a_row_that_already_has_a_reference_is_not_re_requested():
    ws = FakeWorksheet()
    got = enrol(ws, bp_ref="BP-254178")
    assert got.state == pe.ALREADY_PUBLISHED
    assert ws.appended == []


def test_no_work_date_means_no_request_id_and_no_row():
    ws = FakeWorksheet()
    got = enrol(ws, work_date="")
    assert got.state == pe.REFUSED
    assert ws.appended == []


# --- team isolation ----------------------------------------------------------

@pytest.mark.parametrize("team_id", [19, 20, 22, 23])
def test_a_manual_only_namespace_is_not_enrolled(team_id):
    """Those four keep their existing workflow, and the reason is their
    Task ID namespace, not a list in the enrolment module.

    A publish request is keyed on a Task ID. Under MANUAL_ONLY the
    issuer writes no cell, so a dashboard save never receives one, and
    the request could only name an id that does not exist."""
    ws = FakeWorksheet()
    got = pe.enrol(team_id=team_id, temp_ref="TMP-18-0001", work_date=DAY,
                   requested_by="mgmt", commit=True,
                   client=FakeClient(ws))
    assert got.state == pe.NOT_ENROLLED_TEAM
    assert ws.appended == []
    assert "MANUAL_ONLY" in got.reason


@pytest.mark.parametrize("team_id", [19, 20, 22, 23])
def test_arming_a_manual_only_team_does_not_enrol_it(team_id, monkeypatch):
    """The switch is the LAST gate, never the only one. Setting a
    department's flag must not buy it a capability its namespace
    approval does not give it."""
    key = f"team{team_id}"
    monkeypatch.setenv(pdept.switch_for(key), "1")
    ws = FakeWorksheet()
    got = pe.enrol(team_id=team_id, temp_ref=f"TMP-{team_id}-0001",
                   work_date=DAY, requested_by="mgmt", commit=True,
                   client=FakeClient(ws))
    assert got.state == pe.NOT_ENROLLED_TEAM
    assert ws.appended == []


def test_an_unknown_team_is_refused():
    ws = FakeWorksheet()
    got = pe.enrol(team_id=99, temp_ref="TMP-18-0001", work_date=DAY,
                   requested_by="mgmt", commit=True,
                   client=FakeClient(ws))
    assert got.state == pe.REFUSED
    assert ws.appended == []


def test_nothing_is_enrolled_until_its_own_switch_is_armed(monkeypatch):
    """Team 18 passes the contract and namespace gates, so the switch is
    all that stands between it and writing - which is the point."""
    for key in pdept.known_departments():
        monkeypatch.delenv(pdept.switch_for(key), raising=False)
    monkeypatch.delenv(pdept.GLOBAL_SWITCH, raising=False)
    assert pe.enrolled_teams() == ()

    monkeypatch.setenv(pdept.switch_for("team18"), "1")
    assert pe.enrolled_teams() == ("team18",)
    assert pe.is_enrolled_team("team18") is True
    for other in ("team19", "team20", "team22", "team23", "dm", "ebay"):
        assert pe.is_enrolled_team(other) is False


def test_the_global_switch_arms_team18_and_nothing_else(monkeypatch):
    """The flag already set in production was introduced for Team 18.
    It must not silently arm a department nobody has approved."""
    for key in pdept.known_departments():
        monkeypatch.delenv(pdept.switch_for(key), raising=False)
    monkeypatch.setenv(pdept.GLOBAL_SWITCH, "1")
    assert pdept.is_armed("team18") is True
    for other in ("team19", "team20", "team22", "team23", "dm", "ebay"):
        assert pdept.is_armed(other) is False


# --- failures are reported, never guessed ------------------------------------

def test_a_missing_request_tab_is_reported_not_created(armed):
    """Creating the tab is the worker's `--setup-tab`, on the authorised
    machine. A tab conjured here would be read as a real one."""
    class NoTab:
        def open_by_key(self, _k):
            class B:
                def worksheet(self, _t):
                    raise RuntimeError("WorksheetNotFound")
            return B()
    got = pe.enrol(team_id=18, temp_ref="TMP-18-0001", work_date=DAY,
                   requested_by="mgmt", commit=True, client=NoTab())
    assert got.state == pe.FAILED
    assert "--setup-tab" in got.reason


def test_an_unreadable_tab_never_writes():
    """An unknown answer is not read as 'nothing exists'."""
    ws = FakeWorksheet(read_fails=True)
    got = enrol(ws)
    assert got.state == pe.FAILED
    assert ws.appended == []
    assert "unknown" in got.reason


def test_a_failed_append_says_the_task_is_still_safe(armed):
    ws = FakeWorksheet(append_fails=True)
    got = enrol(ws)
    assert got.state == pe.FAILED
    assert "17:45" in got.reason
    assert "nothing is published twice" in got.reason


def test_an_append_that_cannot_be_read_back_is_not_reported_as_requested(armed):
    """An append that returned without raising is not proof."""
    ws = FakeWorksheet(swallow_append=True)
    got = enrol(ws)
    assert got.state == pe.FAILED
    assert got.ok is False
    assert "could not be read back" in got.reason


# --- it holds no credential --------------------------------------------------

def test_the_module_names_no_dsn_and_no_url():
    text = Path(pe.__file__).read_text(encoding="utf-8")
    for forbidden in ("postgresql://", "postgres://", "https://",
                      "fn_task_submit("):
        assert forbidden not in text, forbidden


# --- requirement 10: what a hand-typed row needs -----------------------------

def queue_row(**kw):
    base = {"Task ID": "TMP-18-0001", "BP Ref (Phase 2)": "",
            "Sync Status": "PENDING_SYNC", "Current Status": ""}
    base.update(kw)
    return base


def test_a_pending_row_with_a_real_id_is_enrollable():
    got = pe.eligible_for_enrolment([queue_row()])
    assert got[pe.ENROLLABLE] == ["TMP-18-0001"]


def test_a_blank_task_id_waits_for_one():
    got = pe.eligible_for_enrolment([queue_row(**{"Task ID": ""})])
    assert got[pe.WAITING_FOR_ID] == [""]


def test_a_short_task_id_is_not_mistaken_for_a_real_one():
    """`TEMP_REF_BODY` wants four digits or more: TMP-18-1 is not an id,
    and treating it as one would queue a request the worker rejects."""
    got = pe.eligible_for_enrolment([queue_row(**{"Task ID": "TMP-18-1"})])
    assert got[pe.ENROLLABLE] == []
    assert got[pe.WAITING_FOR_ID] == ["TMP-18-1"]


def test_a_row_on_the_board_is_not_enrollable():
    got = pe.eligible_for_enrolment(
        [queue_row(**{"BP Ref (Phase 2)": "BP-1"})])
    assert got[pe.ALREADY_ON_BOARD] == ["TMP-18-0001"]


def test_a_closed_row_is_not_enrollable():
    got = pe.eligible_for_enrolment(
        [queue_row(**{"Current Status": "CANCELLED"})])
    assert got[pe.CLOSED] == ["TMP-18-0001"]


def test_a_row_with_an_open_request_is_not_enrolled_again():
    got = pe.eligible_for_enrolment(
        [queue_row()],
        [pr.Request(request_id="x", temp_ref="TMP-18-0001",
                    state=pr.PUBLISH_REQUESTED)])
    assert got[pe.ALREADY_REQUESTED] == ["TMP-18-0001"]


def test_a_terminal_request_does_not_block_the_report():
    got = pe.eligible_for_enrolment(
        [queue_row()],
        [pr.Request(request_id="x", temp_ref="TMP-18-0001",
                    state=pr.SUBMITTED)])
    assert got[pe.ENROLLABLE] == ["TMP-18-0001"]


def test_a_row_that_is_not_pending_sync_is_reported_as_such():
    got = pe.eligible_for_enrolment(
        [queue_row(**{"Sync Status": "SYNCED"})])
    assert got[pe.NOT_PENDING] == ["TMP-18-0001"]


def test_closure_outranks_everything_in_the_report():
    got = pe.eligible_for_enrolment(
        [queue_row(**{"Current Status": "CANCELLED",
                      "BP Ref (Phase 2)": "BP-1"})])
    assert got[pe.CLOSED] == ["TMP-18-0001"]
    assert got[pe.ALREADY_ON_BOARD] == []


def test_the_report_writes_nothing_and_opens_nothing():
    """It takes no client and performs no I/O, so it cannot."""
    import inspect
    sig = inspect.signature(pe.eligible_for_enrolment)
    assert "client" not in sig.parameters
    assert "commit" not in sig.parameters


def test_every_verdict_key_is_always_present():
    """A missing key reads as 'this cannot happen', and all seven can."""
    got = pe.eligible_for_enrolment([])
    assert set(got) == {pe.ENROLLABLE, pe.WAITING_FOR_ID,
                        pe.ALREADY_REQUESTED, pe.ALREADY_ON_BOARD,
                        pe.CLOSED, pe.NOT_PENDING, pe.NOT_PROMOTED}
    assert all(v == [] for v in got.values())


# --- requirement 12: the switch is off until someone turns it on -------------

def test_the_switch_is_off_by_default():
    assert pe.enrolment_armed() is False


@pytest.mark.parametrize("value", ["1", "true", "TRUE", "yes", "on", "On"])
def test_the_switch_accepts_the_obvious_on_values(monkeypatch, value):
    monkeypatch.setenv(pe.ENROL_SWITCH, value)
    assert pe.enrolment_armed() is True


@pytest.mark.parametrize("value", ["", "0", "false", "no", "off", "maybe",
                                   " ", "2"])
def test_anything_else_leaves_it_off(monkeypatch, value):
    monkeypatch.setenv(pe.ENROL_SWITCH, value)
    assert pe.enrolment_armed() is False


def test_unarmed_a_confirmed_save_writes_no_request():
    ws = FakeWorksheet()
    got = enrol(ws)                       # commit=True, switch not set
    assert got.state == pe.DRY_RUN
    assert ws.appended == []


def test_unarmed_it_still_shows_exactly_what_it_would_have_written():
    ws = FakeWorksheet()
    got = enrol(ws)
    written = dict(zip(pr.COLUMNS, got.written))
    assert written["Task ID"] == "TMP-18-0001"
    assert written["State"] == pr.PUBLISH_REQUESTED
    assert written["BP Ref"] == ""


def test_unarmed_it_says_the_task_is_still_published_by_the_1745_pass():
    ws = FakeWorksheet()
    got = enrol(ws)
    assert "17:45" in got.reason
    assert "saved normally" in got.reason


def test_commit_alone_cannot_arm_it():
    """`commit` means the user confirmed; the switch means this
    deployment may write requests. Both are required."""
    ws = FakeWorksheet()
    assert enrol(ws, commit=True).state == pe.DRY_RUN
    assert ws.appended == []


def test_armed_the_same_call_writes(armed):
    ws = FakeWorksheet()
    assert enrol(ws).state == pe.ENROLLED
    assert len(ws.appended) == 1


def test_the_switch_does_not_bypass_any_refusal(armed):
    """Arming must not turn a refusal into a write."""
    ws = FakeWorksheet()
    assert enrol(ws, current_status="CANCELLED").state == pe.ROW_CLOSED
    assert enrol(ws, temp_ref="").state == pe.AWAITING_TASK_ID
    assert enrol(ws, bp_ref="BP-1").state == pe.ALREADY_PUBLISHED
    assert enrol(ws, team_id=19).state == pe.NOT_ENROLLED_TEAM
    assert ws.appended == []


def test_the_arming_note_says_which_state_it_is_in(monkeypatch):
    assert "DRY RUN" in pe.arming_note()
    monkeypatch.setenv(pe.ENROL_SWITCH, "1")
    assert "ARMED" in pe.arming_note()
    assert "--live" in pe.arming_note()


# --- a blank Sync Status is not PENDING_SYNC ---------------------------------

def test_a_blank_sync_status_is_not_reported_enrollable():
    """`rows()` reads blank AS PENDING_SYNC, so such a row does reach
    `eligible_rows` - guarded there by the publisher check, `queue_rules`
    and the pre-flight, none of which this pure function can apply.
    `queue_intake` promotes to PENDING_SYNC only when all twelve fields
    are present, so blank means intake has not passed it."""
    rows = [{"Task ID": "TMP-18-0005", "Sync Status": "",
             "Current Status": "ASSIGNED", "BP Ref (Phase 2)": ""}]
    got = pe.eligible_for_enrolment(rows)
    assert got[pe.NOT_PROMOTED] == ["TMP-18-0005"]
    assert got[pe.ENROLLABLE] == []


def test_pending_sync_is_still_enrollable():
    rows = [{"Task ID": "TMP-18-0011", "Sync Status": "PENDING_SYNC",
             "Current Status": "ASSIGNED", "BP Ref (Phase 2)": ""}]
    got = pe.eligible_for_enrolment(rows)
    assert got[pe.ENROLLABLE] == ["TMP-18-0011"]
    assert got[pe.NOT_PROMOTED] == []


def test_enrolling_runs_no_sweep_over_history():
    """Requirement: enabling a worker must not publish historical
    pending tasks. `eligible_for_enrolment` is pure - it takes no client
    and opens nothing - and `enrol` acts on ONE named Task ID. There is
    no code path that walks the queue and enrols what it finds."""
    import inspect
    sig = inspect.signature(pe.eligible_for_enrolment).parameters
    assert set(sig) == {"rows", "requests"}, (
        "a client parameter would make a sweep possible")
    assert "temp_ref" in inspect.signature(pe.enrol).parameters, (
        "enrol acts on one named task, never on a scan")
