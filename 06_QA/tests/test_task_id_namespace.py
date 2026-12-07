"""Manual `TMP-DM-NNNN` Task IDs: the namespace, the gate, and what the
queue pass must refuse to do with them.

`CONTRACT.md` 1.7 is the approval record. The decision these tests pin is
narrower than it looks, so it is worth stating before the assertions:

* Digital Marketing Task IDs are **typed by a human** and `issue_task_ids`
  writes **no cell** on that queue. It reads, validates and reports.
* Team 18 is unchanged: `TMP-18-`, AUTOMATIC, and the same ids in
  `person_board_post` as before.

Every id here is synthetic. Nothing in this file calls `fn_task_submit`,
reads Google or needs a database.

What was actually broken before this change, and is asserted below so it
cannot come back:

1. `issue_task_ids.TEAM_ID` came from `config/team18_pilot.json` and
   `--team-id` was typed `int`, so the DM workbook could only ever have
   been given **Team 18 ids** (`test_the_issuer_has_no_integer_team_flag`,
   `test_the_dm_plan_never_produces_a_team18_id`).
2. `task_identity._TMP` matched neither `DM-TSK-0001` nor `TMP-DM-0001`,
   so every DM row read `MISSING_BP_REF`
   (`test_a_dm_id_is_a_usable_task_reference`).
3. `publish_requests._REQ_RE` retyped the id shape as `TMP-\\d+-\\d+`, so a
   Request ID built around a DM id could not be parsed back - and the
   duplicate guard that stops a second click queueing a second publish
   would have guarded nothing
   (`test_a_request_id_round_trips_a_dm_task_id`).
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from collector import dm_queue as dq
from collector import publish_profile as pp
from collector import publish_requests as prq
from collector import task_id_namespace as tin
from collector import task_identity as ti

#: The Task ID column headings `issue_task_ids` reads, in its own order.
FIXTURE_HEADERS = ["Task ID", "BP Ref (Phase 2)", "Assigned To",
                   "Task Title", "Instructions", "Deliverable",
                   "Acceptance Criteria"]
FIRST_ROW = 5


def issuer():
    """`automation/issue_task_ids.py`, imported the way the repo does."""
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    for extra in (root / "automation", root / "04_Build"):
        if str(extra) not in sys.path:
            sys.path.insert(0, str(extra))
    import issue_task_ids
    return issue_task_ids


def _point_dm_config_at(monkeypatch, path):
    """Make `namespace('dm')` read `path`.

    `TeamProfile` is a frozen dataclass, so the real profile's field
    cannot be assigned; a copy is substituted through `get_profile`
    instead. Nothing in the repository's own configuration is touched.
    """
    swapped = replace(tin.tp.DM, config_file=path)
    real = tin.tp.get_profile

    def fake(key=None):
        resolved = (key or tin.tp.DEFAULT_TEAM_KEY).strip().lower()
        return swapped if resolved == "dm" else real(key)

    monkeypatch.setattr(tin.tp, "get_profile", fake)

def row(task_id="", title="a task", instructions="do the thing"):
    return [task_id, "", "Someone", title, instructions, "", ""]


def plan(rows, team):
    return issuer().plan(FIXTURE_HEADERS, rows, FIRST_ROW, team=team)


def outcomes(decisions):
    return [d.outcome for d in decisions]


def codes(findings):
    return [f.code for f in findings]


# ===========================================================================
# 1. The namespace itself
# ===========================================================================

def test_the_two_approved_namespaces():
    dm = tin.namespace("dm", reload=True)
    t18 = tin.namespace("team18", reload=True)

    assert dm.prefix == "TMP-DM-"
    assert dm.token == "DM"
    assert dm.issuing == tin.MANUAL_ONLY
    assert dm.issues_automatically is False
    assert dm.state == tin.APPROVED
    # An APPROVED key must name a person and a time, or it is not one.
    assert dm.approved_by
    assert dm.approved_at

    assert t18.prefix == "TMP-18-"
    assert t18.token == "18"
    assert t18.issuing == tin.AUTOMATIC
    assert t18.issues_automatically is True


def test_the_dm_management_signoff_is_still_pending():
    """An operational approval is not a management sign-off.

    The same rule as the 17:45 cutoff in `CONTRACT.md` 1. A test, because
    turning this field into an approval is a one-word edit.
    """
    assert tin.namespace("dm", reload=True).management_signoff == "PENDING"


def test_an_unapproved_namespace_is_refused_not_defaulted(tmp_path,
                                                          monkeypatch):
    """There is no fallback prefix, and that is deliberate.

    The only prefix available to fall back on is the other team's, which
    is the one outcome this change exists to prevent - and `x or
    default()` in a lookup like this is how the 2026-11-25 incident
    connected a job to the wrong database.
    """
    cfg = json.loads(
        (tin.tp.get_profile("dm").config_file).read_text(encoding="utf-8"))
    for broken, match in (
            ({**cfg[tin.CONFIG_KEY], "state": "PROPOSED"}, "PROPOSED"),
            ({**cfg[tin.CONFIG_KEY], "approved_by": ""}, "approved_by"),
            ({**cfg[tin.CONFIG_KEY], "approved_at": ""}, "approved_at"),
            ({**cfg[tin.CONFIG_KEY], "issuing": "SOMETIMES"}, "issuing"),
            ({**cfg[tin.CONFIG_KEY], "value": "DM-TSK-"}, "TMP-<token>-"),
            ({**cfg[tin.CONFIG_KEY], "state": "YES"}, "state"),
    ):
        path = tmp_path / "dm_pilot.json"
        path.write_text(json.dumps({**cfg, tin.CONFIG_KEY: broken}),
                        encoding="utf-8")
        _point_dm_config_at(monkeypatch, path)
        with pytest.raises(tin.TaskIdNamespaceError, match=match):
            tin.namespace("dm", reload=True)
    # That the real file loads is `test_the_two_approved_namespaces`; it
    # cannot be asserted here, because `monkeypatch` is undone at teardown
    # and `get_profile` is still pointed at the broken copy on this line.


def test_a_missing_namespace_block_is_refused(tmp_path, monkeypatch):
    cfg = json.loads(
        (tin.tp.get_profile("dm").config_file).read_text(encoding="utf-8"))
    cfg.pop(tin.CONFIG_KEY)
    path = tmp_path / "dm_pilot.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    _point_dm_config_at(monkeypatch, path)
    with pytest.raises(tin.TaskIdNamespaceError, match="business-config"):
        tin.namespace("dm", reload=True)


def test_no_two_teams_share_a_namespace():
    assert tin.assert_isolated(reload=True)


def test_a_shared_token_is_refused(monkeypatch):
    """Two queues issuing the same ids would collide in `source_ref`."""
    clash = tin.Namespace(
        team_key="dm", prefix="TMP-18-", token="18",
        issuing=tin.MANUAL_ONLY, state=tin.APPROVED, approved_by="x",
        approved_at="y", management_signoff="PENDING")
    # `assert_isolated` reads DECLARED namespaces, so that an unapproved
    # team is checked for collision too; patch the function it calls.
    monkeypatch.setattr(tin, "declared_namespaces",
                        lambda **kw: {"team18": tin.namespace("team18"),
                                      "dm": clash})
    with pytest.raises(tin.TaskIdNamespaceError,
                       match="indistinguishable"):
        tin.assert_isolated()


def test_an_unapproved_team_does_not_blind_the_collision_check(monkeypatch):
    """A PROPOSED namespace used to make isolation raise for every team.

    That made the check blind exactly when a team was being added, which
    is the only moment a collision can be introduced.

    This asserted the real registry while eBay was PROPOSED. eBay was
    approved on 2026-12-04, leaving NO unapproved team to point at, so it
    now injects one: the property under test is about any unapproved
    team, and tying it to whichever team happens to be unapproved is what
    made it go stale.
    """
    real = tin.declared_namespaces(reload=True)
    assert set(real) >= {"team18", "dm", "ebay"}

    pending = tin.Namespace(
        team_key="newteam", prefix="TMP-NEW-", token="NEW",
        issuing=tin.MANUAL_ONLY, state=tin.PROPOSED, approved_by="",
        approved_at="", management_signoff="PENDING")
    monkeypatch.setattr(tin, "declared_namespaces",
                        lambda **kw: {**real, "newteam": pending})
    spaces = tin.assert_isolated()
    assert spaces["newteam"].state == tin.PROPOSED
    assert set(spaces) >= {"team18", "dm", "ebay", "newteam"}


def test_an_unapproved_namespace_still_cannot_issue_anything(
        tmp_path, monkeypatch):
    """Reading a declared prefix is not permission to use it.

    Proved against a COPY of a real config with its state forced back to
    PROPOSED; the real files are never written by a test.
    """
    original = tin.tp.get_profile
    raw = json.loads(original("ebay").config_file.read_text("utf-8"))
    raw["task_id_prefix"]["state"] = tin.PROPOSED
    raw["task_id_prefix"]["approved_by"] = None
    raw["task_id_prefix"]["approved_at"] = None
    copy = tmp_path / "pilot_proposed.json"
    copy.write_text(json.dumps(raw), encoding="utf-8")

    class _Stand:
        key = "ebay"
        config_file = copy

    monkeypatch.setattr(tin.tp, "get_profile", lambda k=None: _Stand)
    assert tin.declared_namespaces(reload=True)["ebay"].prefix == "TMP-EBAY-"
    with pytest.raises(tin.TaskIdNamespaceError, match="PROPOSED"):
        tin.namespace("ebay", reload=True)

    monkeypatch.setattr(tin.tp, "get_profile", original)
    assert tin.namespace("ebay", reload=True).state == tin.APPROVED


def test_a_colliding_prefix_is_caught_while_still_unapproved(monkeypatch):
    """The case the old behaviour could not see at all."""
    clash = tin.Namespace(
        team_key="ebay", prefix="TMP-18-", token="18",
        issuing=tin.MANUAL_ONLY, state=tin.PROPOSED, approved_by="",
        approved_at="", management_signoff="PENDING")
    monkeypatch.setattr(tin, "declared_namespaces",
                        lambda **kw: {"team18": tin.namespace("team18"),
                                      "ebay": clash})
    with pytest.raises(tin.TaskIdNamespaceError,
                       match="indistinguishable"):
        tin.assert_isolated()


# ===========================================================================
# 2. Manual ids: accepted, and never rewritten
# ===========================================================================

def test_a_dm_id_is_a_usable_task_reference():
    assert ti.is_temp_ref("TMP-DM-0001")
    assert ti.is_any_ref("TMP-DM-0001")
    assert ti.parse_temp_ref("TMP-DM-0001") == ("DM", 1)
    # The namespace that was declared in three files and never issued.
    assert not ti.is_temp_ref("DM-TSK-0001")
    assert not ti.is_any_ref("DM-TSK-0001")


def test_a_manual_id_off_a_spreadsheet_cell_normalises():
    """Case and surrounding whitespace are tolerated on the way IN.

    The BP path has done this since its first version, because the value
    reaches us through a cell. What is never done is writing the canonical
    form back: see `test_a_manual_id_is_never_rewritten`.
    """
    for spelling in ("TMP-DM-0001", "tmp-dm-0001", "  TMP-DM-0001 ",
                     "Tmp-Dm-0001"):
        assert ti.normalise_ref(spelling) == "TMP-DM-0001"


def test_a_manual_id_is_never_rewritten():
    rows = [row("TMP-DM-0007"), row(" tmp-dm-0009 ")]
    _, decisions, findings = plan(rows, "dm")
    assert outcomes(decisions) == [ti.ID_KEPT, ti.ID_KEPT]
    # The cell's own text, not a canonicalised version of it.
    assert [d.temp_ref for d in decisions] == ["TMP-DM-0007", "tmp-dm-0009"]
    assert not any(d.writes for d in decisions)
    assert codes(findings) == []


def test_a_manual_id_survives_a_resort():
    """Sorting the tab must change no id. That is what makes one permanent."""
    rows = [row("TMP-DM-0003"), row("TMP-DM-0001"), row("TMP-DM-0002")]
    _, forwards, _ = plan(rows, "dm")
    _, backwards, _ = plan(list(reversed(rows)), "dm")
    assert sorted(d.temp_ref for d in forwards) == \
        sorted(d.temp_ref for d in backwards)


def test_a_malformed_manual_id_is_reported_and_left_alone():
    """A nearly-right id is the dangerous kind: it reads as an id to a
    human scanning the column while matching nothing in code."""
    rows = [row("TMP-DM-1"), row("TMP-DM-00A1"), row("DM-TSK-0001"),
            row("TMP--0001")]
    _, decisions, findings = plan(rows, "dm")
    assert outcomes(decisions) == [ti.ID_KEPT] * 4
    assert not any(d.writes for d in decisions)
    assert codes(findings) == [ti.MISSING_BP_REF] * 4
    for raw, f in zip(["TMP-DM-1", "TMP-DM-00A1", "DM-TSK-0001",
                       "TMP--0001"], findings):
        assert raw in f.detail
        assert "left exactly as it is" in f.detail


def test_a_dm_content_row_with_no_id_is_owed_one_and_nothing_is_written():
    rows = [row("TMP-DM-0001"), row(""), ["", "", "", "", "", "", ""]]
    _, decisions, findings = plan(rows, "dm")
    assert outcomes(decisions) == [ti.ID_KEPT, ti.ID_MANUAL_REQUIRED,
                                   ti.ID_SKIPPED_EMPTY]
    assert not any(d.writes for d in decisions)
    assert decisions[1].temp_ref is None
    assert "typed by a human" in decisions[1].detail
    assert "TMP-DM-NNNN" in decisions[1].detail
    assert codes(findings) == []


def test_the_dm_queue_tab_tells_the_lead_to_type_the_id():
    """The column moved out of the AUTOMATIC band with the decision.

    A grey "Generated. Do not type here" note on the one cell she must
    type in would be the sheet lying about itself.
    """
    col = dq.column("Task ID")
    assert col.band == dq.BAND_INPUT
    note = dq.help_text_for("Task ID")
    assert note.startswith("Type the next unused TMP-DM-NNNN")
    assert "Generated" not in note
    # And the namespace is resolved, not written into the string.
    assert "{prefix}" in col.help_text


def test_the_task_id_help_is_not_a_literal():
    """D7, and the lesson of the 2026-11-25 breach.

    `run_dm_eod_validation.py` published the deadline as the literal
    `15:00 (VERIFIED, MD-064)`, so moving the approved time would have
    left the report printing the old one. A worked Task ID in a cell note
    is the same shape of literal.
    """
    from pathlib import Path
    src = (Path(__file__).resolve().parents[2]
           / "04_Build" / "collector" / "dm_queue.py").read_text(
               encoding="utf-8")
    offenders = [
        (i + 1, line) for i, line in enumerate(src.splitlines())
        if "TMP-DM-" in line
        and not line.lstrip().startswith(("#", "*", '"""'))
        and '"""' not in line
    ]
    assert offenders == [], offenders


# ===========================================================================
# 3. Duplicates
# ===========================================================================

def test_a_duplicate_manual_id_is_detected():
    rows = [row("TMP-DM-0002"), row("TMP-DM-0002"), row("TMP-DM-0003")]
    _, decisions, findings = plan(rows, "dm")
    assert codes(findings) == [ti.DUPLICATE_BP_REF]
    assert findings[0].bp_ref == "TMP-DM-0002"
    assert "2 rows" in findings[0].detail
    # Still never rewritten. A duplicate is a human's to resolve.
    assert outcomes(decisions) == [ti.ID_KEPT] * 3


def test_a_duplicate_is_detected_through_a_different_spelling():
    """`tmp-dm-0002` and `TMP-DM-0002` are one id, so two rows carrying
    them are a duplicate - not two ids that merely look alike."""
    rows = [row("TMP-DM-0002"), row(" tmp-dm-0002 ")]
    _, _, findings = plan(rows, "dm")
    assert codes(findings) == [ti.DUPLICATE_BP_REF]
    assert findings[0].bp_ref == "TMP-DM-0002"


def test_a_duplicate_stops_team18_issuing_into_an_ambiguous_tab():
    rows = [row("TMP-18-0002"), row("TMP-18-0002"), row("")]
    _, decisions, findings = plan(rows, "team18")
    assert codes(findings) == [ti.DUPLICATE_BP_REF]
    assert decisions[2].outcome == ti.ID_REFUSED_AMBIGUOUS
    assert not any(d.writes for d in decisions)


def test_a_duplicate_bp_ref_is_still_detected():
    """The check that predates temporary ids must keep working."""
    rows = [row("BP-254178"), row("BP-254178")]
    _, _, findings = plan(rows, "dm")
    assert codes(findings) == [ti.DUPLICATE_BP_REF]
    assert findings[0].bp_ref == "BP-254178"


# ===========================================================================
# 4. Team 18 must not move, and must not leak into DM
# ===========================================================================

def test_the_dm_plan_never_produces_a_team18_id():
    """The defect this change exists to fix.

    With `TEAM_ID` read from `team18_pilot.json`, pointing the issuer at
    the DM workbook stamped `TMP-18-` ids on DM rows.
    """
    rows = [row(""), row(""), row("")]
    _, decisions, _ = plan(rows, "dm")
    issued = [d.temp_ref for d in decisions if d.temp_ref]
    assert issued == []
    assert not any((d.temp_ref or "").upper().startswith("TMP-18-")
                   for d in decisions)


def test_the_issuer_has_no_integer_team_flag():
    """`--team-id 18` was the footgun: an int cannot name a department.

    DM has no team number - `ph_allocation_team` holds five teams and
    none is this one - so the flag now takes a team KEY.
    """
    import argparse
    iti = issuer()
    with pytest.raises(SystemExit):
        iti.main(["--team-id", "18", "--fixture"])
    assert iti.DEFAULT_TEAM == "team18"
    assert isinstance(argparse.ArgumentParser(), argparse.ArgumentParser)


def test_another_teams_id_on_the_dm_tab_is_a_finding_not_an_id():
    rows = [row("TMP-18-0004"), row("TMP-DM-0001")]
    _, decisions, findings = plan(rows, "dm")
    assert codes(findings) == [ti.FOREIGN_TEAM_REF]
    assert findings[0].bp_ref == "TMP-18-0004"
    assert "belongs to team 18" in findings[0].detail
    # Reported, and still never overwritten.
    assert outcomes(decisions) == [ti.ID_KEPT, ti.ID_KEPT]
    assert not any(d.writes for d in decisions)


def test_another_teams_id_does_not_advance_this_tabs_sequence():
    """`TMP-DM-0099` must not be reachable by putting `TMP-18-0098` on
    the DM tab - the two are separate sequences."""
    assert ti.next_temp_ref("dm", {"TMP-18-0098", "TMP-DM-0002"}) == \
        "TMP-DM-0003"
    assert ti.next_temp_ref(18, {"TMP-DM-0098", "TMP-18-0002"}) == \
        "TMP-18-0003"


def test_team18_still_issues_exactly_as_it_did():
    rows = [row("TMP-18-0001"), row(""), ["", "", "", "", "", "", ""],
            row("")]
    _, decisions, findings = plan(rows, "team18")
    assert outcomes(decisions) == [ti.ID_KEPT, ti.ID_ISSUED,
                                   ti.ID_SKIPPED_EMPTY, ti.ID_ISSUED]
    assert [d.temp_ref for d in decisions if d.writes] == \
        ["TMP-18-0002", "TMP-18-0003"]
    assert codes(findings) == []


def test_the_team18_namespace_is_the_one_in_person_board_post():
    """`TMP-18-0007` became `BP-337896`. Renaming this orphans every
    `TEAM18-QUEUE-TMP-18-nnnn` source_ref there is."""
    assert pp.TEAM18.task_id_prefix == "TMP-18-"
    assert pp.TEAM18.queue_ref_prefix == "TEAM18-QUEUE-"
    assert pp.TEAM18.source_ref_for("TMP-18-0007") == \
        "TEAM18-QUEUE-TMP-18-0007"


def test_the_generator_substitution_matches_the_two_namespaces():
    """The DM Apps Script is DERIVED from Team 18's by this pair."""
    import generate_dm_apps_script as gen
    pair = (tin.namespace("team18", reload=True).prefix,
            tin.namespace("dm", reload=True).prefix)
    assert pair in gen.SUBSTITUTIONS


# ===========================================================================
# 5. The mirror rows, and the BP Ref column
# ===========================================================================

def test_a_bot_mirror_row_is_untouched():
    """`BOT-BP-<id>` mirrors a task that already exists.

    It is MEANT to fail the temporary-id shape - one of the three guards
    that stop a read-only mirror becoming a second task - and the
    `MISSING_BP_REF` it raises on every issuer run is by design, not a
    regression (SKILL.md 11).
    """
    assert not ti.is_temp_ref("BOT-BP-312076")
    assert ti.is_imported_ref("BOT-BP-312076")
    rows = [row("BOT-BP-312076")]
    _, decisions, findings = plan(rows, "dm")
    assert outcomes(decisions) == [ti.ID_KEPT]
    assert not any(d.writes for d in decisions)
    assert codes(findings) == [ti.MISSING_BP_REF]
    assert dq.MIRROR_PREFIX == ti.IMPORTED_PREFIX


def test_the_bp_ref_column_is_never_written_by_the_id_path():
    """`BP Ref (Phase 2)` stays empty until `fn_task_submit` returns.

    The only column `apply_to_sheet` locates is `Task ID`, and it finds it
    by name on a fresh read of the grid.
    """
    from pathlib import Path
    src = (Path(__file__).resolve().parents[2]
           / "automation" / "issue_task_ids.py").read_text(encoding="utf-8")
    body = src.split("def apply_to_sheet", 1)[1].split("\ndef ", 1)[0]
    assert "COL_TASK_ID" in body
    assert "BP Ref" not in body
    # And a decision carries only a Task ID value, never a BP Ref.
    assert set(ti.IdDecision(1, "TMP-DM-0001", ti.ID_KEPT, "x").as_dict()) \
        == {"row_hint", "temp_ref", "outcome", "detail"}


def test_the_issuer_refuses_to_write_on_a_manual_queue():
    """Second of two guards. The planner already returns nothing with
    `writes` set; this is the one a future edit reaches first."""
    iti = issuer()
    with pytest.raises(tin.TaskIdNamespaceError, match="MANUAL_ONLY"):
        iti.apply_to_sheet(None, [], ns=tin.namespace("dm", reload=True))


def test_the_issuer_cli_writes_nothing_for_dm(capsys):
    iti = issuer()
    rc = iti.main(["--team", "dm", "--fixture"])
    out = capsys.readouterr().out
    assert rc == 3                      # a queue row is owed an action
    assert "MANUAL_ONLY" in out
    assert "Nothing is written" in out
    assert "TMP-18-" not in out


def test_the_issuer_cli_still_issues_for_team18(capsys):
    iti = issuer()
    rc = iti.main(["--fixture"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "AUTOMATIC" in out
    assert "TMP-18-0002" in out
    assert "Dry run" in out


# ===========================================================================
# 6. Publishing compatibility
# ===========================================================================

def test_a_dm_source_ref_is_built_from_the_manual_id():
    assert dq.source_ref_for("TMP-DM-0001") == "DM-QUEUE-TMP-DM-0001"
    assert pp.DM.source_ref_for("TMP-DM-0001") == "DM-QUEUE-TMP-DM-0001"
    # Still distinct from Team 18's, which is what keeps the two apart in
    # `person_board_post`.
    assert not dq.source_ref_for("TMP-DM-0001").startswith("TEAM18-")


def test_an_empty_task_id_still_cannot_build_a_submission_key():
    """An empty idempotency key matches every row and guards none."""
    with pytest.raises(ValueError, match="empty"):
        dq.source_ref_for("")


def test_a_request_id_round_trips_a_dm_task_id():
    """The bug the retyped regex hid.

    `_REQ_RE` spelled the id shape as `TMP-\\d+-\\d+`, which has digits
    where a DM id has letters. `request_id` would have written a row and
    `parse_request_id` would have returned None for it, so the OPEN-state
    duplicate guard - the thing that stops a second click queueing a
    second publish - would have matched nothing.
    """
    rid = prq.request_id("2026-11-27", "TMP-DM-0004", 1)
    assert rid == "2026-11-27:REQ:TMP-DM-0004:1"
    assert prq.parse_request_id(rid) == ("2026-11-27", "TMP-DM-0004", 1)
    # Team 18 unchanged.
    t18 = prq.request_id("2026-11-27", "TMP-18-0004", 2)
    assert prq.parse_request_id(t18) == ("2026-11-27", "TMP-18-0004", 2)
    # And something that is not an id is still not one.
    assert prq.parse_request_id("2026-11-27:REQ:DM-TSK-0004:1") is None


def test_publishing_still_authorises_nobody_for_dm():
    """A namespace is not a permission.

    `config/dm_pilot.json` approves no publisher, so an approved Task ID
    namespace must not have made a DM task publishable.
    """
    from collector import task_queue as tq
    cfg = tq.load_pilot_config(pp.DM.config_file, use_overlay=False)
    assert [p for p in cfg.publishers if p.approved_by] == []
    for publisher in cfg.publishers:
        assert not tq.resolve_publisher(cfg, publisher.staff_id).allowed


def test_the_apps_script_pattern_still_mirrors_the_python_one():
    """Both `.gs` validators read the same shape as Python.

    `test_queue_rules_gs_parity.py` asserts the Team 18 file; this adds
    the generated DM one, which is the file a DM lead would install.
    """
    from pathlib import Path
    docs = Path(__file__).resolve().parents[2] / "09_Documentation"
    backslash = chr(92)
    want = ti._TMP.pattern.replace(backslash, backslash * 2)
    for name in ("team18_queue_validation.gs", "dm_queue_validation.gs"):
        text = (docs / name).read_text(encoding="utf-8")
        assert f"taskIdPattern: '{want}'" in text, name
