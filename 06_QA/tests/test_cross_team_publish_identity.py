"""Cross-team publishing identity: a DM task must never go out as Team 18's.

WHAT WENT WRONG, and what each test here pins
---------------------------------------------
On 2026-11-27 at 13:48 SL, Digital Marketing task `TMP-DM-0001` was
published for Dilaksi (staff 51) and landed in `staging_ai.person_board_post`
as post 589157 with::

    source_ref  TEAM18-QUEUE-TMP-DM-0001     (should be DM-QUEUE-TMP-DM-0001)
    owner_bot   TEAM18_QUEUE                 (should be DM_QUEUE)
    created_by  TEAM18_QUEUE via fn_task_submit

`publish_profile.DM` already held the right values. They were never read:
`GoogleQueueReader.rows()` stamped the literal `"TEAM18_QUEUE"` and called
`queue_reconcile.source_ref_for(temp_ref)` with no team, and every one of
the three `sync_one` call sites - the 17:45 publisher, the publish-request
worker and the publish API - takes its row from that reader.

The ten checks the brief asks for, by test:

1.  DM publishes with `DM_QUEUE`          `test_1_*`
2.  DM gets a `DM-QUEUE-` source_ref      `test_2_*`
3.  Team 18 still uses `TEAM18_QUEUE`     `test_3_*`
4.  The namespaces never overlap          `test_4_*`
5.  Missing team context fails safely     `test_5_*`
6.  A retry never duplicates a task       `test_6_*`
7.  BP-589157 is seen as already sent     `test_7_*`
8.  Identity survives the real submit     `test_8_*`
9.  My Work delivery is reconciled apart  `test_9_*`
10. Dry run and live agree on identity    `test_10_*`

Every test runs against fakes. Nothing here reads or writes production.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import sync_queue_to_board as sync                   # noqa: E402
from collector import dev_fixture as fx              # noqa: E402
from collector import publish_profile as pp          # noqa: E402
from collector import queue_reconcile as qr          # noqa: E402
from collector import task_delivery as td            # noqa: E402
from collector import task_identity as ti            # noqa: E402
from collector import task_queue as tq               # noqa: E402
from collector import team_profile as tp             # noqa: E402

SL = ZoneInfo("Asia/Colombo")
NOW = datetime(2026, 11, 27, 13, 48, tzinfo=SL)

#: The real figures from the incident, so the tests fail if the story
#: they are built on stops being the story.
DM_TASK_ID = "TMP-DM-0001"
DM_STAFF = 51                       # Dilaksi
DM_PUBLISHER = "Muguntha"           # staff 24, the verified DM lead
LEGACY_REF = "TEAM18-QUEUE-TMP-DM-0001"
CORRECT_REF = "DM-QUEUE-TMP-DM-0001"
BP_589157 = 589157

T18_TASK_ID = "TMP-18-0009"
T18_STAFF = 325                     # a Team 18 employee
T18_PUBLISHER = "Utharsika"

R = sync.GoogleQueueReader

HEADERS = [R.COL_TASK_ID, R.COL_BP_REF, R.COL_ASSIGNEE, R.COL_PUBLISHER,
           R.COL_TITLE, R.COL_INSTRUCTIONS, R.COL_DELIVERABLE,
           R.COL_ACCEPTANCE, R.COL_PRIORITY, R.COL_OBJECTIVE,
           R.COL_OBJECTIVE_HOW, R.COL_VALUE, "Assignment Date",
           R.COL_DEADLINE, "Current Status", "Created At", R.COL_SYNC,
           "Required Fields", "Missing"]

HOW = "Correct collection pages raise conversion on traffic we already pay for"
LONG = ("The Wire Connectors collection page has no intro copy and its "
        "facets are unordered, so shoppers landing on it from search cannot "
        "narrow down to the connector they came for.")


class FakeWorksheet:
    """Behaves like a real Central Task Queue tab, for either team."""

    def __init__(self, rows, *, banner="Yarl PH | Tab 1 of 10"):
        self.headers = list(HEADERS)
        self.rows = [list(r) for r in rows]
        self.updates: list[dict] = []
        self.banner = banner

    def get_all_values(self):
        blank = [""] * len(self.headers)
        out = [list(blank) for _ in range(3)]
        out[0][0] = self.banner
        out.append(list(self.headers))
        out.extend(self.rows)
        return out

    def batch_update(self, updates):
        self.updates.extend(updates)
        return {"replies": [{} for _ in updates]}


def tab_row(task_id, assignee, publisher, *, sync_status=ti.PENDING_SYNC,
            bp_ref=""):
    return [task_id, bp_ref, assignee, publisher,
            "Optimise Wire Connectors Collection Page",
            LONG, "The page live with intro copy and ordered facets",
            "Intro copy present and facets ordered", "P0",
            "OBJ-2", HOW, "45", "2026-11-27", "2026-11-28 17:00",
            "ASSIGNED", "2026-11-27 13:40", sync_status, "OK", ""]


def reader_for(team, ws):
    """The REAL reader, construction gate bypassed, team stated.

    Bypassing `__init__` skips only the credential/gspread checks. `rows()`
    - the method that stamps `bot` and `source_ref`, and the method the
    defect lived in - is the production one.
    """
    r = object.__new__(sync.GoogleQueueReader)
    r.spreadsheet_id = "SHEET"
    r.cred_file = "cred.json"
    r.team_key = team
    r._ws = ws
    r._gc_client = None
    r.pilot_path = str(tp.get_profile(team).config_file)
    r.overlay_path = None
    return r


@pytest.fixture
def dm_pilot():
    cfg = tq.load_pilot_config(tp.DM.config_file)
    return fx.approved_config(cfg, publisher_label=DM_PUBLISHER)


@pytest.fixture
def t18_pilot():
    return fx.approved_config(tq.load_pilot_config(),
                              publisher_label=T18_PUBLISHER)


def dm_reader():
    ws = FakeWorksheet([tab_row(DM_TASK_ID, "Dilaksi", DM_PUBLISHER)])
    r = reader_for("dm", ws)
    # `config/dm_pilot.json` carries placeholders, never staff names
    # (CLAUDE.md), and the real names overlay is git-ignored, so a test
    # must supply the mapping it needs rather than depend on that file.
    r._roster_cache = {DM_STAFF: "Dilaksi", 24: DM_PUBLISHER,
                       153: "Sathees"}
    return r


def t18_reader():
    ws = FakeWorksheet([tab_row(T18_TASK_ID, "Jathisha", T18_PUBLISHER)])
    r = reader_for("team18", ws)
    r._roster_cache = {T18_STAFF: "Jathisha", 136: T18_PUBLISHER}
    return r


def publish(reader, pilot, *, dry_run=False, board=None, sheets=...):
    board = board if board is not None else sync.FakeBoard(behaviour={})
    if sheets is ...:
        sheets = sync.FakeSheets(board=board)
    rows = reader.rows()
    results = sync.sync_all(rows, cfg=pilot, board=board, queue=reader,
                            sheets=sheets, dry_run=dry_run, now=NOW)
    return results, board


# ===========================================================================
# 1 + 2. A DM task publishes as Digital Marketing
# ===========================================================================

def test_1_a_dm_task_is_submitted_with_the_dm_bot(dm_pilot):
    results, board = publish(dm_reader(), dm_pilot)
    assert len(board.submitted) == 1, results[0].reason
    assert board.submitted[0].bot == "DM_QUEUE"
    assert board.submitted[0].bot != "TEAM18_QUEUE"


def test_2_a_dm_task_is_submitted_with_the_dm_source_ref(dm_pilot):
    _, board = publish(dm_reader(), dm_pilot)
    assert board.submitted[0].source_ref == CORRECT_REF
    assert not board.submitted[0].source_ref.startswith("TEAM18-")


def test_2a_the_queue_row_itself_carries_the_dm_identity():
    """The defect was in the reader, so the reader is asserted directly."""
    row = dm_reader().rows()[0]
    assert row["bot"] == "DM_QUEUE"
    assert row["source_ref"] == CORRECT_REF


def test_2b_the_published_identity_matches_the_incident_expectation():
    """Exactly what the report asked for, spelled out."""
    assert qr.source_ref_for(DM_TASK_ID, team="dm") == CORRECT_REF
    assert pp.get_profile("dm").bot == "DM_QUEUE"
    assert qr.source_ref_for(DM_TASK_ID, team="dm") != LEGACY_REF


# ===========================================================================
# 3. Team 18 is unchanged
# ===========================================================================

def test_3_a_team18_task_still_uses_the_team18_bot_and_prefix(t18_pilot):
    _, board = publish(t18_reader(), t18_pilot)
    assert len(board.submitted) == 1
    assert board.submitted[0].bot == "TEAM18_QUEUE"
    assert board.submitted[0].source_ref == "TEAM18-QUEUE-TMP-18-0009"


def test_3a_the_team18_key_is_byte_identical_without_a_team_argument():
    """Every pre-existing Team 18 call site passes no team at all."""
    assert qr.source_ref_for("TMP-18-0001") == "TEAM18-QUEUE-TMP-18-0001"
    assert pp.get_profile().bot == "TEAM18_QUEUE"


def test_3b_a_team18_row_is_unaffected_by_the_dm_profile_existing(t18_pilot):
    results, _ = publish(t18_reader(), t18_pilot)
    assert results[0].state == td.SHEET_VISIBLE, results[0].reason


# ===========================================================================
# 4. The namespaces never overlap
# ===========================================================================

def test_4_no_two_teams_share_a_prefix_or_a_bot():
    """`load_profiles` refuses such a registry; this asserts it refuses."""
    profiles = pp.load_profiles()
    assert len({p.queue_ref_prefix for p in profiles.values()}) == len(profiles)
    assert len({p.bot for p in profiles.values()}) == len(profiles)


def test_4a_no_prefix_is_a_prefix_of_another():
    """A LIKE or startswith search for one must not match the other's."""
    prefixes = [p.queue_ref_prefix for p in pp.load_profiles().values()]
    for a in prefixes:
        for b in prefixes:
            if a != b:
                assert not b.startswith(a)


def test_4b_each_namespace_resolves_back_to_exactly_its_own_team():
    assert pp.profile_for_source_ref(CORRECT_REF).team_key == "dm"
    assert pp.profile_for_source_ref(
        "TEAM18-QUEUE-TMP-18-0009").team_key == "team18"


def test_4c_a_dm_task_may_not_be_published_onto_a_team18_board(dm_pilot):
    """The guard that would have stopped BP-589157 at source."""
    ws = FakeWorksheet([tab_row(DM_TASK_ID, "Dilaksi", DM_PUBLISHER)])
    r = reader_for("dm", ws)
    r._roster_cache = {T18_STAFF: "Dilaksi", 24: DM_PUBLISHER}
    results, board = publish(r, dm_pilot)
    assert board.submitted == []
    assert [f["code"] for f in results[0].findings] == ["CROSS_TEAM_IDENTITY"]
    assert "not " + repr("dm") in results[0].reason


def test_4d_the_exact_bp_589157_shape_is_refused():
    """source_ref Team 18, bot Team 18, assignee Digital Marketing."""
    with pytest.raises(pp.PublishProfileError) as e:
        pp.assert_identity(source_ref=LEGACY_REF, bot="TEAM18_QUEUE",
                           staff_id=DM_STAFF)
    assert "is on team 'dm'" in str(e.value)


def test_4e_a_mismatched_bot_and_source_ref_is_refused():
    with pytest.raises(pp.PublishProfileError) as e:
        pp.assert_identity(source_ref=CORRECT_REF, bot="TEAM18_QUEUE",
                           staff_id=DM_STAFF)
    assert "owner_bot" in str(e.value)


# ===========================================================================
# 5. Missing or unresolvable team context fails safely
# ===========================================================================

def test_5_an_unknown_pilot_config_raises_instead_of_defaulting():
    with pytest.raises(tp.TeamProfileError) as e:
        tp.key_for_config(ROOT / "config" / "no_such_team_pilot.json")
    assert "refusing to guess" in str(e.value)


def test_5a_a_reader_pointed_at_an_unknown_config_will_not_construct():
    with pytest.raises(sync.NotConfigured):
        sync.GoogleQueueReader(
            "SHEET", "cred.json",
            pilot_path=str(ROOT / "config" / "no_such_team_pilot.json"))


def test_5b_a_source_ref_in_no_namespace_is_never_submitted(dm_pilot):
    rows = dm_reader().rows()
    rows[0]["source_ref"] = "SOMETHING-ELSE-TMP-DM-0001"
    board = sync.FakeBoard(behaviour={})
    results = sync.sync_all(rows, cfg=dm_pilot, board=board,
                            queue=dm_reader(), sheets=None, dry_run=False,
                            now=NOW)
    assert board.submitted == []
    assert "no configured team's namespace" in results[0].reason


def test_5c_an_absent_source_ref_is_never_submitted():
    with pytest.raises(pp.PublishProfileError) as e:
        pp.assert_identity(source_ref=None, bot="DM_QUEUE",
                           staff_id=DM_STAFF)
    assert "no source_ref" in str(e.value)


def test_5d_a_submission_with_no_bot_cannot_be_built():
    """`Submission.bot` defaulted to TEAM18_QUEUE. It has no default now."""
    with pytest.raises(ValueError) as e:
        td.Submission(staff_id=DM_STAFF, text="t", detail="d",
                      objective="BOTH", objective_how="x" * 25)
    assert "no default" in str(e.value)


def test_5e_a_draft_with_no_bot_is_a_blocking_finding():
    rows = dm_reader().rows()
    draft = dict(rows[0])
    draft["bot"] = ""
    pf = td.preflight(draft, roster={DM_STAFF: "Dilaksi"})
    assert not pf.ok
    assert "OWNER_BOT" in pf.message()
    assert pf.submission is None


# ===========================================================================
# 6. A retry never duplicates a task
# ===========================================================================

def test_6_a_second_pass_recovers_instead_of_submitting_again(dm_pilot):
    board = sync.FakeBoard(behaviour={})
    first, _ = publish(dm_reader(), dm_pilot, board=board)
    assert len(board.submitted) == 1
    second, _ = publish(dm_reader(), dm_pilot, board=board)
    assert len(board.submitted) == 1, (
        "the second pass submitted again: that is a duplicate task for a "
        "real person")
    assert second[0].recovered
    assert second[0].bp_ref == first[0].bp_ref


def test_6a_a_failed_write_back_still_does_not_duplicate(dm_pilot):
    """The row stays PENDING_SYNC, so the next pass sees it again."""
    class DeadQueue(sync.GoogleQueueReader):
        def write_back(self, temp_ref, *, bp_ref, sync_status):
            raise OSError("Google returned 502")

    board = sync.FakeBoard(behaviour={})
    for _ in range(2):
        r = dm_reader()
        r.__class__ = DeadQueue
        publish(r, dm_pilot, board=board)
    assert len(board.submitted) == 1


def test_6b_an_unprovable_lookup_refuses_rather_than_risking_a_duplicate(
        dm_pilot):
    board = sync.FakeBoard(behaviour={}, search_broken=True)
    results, _ = publish(dm_reader(), dm_pilot, board=board)
    assert board.submitted == []
    assert [f["code"] for f in results[0].findings] == ["DUPLICATE_UNPROVEN"]


# ===========================================================================
# 7. The task already in production is recognised
# ===========================================================================

def test_7_bp_589157_is_recognised_although_its_prefix_is_the_legacy_one(
        dm_pilot):
    """THE critical case: correcting the prefix must not resubmit.

    The board holds one post for `TEAM18-QUEUE-TMP-DM-0001`. The publisher
    now builds `DM-QUEUE-TMP-DM-0001`. A lookup on the new key alone finds
    nothing and submits a second task to Dilaksi.
    """
    board = sync.FakeBoard(behaviour={})
    board.seed(source_ref=LEGACY_REF, staff_id=DM_STAFF,
               post_id=BP_589157)
    results, board = publish(dm_reader(), dm_pilot, board=board)
    assert board.submitted == [], (
        "BP-589157 already exists under the legacy Team 18 prefix; "
        "submitting again would give Dilaksi the task twice")
    assert results[0].recovered
    assert results[0].bp_ref == f"BP-{BP_589157}"


def test_7a_the_lookup_asks_for_every_configured_namespace():
    """The two properties that stop BP-589157 happening again.

    Written when there were two namespaces and asserted the exact pair.
    PH teams 19, 22 and 23 were registered on 2026-11-30, so the list is
    now five long - which is what `sibling_source_refs` documents ("that
    same trailing id under every other configured namespace") and what
    makes a namespace correction safe however many teams exist. Pinning
    the literal pair would mean this test had to be edited every time a
    team was added, and would fail for the wrong reason.

    A foreign-namespace hit is not a coincidence: the trailing id is
    already unique across teams (`TMP-DM-` vs `TMP-19-`), so
    `TEAM19-QUEUE-TMP-DM-0001` could only have been built from this row.
    """
    from collector import publish_profile as pp
    prefixes = [p.queue_ref_prefix for p in pp.load_profiles().values()]

    for ref in (CORRECT_REF, LEGACY_REF):
        refs = qr.sibling_source_refs(ref)
        # 1. The key this submission actually carries is asked FIRST,
        #    never one rebuilt from the Task ID.
        assert refs[0] == ref
        # 2. Every configured namespace is covered exactly once, so a row
        #    filed under any team's prefix is found.
        assert len(refs) == len(prefixes) == len(set(refs))
        assert sorted(refs) == sorted(f"{p}TMP-DM-0001" for p in prefixes)

    # And specifically: each of the pair finds the other. This is the
    # case that gave Dilaksi BP-589157 under Team 18's prefix.
    assert LEGACY_REF in qr.sibling_source_refs(CORRECT_REF)
    assert CORRECT_REF in qr.sibling_source_refs(LEGACY_REF)


def test_7b_a_post_under_each_prefix_needs_a_human_not_a_third(dm_pilot):
    board = sync.FakeBoard(behaviour={})
    board.seed(source_ref=LEGACY_REF, staff_id=DM_STAFF, post_id=BP_589157)
    board.seed(source_ref=CORRECT_REF, staff_id=DM_STAFF, post_id=600001)
    results, board = publish(dm_reader(), dm_pilot, board=board)
    assert board.submitted == []
    assert [f["code"] for f in results[0].findings] == ["ALREADY_DUPLICATED"]


def test_7c_the_closed_state_of_the_recovered_post_is_reported_not_hidden(
        dm_pilot):
    """BP-589157 is closed - rejected by the lead at 14:17 on 27 Nov.

    Recovering it must not read as a delivered task: the row is recorded
    `SYNC_FAILED`, with the reason, so the tab does not claim a delivery
    the employee will never see.
    """
    board = sync.FakeBoard(behaviour={})
    board.seed(source_ref=LEGACY_REF, staff_id=DM_STAFF,
               post_id=BP_589157, still_open=False)
    r = dm_reader()
    results, board = publish(r, dm_pilot, board=board)
    assert board.submitted == []
    assert results[0].state == td.FAILED
    assert results[0].bp_ref == f"BP-{BP_589157}"
    assert "closed" in results[0].reason.lower()


# ===========================================================================
# 8. Identity survives the real submit path
# ===========================================================================

def test_8_the_bot_reaches_the_real_submit_sql_as_a_bound_parameter(dm_pilot):
    """`BoardWriter.submit` is faked, but the SQL it binds is the real one."""
    _, board = publish(dm_reader(), dm_pilot)
    sub = board.submitted[0]
    assert "p_bot => %(bot)s" in sub.call_sql()
    assert sub.params()["bot"] == "DM_QUEUE"
    assert sub.params()["source_ref"] == CORRECT_REF


def test_8a_the_postgres_writer_binds_the_submissions_own_bot(dm_pilot):
    """No literal between the Submission and the statement.

    `PostgresBoardWriter.submit` is not called here - that needs the
    database - so the thing asserted is that the parameters it would bind
    come from the submission and name no team.
    """
    src = Path(sync.__file__).read_text(encoding="utf-8")
    writer = src[src.index("class PostgresBoardWriter"):]
    writer = writer[:writer.index("class FakeQueue")
                    if "class FakeQueue" in writer else len(writer)]
    assert "TEAM18_QUEUE" not in writer
    assert "TEAM18-QUEUE" not in writer


def test_8b_identity_is_asserted_before_the_submit_call(dm_pilot):
    """Order matters: a check after the insert is not a check."""
    src = Path(sync.__file__).read_text(encoding="utf-8")
    body = src[src.index("def sync_one("):]
    assert body.index("assert_identity") < body.index("board.submit(sub)")


# ===========================================================================
# 9. My Work delivery is reconciled independently of the submission
# ===========================================================================

def test_9_a_submitted_task_is_not_reported_delivered_without_a_sheet_read(
        dm_pilot):
    results, board = publish(dm_reader(), dm_pilot, sheets=None)
    assert len(board.submitted) == 1
    assert results[0].state == td.SAVED
    assert "Delivery not checked" in results[0].reason


def test_9a_an_unreadable_feed_is_not_a_failed_delivery(dm_pilot):
    board = sync.FakeBoard(behaviour={})
    sheets = sync.FakeSheets(board=board, down=(DM_STAFF,))
    results, board = publish(dm_reader(), dm_pilot, board=board,
                             sheets=sheets)
    assert results[0].state == td.FEED_PUBLISHED


def test_9e_a_dm_queue_task_is_reported_as_human_assigned_not_bot():
    """`import_assigned_tasks_to_queue.task_source`, which takes --team.

    Matched against `TEAM18-QUEUE-` alone, a task a human published
    through the DM queue carried `DM-QUEUE-`, matched nothing, and fell
    through to "bot-assigned" on the column that tells the DM lead who
    asked for the work.
    """
    import import_assigned_tasks_to_queue as iat
    assert iat.task_source({"source_ref": CORRECT_REF,
                            "owner_bot": "DM_QUEUE"}) == iat.SRC_MANUAL
    assert iat.task_source(
        {"source_ref": "TEAM18-QUEUE-TMP-18-0009"}) == iat.SRC_MANUAL
    assert iat.task_source({"created_by": "SEO Bot"}) == iat.SRC_BOT
    assert iat.task_source({}) == iat.SRC_UNKNOWN


def test_9c_the_reconciliation_finds_a_dm_post_under_the_dm_key():
    """`reconcile` rebuilt the key with no team, so it was Team 18's.

    The caller fills `posts_by_source_ref` with `DM-QUEUE-...`; the
    function looked up `TEAM18-QUEUE-...`; nothing matched, and every DM
    row came back NEEDS_HUMAN with "no post carries this row's source_ref"
    about a post the caller had already fetched. Reproduced live on
    2026-11-27 against row 14 of the DM Central Task Queue.
    """
    row = {"temp_ref": DM_TASK_ID, "staff_id": DM_STAFF,
           "sync_status": ti.SYNCED, "bp_ref": f"BP-{BP_589157}"}
    posts = {CORRECT_REF: [{"post_id": BP_589157, "staff_id": DM_STAFF,
                            "still_open": True, "close_note": "",
                            "held": False, "source_ref": CORRECT_REF}]}

    found = qr.reconcile([row], posts_by_source_ref=posts, team="dm")
    assert found.rows[0].bp_ref == f"BP-{BP_589157}"
    assert "no post carries" not in found.rows[0].reason

    lost = qr.reconcile([row], posts_by_source_ref=posts)   # no team
    assert lost.rows[0].bp_ref != f"BP-{BP_589157}" or \
        "no post carries" in lost.rows[0].reason


def test_9d_the_reconciliation_still_finds_a_team18_post_with_no_team_arg():
    """Every pre-existing Team 18 call passes no team. Unchanged."""
    ref = "TEAM18-QUEUE-" + T18_TASK_ID
    row = {"temp_ref": T18_TASK_ID, "staff_id": T18_STAFF,
           "sync_status": ti.SYNCED, "bp_ref": "BP-479516"}
    posts = {ref: [{"post_id": 479516, "staff_id": T18_STAFF,
                    "still_open": True, "close_note": "", "held": False,
                    "source_ref": ref}]}
    report = qr.reconcile([row], posts_by_source_ref=posts)
    assert report.rows[0].bp_ref == "BP-479516"


def test_9b_delivery_is_decided_by_person_sheet_position_not_by_the_post():
    """`None` rows means unknown, never "not delivered"."""
    state, _ = pp.delivery_state(None, post_id=BP_589157,
                                 staff_id=DM_STAFF)
    assert state == pp.DELIVERY_UNKNOWN
    state, _ = pp.delivery_state([], post_id=BP_589157, staff_id=DM_STAFF)
    assert state == pp.NOT_YET_DELIVERED
    state, why = pp.delivery_state(
        [{"pos": 16, "first_shown_at": "2026-11-27T13:59:01+05:30"}],
        post_id=BP_589157, staff_id=DM_STAFF)
    assert state == pp.DELIVERED
    assert "13:59" in why


# ===========================================================================
# 10. A dry run and a live run agree on the identity
# ===========================================================================

def test_10_a_dry_run_builds_the_same_identity_as_a_live_run(dm_pilot):
    dry_rows = dm_reader().rows()
    live_rows = dm_reader().rows()
    assert dry_rows[0]["bot"] == live_rows[0]["bot"] == "DM_QUEUE"
    assert dry_rows[0]["source_ref"] == live_rows[0]["source_ref"]

    dry, dry_board = publish(dm_reader(), dm_pilot, dry_run=True)
    assert dry_board.submitted == []
    assert dry[0].state == td.CREATED
    live, live_board = publish(dm_reader(), dm_pilot, dry_run=False)
    assert live_board.submitted[0].source_ref == CORRECT_REF


def test_10a_a_dry_run_refuses_a_cross_team_row_exactly_as_a_live_run_does(
        dm_pilot):
    """The identity check runs BEFORE the dry-run return, on purpose.

    A dry run that said "would be submitted" about a row a live run
    refuses is worse than no dry run: it is the reassurance that gets the
    live pass started.
    """
    out = []
    for dry in (True, False):
        ws = FakeWorksheet([tab_row(DM_TASK_ID, "Dilaksi", DM_PUBLISHER)])
        r = reader_for("dm", ws)
        r._roster_cache = {T18_STAFF: "Dilaksi", 24: DM_PUBLISHER}
        results, board = publish(r, dm_pilot, dry_run=dry)
        assert board.submitted == []
        out.append([f["code"] for f in results[0].findings])
    assert out[0] == out[1] == ["CROSS_TEAM_IDENTITY"]
