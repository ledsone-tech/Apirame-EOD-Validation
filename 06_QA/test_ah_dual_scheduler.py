"""Task F: the sixteen required scenarios, as regression tests.

QA is kept separate from development: this file tests the shipped modules
through their public functions and asserts on observed facts, never on
whatever the code happens to print today.

Four of the sixteen (12, 13, 14 and part of 10) are about Central Task Queue
publishing, which is BLOCKED. Their tests assert that the block actually
holds - that a publish cannot happen by accident - because that is the only
honest thing to verify while no AH task source, publisher approval or My Work
registry exists.

Run:  python -m pytest 06_QA/test_ah_dual_scheduler.py -q
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent
AUTOMATION = PROJECT / "automation"
PERIES = Path(r"C:\Users\LED 222\Peries-EOD-Validation-Team-Configurable")
sys.path.insert(0, str(AUTOMATION))

import collect_ah_1750 as c1750                              # noqa: E402
import compare_ah_snapshots as cmpsnap                       # noqa: E402
import run_ah_0900 as runner                                 # noqa: E402
import sheet_pg_source as src                                # noqa: E402

SL = timezone(timedelta(hours=5, minutes=30))


def _doc(person, date, rows, last_saved="2026-12-07 18:00", hash_="h1"):
    return {f"{date}_{person}": {
        "_name": f"{date}_{person}", "_updateTime": None,
        "date": date, "person": person, "_block_hash": hash_,
        "_last_saved_seen": last_saved, "_source_mode": "sheet+postgres",
        "s_type": [dict(tid=t, id="", name="n", account="a", asins="",
                        remarks=r.get("remarks", ""), status=r["status"],
                        at="10:00", priority="", imgs=[],
                        cf={"__hours__": "1", "__other__": ""})
                   for t, r in rows.items()]}}


def _cap(docs, pg=None, skip=("Note", "Team Related Tasks")):
    return {"_source": {"mode": "sheet+postgres",
                        "captured_at": "2026-12-08T09:00:00+05:30",
                        "excluded_task_types": list(skip)},
            "documents": docs,
            "_postgres": pg if pg is not None else {"_available": True,
                                                    "by_day": {}}}


# ---------------------------------------------------------------- 1, 2, 3


def _executable_source(path) -> str:
    """The module's code with every comment and string literal removed.

    These modules DOCUMENT the calls they deliberately do not make - the
    styler's own docstring explains that the 17:50 phases use
    `values:batchUpdate`, and a comment records which values the preserved
    conditional formats colour, including "DONE". A naive substring scan
    matches that prose and fails on a correct module. This project has
    already been bitten twice the same way, once by a comment explaining
    that `--allow-dev-pg` is never passed.
    """
    import io
    import tokenize
    out = []
    src = pathlib.Path(path).read_text(encoding="utf-8")
    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        if tok.type in (tokenize.COMMENT,):
            continue
        if tok.type == tokenize.STRING:
            # keep a placeholder so f"...{x}..." does not merge identifiers
            out.append('""')
            continue
        out.append(tok.string)
    return " ".join(out)

def test_1_same_day_1750_collection_uses_today():
    """17:50 collects the CURRENT work date, not the previous one."""
    thu = datetime(2026, 12, 3, 17, 50, tzinfo=SL)
    assert c1750.working_day(thu) == "2026-12-03"


def test_2_next_working_day_0900_reads_the_previous_working_day():
    mon = datetime(2026, 12, 7, 9, 0, tzinfo=SL)
    assert runner.previous_working_day(mon) == "2026-12-04"


@pytest.mark.parametrize("stamp,expected", [
    (datetime(2026, 12, 5, 17, 50, tzinfo=SL), "2026-12-05"),   # Friday
    (datetime(2026, 12, 6, 17, 50, tzinfo=SL), None),           # Saturday
    (datetime(2026, 12, 7, 17, 50, tzinfo=SL), None),           # Sunday
])
def test_3a_the_1750_run_skips_the_weekend(stamp, expected):
    # 2026-12-05 is a Saturday and 2026-12-07 a Monday in this calendar;
    # resolve the real weekday rather than trusting the comment.
    want = None if stamp.weekday() >= 5 else stamp.strftime("%Y-%m-%d")
    assert c1750.working_day(stamp) == want


def test_3b_monday_0900_reaches_back_to_friday():
    """Friday-to-Monday: the Monday run must not reconcile Sunday."""
    for day in range(1, 32):
        stamp = datetime(2026, 12, day, 9, 0, tzinfo=SL)
        if stamp.weekday() != 0:          # Mondays only
            continue
        prev = runner.previous_working_day(stamp)
        assert datetime.strptime(prev, "%Y-%m-%d").weekday() == 4, prev


# ------------------------------------------------------------- 4, 5, 6, 7

def test_4_status_changed_at_1830_is_detected():
    before = _doc("staff 176", "2026-12-07", {"AH001": {"status": "progress"}})
    after = _doc("staff 176", "2026-12-07", {"AH001": {"status": "done"}})
    out = cmpsnap.compare({"documents": before}, _cap(after), "2026-12-07")
    hit = [f for f in out if f["task_id"] == "AH001"][0]
    assert hit["category"] == "STATUS_CHANGED"
    assert hit["status_at_1750"] == "progress" and hit["status_now"] == "done"


def test_5_a_task_added_after_1750_is_new_not_missing():
    before = _doc("staff 176", "2026-12-07", {"AH001": {"status": "done"}})
    after = _doc("staff 176", "2026-12-07", {"AH001": {"status": "done"},
                                           "AH002": {"status": "done"}})
    out = cmpsnap.compare({"documents": before}, _cap(after), "2026-12-07")
    cats = {f["task_id"]: f["category"] for f in out}
    assert cats["AH002"] == "NEW_AFTER_1750"
    assert cats["AH001"] == "UNCHANGED"


def test_6_a_proof_link_changed_overnight_is_detected():
    before = _doc("staff 27", "2026-12-07",
                  {"ML001": {"status": "done", "remarks": "no link yet"}})
    after = _doc("staff 27", "2026-12-07",
                 {"ML001": {"status": "done",
                            "remarks": "Image 1: https://drive.google.com/x"}})
    out = cmpsnap.compare({"documents": before}, _cap(after), "2026-12-07")
    hit = [f for f in out if f["task_id"] == "ML001"][0]
    assert hit["category"] == "EVIDENCE_CHANGED"


def test_6b_a_row_removed_from_the_register_is_reported():
    before = _doc("staff 30", "2026-12-07", {"MS001": {"status": "done"}})
    out = cmpsnap.compare({"documents": before}, _cap({}), "2026-12-07")
    hit = [f for f in out if f["task_id"] == "MS001"][0]
    assert hit["category"] == "REMOVED_FROM_SOURCE"


def test_7_a_backdated_edit_on_an_older_date_is_found_by_block_hash():
    """The 17:50 snapshot of one date says nothing about another, so older
    dates are checked against the revision ledger instead."""
    docs = _doc("staff 176", "2026-12-04", {"AH001": {"status": "done"}},
                hash_="new-hash")
    ledger = {"documents": {"2026-12-04_staff 176":
                            {"update_time": "old-hash", "rows": 1}}}
    out = cmpsnap.backdated(ledger, _cap(docs), "2026-12-07")
    assert len(out) == 1
    assert out[0]["document"] == "2026-12-04_staff 176"
    assert out[0]["hash_was"] == "old-hash"[:12]


def test_7b_an_unchanged_older_date_is_not_reported_as_edited():
    docs = _doc("staff 176", "2026-12-04", {"AH001": {"status": "done"}},
                hash_="same")
    ledger = {"documents": {"2026-12-04_staff 176":
                            {"update_time": "same", "rows": 1}}}
    assert cmpsnap.backdated(ledger, _cap(docs), "2026-12-07") == []


# ------------------------------------------------------------------- 8, 9

def test_8_a_filtered_task_type_is_reported_as_coverage_not_absence():
    out = cmpsnap.compare({"documents": {}}, _cap({}), "2026-12-07")
    f = [x for x in out if x["category"] == "FILTERED_EXPORT"][0]
    assert "Note" in f["why"] and "Team Related Tasks" in f["why"]
    assert "not an" in f["why"] and "absence of work" in f["why"]


def test_8b_with_no_filter_configured_nothing_is_claimed_filtered():
    out = cmpsnap.compare({"documents": {}}, _cap({}, skip=()), "2026-12-07")
    assert not [x for x in out if x["category"] == "FILTERED_EXPORT"]


def test_9_mirror_lag_is_late_mirror_not_a_sync_error():
    docs = _doc("staff 176", "2026-12-07", {"AH001": {"status": "done"}},
                last_saved="2026-12-07 18:00")
    pg = {"_available": True, "last_synced_at": "2026-12-06 20:00",
          "by_day": {}}
    out = cmpsnap.compare({"documents": docs}, _cap(docs, pg), "2026-12-07")
    hit = [f for f in out if f["task_id"] == "AH001"][0]
    assert hit["mirror"].startswith("LATE_MIRROR")


def test_9b_an_unreadable_mirror_is_not_verified_not_zero():
    docs = _doc("staff 176", "2026-12-07", {"AH001": {"status": "done"}})
    pg = {"_available": False, "_reason": "credential gate shut", "by_day": {}}
    out = cmpsnap.compare({"documents": docs}, _cap(docs, pg), "2026-12-07")
    hit = [f for f in out if f["task_id"] == "AH001"][0]
    assert hit["mirror"].startswith("NOT_VERIFIED")
    assert "credential gate shut" in hit["mirror"]


# ------------------------------------------------- 10, 11 identity and refs

def test_10_a_duplicate_temp_ref_cannot_be_minted_twice():
    """Duplicate BP Ref: the namespace formats one ref per sequence number,
    and a malformed one is refused."""
    sys.path.insert(0, str(PERIES / "04_Build"))
    from collector import task_identity as ti
    one = ti.format_temp_ref(ti.team_token("AH"), 1)
    assert one == "TMP-AH-0001"
    assert ti.format_temp_ref(ti.team_token("AH"), 1) == one   # deterministic
    assert ti.format_temp_ref(ti.team_token("AH"), 2) != one
    assert ti.is_temp_ref("TMP-AH-0001") is True
    assert ti.is_temp_ref("TMP-AH-1") is False                 # too short


def test_10b_no_ah_ref_has_ever_been_published():
    """Duplicate prevention starts from a verified zero: if a TMP-AH- or
    AH-QUEUE- ref already existed on the board, a new publisher could
    re-issue it. Observed 2026-12-07: none exist in 26,587 posts."""
    evidence = PROJECT / "03_Data" / "ah_queue_readiness_2026-12-07.json"
    if not evidence.is_file():
        pytest.skip("readiness evidence not captured")
    ev = json.loads(evidence.read_text(encoding="utf-8"))
    assert ev["refs_on_board"]["TMP-AH%"] == 0
    assert ev["refs_on_board"]["AH-QUEUE%"] == 0


def test_11_staff_mapping_comes_from_the_authoritative_directory():
    """Incorrect staff mapping: the five ids are not hard-coded guesses -
    they are the ids v_staff_directory gives for department='Amazon'."""
    assert sorted(src.AH_STAFF) == [27, 30, 37, 164, 176]
    code = (AUTOMATION / "sheet_pg_source.py").read_text(encoding="utf-8")
    assert "v_staff_directory" in code
    assert "department = 'Amazon'" in code


def test_11b_the_directory_is_recorded_with_the_ids():
    """The five ids must come back from the directory as a set, and the names
    are deliberately NOT asserted here: CLAUDE.md forbids committing staff
    names, so this file holds ids only and checks that each id resolves to a
    non-empty name in the git-ignored evidence."""
    evidence = PROJECT / "03_Data" / "ah_queue_readiness_2026-12-07.json"
    if not evidence.is_file():
        pytest.skip("readiness evidence not captured")
    ev = json.loads(evidence.read_text(encoding="utf-8"))
    got = {d["staff_id"]: d["name"] for d in ev["staff_directory"]}
    assert sorted(got) == [27, 30, 37, 164, 176]
    assert all(isinstance(n, str) and n.strip() for n in got.values())


# -------------------------------------- 12, 13, 14 publishing stays blocked

def test_12_the_engine_now_knows_ah_and_the_seven_ph_profiles_survived():
    """Rewritten 2026-12-07. The earlier version asserted AH was ABSENT from
    the engine, with exactly seven profiles. That premise was retired by the
    account owner's instruction to register AH, so the thing worth protecting
    changed: not that AH is missing, but that adding it took nothing away.
    An eighth profile that quietly displaced one of the seven would break five
    live PH teams and the 09:00 run they share."""
    sys.path.insert(0, str(PERIES / "04_Build"))
    from collector import publish_profile as pp
    from collector import task_id_namespace as tn
    keys = [x.team_key for x in pp._PROFILES]
    SEVEN = ["team18", "dm", "team19", "team20", "team22", "team23", "ebay"]
    for k in SEVEN:
        assert k in keys, f"{k} was lost when ah was added"
    assert "ah" in keys
    assert len(keys) == 8, keys
    ns = list(tn.declared_namespaces())
    for k in SEVEN:
        assert k in ns
    assert "ah" in ns
    # and no two teams can collide in person_board_post
    tn.assert_isolated()
    pp.load_profiles()


def test_12b_the_ah_namespace_resolves_to_its_own_token():
    """It used to raise, which was correct while nothing had approved it.
    Now it must resolve, and resolve to AH's own prefix rather than to a PH
    team's - the whole point of the namespace being per-team."""
    sys.path.insert(0, str(PERIES / "04_Build"))
    from collector import task_id_namespace as tn
    a = tn.namespace("ah", reload=True)
    assert a.token == "AH"
    for other in ("18", "19", "20", "22", "23", "DM", "EBAY"):
        assert a.token != other


def test_13_delivery_is_proven_and_production_writes_are_still_off():
    """Scenario 13, rewritten twice now, and each time because evidence beat
    an assumption.

    First version: no AH My Work registry exists. Wrong - all five are in
    staging_ai.v_person_links and each is already fed from person_board_post
    as BP-<post_id>.

    Second version: therefore publishing is unapproved, proven by
    ah_delivery.json and ah_publishers.json being ABSENT. Both now exist, by
    the account owner's instruction, so file absence can no longer carry the
    claim. What still holds - and is the only thing that ever mattered - is
    that nothing writes: the three delivery switches are off.
    """
    real = PROJECT / "config" / "ah_mywork_sources.json"
    if real.is_file():
        d = json.loads(real.read_text(encoding="utf-8"))
        assert len(d["sources"]) == 5
        assert all(x["mapping_confirmed"] for x in d["sources"])
    dl = pathlib.Path.home() / ".eod_secrets" / "ah_delivery.json"
    assert dl.is_file(), "the delivery file should exist now"
    cfg = json.loads(dl.read_text(encoding="utf-8"))
    assert cfg["enabled"] is False, "production writes were enabled"
    assert cfg["approved_by"] is None and cfg["approved_at"] is None
    assert cfg["dsn"] is None, "a credential was put in the delivery file"


def test_14_the_overlay_approves_the_lead_and_cannot_invent_an_identity():
    """Retry idempotence still cannot be exercised - no task has been
    published - but the reason is no longer "nobody is authorised". One
    publisher is. So this protects the property that makes that safe: the
    out-of-repo overlay supplies an APPROVAL and nothing else. If it could
    also supply a staff_id, a file on one PC could attribute work to anyone.
    """
    ov = pathlib.Path.home() / ".eod_secrets" / "ah_publishers.json"
    assert ov.is_file()
    d = json.loads(ov.read_text(encoding="utf-8"))
    entries = d["publishers"]
    assert len(entries) == 1
    e = entries[0]
    assert e["approved_by"] and e["approved_at"]
    # The overlay must NOT carry an identity: task_queue reads staff_id from
    # the committed pilot config only, so this key must be absent entirely.
    assert "staff_id" not in e, "the overlay carries an identity it must not"
    assert "candidate_staff_id" not in e
    assert e["management_signoff"] == "PENDING"


def test_14b_the_publisher_cannot_touch_the_leads_queue_tab():
    """Rewritten 2026-12-07, and this is now the most important test here.

    It used to check that the publisher wrote only a NOTE to TAB 02 and never
    a task row. That stopped being enough when TAB 02 became the Team Lead's
    own task-entry surface, because the danger is no longer writing the wrong
    row - it is writing at all. The refresh writes each tab from A1 and then
    values:batchClear's everything beneath, to the end of the grid, so a task
    the lead typed there would be destroyed: overwritten if it sat inside the
    rewritten block, cleared if it sat below it.

    So the assertion is now the absence of that tab from the write path.
    """
    code = (AUTOMATION / "publish_ah_workbook.py").read_text(encoding="utf-8")
    # The mirror goes to its own tab, named by a constant.
    assert 'MIRROR_TAB = "04 ASSIGNMENT MIRROR"' in code
    assert "(MIRROR_TAB," in code
    # And TAB 02 may appear ONLY in prose, never as a write target.
    for line in code.splitlines():
        if "02 CENTRAL TASK QUEUE" not in line:
            continue
        stripped = line.strip()
        assert stripped.startswith("#") or stripped.startswith("#:") or             stripped.startswith('"') or stripped.startswith("'"), (
                f"TAB 02 appears outside a comment, so it may be a write "
                f"target again: {line!r}")


# ------------------------------------------------------------------ 15, 16

def test_15_a_failing_phase_cannot_fail_the_shared_task():
    """Scheduler failure and recovery: both wrappers exit 0 so a bad AH run
    cannot make a good PH morning look failed. This is not a style choice -
    the first supervised test DID fail rc=6 and the wrapper still exited 0."""
    for name in ("run_ah_sheetpg_0900.cmd", "run_ah_1750.cmd"):
        text = (AUTOMATION / name).read_text(encoding="utf-8")
        assert "exit /b 0" in text, name
        # Both files MENTION --allow-dev-pg in a comment explaining that they
        # never pass it. Check the executable lines, not the prose.
        live = [l for l in text.splitlines()
                if l.strip() and not l.strip().lower().startswith("rem")]
        assert not any("--allow-dev-pg" in l for l in live), name
        assert any("python " in l for l in live), name


def test_15b_recovery_is_possible_because_snapshots_are_never_overwritten():
    code = (AUTOMATION / "collect_ah_1750.py").read_text(encoding="utf-8")
    assert "Never overwrite a snapshot" in code
    assert "_r{n}" in code


def test_15c_a_snapshot_on_disk_is_read_only():
    snaps = sorted((PROJECT / "03_Data" / "snapshots").glob("ah_1750_*.json"))
    if not snaps:
        pytest.skip("no snapshot collected yet")
    assert not os.access(snaps[-1], os.W_OK)


def test_16_the_ph_action_is_untouched_and_runs_first():
    """PH teams remain unaffected: the backup taken before the change still
    matches the first action of the live task."""
    backup = (PROJECT / "10_Deployment"
              / "Team18_Daily_0900_Validation_BACKUP_2026-12-07.xml")
    assert backup.is_file()
    # Export-ScheduledTask | Out-File -Encoding utf8 writes UTF-8; older
    # exports in this project are UTF-16. Try both rather than guessing.
    xml = ""
    for enc in ("utf-8", "utf-16", "utf-8-sig"):
        try:
            xml = backup.read_text(encoding=enc, errors="replace")
        except (UnicodeError, ValueError):
            continue
        if "run_all_teams_0900_hidden.vbs" in xml:
            break
    assert "run_all_teams_0900_hidden.vbs" in xml
    # and the AH phase was NOT in the backup - it is the new, last action
    assert "run_ah_sheetpg_hidden.vbs" not in xml


def test_16b_the_1750_task_is_separate_from_the_ph_task():
    """17:50 is an AH-only checkpoint; it must not share the PH task."""
    text = (AUTOMATION / "run_ah_1750.cmd").read_text(encoding="utf-8")
    assert "OWN scheduled task" in text
    assert "run_all_teams_0900" not in text


# ------------------------------------------------ TAB 02: assignment records

def _board_cap(available=True):
    return {"_board": {
        "_available": available,
        "_reason": "" if available else "gate shut",
        "by_staff": {"27": [{"post_id": 1, "source_ref": "X-1", "priority": "TASK",
                             "text": "t", "detail": "d", "due_on": "2026-12-07",
                             "created_at": "2026-12-07 10:00", "created_by": "c",
                             "owner_bot": "Amazon", "closed_at": None,
                             "objective": "OBJ-1", "value_gbp_week": None}]}}}


def test_tab02_rows_are_full_width_or_the_merge_swallows_them():
    """Every queue row must carry all 18 cells.

    Row 2 of this tab is a merged A2:R2 cell in the template. A row written
    there keeps column A only - which silently lost 17 cells on the first
    assignment row until the merge was found. The note owns that row now and
    the assignments start at row 3.
    """
    import publish_ah_workbook as pub
    rows = pub.tab2_rows(_board_cap())
    assert len(rows) == 1
    assert len(rows[0]) == len(pub.TAB2_HEADER) == 18


def test_the_mirror_note_is_written_before_any_assignment_row():
    """The merged-row lesson, carried to the tab that now holds the mirror.

    On TAB 02 row 2 was a merged A2:R2 cell, and an 18-cell row written there
    kept column A and silently lost the other seventeen. The mirror moved to
    its own tab on 2026-12-07, so the merge no longer applies - but the
    assembly order does, because the note is what tells a reader these are
    EXISTING posts rather than queue assignments.
    """
    code = (AUTOMATION / "publish_ah_workbook.py").read_text(encoding="utf-8")
    assembly = code.split("(MIRROR_TAB,")[1][:200]
    assert "[TAB2_HEADER, mirror_note()] + tab2_rows" in assembly


def test_tab02_says_which_fields_the_source_cannot_supply():
    import publish_ah_workbook as pub
    row = pub.tab2_rows(_board_cap())[0]
    assert row[6] == "not recorded in the source"      # Deliverable
    assert row[7] == "not recorded in the source"      # Acceptance Criteria
    assert "no column in the source" in row[14]
    assert "NOT published by this tool" in row[13]


def test_tab02_is_empty_when_the_board_cannot_be_read():
    """No board, no invented rows."""
    import publish_ah_workbook as pub
    assert pub.tab2_rows(_board_cap(available=False)) == []
    assert pub.tab2_rows({}) == []


def test_the_1750_collector_writes_the_capture_it_built_from():
    """The builder and publisher both read the NEWEST capture file, so the
    collector must write its own or the tabs come from a stale one - which is
    why the queue tab was empty at first."""
    code = (AUTOMATION / "collect_ah_1750.py").read_text(encoding="utf-8")
    assert "sheetpg_capture_" in code
    assert "cap_path.write_text" in code


# ------------------------------------------- My Work publishing: the AH gaps

PERIES_CONFIG = PERIES / "config"


def test_all_five_mywork_mappings_are_verified():
    """All five sheets were found and opened on 2026-12-07, so the real
    config must carry five confirmed mappings - not placeholders."""
    p = PROJECT / "config" / "ah_mywork_sources.json"
    if not p.is_file():
        pytest.skip("the real (git-ignored) mapping file is not on this machine")
    d = json.loads(p.read_text(encoding="utf-8"))
    assert [s["staff_id"] for s in d["sources"]] == [27, 30, 37, 164, 176]
    for s_ in d["sources"]:
        assert s_["mapping_confirmed"] is True, s_
        assert len(s_["sheet_id"]) == 44, s_["staff_id"]
        assert s_["access"] == "VERIFIED", s_


def test_the_committed_template_still_carries_no_real_id_or_name():
    p = PROJECT / "config" / "ah_mywork_sources.example.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    for s_ in d["sources"]:
        assert s_["sheet_id"] == "PASTE_SHEET_ID_HERE", s_
        assert s_["employee"] == f"staff {s_['staff_id']}", s_
    # The forbidden names are read from the GIT-IGNORED real file, so this
    # test can enforce "no staff name is committed" without containing one.
    blob = json.dumps(d)
    real = PROJECT / "config" / "ah_mywork_sources.json"
    if not real.is_file():
        pytest.skip("the real mapping file is not on this machine")
    for s_ in json.loads(real.read_text(encoding="utf-8"))["sources"]:
        name = s_["employee"]
        if name.startswith("staff "):
            continue
        assert name not in blob, f"a real staff name reached the template"
        assert s_["sheet_id"] not in blob, "a real sheet id reached the template"


def test_ah_has_two_layouts_and_they_are_not_interchangeable():
    """The hazard this discovery turned up.

    Staff 27 uses the PH 16-column contract (Ref in C, PROOF LINK in K).
    The other four use an 11-column layout where Ref is in B and K is
    TEAM LEADER. A writer that assumed one layout for the team would put a
    proof link into the team leader's column.
    """
    d = json.loads((PROJECT / "config" / "ah_mywork_sources.example.json")
                   .read_text(encoding="utf-8"))
    lay = {s_["staff_id"]: s_["layout"] for s_ in d["sources"]}
    assert lay[27] == "MY_UPDATE_16COL"
    assert {lay[k] for k in (30, 37, 164, 176)} == {"MY_ANSWER_11COL"}
    a = d["layouts"]["MY_UPDATE_16COL"]
    b = d["layouts"]["MY_ANSWER_11COL"]
    assert a["ref_column"] == "C" and b["ref_column"] == "B"
    assert "PROOF LINK" in a["employee_owned_columns"]["K"]
    assert "TEAM LEADER" in b["employee_owned_columns"]["K"]
    assert "overwrites the team leader" in b["_warning"]
    # A is the employee's in both, and DONE must never be written to it
    for l_ in (a, b):
        assert "never DONE" in l_["employee_owned_columns"]["A"]


def test_the_ah_template_keeps_the_ph_column_contract():
    """Columns A, J and K are the employee's. The contract must carry them
    through unchanged, or a future writer could overwrite them."""
    d = json.loads((PROJECT / "config" / "ah_mywork_sources.example.json")
                   .read_text(encoding="utf-8"))
    lay = d["layouts"]["MY_UPDATE_16COL"]
    cols = {k: v for k, v in lay["columns"].items()}
    assert lay["header_row"] == 4
    assert "MY UPDATE" in cols["A"]
    assert "MY NOTE" in cols["J"]
    assert "PROOF LINK" in cols["K"]
    assert cols["I"] == "Status"
    assert cols["C"] == "Ref"


def test_no_ah_staff_id_appears_in_another_teams_mywork_sources():
    """If an AH staff id were listed under another team, a publish for that
    team could deliver an Amazon task to the wrong sheet."""
    import glob
    files = glob.glob(str(PERIES_CONFIG / "*mywork_sources*.json"))
    if not files:
        pytest.skip("no sources files on this machine")
    ah = {27, 30, 37, 164, 176}
    for f in files:
        d = json.loads(pathlib.Path(f).read_text(encoding="utf-8"))
        # Compare numerically. A substring check matches "staff_id": 272
        # inside "staff_id": 27 and reports a clash that is not there.
        ids = {s.get("staff_id") for s in (d.get("sources") or [])
               if isinstance(s, dict)}
        clash = ids & ah
        assert not clash, f"{pathlib.Path(f).name} lists AH staff {sorted(clash)}"


def test_nothing_in_this_project_can_reach_a_my_work_sheet_id():
    """Requirement 8/9, enforced by reach rather than by intent.

    TWO modules now READ config/ah_mywork_sources.json - the queue creator
    for its Assigned To dropdown, and the My Work block to turn a staff_id
    into the name a reader recognises. Reading employee labels is harmless;
    what
    must stay impossible is getting hold of a My Work *sheet id*, because
    that is the only way a write could land on an employee's columns A, J or
    K. So the rule is: no module may take sheet_id out of that file.
    """
    readers = []
    for p in AUTOMATION.glob("*.py"):
        code = p.read_text(encoding="utf-8")
        if "ah_mywork_sources" in code:
            readers.append(p.name)
            # A boundary, or this matches "spreadsheet_id" - the queue
            # workbook's OWN id, which is fine and is not a My Work sheet.
            hits = re.findall(r"(?<![A-Za-z_])sheet_id", code)
            assert not hits, (
                f"{p.name} reads the My Work registry AND takes sheet_id "
                f"out of it ({len(hits)} occurrence(s))")
        assert "v_person_links" not in code, f"{p.name} resolves My Work links"
    # The allowlist is deliberately exact: a new reader has to be added
    # here on purpose, which is the moment to ask whether it wants names or
    # whether it is reaching for a sheet id. Both of these want names.
    assert sorted(readers) == ["ah_queue_mywork_block.py",
                               "create_ah_queue_workbook.py"], readers
    # and no module writes a completion status into anybody's row
    # Executable code only: a comment that NAMES "DONE" - the styler has one,
    # recording which values the preserved conditional formats colour - is
    # documentation, not a write.
    joined = " ".join(_executable_source(p) for p in AUTOMATION.glob("*.py"))
    assert "DONE" not in joined, "a literal DONE is written somewhere"


def test_ah_is_registered_and_the_committed_config_still_approves_nobody():
    """This test used to assert AH was absent, and said why: "the gate stays
    shut until a human registers AH deliberately." A human did, on 2026-12-07.
    So it now guards the split that keeps the gate meaningful afterwards -
    identity in the repository, approval outside it. The committed file alone
    must authorise nobody, or a clone of this repo would carry the authority
    to publish to real employees.
    """
    sys.path.insert(0, str(PERIES / "04_Build"))
    from collector import task_queue as tq
    cfg_path = PERIES / "config" / "ah_pilot.json"
    assert cfg_path.is_file()
    shipped = tq.load_pilot_config(cfg_path, use_overlay=False)
    assert tq.authorised_publishers(shipped) == [], (
        "the committed AH config authorises a publisher; publishing is no "
        "longer fail-closed in a fresh clone")
    # the entry is there, with an identity and deliberately no approval
    raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    entries = raw["publishers"]["entries"]
    assert len(entries) == 1 and entries[0]["staff_id"] == 27
    assert "approved_by" not in entries[0]
    assert "approved_at" not in entries[0]
    # and with the overlay, exactly one publisher - the lead, nobody else
    ov = pathlib.Path.home() / ".eod_secrets" / "ah_publishers.json"
    live = tq.load_pilot_config(cfg_path, overlay=ov, use_overlay=True)
    assert [(x.label, x.staff_id) for x in tq.authorised_publishers(live)] == \
        [("Amazon Team Lead", 27)]
    for member in (30, 37, 164, 176, None, 999):
        assert not tq.resolve_publisher(live, member).allowed


def test_the_ah_queue_source_ref_scheme_is_documented_and_unused():
    """AH-QUEUE- is the idempotency key AH would use. Nothing may have used
    it yet, or duplicate prevention would not start from zero."""
    doc = (PROJECT / "02_Discovery"
           / "PH_PUBLISHING_ARCHITECTURE_AND_AH_GAP.md").read_text(encoding="utf-8")
    assert "AH-QUEUE-TMP-AH-0001" in doc
    assert "fn_task_submit" in doc
    ev = PROJECT / "03_Data" / "ah_queue_readiness_2026-12-07.json"
    if ev.is_file():
        assert json.loads(ev.read_text(encoding="utf-8"))["refs_on_board"]["AH-QUEUE%"] == 0


# ------------------------------------------- the AH queue workbook + publisher

def test_the_queue_workbook_uses_the_ph_contract_not_a_retyped_copy():
    """Requirement 5 of the earlier spec, still binding: reuse, do not rebuild.

    The creator must take its columns from collector.dm_queue, so AH cannot
    drift from PH without the PH definition changing first.
    """
    code = (AUTOMATION / "create_ah_queue_workbook.py").read_text(encoding="utf-8")
    assert "from collector import dm_queue as tmpl" in code
    assert "tmpl.COLUMNS" in code
    assert "tmpl.required_fields_formula" in code
    assert "tmpl.band_spans()" in code
    # the two AH-only tokens
    assert 'TASK_ID_PREFIX = "TMP-AH-"' in code
    assert 'QUEUE_REF_PREFIX = "AH-QUEUE-"' in code


def test_the_queue_creator_refuses_to_make_a_second_workbook():
    code = (AUTOMATION / "create_ah_queue_workbook.py").read_text(encoding="utf-8")
    assert "ALREADY EXISTS" in code
    assert "second opinion about what Amazon has been asked" in code


def test_the_roster_dropdown_comes_from_the_verified_mappings():
    """A name typed into this script could disagree with delivery."""
    code = (AUTOMATION / "create_ah_queue_workbook.py").read_text(encoding="utf-8")
    assert "ah_mywork_sources.json" in code
    assert 'd["sources"]' in code


def test_the_publisher_proposal_records_that_it_was_superseded():
    """The proposal was written when no grant existed and said so. The grant
    now exists, so a file still claiming "AWAITING SIGN-OFF" would be the
    stalest kind of wrong: a reader would think publishing was unauthorised
    when a publisher is live. It must name what replaced it."""
    p = PROJECT / "config" / "ah_publishers.PROPOSED.json"
    assert p.is_file()
    d = json.loads(p.read_text(encoding="utf-8"))
    assert "SUPERSEDED" in d["_status"].upper()
    assert "ah_publishers.json" in json.dumps(d)


def test_requirement_1_was_a_refusal_and_is_recorded_as_resolved():
    """It WAS a refusal, on 2026-12-07, and the record of why must survive
    being resolved: the email was in neither source, so the gate refused it.
    What resolved it was not the email becoming more convincing but six
    authoritative sources being found that name its owner."""
    d = json.loads((PROJECT / "config" / "ah_publishers.PROPOSED.json")
                   .read_text(encoding="utf-8"))
    f = d["_blocking_finding_requirement_1"]
    assert f["answer"] == "NO."
    assert f["decision_code_today"] == "EMAIL_NOT_IN_IDENTITY_REGISTRY"
    # and no email literal is committed here
    assert "@" not in json.dumps(d).replace("email", "")


# ------------------------------------- the queue workbook and its Apps Script

def test_the_single_workbook_is_recorded_with_all_five_tabs():
    st = PROJECT / "config" / "ah_queue_workbook.json"
    if not st.is_file():
        pytest.skip("the queue workbook state file is git-ignored")
    d = json.loads(st.read_text(encoding="utf-8"))
    assert len(d["spreadsheet_id"]) == 44
    assert d["task_id_prefix"] == "TMP-AH-"
    assert d["queue_ref_prefix"] == "AH-QUEUE-"
    # Five tabs in ONE workbook since the 2026-12-07 correction: the three
    # EOD tabs, the lead's queue, and the worker's request tab.
    for tab in ("01 DAILY TASK DETAILS", "02 CENTRAL TASK QUEUE",
                "03 EOD VALIDATION", "04 ASSIGNMENT MIRROR",
                "Publish Requests"):
        assert tab in d["tabs"], tab
    # the row the headers are on is load-bearing: the worker asserts the
    # Publish Requests header on row 1, and a banner above it would break it
    assert "row 1" in d["tabs"]["Publish Requests"]
    assert "row 2" in d["tabs"]["02 CENTRAL TASK QUEUE"]
    # the separate queue workbook must be recorded as retired, not forgotten
    r = d["_retired_separate_workbook"]
    assert "RETIRED" in r["status"]
    assert "explicit approval" in r["not_deleted"]


def test_the_apps_script_is_bound_to_ahs_own_workbook():
    """Not merely installed - bound to AH's workbook and no other. The
    installer compares parentId against the team's spreadsheet_id before it
    writes, which is what stops one team's files landing in another's."""
    ledger = pathlib.Path.home() / ".eod_secrets" / "team_apps_script_ids.json"
    if not ledger.is_file():
        pytest.skip("the script id ledger is outside the repo")
    d = json.loads(ledger.read_text(encoding="utf-8"))
    assert "ah" in d, "no AH script project is recorded"
    # the other teams' entries must survive AH being added
    for k in ("team19", "team22", "team23"):
        assert k in d, f"{k}'s script project id was lost"


def test_the_generated_ah_script_matches_the_generator():
    """A hand-edit would give AH different rules from PH with nothing
    failing - the reason these files are generated at all."""
    sys.path.insert(0, str(PERIES / "automation"))
    sys.path.insert(0, str(PERIES / "04_Build"))
    try:
        import generate_team_apps_script as gen
    except Exception as exc:                        # pragma: no cover
        pytest.skip(f"the generator is not importable here: {exc}")
    assert "ah" in gen.TEAMS
    spec = gen.TEAMS["ah"]
    assert spec.token == "AH"
    assert spec.team_id is None, (
        "AH is a department, not a PH allocation team; a team_id would put it "
        "in the numeric namespace")
    stale = [p.name for p, text in gen.expected(("ah",)).items()
             if not p.is_file() or p.read_text(encoding="utf-8") != text]
    assert stale == [], f"hand-edited or stale: {stale}"


def test_no_task_has_been_published_for_ah():
    """The claim this whole deployment must not make falsely. Checked against
    the project's own record rather than the database, so it runs offline."""
    dl = pathlib.Path.home() / ".eod_secrets" / "ah_delivery.json"
    if dl.is_file():
        cfg = json.loads(dl.read_text(encoding="utf-8"))
        assert cfg["enabled"] is False
        assert cfg["dsn"] is None
    # and the queue's own task-row guard still holds
    st = PROJECT / "config" / "ah_queue_workbook.json"
    if st.is_file():
        d = json.loads(st.read_text(encoding="utf-8"))
        assert "_not_enabled" in d


def test_the_styler_writes_no_cell_value_and_preserves_meaning():
    """Formatting only, and it must stay that way.

    The styling script runs against the workbook that holds the Team Lead's
    own queue tab, so a values write from it would be a write to their data.
    It must also not delete the conditional-format rules the workbook already
    carried: those colour PASS/FAIL, Done/In progress and NOT VERIFIED, which
    is the colour a reader relies on to find failed rows.
    """
    path = AUTOMATION / "style_ah_workbook.py"
    code = path.read_text(encoding="utf-8")
    # Executable code only - the docstring explains what the PHASES do with
    # values:batchUpdate, which is prose about other code, not a call here.
    live = _executable_source(path)
    # No values WRITE, in any form. The styler does GET values - it reads
    # each tab's header row to size columns by the text they hold - so the
    # test has to separate reading from writing rather than ban the word.
    for forbidden in ("values:batchUpdate", "values:batchClear",
                      "values:append", "userEnteredValue"):
        assert forbidden not in live, (
            f"the styler can write values: {forbidden} appears in code")
    # and every values endpoint it touches at all is a read
    for line in code.splitlines():
        if "/values/" not in line:
            continue
        assert "s.get(" in line, f"a values endpoint is not a read: {line!r}"
    # The styler DOES delete conditional-format rules now - its own, so a
    # second run does not stack another copy of all 21. What must hold is
    # that the deletion is BOUNDED by the eight rules the workbook already
    # carried, which colour PASS/FAIL, Done/In progress, NOT VERIFIED and
    # BLOCKED/DONE. An unbounded clear would look like a tidier script and
    # would silently throw that colour away.
    # TAB03 went 3 -> 0 on 2026-12-08, deliberately: its three rules
    # were PASS / FAIL / NOT VERIFIED on the old "Validation Result"
    # column U, and the six-column change removed that column. A rule
    # for a column that no longer exists is a leftover, not formatting
    # worth preserving. TAB01 and QUEUE are untouched, which is what
    # this test is really guarding.
    assert "ORIGINAL_CF = {TAB01: 3, TAB03: 0, QUEUE: 2," in code
    assert "keep = ORIGINAL_CF.get(name, have)" in code
    assert "range(max(0, have - keep))" in code
    assert "preserving" in code


def test_the_my_work_block_cannot_reach_the_leads_entry_rows():
    """TAB 02 is written now - but only row 53 and below.

    The lead's rows are protected by construction rather than by care:
    every range ah_queue_mywork_block writes goes through reserved(), which
    raises when the range starts above RESERVED_FIRST_ROW. That guard has
    already earned its place - it refused 'O53:P202' while the boundary was
    set one row too high, which is how the off-by-one was found instead of
    shipped.
    """
    import importlib.util
    path = AUTOMATION / "ah_queue_mywork_block.py"
    spec = importlib.util.spec_from_file_location("ah_blk", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["ah_blk"] = mod
    spec.loader.exec_module(mod)

    # The 2026-12-07 layout: report under the headings, lead's rows below.
    assert mod.REPORT_FIRST_ROW == 3
    assert mod.REPORT_LAST_ROW == 32
    assert mod.SEPARATOR_ROW == 33
    assert mod.LEAD_FIRST_ROW == 35
    assert mod.LEAD_LAST_ROW == 84
    # the band, the headings and EVERY one of the lead's rows are refused
    for rng in ("A1", "A2", "A2:U2", "A35", "A35:U84", "A84", "A100"):
        with pytest.raises(ValueError, match="REFUSED"):
            mod.reserved(rng)
    # a range that starts inside the report but runs into the lead's rows
    # is refused too - the guard checks both ends, which the first version
    # did not
    with pytest.raises(ValueError, match="REFUSED"):
        mod.reserved("A3:U84")
    # and the report band plus its summary line are reachable
    for rng in ("A3", "A3:U32", "A33", "A11:U32"):
        assert mod.TAB in mod.reserved(rng)
    # a range naming no row is refused, not guessed at
    with pytest.raises(ValueError, match="names no row"):
        mod.reserved("A:U")

    # Both scheduled paths refresh it. run_ah_sheetpg.py is in this list
    # because it, not run_ah_0900.py, is what the 09:00 task actually runs:
    # action 2 of Team18_Daily_0900_Validation is run_ah_sheetpg_hidden.vbs.
    # run_ah_0900.py's sheet+postgres mode returns before its own refresh and
    # delegates here, so a hook only there would never run in the morning.
    for name in ("collect_ah_1750.py", "run_ah_0900.py",
                 "run_ah_sheetpg.py"):
        src = (AUTOMATION / name).read_text(encoding="utf-8")
        assert "ah_queue_mywork_block.py" in src, f"{name} does not refresh it"

    code = path.read_text(encoding="utf-8")
    # it says what each row IS, so a reminder is never shown as assigned work
    assert '"EOD-MISS:": "EOD REMINDER - not assigned work"' in code
    assert '"LEADTASK:": "LEAD NAG - not assigned work"' in code

    # ONE schema for the tab: the report's headers are the lead's headers,
    # taken from the queue contract rather than retyped, and the live row 2
    # is compared before anything is written. Two schemas on one tab would
    # give one column letter two meanings.
    assert "def canonical_headings()" in code
    assert "c.heading for c in tmpl.COLUMNS" in code
    assert "if [h.strip() for h in live] != [h.strip() for h in want]:" in code
    assert "REFUSED: row 2 does not match the queue contract" in code
    assert len(mod.canonical_headings()) == 21
    # the old 10-column report schema is gone
    assert '"Ref", "Employee", "Kind"' not in code
    assert "COLS = [" not in code
    # rows are 21 wide, and the clear covers all 21 columns
    assert 'row = [""] * 21' in code
    assert 'f"A{clear_from}:U{REPORT_LAST_ROW}"' in code

    # PUBLISHER names who published it, and that is legitimately a bot or
    # a person - the producer bot for a board row, the Team Lead for a row
    # published from this tab. An earlier version wrote
    # "n/a - not published from this tab" into every one of them, which was
    # too cautious: it threw away a fact the source does hold.
    # Executable code only: the comment above the mapping quotes the old
    # string to explain why it went. Fifth time in this project.
    assert "n/a - not published from this tab" not in _executable_source(path)
    assert 'p.get("created_by")' in code and 'p.get("owner_bot")' in code
    assert "row[3] = (str(p.get(" in code
    # Task Source is provenance, not the publisher repeated
    assert 'row[19] = "staging_ai.person_board_post' in code

    # Status is still NOT a completion claim - that part was right.
    assert '"OPEN - no employee completion in this source"' in code

    # A row published from this tab keeps its real queue Task ID; a board
    # row gets the template's BOT- marker. Column A therefore tells the two
    # apart on its own, which is what the row colour tests.
    assert 'ref[len(QUEUE_REF_PREFIX):] if from_queue' in code
    assert 'else f"BOT-{p[' in code
    # It publishes nothing, and reuses the project's existing read.
    # Executable code only: the module's docstring explains that it does NOT
    # call fn_task_submit, and a raw scan matches that sentence. This is the
    # fourth test in this project to make that mistake - hence the helper.
    assert "fn_task_submit" not in _executable_source(path)
    assert "read_board_tasks" in code


def test_row_colour_says_who_assigned_the_work():
    """A whole-row tint: green if a person assigned it, blue if a bot did.

    Two things have to hold, and the second is the one that broke first.
    """
    code = (AUTOMATION / "style_ah_workbook.py").read_text(encoding="utf-8")

    assert 'BY_BOT = rgb("#E3EDF9")' in code
    assert 'BY_LEAD = rgb("#E6F4EA")' in code

    # The report zone splits on column A: a board row carries the
    # template's BOT- marker, a row published from this tab carries its
    # real queue Task ID. Task Source cannot be the test any more - it now
    # holds the table name, because owner_bot moved to Publisher.
    assert 'LEFT($A{DATA_FIRST_ROW},4)="BOT-"' in code
    assert 'LEFT($A{DATA_FIRST_ROW},4)<>"BOT-"' in code
    # The lead's zone needs no test of origin - it is their surface, so any
    # filled row is theirs.
    # The lead tint must test the TEMPLATE's idea of a filled row, not
    # COUNTA over the whole row: O and P hold formulas returning "" on an
    # empty row, and COUNTA counts a formula cell regardless. The first
    # version did exactly that and painted all fifty empty rows solid
    # green, so the tab opened on a blank green field with the data far
    # below it. That is what the screenshot showed.
    assert 'COUNTA($A{LEAD_FIRST_ROW}:$U{LEAD_FIRST_ROW})' not in code, (
        "the lead tint counts the formula columns again")
    assert 'filled = ",".join(' in code
    assert 'f"=COUNTA({filled})>0"' in code
    for h in ("Assigned To", "Task Title", "Priority", "Deadline"):
        assert f'"{h}"' in code

    # ORDER. Every rule goes in at index 0, so each new one pushes the last
    # down and the final order is the REVERSE of the order added. The
    # whole-row tints must therefore be added BEFORE the narrow chips, or
    # they end up on top and swallow them - Sheets applies only the first
    # matching rule to a cell. Proven in the live sheet: a bot row shows 18
    # of 21 cells tinted, the other three being the BP Ref, Required Fields
    # and Sync Status chips sitting correctly above it.
    assert code.index("reqs += row_colour(") < code.index("reqs += chips("), (
        "the row tints are added after the chips, so they will cover them")

    # Sync Status chips must live in THIS file. Added by hand to the sheet
    # once, they vanished the next time this script ran - correctly, since
    # it cleans its own rules back to the originals. A rule only survives if
    # it is declared here.
    for label in ("EOD REMINDER", "LEAD NAG", "existing assigned task",
                  "published from this tab"):
        assert f'("{label}", ' in code, f"no Sync Status chip for {label}"

    # and the legend that explains the two colours is written by the block,
    # not typed into the sheet where it could drift from the rules above
    blk = (AUTOMATION / "ah_queue_mywork_block.py").read_text(encoding="utf-8")
    # the colour key now rides on the one summary line under the report,
    # rather than a separate legend row and a four-clause banner
    assert "GREEN = assigned by the Team Lead" in blk
    assert "BLUE = assigned by a bot" in blk
    assert "SEPARATOR_ROW = 33" in blk
    assert "def separator(" in blk


def test_a_merge_in_the_leads_zone_is_refused_not_written_over():
    """A merge inside rows 3-52 must stop the report being written.

    This guard exists because of a real fault that was very hard to read: a
    stray B3:U3 merge made writes to C3, D3 and E3 return HTTP 200 with the
    range they asked for, and read back EMPTY. It looked exactly like a
    script deleting the lead's first row on every run. publish_ah_workbook
    was suspected and run in isolation to clear it - it was innocent, and
    its clear ranges never leave its own three tabs.

    So the module now reads the tab's merges first and refuses, naming the
    repair, rather than writing a report above a row that silently eats
    input.
    """
    code = (AUTOMATION / "ah_queue_mywork_block.py").read_text(encoding="utf-8")
    assert 'merged = [m for m in (sh_meta.get("merges") or [])' in code
    assert "LEAD_FIRST_ROW - 1 <= m.get(" in code
    assert "REFUSED: the Team Lead's zone contains a merged range" in code
    assert "repair_ah_queue_lead_zone.py --apply" in code
    assert "return 4" in code

    # and the repair rebuilds from the contract, never by hand
    rep = (AUTOMATION / "repair_ah_queue_lead_zone.py").read_text(encoding="utf-8")
    assert "unmergeCells" in rep
    assert "tmpl.required_fields_formula(row)" in rep
    assert "tmpl.missing_fields_formula(row)" in rep
    assert "valueInputOption=USER_ENTERED" in rep, (
        "formulas written as RAW would land as text, not formulas")
    # it must not touch the report zone
    assert "FIRST, LAST = 35, 84" in rep
    assert "REPORT_FIRST, REPORT_LAST, SEPARATOR = 3, 32, 33" in rep


def test_tab02_says_what_was_assigned_TODAY_not_just_what_is_open():
    # The lead could not see today's work on TAB 02, and the reason was
    # not a missing row: 8 tasks were open and NONE had been assigned
    # that day - the newest board post for the team was the previous
    # afternoon. The tab showed 17 November rows at the top with nothing
    # distinguishing them, so "open" and "assigned today" were
    # indistinguishable. Two different questions, now answered
    # separately.
    import ah_queue_mywork_block as blk
    old = {"created_at": "2026-11-17 09:00", "post_id": 1, "staff_id": 30}
    new = {"created_at": "2026-12-08 08:30", "post_id": 2, "staff_id": 30}
    assert blk.assigned_on(new, "2026-12-08")
    assert not blk.assigned_on(old, "2026-12-08")
    assert not blk.assigned_on({}, "2026-12-08")

    # newest first, so today is at the top of the band
    rows = blk.rows_for([old, new], {}, "2026-12-08")
    code = (PROJECT / "automation" /
            "ah_queue_mywork_block.py").read_text(encoding="utf-8")
    assert "reverse=True" in code
    i_sync = 13
    assert "ASSIGNED TODAY" in rows[0][i_sync] or \
        "ASSIGNED TODAY" in rows[1][i_sync]
    assert any("CARRIED OVER from 2026-11-17" in r[i_sync] for r in rows)

    # and the summary states the count outright, including zero
    line = blk.separator([old], {}, "now", "2026-12-08")
    assert "ASSIGNED TODAY (2026-12-08) = 0" in line
    assert "CARRIED OVER, still open = 1" in line
    line2 = blk.separator([old, new], {}, "now", "2026-12-08")
    assert "ASSIGNED TODAY (2026-12-08) = 1" in line2
