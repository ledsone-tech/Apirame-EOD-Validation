"""The team 19/22/23 Apps Script is DERIVED from Team 18's, and stays derived.

The Team 18 queue validator is 45 KB of rules that
`test_queue_rules_gs_parity.py` already polices against
`collector.queue_rules`. A hand-written per-team copy would be a fourth
and fifth place for those rules to live and the parity test would police
only one of them - so each team's files are generated, and the first test
here regenerates them and compares. A hand-edit fails the build instead
of quietly giving one team different rules from another.

These tests check the TEXT. What the generated code DOES when it runs is
`06_QA/tests/gs/test_team_queue_validation_gs.js`, which loads each
team's three files into one sandbox and executes them - because a
substitution table that renamed a function in its declaration but missed
one call site produces a file that passes every text test here and then
silently falls back to an empty Task ID prefix at run time.

Nothing here deploys anything. Pasting a file into a workbook's Apps
Script project is a human act and installing a trigger is a separate one.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import automation.generate_team_apps_script as gen
from collector import checkpoints
from collector import publish_profile as pp
from collector import task_queue as tq
from collector import task_id_namespace as tin

DOCS = Path(gen.DOCS)
KEYS = tuple(gen.TEAMS)

#: Every (team, ported stem) pair, for the parametrised checks.
PORTED_PAIRS = [(k, s) for k in KEYS for s in gen.PORTED]


# ---------------------------------------------------------------------------
# Derived, and still derived
# ---------------------------------------------------------------------------

def test_every_generated_file_matches_the_generator():
    """The whole point. Run `--write` if this fails."""
    stale = [p.name for p, text in gen.expected().items()
             if not p.is_file() or p.read_text(encoding="utf-8") != text]
    assert stale == [], (
        f"these team Apps Script files were hand-edited or are out of "
        f"date: {stale}. Change the Team 18 source or the team's "
        f"config/<team>_pilot.json, then run "
        f"automation/generate_team_apps_script.py --write")


def test_every_team_with_a_workbook_is_covered():
    """Team 20 was deliberately absent while it had no pilot config and
    no workbook. It has had both since 2026-12-02, and being absent cost
    it the lead's half of the publish chain: its `Publish Requests` tab
    has never held a row, because nothing on that workbook can append
    one. A team with a pilot config belongs here."""
    assert KEYS == ("team19", "team20", "team22", "team23")
    for key in KEYS:
        assert (gen.ROOT / "config" / f"{key}_pilot.json").is_file()


def test_this_generator_does_not_own_the_dm_or_team18_files():
    """The DM output carries a department-specific config header approved
    on 2026-11-23, and Team 18 is the SOURCE. Either appearing here would
    mean this generator had started overwriting them."""
    owned = {p.name for p in gen.expected()}
    for name in owned:
        assert not name.startswith("dm_"), name
        assert not name.startswith("team18_"), name
    assert "team18_queue_validation.gs" not in owned


@pytest.mark.parametrize("key,stem", PORTED_PAIRS)
def test_the_ported_body_keeps_no_team18_reference(key, stem):
    """A team-19 file telling a lead to create `team18_queue_validation`,
    or naming `TEAM18-QUEUE-` as the idempotency key, sends them to the
    wrong place. The generated HEADER names its source on purpose and is
    skipped."""
    text = (DOCS / f"{key}_{stem}.gs").read_text(encoding="utf-8")
    body = text.split("*/", 1)[1]          # drop the generated header
    for token in ("TEAM18", "team18", "Team 18", "TMP-18"):
        assert token not in body, f"{key}/{stem}: {token!r} survived"


def _every_staff_name() -> set[str]:
    """Every person and team name in `config/teams.json`.

    Read from the registry rather than written out here, so this test
    needs no staff name of its own and widens automatically when a team
    or a member is added. The registry itself holds the names; CLAUDE.md
    line 24 is about not spreading them further.
    """
    import json
    data = json.loads((gen.ROOT / "config" / "teams.json")
                      .read_text(encoding="utf-8"))
    names: set[str] = set()
    for team in data["teams"]:
        for word in str(team.get("name") or "").split():
            if word not in {"Team", ""}:
                names.add(word)
        for member in team.get("members") or []:
            for word in str(member.get("name") or "").split():
                if word:
                    names.add(word)
        for label in (team.get("expected_staff_ids") or {}).values():
            names.add(str(label))
    return {n for n in names if len(n) > 3}


@pytest.mark.parametrize("key,stem", PORTED_PAIRS)
def test_no_staff_name_survives_into_a_generated_file(key, stem):
    """CLAUDE.md line 24: never commit staff names.

    The Team 18 source opens by naming its lead - "<name> types a task
    onto the `Central Task Queue` tab" - so the substitution table has
    to rewrite it, or Team 18's lead ends up named in another team's
    file. This is the check `test_dm_apps_script.py` does NOT have,
    which is why the DM file still carries that name.

    The replacement is a ROLE WORD and not this team's lead's name, for
    the same reason: the team DISPLAY names in `config/teams.json` are
    built from the lead's name, so the captions here use the numeric
    form, "Team 19".
    """
    text = (DOCS / f"{key}_{stem}.gs").read_text(encoding="utf-8")
    for name in _every_staff_name():
        assert name not in text, f"{key}/{stem}: staff name {name!r}"


@pytest.mark.parametrize("key,stem", PORTED_PAIRS)
def test_the_ported_file_is_as_well_formed_as_its_source(key, stem):
    """Brace counts equal to the SOURCE's, not necessarily balanced:
    `team18_queue_validation.gs` has one `{` inside a regex literal.
    Equal-to-source is the honest check; equal-to-each-other would fail
    on a file that was already fine."""
    src = (DOCS / f"team18_{stem}.gs").read_text(encoding="utf-8")
    out = (DOCS / f"{key}_{stem}.gs").read_text(encoding="utf-8")
    for ch in "{}()":
        assert out.count(ch) == src.count(ch), f"{key}/{stem}: {ch!r}"


@pytest.mark.parametrize("key,stem", PORTED_PAIRS)
def test_every_function_survived_the_substitution(key, stem):
    src = (DOCS / f"team18_{stem}.gs").read_text(encoding="utf-8")
    out = (DOCS / f"{key}_{stem}.gs").read_text(encoding="utf-8")
    names = lambda t: set(re.findall(r"^function ([A-Za-z0-9_]+)", t, re.M))
    assert names(out) == names(src), f"{key}/{stem}"


def test_the_teams_do_not_share_a_config_accessor_name():
    """Two files declaring `TEAM18_CHECKPOINT_CONFIG_` in one project
    would make the second silently win - Apps Script hoists every
    function declaration before running any top-level statement, and
    gives no warning."""
    seen = {}
    for key in KEYS:
        fn = gen.TEAMS[key].config_fn
        assert fn not in seen, f"{key} and {seen[fn]} share {fn}"
        seen[fn] = key
        assert fn != "TEAM18_CHECKPOINT_CONFIG_"
        assert fn != "DM_CHECKPOINT_CONFIG_"


# ---------------------------------------------------------------------------
# What is NOT ported, and why
# ---------------------------------------------------------------------------

def test_the_unported_files_are_named_with_a_reason():
    assert set(gen.NOT_PORTED) == {
        "queue_publish", "0900_checkpoint", "1500_eod", "sheet_setup"}
    for stem, why in gen.NOT_PORTED.items():
        # A reason somebody can act on, not "same".
        assert len(why) > 30, f"{stem}: {why!r}"


@pytest.mark.parametrize("key", KEYS)
@pytest.mark.parametrize("stem", ["0900_checkpoint", "1500_eod"])
def test_no_team_apps_script_checkpoint_exists(key, stem):
    """The live checkpoint is the Python engine on Windows Task
    Scheduler. An Apps Script copy would be a SECOND scheduled run of
    the same checkpoint against the same run key."""
    assert not (DOCS / f"{key}_{stem}.gs").exists()


@pytest.mark.parametrize("key", KEYS)
def test_no_team_publish_api_script_exists(key):
    """`team18_queue_publish.gs` calls an HTTPS API its own header says
    is not deployed and should not be, because the only database
    credential available is write-capable on the table that stores
    publisher authorisation itself."""
    assert not (DOCS / f"{key}_queue_publish.gs").exists()


@pytest.mark.parametrize("key", KEYS)
def test_the_ported_files_cannot_reach_another_workbook(key):
    """The cross-team guard that matters most.

    `SpreadsheetApp.getActive()` binds to whichever workbook the script
    is installed in; `openById` would let team 19's script read or write
    team 22's. Only `team18_0900_checkpoint.gs` contains `openById`, and
    it is deliberately not ported - so no generated file can name
    another team's spreadsheet, and none of them holds a spreadsheet id
    to name it with.
    """
    for stem in gen.PORTED:
        text = (DOCS / f"{key}_{stem}.gs").read_text(encoding="utf-8")
        assert "openById" not in text, f"{key}/{stem}"
        assert "docs.google.com/spreadsheets" not in text, f"{key}/{stem}"


# ---------------------------------------------------------------------------
# The team configuration
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("key", KEYS)
def test_the_manifest_pins_the_teams_timezone(key):
    """A new Apps Script project takes its `timeZone` from the creating
    user's locale, and the Team 18 WORKBOOK was measured at
    `America/Los_Angeles` on 2026-11-16 - so the default is known to be
    wrong here. A wrong project zone makes `new Date()` read a different
    day."""
    import json as _json
    cfg = checkpoints.settings(team=key, reload=True)
    text = (DOCS / f"{key}_appsscript.json").read_text(encoding="utf-8")
    manifest = _json.loads(text)
    assert manifest["timeZone"] == cfg.timezone_name
    assert manifest["runtimeVersion"] == "V8"


@pytest.mark.parametrize("key", KEYS)
def test_the_manifest_declares_no_oauth_scope(key):
    """Exactly as the live Team 18 manifest does.

    With no `oauthScopes`, Apps Script infers the narrowest set from the
    code actually present - Spreadsheet and Ui. A hand-written list could
    only widen it, and `script.external_request` in particular must never
    appear: nothing ported here calls `UrlFetchApp`, and the live
    `team18_manual_publish.gs` that does is deliberately not ported.
    """
    import json as _json
    manifest = _json.loads(
        (DOCS / f"{key}_appsscript.json").read_text(encoding="utf-8"))
    assert "oauthScopes" not in manifest


@pytest.mark.parametrize("key", KEYS)
def test_no_manual_publish_script_exists(key):
    """The live Team 18 project carries `team18_manual_publish.gs`, which
    is in no repository, has no generator and no test.

    Read on 2026-11-30: it POSTs to an endpoint held in Script Properties
    with a Bearer token, then WRITES Task ID, BP Ref and Sync Status -
    the three columns `qvAssertWritable_` exists to keep the validator
    out of. It also hard-codes `TMP-18-` and carries its own objective
    rule (OBJ-1/OBJ-2/BOTH), a second place for a rule to live.

    It is deliberately NOT ported. Its execution history over the ~30-day
    retention window is EMPTY - `publishSelectedTask` has never run -
    so nothing is lost by leaving it behind.
    """
    assert not (DOCS / f"{key}_manual_publish.gs").exists()
    for stem in gen.PORTED:
        text = (DOCS / f"{key}_{stem}.gs").read_text(encoding="utf-8")
        # Not the bare name: `qvPublishClientPresent_`'s comment NAMES
        # `publishSelectedTask` to explain the bug the guard exists for -
        # a menu item wired to a function defined in no file, where every
        # click failed. Banning the word would delete the explanation.
        # What must not exist is a DECLARATION or a MENU TARGET.
        assert "function publishSelectedTask" not in text, f"{key}/{stem}"
        assert "'publishSelectedTask'" not in text, f"{key}/{stem}"
        assert '"publishSelectedTask"' not in text, f"{key}/{stem}"


@pytest.mark.parametrize("key", KEYS)
def test_the_config_declares_the_real_team_id(key):
    """Unlike Digital Marketing, these ARE PH allocation teams, so the
    config states a number instead of null."""
    spec = gen.TEAMS[key]
    text = (DOCS / f"{key}_checkpoint_config.gs").read_text(encoding="utf-8")
    assert f"teamId: {spec.team_id}," in text
    assert f'teamKey: "{key}"' in text
    assert "teamId: null" not in text


@pytest.mark.parametrize("key", KEYS)
def test_the_config_carries_this_teams_namespace(key):
    text = (DOCS / f"{key}_checkpoint_config.gs").read_text(encoding="utf-8")
    ns = tin.namespace(key, reload=True)
    assert f'taskIdPrefix: "{ns.prefix}"' in text
    assert f'taskIdIssuing: "{ns.issuing}"' in text
    # Distinct from Team 18's. The two share the `TMP-` stem on purpose -
    # one pattern reads both, so a cross-team id is reported rather than
    # unreadable - and differ in the team token.
    assert ns.prefix == f"TMP-{gen.TEAMS[key].token}-"
    assert ns.prefix != tin.namespace("team18", reload=True).prefix


@pytest.mark.parametrize("key", KEYS)
def test_the_config_says_task_ids_are_typed_by_a_human(key):
    """No TMP-19-/22-/23- id has ever been issued and nothing can
    publish one, so the config must not promise that a pass will fill
    the cell in."""
    assert tin.namespace(key, reload=True).issuing == tin.MANUAL_ONLY
    text = (DOCS / f"{key}_checkpoint_config.gs").read_text(encoding="utf-8")
    assert "MANUAL_ONLY" in text


@pytest.mark.parametrize("key", KEYS)
def test_the_config_omits_a_source_ref_prefix(key):
    """Digital Marketing's config carries `sourceRefPrefix` because
    `DM-QUEUE-` is registered in `collector.publish_profile`.
    `TEAM19-QUEUE-` is NOT, so stating it as configuration would assert
    an approval that does not exist. No `.gs` code reads the field - the
    ported files read `taskIdPrefix` and `taskIdIssuing` and nothing
    else."""
    text = (DOCS / f"{key}_checkpoint_config.gs").read_text(encoding="utf-8")
    assert "sourceRefPrefix:" not in text


@pytest.mark.parametrize("key", KEYS)
def test_the_config_agrees_with_the_python_configuration(key):
    """Apps Script cannot read `config/<team>_pilot.json`, so the values
    are copied into it - and a copy that drifts is how a spreadsheet ends
    up with a different 09:00 from the engine."""
    cfg = checkpoints.settings(team=key, reload=True)
    text = (DOCS / f"{key}_checkpoint_config.gs").read_text(encoding="utf-8")
    assert f'tz: "{cfg.timezone_name}"' in text
    assert f"cutoffHour: {cfg.assignment_cutoff.hour}" in text
    assert f"cutoffMin: {cfg.assignment_cutoff.minute}" in text
    assert f"eodHour: {cfg.eod_deadline.hour}" in text
    assert f"eodMin: {cfg.eod_deadline.minute}" in text
    assert (f"taskHistoryLookbackDays: "
            f"{cfg.task_history_lookback_days}") in text


@pytest.mark.parametrize("key", KEYS)
def test_the_inherited_cutoff_is_labelled_as_unverified(key):
    """`config/<team>_pilot.json` marks the 09:00 assignment cutoff
    INHERITED_FROM_TEAM18_NOT_INDEPENDENTLY_VERIFIED. The lead-facing
    file must not present it as this team's measured business rule."""
    text = (DOCS / f"{key}_checkpoint_config.gs").read_text(encoding="utf-8")
    assert "NOT INDEPENDENTLY VERIFIED" in text
    # The EOD deadline is different: MD-064 is a company rule and
    # transfers on its own authority.
    assert "MD-064" in text


# ---------------------------------------------------------------------------
# Publishing stays shut
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("key", KEYS)
def test_a_publish_profile_exists_but_grants_nothing(key):
    """The gate this expansion must not open.

    Until 2026-11-30 there was no profile and `get_profile` RAISED. One
    was then registered per team, which changed nothing about who may
    publish and fixed a worse failure: without a profile
    `publish_request_worker.py --team team19` died with a traceback
    instead of reporting "no approved publisher". Fail-closed either way,
    but one is a diagnosis and the other is a crash.

    What still holds the gate, and what this asserts: the team's own
    `publishers.entries` is empty, so `resolve_publisher` refuses every
    identity. A profile says which namespace a team WOULD publish under.
    It grants nothing.
    """
    profile = pp.get_profile(key)
    assert profile.team_key == key
    # Distinct from every other team's, or two teams' submissions would be
    # indistinguishable in person_board_post. load_profiles() enforces it.
    assert profile.queue_ref_prefix == f"TEAM{gen.TEAMS[key].token}-QUEUE-"
    assert not profile.queue_ref_prefix.startswith("TEAM18")

    #: `use_overlay=False`: what must grant nothing is the file in the
    #: repository. team22 carries an entry for Jubista since 2026-12-01,
    #: authorised by the account owner in a git-ignored overlay; the
    #: committed file still approves nobody, which is the gate.
    cfg = tq.load_pilot_config(gen.ROOT / "config" / f"{key}_pilot.json",
                               use_overlay=False)
    assert not tq.authorised_publishers(cfg), (
        f"{key}'s committed config authorises a publisher; publishing is "
        f"no longer fail-closed and the install documentation must say so")
    for staff_id in (None, 109, 329):
        assert not tq.resolve_publisher(cfg, staff_id).allowed


@pytest.mark.parametrize("key", KEYS)
def test_the_generated_header_never_promises_that_publishing_is_live(key):
    """A lead reading the file must not think clicking the button
    publishes. It appends a request row; what happens next depends on
    an approval this repository does not carry.

    This used to assert the literal words "publish_profile has no
    entry", which pinned a FACT rather than the invariant. The fact
    expired the day teams 19, 22 and 23 were given profiles and
    publishers, and because the header was a frozen string the test
    kept passing while the file told its reader the opposite of the
    truth. So the header is now derived from the configuration, and
    what is asserted here is the part that must hold however the
    configuration changes: it is not deployed, and it never claims
    anybody is approved.
    """
    for stem in gen.PORTED:
        text = (DOCS / f"{key}_{stem}.gs").read_text(encoding="utf-8")
        header = text.split("*/", 1)[0]
        assert "NOT DEPLOYED" in header, f"{key}/{stem}"
        #: Either the path cannot run at all, or it can only run for
        #: somebody the committed file does not approve.
        assert ("NOT live" in header or "approves NOBODY" in header), (
            f"{key}/{stem} header does not say publishing is gated")
        assert "re-checks" in header or "NOT live" in header, f"{key}/{stem}"


def _code_only(text: str) -> str:
    """JavaScript with its comments removed.

    Scanned rather than grepped whole, because the file's own header
    says "it holds no credential, no dsn and no url" - and a test that
    read that sentence as evidence of a DSN would be reading the
    opposite of what it says.
    """
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    return re.sub(r"//.*", " ", text)


#: What would actually be dangerous in a spreadsheet-bound script: a way
#: to call out, or a secret to call out WITH.
_CREDENTIAL_PATTERNS = (
    r"UrlFetchApp",
    r"getOAuthToken",
    r"ScriptApp\.getIdentityToken",
    r"Bearer\s",
    r"postgres(?:ql)?://",
    r"password\s*[:=]",
    r"PropertiesService",      # where a secret would be stashed
)


@pytest.mark.parametrize("key,stem", PORTED_PAIRS)
def test_the_generated_script_holds_no_credential(key, stem):
    code = _code_only((DOCS / f"{key}_{stem}.gs").read_text(encoding="utf-8"))
    for pattern in _CREDENTIAL_PATTERNS:
        assert not re.search(pattern, code, re.I), f"{key}/{stem}: {pattern}"


@pytest.mark.parametrize("key", KEYS)
def test_a_click_is_a_request_not_a_publication(key):
    text = (DOCS / f"{key}_queue_request.gs").read_text(encoding="utf-8")
    assert "PUBLISH_REQUESTED" in text
    assert "a click is a request" in text.lower()


@pytest.mark.parametrize("key", KEYS)
def test_the_validator_writes_no_cell_value(key):
    """`qvAssertWritable_` is what keeps it to backgrounds and notes in
    the twelve mandatory columns - so Task ID, BP Ref and Sync Status
    stay out of its reach."""
    text = (DOCS / f"{key}_queue_validation.gs").read_text(encoding="utf-8")
    assert "function qvAssertWritable_" in text


# ---------------------------------------------------------------------------
# One onOpen / onEdit per project
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("key", KEYS)
def test_only_the_menu_file_declares_onopen_and_onedit(key):
    """Apps Script allows two `onOpen` declarations in one project and
    silently runs the last one. The menu file is the only place either
    may be declared, so a team's project has exactly one of each."""
    for stem in gen.PORTED:
        text = (DOCS / f"{key}_{stem}.gs").read_text(encoding="utf-8")
        declares = set(re.findall(r"^function (onOpen|onEdit)\b", text, re.M))
        if stem == "queue_validation_menu":
            assert declares == {"onOpen", "onEdit"}, f"{key}/{stem}"
        else:
            assert declares == set(), f"{key}/{stem}: {declares}"


def test_no_two_teams_files_can_share_one_project():
    """A safety note as a test.

    Every team's `queue_validation` declares the SAME 70 globals -
    `qvAddMenu`, `onOpen`, `QV_RULES` and the rest - because they are
    derived from one source. That is correct for separate bound
    projects, one per workbook, and FATAL if two are pasted into the
    same project: the second declaration wins with no warning.

    The only thing that differs is the config accessor, which is why it
    is team-tokenised: pasting team 22's validator into team 19's
    project leaves `TEAM22_CHECKPOINT_CONFIG_` undefined, and
    `qvNamespace_` falls back to an empty prefix instead of validating
    against the wrong team's.
    """
    names = lambda t: set(re.findall(r"^function ([A-Za-z0-9_]+)", t, re.M))
    sets = {k: names((DOCS / f"{k}_queue_validation.gs")
                     .read_text(encoding="utf-8")) for k in KEYS}
    first = sets[KEYS[0]]
    for key in KEYS[1:]:
        assert sets[key] == first, key
    # ... and each project's own accessor is unique to it, so a
    # cross-pasted file cannot resolve another team's settings.
    accessors = {gen.TEAMS[k].config_fn for k in KEYS}
    assert len(accessors) == len(KEYS)
