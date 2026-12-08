"""Regression tests for the AH Firestore automation (Developer Standard S4).

Each test fails if a specific, already-observed defect comes back. Run:

    cd "C:\\Users\\LED 222\\Amazon_Team_EOD_Validation"
    python -m pytest 06_QA/test_ah_automation.py -q

No test touches Firestore, Google, any database or any credential.
"""

import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT / "automation"))

import firestore_reader as fsr          # noqa: E402
import run_ah_0900 as runner            # noqa: E402

SL = timezone(timedelta(hours=5, minutes=30))


def day(date, person, rows, update_time):
    doc = {"_name": f"{date}_{person}", "_updateTime": update_time,
           "date": date, "person": person}
    if rows:
        doc["health"] = [{"tid": f"AH{i:03d}", "id": f"sid{i}",
                          "status": "done", "name": "x"}
                         for i in range(1, rows + 1)]
    return doc


# ---------------------------------------------------------------- B-20 / B.6

def test_backdated_edit_to_a_closed_date_is_detected_and_labelled():
    """The 2026-12-04 defect: a closed day gained two rows on 2026-12-07.

    This is the case that cannot be reproduced from two live captures taken
    after the edit, so it is pinned here with the real timestamps observed.
    """
    before = {"documents": {"2026-12-04_staff 176": {
        "update_time": "2026-12-04T03:52:39.387126Z", "rows": 8}}}
    after = {"2026-12-04_staff 176": day("2026-12-04", "staff 176", 10,
                                       "2026-12-07T06:05:04.748669Z")}

    found = runner.detect_revisions(after, before)

    assert len(found) == 1
    r = found[0]
    assert r["change"] == "REVISED"
    assert r["rows_was"] == 8 and r["rows_now"] == 10
    assert r["row_delta"] == 2
    # The whole point: the edit landed on a LATER calendar day than the work
    # date, so the closed day is mutable and the reading is stale.
    assert r["backdated"] is True, (
        "a closed work date edited days later must be flagged as backdated; "
        "without this the 09:00 previous-day read silently reports stale "
        "figures (B-20)")


def test_an_edit_on_the_work_date_itself_is_not_called_backdated():
    before = {"documents": {"2026-12-07_staff 176": {
        "update_time": "2026-12-07T04:00:00Z", "rows": 4}}}
    after = {"2026-12-07_staff 176": day("2026-12-07", "staff 176", 5,
                                       "2026-12-07T06:30:00Z")}
    r = runner.detect_revisions(after, before)[0]
    assert r["change"] == "REVISED" and r["backdated"] is False


def test_new_and_disappeared_documents_are_both_reported():
    before = {"documents": {"2026-12-04_gone": {
        "update_time": "2026-12-04T03:00:00Z", "rows": 3}}}
    after = {"2026-12-07_fresh": day("2026-12-07", "fresh", 1,
                                     "2026-12-07T06:25:00Z")}
    kinds = {r["document"]: r["change"]
             for r in runner.detect_revisions(after, before)}
    assert kinds == {"2026-12-07_fresh": "NEW", "2026-12-04_gone": "DISAPPEARED"}


def test_unchanged_document_produces_no_revision():
    stamp = "2026-12-04T03:52:39Z"
    before = {"documents": {"2026-12-04_a": {"update_time": stamp, "rows": 2}}}
    after = {"2026-12-04_a": day("2026-12-04", "a", 2, stamp)}
    assert runner.detect_revisions(after, before) == []


# -------------------------------------------------------------- previous day

@pytest.mark.parametrize("today,expected", [
    ("2026-12-07", "2026-12-04"),   # Monday  -> Friday, the real pilot case
    ("2026-12-08", "2026-12-07"),   # Tuesday -> Monday
    ("2026-12-05", "2026-12-04"),   # Saturday-> Friday
])
def test_previous_working_day_skips_the_weekend(today, expected):
    d = datetime.fromisoformat(today + "T09:00:00+05:30")
    assert runner.previous_working_day(d) == expected


# ------------------------------------------------------- the vocabulary guard

def test_the_two_status_vocabularies_are_genuinely_different():
    """If these ever coincide, the next test stops proving anything."""
    pack = json.loads(next((PROJECT / "03_Data").glob(
        "evidence_pack_*.json")).read_text(encoding="utf-8"))
    sheet = set(pack["status_vocabulary"]["in_progress"])
    source = set(pack["firestore_status_vocabulary"]["in_progress"])
    assert sheet != source
    assert "progress" in source and "progress" not in sheet, (
        "the source records 'progress'; the sheet displays 'In progress'. "
        "Counting one against the other reports every in-progress task as 0.")


def test_blocked_has_no_value_in_the_source():
    pack = json.loads(next((PROJECT / "03_Data").glob(
        "evidence_pack_*.json")).read_text(encoding="utf-8"))
    assert pack["firestore_status_vocabulary"]["blocked"] == [], (
        "the application has no 'blocked' status. If a value is ever added "
        "here it must come from the application's own source, not from an "
        "assumption that blocked work exists.")


def test_builder_refuses_when_the_source_vocabulary_is_absent(tmp_path):
    """The builder must not silently fall back to the sheet's vocabulary."""
    src = (PROJECT / "automation" / "build_ah_workbook_firestore.py").read_text(
        encoding="utf-8")
    assert 'ev["firestore_status_vocabulary"]' in src
    assert "BLOCKED: the evidence pack has no" in src, (
        "the builder must raise with a reason when the source vocabulary is "
        "missing, never read status_vocabulary instead")


# ---------------------------------------------------------- the gates (A, B)

def test_operational_gate_refuses_a_blank_approval():
    ok, why = runner.operational_gate({"approved_by": None,
                                       "approved_at": None})
    assert ok is False and "must name a person and a date" in why


def test_operational_gate_opens_only_with_both_fields():
    assert runner.operational_gate(
        {"approved_by": "x", "approved_at": "2026-12-07"})[0] is True
    assert runner.operational_gate(
        {"approved_by": "x", "approved_at": ""})[0] is False
    assert runner.operational_gate(
        {"approved_by": "", "approved_at": "2026-12-07"})[0] is False


def test_shipped_config_records_who_approved_it():
    """It WAS unapproved; the deployment of 2026-12-07 approved it. The
    invariant that still matters is that approval is never anonymous or
    undated - an empty string must not pass for consent."""
    cfg = json.loads((PROJECT / "config" / "ah_morning_run.json")
                     .read_text(encoding="utf-8"))
    assert cfg["approved_by"] and len(str(cfg["approved_by"])) > 20
    assert cfg["approved_at"] == "2026-12-07"
    assert cfg["source_mode"] == "sheet+postgres"
    # The approval is scoped, and the queue is explicitly outside it.
    assert "Central Task Queue" in cfg["_approval_scope"]


#: The three tab titles the target gate requires, in order. A workbook whose
#: tabs are anything else is not ours and must never be rewritten.
#: The tabs the 17:50 and 09:00 phases WRITE, matching
#: config/ah_morning_run.json. "02 CENTRAL TASK QUEUE" is deliberately
#: NOT here: it is the Team Lead's task-entry surface and no phase
#: writes it, so naming it would imply a write that must never happen.
WANT = ["01 DAILY TASK DETAILS", "03 EOD VALIDATION",
        "04 ASSIGNMENT MIRROR"]


class _FakeSession:
    """The smallest thing target_gate needs: a .get() returning a response
    with .status_code, .json() and .text. No network, no credential."""

    def __init__(self, titles, status=200):
        self._titles = titles
        self.status_code = status
        self.text = ""

    def get(self, url, timeout=None):                     # noqa: ARG002
        return self

    def json(self):
        return {"properties": {"title": "Amazon Team (AH) - EOD Validation"},
                "sheets": [{"properties": {"title": t}} for t in self._titles]}


def test_target_gate_opens_for_our_own_workbook():
    ok, _ = runner.target_gate(_FakeSession(WANT), "id", WANT)
    assert ok is True


@pytest.mark.parametrize("titles", [
    ["Amazon Team"],                                   # the AH EOD Register
    ["My Work"],                                       # an employee's sheet
    WANT[:2],                                          # a tab we write is absent
    [],                                                # nothing at all
])
def test_target_gate_refuses_a_workbook_missing_a_tab_we_write(titles):
    """The gate's purpose, unchanged: never rewrite a workbook that is not
    ours, and write nothing when refusing."""
    ok, why = runner.target_gate(_FakeSession(titles), "id", WANT)
    assert ok is False
    assert "not ours" in why and "Nothing was written" in why


@pytest.mark.parametrize("titles", [
    WANT + ["Scratch"],                                # an extra tab
    ["Publish Requests"] + WANT,                       # the worker's own tab
    list(reversed(WANT)),                              # reordered
])
def test_target_gate_tolerates_extra_and_reordered_tabs(titles):
    """Relaxed deliberately on 2026-12-07, and these two cases used to be
    REFUSALS. They had to stop being refusals: the single Amazon workbook
    gained a 'Publish Requests' tab and an assignment mirror, and an
    equality check would have shut this gate on both the 17:50 and the 09:00
    phase - which write nothing when it shuts, and still exit 0. That is a
    silent no-op refresh, and it is worse than a crash because nothing looks
    wrong.

    Tab ORDER was never a safety property either; it is a property of
    whoever last dragged a tab.
    """
    ok, why = runner.target_gate(_FakeSession(titles), "id", WANT)
    assert ok is True, why


# ------------------------------------------------------------ credential (A)

def _code_only(path: Path) -> str:
    """Source with the module docstring and comment lines removed.

    Needed because these modules DOCUMENT the calls they deliberately do not
    make ("there is no POST, PATCH, DELETE, :commit ... in this file"), and a
    naive substring scan matches that prose and fails on a correct module.
    """
    import ast
    src = path.read_text(encoding="utf-8")
    doc = ast.get_docstring(ast.parse(src))
    if doc:
        src = src.replace(doc, "", 1)
    return "\n".join(l for l in src.splitlines()
                     if not l.lstrip().startswith("#"))


def test_the_reader_has_no_password_path_at_all():
    src = _code_only(PROJECT / "automation" / "firestore_reader.py")
    for forbidden in ("signInWithPassword", "identitytoolkit",
                      '"password"', "'password'"):
        assert forbidden not in src, (
            f"{forbidden!r} must not appear in the automation's reader: a "
            f"scheduled job must never authenticate as a person")
    assert fsr.credential_state()["accepts_password"] is False


def test_the_reader_issues_no_write_call():
    src = _code_only(PROJECT / "automation" / "firestore_reader.py")
    for forbidden in (":commit", ":batchWrite", '"PATCH"', '"DELETE"',
                      '"POST"', 'method="POST"'):
        assert forbidden not in src, f"{forbidden} is a write path"
    assert 'method="GET"' in src, "the one HTTP primitive must be a GET"


def test_least_privilege_role_and_scope_are_pinned():
    assert fsr.ROLE == "roles/datastore.viewer"
    assert fsr.SCOPES == ["https://www.googleapis.com/auth/datastore"]


def test_public_web_config_is_rejected_as_a_credential(tmp_path, monkeypatch):
    """firebase.txt-style config must never be accepted as a service account."""
    fake = tmp_path / "web_config.json"
    fake.write_text(json.dumps({
        "apiKey": "x", "authDomain": "<firestore-project, in the git-ignored config>.firebaseapp.com",
        "projectId": "<firestore-project, in the git-ignored config>"}), encoding="utf-8")
    monkeypatch.setenv("AH_FIRESTORE_CRED_FILE", str(fake))
    with pytest.raises(fsr.CredentialMissing) as e:
        fsr._token()
    assert "is NOT a credential" in str(e.value)


# ------------------------------------------------------- the runner's refusals

def test_runner_refuses_live_on_the_replay_path():
    r = subprocess.run(
        [sys.executable, str(PROJECT / "automation" / "run_ah_0900.py"),
         "--from-capture", "nonexistent.json", "--live"],
        capture_output=True, text=True, cwd=str(PROJECT))
    assert r.returncode == 2
    assert "must never refresh the production workbook" in r.stdout


def test_runner_exits_3_without_a_credential():
    """Guards the success criterion: no password, so no run."""
    if fsr.available():
        pytest.skip("a Firestore credential now exists; gate opens by design")
    r = subprocess.run(
        [sys.executable, str(PROJECT / "automation" / "run_ah_0900.py")],
        capture_output=True, text=True, cwd=str(PROJECT))
    assert r.returncode == 3
    assert "ACCESS gate : SHUT" in r.stdout
    assert "roles/datastore.viewer" in r.stdout


def test_phase_builds_one_date_not_two():
    """The duplication defect: --also-date defaults to the previous working
    day, so leaving it set doubled every row (58 instead of 29)."""
    src = (PROJECT / "automation" / "run_ah_0900.py").read_text(
        encoding="utf-8")
    assert '"--also-date", ""' in src, (
        "the phase must clear --also-date; its default collides with the "
        "previous working day and doubles every row")


# ----------------------------------------------------- the publisher's limits

def test_publisher_never_names_the_register_or_a_mywork_sheet():
    src = (PROJECT / "automation" / "publish_ah_workbook.py").read_text(
        encoding="utf-8")
    assert "13kLuSB" not in src, (
        "the AH EOD Register's id must not appear in a script that can write")
    assert "mywork" not in src.lower().replace("my work sheet", "")


def test_publisher_refresh_is_values_only():
    src = (PROJECT / "automation" / "publish_ah_workbook.py").read_text(
        encoding="utf-8")
    head = src.split("if a.refresh:", 1)[1].split("return", 1)[0]
    assert "values:batchUpdate" in head
    # values:batchClear is ALLOWED and necessary: it removes values below
    # the new data so a shorter refresh cannot leave the previous run's
    # tail behind (observed: 39 rows in TAB 01 where 29 were written, and
    # all five employees duplicated in TAB 03). It touches values only.
    # These are the calls that would destroy the design.
    for forbidden in ("deleteSheet", "deleteDimension", "repeatCell",
                      "updateSheetProperties", "clearFormat"):
        assert forbidden not in head, (
            f"{forbidden} would destroy the workbook's design; the refresh "
            f"must rewrite values only")
    assert "values:batchClear" in head


# --------------------------------------------------------------- TAB 03
# The six-column EOD Validation report, 2026-12-08.
#
# These exist because the rule they replaced was wrong in a way that read
# as right: `if rows: submitted = "YES"`. Any task row at all counted as
# a filed EOD, so an assignment nobody had touched produced YES, and on
# 2026-12-04 a block saved by an account no canonical source knows
# produced YES for the employee whose name was on it.

import build_ah_workbook_firestore as b3   # noqa: E402
import publish_ah_workbook as pubw         # noqa: E402

SIX = ["Work Date", "Employee", "Employee ID",
       "Amazon Account / Marketplace", "Assigned Tasks", "EOD Submitted"]
IDENT = {"by_email": {"mine@x.com": {"staff_id": 30},
                      "colleague@x.com": {"staff_id": 37}}}


def _saved(n, by):
    return [{"saved_by": by} for _ in range(n)]


def test_tab03_shows_exactly_the_six_columns_in_order():
    assert b3.TAB3_COLS == SIX
    # EOD Submitted must come immediately after Assigned Tasks
    assert b3.TAB3_COLS.index("EOD Submitted") == \
        b3.TAB3_COLS.index("Assigned Tasks") + 1


def test_the_publisher_sends_six_columns_and_not_the_old_schema():
    # One number in two files is a drift hazard, so it is asserted
    # rather than trusted.
    assert pubw.TAB3_VISIBLE_COLS == len(b3.TAB3_COLS) == 6
    code = (PROJECT / "automation" / "publish_ah_workbook.py").read_text(
        encoding="utf-8")
    assert "r[:TAB3_VISIBLE_COLS]" in code, (
        "the publisher must trim TAB 03, or the 31-column CSV reaches "
        "the sheet and the old schema comes straight back")
    # the stale literal that said 23
    assert '"03 EOD VALIDATION": 23' not in code


def test_narrowing_a_tab_clears_the_columns_to_the_RIGHT_as_well():
    # batchUpdate only overwrites what it is given. Going from 23
    # columns to 6 leaves 7-23 holding the previous run, so the tab
    # still SHOWS the old schema and looks unchanged.
    code = (PROJECT / "automation" / "publish_ah_workbook.py").read_text(
        encoding="utf-8")
    assert "columnCount" in code and "_col_a1(" in code
    assert pubw._col_a1(0) == "A" and pubw._col_a1(6) == "G"
    assert pubw._col_a1(26) == "AA" and pubw._col_a1(27) == "AB"


def test_only_the_employees_own_saved_rows_prove_a_submission():
    v, why, savers, res = b3.eod_submitted(
        _saved(3, "mine@x.com"), {}, "MINE@X.com", IDENT)
    assert v == "YES" and res == "yes"
    assert "own account" in why
    # case must not matter: the source writes the address as the
    # dashboard captured it
    assert savers == ["mine@x.com"]


def test_a_block_saved_by_someone_else_is_NOT_VERIFIED_not_YES():
    # The real 2026-12-04 case: every staff 30 row carried a saver that
    # registry.staff_contacts does not know. The old rule said YES.
    v, why, savers, res = b3.eod_submitted(
        _saved(11, "unknown@x.com"), {}, "mine@x.com", IDENT)
    assert v.startswith("NOT VERIFIED")
    assert "YES" != v and "NO" != v
    assert "not in any canonical identity source" in v
    assert res == "no - unresolved"

    # a known colleague is also not proof THIS employee filed
    v2, _, _, res2 = b3.eod_submitted(
        _saved(4, "colleague@x.com"), {}, "mine@x.com", IDENT)
    assert v2.startswith("NOT VERIFIED") and res2 == "no - another employee"


def test_an_assignment_is_not_a_submission():
    # Rows that record no saver at all may be assignments. Neither YES
    # (nothing proves a filing) nor NO (something is there).
    v, why, _, _ = b3.eod_submitted(
        [{"saved_by": ""}, {"saved_by": ""}], {}, "mine@x.com", IDENT)
    assert v.startswith("NOT VERIFIED")
    assert "assignments" in v


def test_a_confirmed_absence_is_NO_and_an_unanswerable_one_is_not():
    # queried successfully, employee known to the register, nothing filed
    assert b3.eod_submitted([], {}, "mine@x.com", IDENT)[0] == "NO"
    assert b3.eod_submitted([], None, "mine@x.com", IDENT)[0] == "NO"
    # no person_id in the register: a missing filing and a missing
    # dashboard account are indistinguishable, so NEVER NO
    v, _, _, _ = b3.eod_submitted([], None, "mine@x.com", IDENT,
                                  in_register=False)
    assert v.startswith("NOT VERIFIED") and "person_id" in v
    # source unreadable must never be reported as non-submission
    v2, _, _, _ = b3.eod_submitted([], None, "mine@x.com", IDENT,
                                   source_ok=False)
    assert v2.startswith("NOT VERIFIED")
    # no canonical email for the employee
    v3, _, _, _ = b3.eod_submitted(_saved(2, "x@y.com"), {}, "", IDENT)
    assert v3.startswith("NOT VERIFIED")


def test_the_verdict_does_not_depend_on_the_identity_file_existing():
    # The employee's own address comes from the evidence pack roster.
    # A missing ~/.eod_secrets/ah_identity.json may weaken the
    # EXPLANATION, never the verdict.
    assert b3.eod_submitted(_saved(2, "mine@x.com"), {},
                            "mine@x.com", None)[0] == "YES"
    assert b3.eod_submitted([], {}, "mine@x.com", None)[0] == "NO"


def test_last_saved_seen_is_never_the_submission_evidence():
    # One value, '2026-12-05 20:17', is shared by 26 person-day
    # documents because an export rewrites whole blocks at once.
    # Reading it as a filing time credits 26 person-days to one refresh.
    # Executable code only. co_consts carries the docstring, which
    # names the field in order to explain why it is refused - the sixth
    # time in this project that a test matched its own prose.
    src = [c for c in b3.eod_submitted.__code__.co_consts
           if c != b3.eod_submitted.__doc__]
    flat = " ".join(str(c) for c in src)
    assert "_last_saved_seen" not in flat
    assert "done" not in flat


def test_the_old_any_row_means_YES_rule_is_gone():
    code = (PROJECT / "automation" /
            "build_ah_workbook_firestore.py").read_text(encoding="utf-8")
    body = code[code.index("def eod_submitted"):]
    body = body[:body.index("\ndef ")]
    # strip the docstring, which quotes the old rule to explain it
    assert 'if rows:\n        return ("YES"' not in body
    assert 'submitted = "YES"' not in code.replace(
        '``if rows: "YES"``', "")


def test_the_evidence_columns_are_kept_not_deleted():
    # Requirement: "saved EOD activity" must stay tellable apart from
    # "an official submission event" in internal evidence, even though
    # the sheet now shows only the verdict.
    assert len(b3.TAB3_COLS) + len(b3.TAB3_EVIDENCE) + len(b3.TAB3_DX) == 31
    for name in ("(dx) EOD Submitted - why",
                 "(dx) Saver accounts on the rows",
                 "(dx) Saver resolved to this employee?"):
        assert name in b3.TAB3_DX
    # the old verdict columns still exist as evidence
    assert "EOD Submitted At" in b3.TAB3_EVIDENCE
    assert "Validation Result - PASS/FAIL/REVIEW/NOT VERIFIED" \
        in b3.TAB3_EVIDENCE


def test_NOT_VERIFIED_is_coloured_before_NO_so_it_cannot_read_as_red():
    # A TEXT_CONTAINS rule for "NO" also matches "NOT VERIFIED". Rules
    # insert at index 0, so the last added is tested first: NOT VERIFIED
    # must be added LAST of the three.
    code = (PROJECT / "automation" / "style_ah_workbook.py").read_text(
        encoding="utf-8")
    # Slice the chips call itself. Slicing to the first "])" stopped
    # at heads.get(name, []), before the colours.
    blk = code[code.index('chips(gi, hs.index("EOD Submitted")'):]
    blk = blk[:blk.index("])") + 2]
    assert blk.index('("NO"') < blk.index('("YES"') < \
        blk.index('("NOT VERIFIED"'), (
            "NOT VERIFIED must be added last, so Sheets tests it first "
            "and an unproven cell is never painted red")


# ---------------------------------------------------------- design lock
# The lead settled on a design on 2026-12-08 and asked that a later data
# update never change it. The live header colour #1B3445 with a per-tab
# accent underline appears in NO palette in this project: the design was
# applied by hand and belongs to the lead, not to style_ah_workbook.py.

def test_the_styler_refuses_to_repaint_a_design_that_is_not_its_own():
    code = (PROJECT / "automation" / "style_ah_workbook.py").read_text(
        encoding="utf-8")
    assert "overwrite-the-leads-design" in code, (
        "repainting the lead's design must take an explicit flag")
    assert "return 5" in code and "REFUSED: the design on this workbook" \
        in code
    # it must compare against the LIVE sheet, not merely a config value
    assert "userEnteredFormat(" in code and "backgroundColor" in code
    # and refuse rather than guess when the comparison cannot be made
    assert "could not read the live design" in code and "return 4" in code


def test_the_leads_design_is_recorded_and_is_not_the_stylers_palette():
    base = json.loads((PROJECT / "config" / "ah_design_baseline.json")
                      .read_text(encoding="utf-8"))
    tabs = base["tabs"]
    assert len(tabs) == 5, "all five tabs belong in the baseline"
    # one header colour across the workbook, with a DIFFERENT accent
    # underline per tab - which is what makes it a design rather than
    # the output of one loop
    bgs = {tuple(v["header_bg"]) for v in tabs.values()}
    assert len(bgs) == 1
    unders = {tuple(v["header_underline"]["colour"]) for v in tabs.values()}
    assert len(unders) == 5, "each tab has its own accent underline"
    # and it is NOT this project's palette
    styler = (PROJECT / "automation" / "style_ah_workbook.py").read_text(
        encoding="utf-8")
    r, g, b = list(bgs)[0]
    hexed = "#%02X%02X%02X" % (round(r * 255), round(g * 255),
                               round(b * 255))
    assert hexed == "#1B3445"
    # The PALETTE, not the whole file: the guard's own comment quotes
    # this colour in order to explain the lock. Seventh time in this
    # project that a test matched its own prose.
    palette = set(re.findall(r'rgb\("(#[0-9A-Fa-f]{6})"\)', styler))
    assert hexed not in {c.upper() for c in palette}, (
        "if this colour ever enters the styler's palette, the lock's "
        "reasoning no longer holds and must be revisited")
    assert "#13315C" in {c.upper() for c in palette}, (
        "sanity: the styler's own navy should be in its palette")


def test_a_data_refresh_cannot_reach_the_design():
    # publish_ah_workbook --refresh returns straight after
    # values:batchUpdate; the formatting block runs only when CREATING a
    # workbook. This is why the 17:50 and 09:00 runs are safe, and it is
    # asserted so a later edit cannot quietly move formatting into the
    # refresh path.
    code = (PROJECT / "automation" / "publish_ah_workbook.py").read_text(
        encoding="utf-8")
    refresh = code[code.index("if a.refresh:"):]
    refresh = refresh[:refresh.index("\n        return\n") + 1]
    for forbidden in ("repeatCell", "updateDimensionProperties",
                      "addConditionalFormatRule", "updateSheetProperties",
                      "mergeCells", "backgroundColor"):
        assert forbidden not in refresh, (
            f"{forbidden} appeared in the refresh path: a daily data run "
            f"must never change the design")
    # values only, and clearing is values-only too
    assert "values:batchUpdate" in refresh
    assert "values:batchClear" in refresh
