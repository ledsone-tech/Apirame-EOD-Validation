"""The DM Apps Script is DERIVED from Team 18's, and stays derived.

The Team 18 queue validator is 45 KB of rules that
`test_queue_rules_gs_parity.py` already polices against
`collector.queue_rules`. A hand-written DM copy would be a second place
for those rules to live and the parity test would police only one of
them - so the DM files are generated, and the first test here
regenerates them and compares. A hand-edit fails the build instead of
quietly giving Digital Marketing different rules from Utharsika.

Nothing here deploys anything. Pasting a file into a workbook's Apps
Script project is a human act and installing a trigger is a separate
one; these tests check the TEXT, which is all that exists so far.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import automation.generate_dm_apps_script as gen
from collector import dm_queue as dq
from collector import dm_workbook as dw

DOCS = Path(gen.DOCS)


# ---------------------------------------------------------------------------
# Derived, and still derived
# ---------------------------------------------------------------------------

def test_every_generated_file_matches_the_generator():
    """The whole point. Run `--write` if this fails."""
    stale = [p.name for p, text in gen.expected().items()
             if not p.is_file() or p.read_text(encoding="utf-8") != text]
    assert stale == [], (
        f"these DM Apps Script files were hand-edited or are out of "
        f"date: {stale}. Change the Team 18 source or "
        f"config/dm_pilot.json, then run "
        f"automation/generate_dm_apps_script.py --write")


@pytest.mark.parametrize("stem", gen.PORTED)
def test_the_ported_body_keeps_no_team18_reference(stem):
    """A DM file telling a lead to create `team18_queue_validation`, or
    naming `TEAM18-QUEUE-` as the idempotency key, sends them to the
    wrong place. The generated HEADER names its source on purpose and is
    skipped."""
    text = (DOCS / f"dm_{stem}.gs").read_text(encoding="utf-8")
    body = text.split("*/", 1)[1]          # drop the generated header
    for token in ("TEAM18", "team18", "Team 18", "TMP-18"):
        assert token not in body, f"{stem}: {token!r} survived"


@pytest.mark.parametrize("stem", gen.PORTED)
def test_the_ported_file_is_as_well_formed_as_its_source(stem):
    """Brace counts equal to the SOURCE's, not necessarily balanced:
    `team18_queue_validation.gs` has 181 `{` and 182 `}` because one
    lives inside a regex literal. Equal-to-source is the honest check;
    equal-to-each-other would fail on a file that was already fine."""
    src = (DOCS / f"team18_{stem}.gs").read_text(encoding="utf-8")
    out = (DOCS / f"dm_{stem}.gs").read_text(encoding="utf-8")
    # Plus whatever DM declares it adds. The DM menu offers three
    # publish-request items Team 18's does not, with the two functions
    # behind them, so the counts differ by exactly those - and the
    # addition itself is the measure, not a number typed here.
    added = "".join(new for _find, new in gen.DM_ADDITIONS.get(stem, ()))
    removed = "".join(find for find, _new in gen.DM_ADDITIONS.get(stem, ()))
    for ch in "{}()":
        want = src.count(ch) + added.count(ch) - removed.count(ch)
        assert out.count(ch) == want, (
            "%s: %r - the file no longer matches its source plus its "
            "declared additions" % (stem, ch))


@pytest.mark.parametrize("stem", gen.PORTED)
def test_every_function_survived_the_substitution(stem):
    src = (DOCS / f"team18_{stem}.gs").read_text(encoding="utf-8")
    out = (DOCS / f"dm_{stem}.gs").read_text(encoding="utf-8")
    names = lambda t: set(re.findall(r"^function ([A-Za-z0-9_]+)", t, re.M))

    # Nothing Team 18 has may go missing - that is the half that
    # matters, because a dropped function is a menu item that fails on
    # click.
    assert names(src) <= names(out), (
        "%s: these Team 18 functions did not survive: %s"
        % (stem, sorted(names(src) - names(out))))

    # Anything EXTRA must be declared in the generator, not hand-typed
    # into a file whose own header says DO NOT EDIT. That is how
    # `qvCheckMenuWiring` and `qvPublishClientPresent_` came to sit in a
    # generated file for a week while the generator could not run.
    declared = "".join(new for _f, new in gen.DM_ADDITIONS.get(stem, ()))
    for extra in sorted(names(out) - names(src)):
        assert "function %s" % extra in declared, (
            "%s: %s is in the DM file but not declared in "
            "generate_dm_apps_script.DM_ADDITIONS" % (stem, extra))


# ---------------------------------------------------------------------------
# What is NOT ported, and why
# ---------------------------------------------------------------------------

def test_the_unported_files_are_named_with_a_reason():
    assert set(gen.NOT_PORTED) == {
        "queue_publish", "0900_checkpoint", "1500_eod", "sheet_setup"}
    for stem, why in gen.NOT_PORTED.items():
        # A reason somebody can act on, not "same".
        assert len(why) > 30, f"{stem}: {why!r}"


@pytest.mark.parametrize("stem", ["0900_checkpoint", "1500_eod"])
def test_no_dm_apps_script_checkpoint_exists(stem):
    """The live checkpoint is the Python engine. An Apps Script copy
    would be a SECOND scheduled run of the same checkpoint against the
    same run key, which is the duplicate Phase 7 forbids."""
    assert not (DOCS / f"dm_{stem}.gs").exists()


def test_no_dm_publish_api_script_exists():
    """`team18_queue_publish.gs` calls an HTTPS API its own header says
    is not deployed and should not be, because the only database
    credential available is write-capable on the table that stores
    publisher authorisation itself."""
    assert not (DOCS / "dm_queue_publish.gs").exists()


# ---------------------------------------------------------------------------
# The DM configuration
# ---------------------------------------------------------------------------

def test_the_config_declares_no_team_id():
    """DM is a department. `ph_allocation_team` holds five teams and
    none is this one, so a number here would be invented."""
    text = (DOCS / "dm_checkpoint_config.gs").read_text(encoding="utf-8")
    assert "teamId: null" in text
    assert 'teamKey: "dm"' in text


def test_the_config_carries_the_dm_namespaces():
    from collector import task_id_namespace as tin
    text = (DOCS / "dm_checkpoint_config.gs").read_text(encoding="utf-8")
    ns = tin.namespace("dm", reload=True)
    assert f'taskIdPrefix: "{ns.prefix}"' in text
    assert f'taskIdIssuing: "{ns.issuing}"' in text
    assert f'sourceRefPrefix: "{dq.QUEUE_REF_PREFIX}"' in text
    # Distinct from Team 18's. The two share the `TMP-` stem on purpose -
    # one pattern reads both, so a cross-team id is a FOREIGN_TEAM_REF
    # finding and not an unreadable cell - and differ in the team token,
    # which is the segment that says which queue an id belongs to.
    assert ns.prefix == "TMP-DM-"
    assert ns.prefix != tin.namespace("team18", reload=True).prefix
    assert not dq.QUEUE_REF_PREFIX.startswith("TEAM18")


def test_the_dm_config_says_task_ids_are_typed_by_a_human():
    """The lead-facing config must not promise an id will be issued.

    `CONTRACT.md` 1.7: Digital Marketing is MANUAL_ONLY, so the validator
    tells her to type the next unused id rather than that a pass will fill
    it in - which on this queue it never will.
    """
    from collector import task_id_namespace as tin
    assert tin.namespace("dm", reload=True).issuing == tin.MANUAL_ONLY
    text = (DOCS / "dm_queue_validation.gs").read_text(encoding="utf-8")
    assert "MANUAL_ONLY" in text
    assert "no pass will issue one" in text


def test_the_config_agrees_with_the_python_configuration():
    """Apps Script cannot read `config/dm_pilot.json`, so the values are
    copied into it - and a copy that drifts is how a spreadsheet ends up
    with a different 09:00 from the engine."""
    from collector import checkpoints
    cfg = checkpoints.settings(team="dm", reload=True)
    text = (DOCS / "dm_checkpoint_config.gs").read_text(encoding="utf-8")
    assert f'tz: "{cfg.timezone_name}"' in text
    assert f"cutoffHour: {cfg.assignment_cutoff.hour}" in text
    assert f"cutoffMin: {cfg.assignment_cutoff.minute}" in text
    assert f"eodHour: {cfg.eod_deadline.hour}" in text
    assert f"eodMin: {cfg.eod_deadline.minute}" in text
    assert (f"taskHistoryLookbackDays: "
            f"{cfg.task_history_lookback_days}") in text


def test_the_config_has_its_own_accessor_name():
    """Both files could end up in one Apps Script project by mistake.
    Two functions called `TEAM18_CHECKPOINT_CONFIG_` would make the
    second silently win."""
    text = (DOCS / "dm_checkpoint_config.gs").read_text(encoding="utf-8")
    assert "function DM_CHECKPOINT_CONFIG_()" in text
    assert "function TEAM18_CHECKPOINT_CONFIG_()" not in text


# ---------------------------------------------------------------------------
# The request path
# ---------------------------------------------------------------------------

def test_the_request_tab_columns_match_the_apps_script():
    """The Apps Script creates the row, so its `PRQ_COLUMNS` is the
    authority for the tab's shape."""
    text = (DOCS / "dm_queue_request.gs").read_text(encoding="utf-8")
    block = re.search(r"PRQ_COLUMNS = \[(.*?)\];", text, re.S).group(1)
    names = tuple(m.group(1) for m in re.finditer(r"'([^']+)'", block))
    assert names == dw.spec("Publish Requests").headers


def _code_only(text: str) -> str:
    """JavaScript with its comments removed.

    Scanned rather than grepped whole, because the file's own header
    says "it holds no credential, no dsn and no url" - and a test that
    read that sentence as evidence of a DSN would be reading the
    opposite of what it says. The same mistake as grepping a docstring
    for the calls it promises not to make.
    """
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    return re.sub(r"//.*", " ", text)


def test_the_request_script_holds_no_credential():
    """It appends one row to one tab. No DSN, no URL, no token.

    `UrlFetchApp` is the one that matters: the file this replaced used
    it to call an HTTPS publishing API, and the whole reason for the
    request/worker split is that no credential should be reachable from
    a spreadsheet.
    """
    _assert_no_credential("dm_queue_request.gs")


def test_the_validator_script_holds_no_credential():
    _assert_no_credential("dm_queue_validation.gs")


#: What would actually be dangerous in a spreadsheet-bound script: a way
#: to call out, or a secret to call out WITH.
#:
#: Deliberately NOT the bare word "postgres": the validator's About
#: dialog says "what the PostgreSQL quality gate will say", which is
#: explanatory text for a lead and not a connection string. A test that
#: failed on it would be flagging the documentation, and the usual
#: response to that is to weaken the test.
_CREDENTIAL_PATTERNS = (
    r"UrlFetchApp",
    r"getOAuthToken",
    r"ScriptApp\.getIdentityToken",
    r"Bearer\s",
    r"postgres(?:ql)?://",
    r"password\s*[:=]",
    r"PropertiesService",      # where a secret would be stashed
)


def _assert_no_credential(filename: str) -> None:
    code = _code_only((DOCS / filename).read_text(encoding="utf-8"))
    for pattern in _CREDENTIAL_PATTERNS:
        assert not re.search(pattern, code, re.I), f"{filename}: {pattern}"


def test_a_click_is_a_request_not_a_publication():
    text = (DOCS / "dm_queue_request.gs").read_text(encoding="utf-8")
    assert "PUBLISH_REQUESTED" in text
    assert "a click is a request" in text.lower()


def test_the_validator_writes_no_cell_value():
    """`qvAssertWritable_` is what keeps it to backgrounds and notes in
    the twelve mandatory columns - so Task ID, BP Ref and Sync Status
    stay out of its reach."""
    text = (DOCS / "dm_queue_validation.gs").read_text(encoding="utf-8")
    assert "function qvAssertWritable_" in text


def test_the_publish_requests_tab_is_never_written_by_a_checkpoint():
    assert "Publish Requests" in dw.INPUT_TABS
    assert "Publish Requests" not in dw.WRITABLE_TABS
