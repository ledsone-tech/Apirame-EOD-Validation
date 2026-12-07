"""Regression tests for the AH Firestore automation (Developer Standard S4).

Each test fails if a specific, already-observed defect comes back. Run:

    cd "C:\\Users\\LED 222\\Amazon_Team_EOD_Validation"
    python -m pytest 06_QA/test_ah_automation.py -q

No test touches Firestore, Google, any database or any credential.
"""

import json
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
