"""Immediate post-publish delivery, aimed at the RIGHT team's sheets.

The delivery path itself (feed build, B4 cache-bust, read-back) is tested
by `test_sheet_refresh.py` and `test_post_publish_delivery.py`. What is
tested here is the one thing that was team-specific and wrong: which My
Work registry the worker consults when it goes looking for the employee's
sheet.

`_MyWorkSheets` read `config/team18_mywork_sources.json` whatever team it
was serving. No DM employee appears in that file, so `source_for` returned
None for all sixteen and the refresh could only ever answer "staff N is
not in this team's My Work registry". Nothing was written to the wrong
sheet - the lookup matches on staff_id and raises otherwise - but
immediate delivery was impossible for Digital Marketing while appearing
to be configured.

**Both registries hold live spreadsheet ids, so both are git-ignored**
(`.gitignore` 28-29) and only `.example.json` templates are tracked. Every
test that needs real contents is skipped when the file is absent, so this
file passes on a clone with no secrets - and the skip reason says which
file was missing rather than reporting a pass it did not earn.
"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import delivery_worker as dw                        # noqa: E402
from collector import publish_profile as pp         # noqa: E402
from collector import team_profile as tp            # noqa: E402

DM = tp.get_profile("dm")
T18 = tp.get_profile("team18")

needs_dm = pytest.mark.skipif(
    not DM.sources_file.is_file(),
    reason=f"{DM.sources_file.name} is git-ignored and absent here")
needs_t18 = pytest.mark.skipif(
    not T18.sources_file.is_file(),
    reason=f"{T18.sources_file.name} is git-ignored and absent here")


def roster_ids(profile) -> set[int]:
    cfg = json.loads(profile.config_file.read_text(encoding="utf-8"))
    return {int(m["staff_id"]) for m in cfg["roster"]["members"]
            if m.get("staff_id")}


def registry_ids(profile) -> set[int]:
    src = json.loads(profile.sources_file.read_text(encoding="utf-8"))
    return {int(s["staff_id"]) for s in src["sources"]}


# --- the defect: which registry gets read ---------------------------------

def test_the_two_registries_are_different_files():
    """If these ever became one file, every test below would prove nothing."""
    assert DM.sources_file != T18.sources_file
    assert DM.sources_file.name == "dm_mywork_sources.json"
    assert T18.sources_file.name == "team18_mywork_sources.json"


@needs_dm
def test_the_sheet_reader_uses_the_team_it_was_given():
    """The regression itself."""
    sheets = dw._MyWorkSheets(str(DM.sources_file))
    assert sheets.path == DM.sources_file
    assert sheets.source_for(51) is not None, (
        "staff 51 is in the DM registry; a reader given that registry "
        "must find her")


def test_no_argument_still_means_team_18():
    """The default must not have moved, whether or not the file is here."""
    if T18.sources_file.is_file():
        assert dw._MyWorkSheets().path == T18.sources_file
    else:
        with pytest.raises(FileNotFoundError,
                           match="team18_mywork_sources"):
            dw._MyWorkSheets()


@needs_dm
@needs_t18
def test_a_dm_employee_is_absent_from_team_18s_registry():
    """Why the wrong registry was not a harmless mistake.

    Had the two registries overlapped, the old code would have worked by
    accident for the overlapping people and the bug would have looked
    intermittent instead of total.
    """
    assert not (roster_ids(DM) & registry_ids(T18))


@needs_dm
def test_the_reader_refuses_an_employee_it_cannot_identify():
    """Fail closed: an unknown id raises, it never guesses a sheet."""
    sheets = dw._MyWorkSheets(str(DM.sources_file))
    assert sheets.source_for(999999) is None
    with pytest.raises(KeyError):
        sheets.read_refresh_cells(999999)


# --- the wiring ------------------------------------------------------------

def test_load_config_carries_the_sources_path():
    cfg = dw.load_config(ROOT / "config" / "does_not_exist.json",
                         sources_path="/x/dm_mywork_sources.json")
    assert cfg.sources_path == "/x/dm_mywork_sources.json"


def test_a_config_file_cannot_set_the_sources_path(tmp_path):
    """It names a path in the repository, so it is not delivery config.

    `dm_delivery.json` lives outside the repository and holds a database
    credential. A key there that redirected the sheet registry would be a
    way to change which employee's sheet is written from a file nobody
    reviews, so `load_config` ignores it.
    """
    p = tmp_path / "d.json"
    p.write_text(json.dumps({"enabled": True,
                             "sources_path": "/attacker/sources.json"}))
    cfg = dw.load_config(p, sources_path="/the/real/one.json")
    assert cfg.sources_path == "/the/real/one.json"


def test_the_worker_passes_its_own_teams_registry():
    """Structural: the call site must not hard-code a team again."""
    src = (ROOT / "automation" / "publish_request_worker.py").read_text(
        encoding="utf-8")
    assert "sources_path=str(PROFILE.team.sources_file)" in src


def test_every_publishing_team_has_its_own_registry_path():
    names = {k: tp.get_profile(k).sources_file for k in pp.load_profiles()}
    assert len(set(names.values())) == len(names), (
        f"two teams share a My Work registry: {names}")


# --- what the DM registry actually covers ---------------------------------

@needs_dm
def test_the_dm_registry_covers_the_roster_or_says_who_is_missing():
    """Documents the real gap rather than asserting a comfortable lie.

    Staff 24 (the DM lead) has no row in the registry, so a task assigned
    to HIM cannot be delivered immediately - it waits for the scheduled
    feed, as before. Fifteen of sixteen can. This pins that number: add
    his sheet and this fails, which is the prompt to delete the gap note;
    delete somebody else's and it fails too.
    """
    missing = roster_ids(DM) - registry_ids(DM)
    assert missing == {24}, (
        f"expected only staff 24 missing from the DM My Work registry; "
        f"missing={sorted(missing)}")


@needs_dm
def test_no_dm_employee_is_on_the_v3_layout():
    """Why the v3 permission gap does not block this team.

    `fn_job_person_sheet_feed_v3` is NOT security-definer, so it runs as
    the calling role, and `ops_admin` lacks four table privileges it
    needs. Every DM employee is v2, and `fn_job_person_sheet_feed_v2` IS
    security-definer, so the immediate rebuild works for all of them.
    Move a DM employee to v3 and this fails - which is the warning that
    their immediate delivery has stopped working.

    The id list is `engine_config.mywork_v3_staff_ids` as read on
    2026-12-03. It is asserted, not fetched: a test must not need the
    production database to run.
    """
    v3_on_2026_12_03 = {30, 33, 36, 37, 144, 149, 164, 176, 198, 324}
    assert not (roster_ids(DM) & v3_on_2026_12_03)
