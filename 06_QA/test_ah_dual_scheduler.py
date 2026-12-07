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

def test_12_the_engine_still_does_not_know_the_ah_team():
    """Central Queue publication: AH is absent from the engine's profiles,
    so a publish cannot be attempted for it even by mistake."""
    sys.path.insert(0, str(PERIES / "04_Build"))
    from collector import publish_profile as pp
    from collector import task_id_namespace as tn
    keys = [p.team_key for p in pp._PROFILES]
    assert "ah" not in keys
    assert len(keys) == 7
    assert "ah" not in list(tn.declared_namespaces())


def test_12b_asking_for_the_ah_namespace_raises():
    sys.path.insert(0, str(PERIES / "04_Build"))
    from collector import task_id_namespace as tn
    with pytest.raises(Exception):
        tn.namespace("ah")


def test_13_my_work_sheets_exist_but_publishing_is_still_unapproved():
    """Scenario 13 rewritten on evidence, 2026-12-07.

    The earlier version asserted that no AH My Work registry existed. That
    was wrong: staging_ai.v_person_links holds all five, every sheet opened
    read-only, and each is already fed from person_board_post as BP-<post_id>.
    So the thing worth protecting is no longer "no sheets" - it is that
    DELIVERY being proven does not make PUBLISHING approved.
    """
    # the mapping now exists and is confirmed
    real = PROJECT / "config" / "ah_mywork_sources.json"
    if real.is_file():
        d = json.loads(real.read_text(encoding="utf-8"))
        assert len(d["sources"]) == 5
        assert all(s_["mapping_confirmed"] for s_ in d["sources"])
    # and publishing is still shut, for reasons the sheets say nothing about
    assert not (pathlib.Path.home() / ".eod_secrets" / "ah_delivery.json").is_file()
    assert not (pathlib.Path.home() / ".eod_secrets" / "ah_publishers.json").is_file()


def test_14_no_ah_publisher_is_approved():
    """Publishing retry idempotence cannot be exercised while no identity is
    authorised to publish. The absence is the test."""
    assert not (Path.home() / ".eod_secrets" / "ah_publishers.json").is_file()


def test_14b_the_shipped_queue_tab_carries_no_task_row():
    csvp = PROJECT / "03_Data" / "tab03_eod_validation_sheetpg.csv"
    assert csvp.is_file()
    code = (AUTOMATION / "publish_ah_workbook.py").read_text(encoding="utf-8")
    assert "tab2_note()" in code          # the note, never a task row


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


def test_tab02_note_is_written_before_any_assignment_row():
    import publish_ah_workbook as pub
    code = (AUTOMATION / "publish_ah_workbook.py").read_text(encoding="utf-8")
    assembly = code.split('("02 CENTRAL TASK QUEUE"')[1][:200]
    assert "[TAB2_HEADER, tab2_note()] + tab2_rows" in assembly, (
        "the note must sit in the merged row 2, before the assignments")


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

    One module now READS config/ah_mywork_sources.json - the queue creator,
    for its Assigned To dropdown. Reading employee labels is harmless; what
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
    # exactly one reader today, and it only wants names
    assert readers == ["create_ah_queue_workbook.py"], readers
    # and no module writes a completion status into anybody's row
    joined = "".join(p.read_text(encoding="utf-8")
                     for p in AUTOMATION.glob("*.py"))
    for forbidden in ('"DONE"', "'DONE'"):
        assert forbidden not in joined, f"a literal {forbidden} is written somewhere"


def test_ah_is_still_absent_from_the_publishing_engine():
    """The gate stays shut until a human registers AH deliberately."""
    sys.path.insert(0, str(PERIES / "04_Build"))
    from collector import publish_profile as pp
    from collector import task_id_namespace as tn
    assert "ah" not in [p.team_key for p in pp._PROFILES]
    assert "ah" not in list(tn.declared_namespaces())
    assert not (pathlib.Path.home() / ".eod_secrets" / "ah_publishers.json").is_file()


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


def test_the_publisher_proposal_is_not_the_live_grant():
    """Requirement 5: prepare for sign-off, do not self-grant."""
    p = PROJECT / "config" / "ah_publishers.PROPOSED.json"
    assert p.is_file()
    d = json.loads(p.read_text(encoding="utf-8"))
    assert "NOT GRANTED" in d["_status"]
    assert d["proposed_publisher"]["confirmed_by"].startswith("MUST BE SET")
    # the live file must still not exist - creating it IS the authorisation
    assert not (pathlib.Path.home() / ".eod_secrets" / "ah_publishers.json").is_file()


def test_requirement_1_is_recorded_as_a_refusal():
    """Knowing the lead's email establishes nothing, and the record says so."""
    d = json.loads((PROJECT / "config" / "ah_publishers.PROPOSED.json")
                   .read_text(encoding="utf-8"))
    f = d["_blocking_finding_requirement_1"]
    assert f["answer"] == "NO."
    assert f["decision_code_today"] == "EMAIL_NOT_IN_IDENTITY_REGISTRY"
    # and no email literal is committed here
    assert "@" not in json.dumps(d).replace("email", "")
