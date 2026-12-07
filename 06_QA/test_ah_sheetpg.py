"""Regression tests for the sheet+postgres source mode.

Run:  python -m pytest 06_QA/test_ah_sheetpg.py -q

These are pinned against observed facts, not against whatever the code
currently prints. Several would have caught a bug made while building this:
the labels-are-a-string bug, the \\n-escape bug, and the three TAB 03 cells
that claimed "none recorded" / "0" / "no" for things the Register cannot
answer.
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent
AUTOMATION = PROJECT / "automation"
DATA = PROJECT / "03_Data"
sys.path.insert(0, str(AUTOMATION))

import pg_credential_gate as gate                            # noqa: E402
import run_ah_0900 as runner                                 # noqa: E402
import sheet_pg_source as src                                # noqa: E402


def _row(**kw):
    base = {c: "" for c in src.SHEET_COLS}
    base.update(kw)
    return base


# ------------------------------------------------------- the credential gate

def test_gate_is_shut_with_no_credential_file(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "EXPECTED", tmp_path / "absent.json")
    monkeypatch.setattr(gate, "LEGACY", tmp_path / "nothing.txt")
    st = gate.state()
    assert st["usable"] is False
    assert "not a credential store" in st["reason"]


def test_gate_refuses_the_exposed_password_with_no_exception(tmp_path,
                                                             monkeypatch):
    """Without a documented exception the exposed secret is still refused."""
    secret = "whatever-the-exposed-one-was"
    monkeypatch.setattr(gate, "EXPOSED_FINGERPRINT", gate.fingerprint(secret))
    cred = tmp_path / "ah_omc.json"
    cred.write_text(json.dumps({"host": "h", "port": 5435, "user": "ops_admin",
                                "password": secret, "dbname": "d"}),
                    encoding="utf-8")
    monkeypatch.setattr(gate, "EXPECTED", cred)
    monkeypatch.setattr(gate, "EXCEPTION", tmp_path / "absent.json")
    st = gate.state()
    assert st["rotated"] is False and st["usable"] is False
    assert "exception" in st["reason"]


def _exception(tmp_path, expires="2099-01-01", **over):
    doc = {"exception_id": "TEST-001", "granted_by": "a named approver",
           "granted_on": "2026-12-07", "expires_on": expires,
           "risk_accepted": {"status": "ACCEPTED FOR NOW - NOT RESOLVED"},
           "narrow_scope": {"user": "ops_admin", "database": "d",
                            "allowed_purpose": "scheduled_refresh",
                            "session_must_be_read_only": True}}
    doc.update(over)
    path = tmp_path / "ah_pg_exception.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def _exposed_cred(tmp_path, monkeypatch):
    secret = "whatever-the-exposed-one-was"
    monkeypatch.setattr(gate, "EXPOSED_FINGERPRINT", gate.fingerprint(secret))
    cred = tmp_path / "ah_omc.json"
    cred.write_text(json.dumps({"host": "h", "port": 5435, "user": "ops_admin",
                                "password": secret, "dbname": "d"}),
                    encoding="utf-8")
    monkeypatch.setattr(gate, "EXPECTED", cred)


def test_a_valid_exception_opens_the_gate_but_says_the_risk_is_unresolved(
        tmp_path, monkeypatch):
    _exposed_cred(tmp_path, monkeypatch)
    monkeypatch.setattr(gate, "EXCEPTION", _exception(tmp_path))
    st = gate.state()
    assert st["usable"] is True
    assert st["rotated"] is False
    assert "NOT been rotated" in st["reason"]
    assert "RISK ACCEPTED, NOT RESOLVED" in st["reason"]


def test_an_expired_exception_does_not_open_the_gate(tmp_path, monkeypatch):
    """An exception with no end date becomes permanent by accident."""
    _exposed_cred(tmp_path, monkeypatch)
    monkeypatch.setattr(gate, "EXCEPTION",
                        _exception(tmp_path, expires="2026-01-01"))
    st = gate.state()
    assert st["usable"] is False
    assert "expired" in st["exception"]["reason"]


def test_an_anonymous_or_undated_exception_is_refused(tmp_path, monkeypatch):
    """An exception with no author, date or expiry is a silent bypass."""
    _exposed_cred(tmp_path, monkeypatch)
    for missing in ("granted_by", "granted_on", "expires_on",
                    "risk_accepted"):
        monkeypatch.setattr(gate, "EXCEPTION",
                            _exception(tmp_path, **{missing: None}))
        st = gate.state()
        assert st["usable"] is False, missing
        assert "incomplete" in st["exception"]["reason"], missing


def test_an_exception_that_drops_the_read_only_rule_is_refused(tmp_path,
                                                              monkeypatch):
    _exposed_cred(tmp_path, monkeypatch)
    monkeypatch.setattr(gate, "EXCEPTION", _exception(
        tmp_path, narrow_scope={"user": "ops_admin", "database": "d",
                                "session_must_be_read_only": False}))
    assert gate.state()["usable"] is False


def test_the_shipped_exception_is_complete_and_unexpired():
    """The real file, as deployed."""
    exc = gate.exception_state()
    assert exc["present"] and exc["valid"], exc.get("reason")
    assert exc["exception_id"] == "AH-PG-EXC-001"
    assert exc["risk_status"].startswith("ACCEPTED FOR NOW")
    assert exc["allowed_purpose"] == "scheduled_refresh"


def test_gate_opens_only_for_a_rotated_credential(tmp_path, monkeypatch):
    cred = tmp_path / "ah_omc.json"
    cred.write_text(json.dumps({"host": "h", "port": 5435, "user": "ops_admin",
                                "password": "a-different-string", "dbname": "d"}),
                    encoding="utf-8")
    monkeypatch.setattr(gate, "EXPECTED", cred)
    st = gate.state()
    assert st["rotated"] is True and st["usable"] is True
    assert gate.dsn()["user"] == "ops_admin"


def test_dsn_raises_rather_than_connecting_when_shut(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "EXPECTED", tmp_path / "absent.json")
    monkeypatch.setattr(gate, "LEGACY", tmp_path / "nothing.txt")
    with pytest.raises(PermissionError) as exc:
        gate.dsn()
    assert "rotated" in str(exc.value).lower()


def test_the_gate_state_never_carries_a_secret(tmp_path, monkeypatch):
    cred = tmp_path / "ah_omc.json"
    cred.write_text(json.dumps({"host": "h", "port": 1, "user": "u",
                                "password": "SUPER-SECRET-VALUE", "dbname": "d"}),
                    encoding="utf-8")
    monkeypatch.setattr(gate, "EXPECTED", cred)
    blob = json.dumps(gate.state())
    assert "SUPER-SECRET-VALUE" not in blob


def test_the_fingerprint_is_not_reversible_in_the_file():
    """Only a 16-char hash is stored, never a password-shaped literal."""
    assert len(gate.EXPOSED_FINGERPRINT) == 16
    assert all(c in "0123456789abcdef" for c in gate.EXPOSED_FINGERPRINT)


# ------------------------------------------------------ the block hash (req 10)

def test_block_hash_ignores_row_order():
    a = _row(**{"Task ID": "AH001", "Task": "one"})
    b = _row(**{"Task ID": "AH002", "Task": "two"})
    assert src.block_hash([a, b]) == src.block_hash([b, a])


def test_block_hash_ignores_last_saved():
    """`Last saved` moves for a whole block on every push; including it would
    report every re-push as a historical revision."""
    a = _row(**{"Task ID": "AH001", "Task": "one", "Last saved": "2026-12-04 09:00"})
    b = _row(**{"Task ID": "AH001", "Task": "one", "Last saved": "2026-12-07 12:37"})
    assert src.block_hash([a]) == src.block_hash([b])


def test_block_hash_changes_when_the_work_changes():
    a = _row(**{"Task ID": "AH001", "Task": "one", "Status": "Done"})
    b = _row(**{"Task ID": "AH001", "Task": "one", "Status": "In progress"})
    assert src.block_hash([a]) != src.block_hash([b])


def test_block_hash_changes_when_a_row_is_added():
    a = _row(**{"Task ID": "AH001"})
    b = _row(**{"Task ID": "AH002"})
    assert src.block_hash([a]) != src.block_hash([a, b])


# --------------------------------------------------------------- the adapter

def test_sheet_status_maps_to_the_sources_own_vocabulary():
    """The Register shows 'In progress'; the builder counts 'progress'. A
    mismatch here silently reports every in-progress task as zero."""
    assert src.STATUS_FROM_SHEET["in progress"] == "progress"
    assert src.STATUS_FROM_SHEET["to do"] == "pending"
    assert src.STATUS_FROM_SHEET["done"] == "done"
    assert "blocked" not in src.STATUS_FROM_SHEET


def test_labels_are_code_label_pairs_not_a_bare_string():
    """A bare string unpacks character by character in the builder."""
    snap = {"read_at": "x", "values": {src.TAB: [
        src.SHEET_COLS,
        [c if c not in ("Date", "person_id", "Task ID", "Task type") else
         {"Date": "2026-12-04", "person_id": "staff 176",
          "Task ID": "AH001", "Task type": "Account Health Related"}[c]
         for c in src.SHEET_COLS]]}}
    docs, labels, _, _ = src.documents_from_register(snap)
    (code, label), = labels.values()
    assert (code, label) == ("AH", "Account Health Related")


def test_the_adapter_refuses_a_register_whose_columns_moved(monkeypatch):
    """A shifted column would mis-report every row, so it must refuse."""
    code = (AUTOMATION / "sheet_pg_source.py").read_text(encoding="utf-8")
    assert "values[0] != SHEET_COLS" in code
    assert "BLOCKED" in code


def test_the_adapter_records_the_filter_rather_than_hiding_it():
    code = (AUTOMATION / "sheet_pg_source.py").read_text(encoding="utf-8")
    assert '"excluded_task_types": ["Note", "Team Related Tasks"]' in code
    assert "INTENTIONALLY EXCLUDED" in code


def test_the_adapter_has_no_write_path():
    """Read-only: no Sheets update call and no SQL verb but SELECT."""
    code = (AUTOMATION / "sheet_pg_source.py").read_text(encoding="utf-8")
    for forbidden in ("update_cells", "batch_update", "append_row",
                      "insert ", "update ", "delete ", "commit("):
        assert forbidden not in code.lower().replace("batch_update(", "")


# -------------------------------------------------------- revision detection

def test_revision_token_prefers_the_server_clock():
    kind, val = runner.revision_token({"_updateTime": "2026-12-07T06:05:04Z",
                                       "_block_hash": "abc"})
    assert (kind, val) == ("server_update_time", "2026-12-07T06:05:04Z")


def test_revision_token_falls_back_to_the_block_hash():
    kind, val = runner.revision_token({"_updateTime": None,
                                       "_block_hash": "abc"})
    assert (kind, val) == ("block_hash", "abc")


def test_a_hash_token_never_claims_to_know_whether_an_edit_was_backdated():
    """Requirement 13: unknown must stay unknown, not become False."""
    docs = {"2026-12-04_staff 176": {"_block_hash": "new-hash",
                                   "rows": [{"tid": "AH001"}]}}
    ledger = {"documents": {"2026-12-04_staff 176":
                            {"update_time": "old-hash", "rows": 1}}}
    rev, = runner.detect_revisions(docs, ledger)
    assert rev["change"] == "REVISED"
    assert rev["token_kind"] == "block_hash"
    assert rev["backdated"] is None


def test_a_server_token_does_answer_backdated():
    docs = {"2026-12-04_staff 176": {"_updateTime": "2026-12-07T06:05:04Z",
                                   "rows": [{"tid": "AH001"}]}}
    ledger = {"documents": {"2026-12-04_staff 176":
                            {"update_time": "2026-12-04T03:52:39Z", "rows": 1}}}
    rev, = runner.detect_revisions(docs, ledger)
    assert rev["backdated"] is True


def test_the_pinned_b20_case_is_detected_as_two_extra_rows():
    """Observed 2026-12-07: staff 176's closed 12-04 block gained AH002 and
    LI001, going from 8 rows to 10."""
    docs = {"2026-12-04_staff 176": {
        "_block_hash": "355fdd71e82cb485ad9f5ba3cff23a7d",
        "rows": [{"tid": f"T{i}"} for i in range(10)]}}
    ledger = {"documents": {"2026-12-04_staff 176":
                            {"update_time": "0" * 32, "rows": 8}}}
    rev, = runner.detect_revisions(docs, ledger)
    assert rev["rows_was"] == 8 and rev["rows_now"] == 10
    assert rev["row_delta"] == 2


# ------------------------------------------------------- the builder's honesty

@pytest.fixture(scope="module")
def built():
    import build_ah_workbook_firestore as builder
    if not list(DATA.glob("sheetpg_capture_*.json")):
        pytest.skip("no sheet+postgres capture on disk")
    tab1, tab3, note, captured, meta = builder.build(
        "2026-12-04", None, "sheet+postgres")
    return builder, tab1, tab3, meta


def test_the_mode_is_recorded_in_the_output(built):
    _, _, _, meta = built
    assert meta["mode"] == "sheet+postgres"


def test_every_roster_member_gets_a_tab3_row(built):
    """Requirement 6, including the ones with no rows at all."""
    _, _, tab3, _ = built
    assert len(tab3) == 5


def test_leave_is_not_verified_rather_than_none_recorded(built):
    builder, _, tab3, _ = built
    col = builder.TAB3_COLS + builder.TAB3_DX
    i = col.index("(dx) Leave (from the source itself)")
    for row in tab3:
        assert row[i].startswith("NOT VERIFIED")
        assert "no leave column" in row[i]


def test_carry_over_is_not_verified_rather_than_zero(built):
    builder, _, tab3, _ = built
    col = builder.TAB3_COLS + builder.TAB3_DX
    i = next(n for n, c in enumerate(col) if c.startswith("(dx) Carry-over"))
    for row in tab3:
        assert row[i].startswith("NOT VERIFIED")


def test_edited_after_the_work_date_cites_the_hash_not_a_clock(built):
    builder, _, tab3, _ = built
    col = builder.TAB3_COLS + builder.TAB3_DX
    i = col.index("(dx) Edited after the work date?")
    assert any("Block hash" in row[i] for row in tab3)
    for row in tab3:
        assert row[i].startswith("NOT VERIFIED")


def test_the_mirror_is_not_verified_while_the_pg_gate_is_shut(built):
    builder, _, tab3, meta = built
    if meta.get("postgres_available"):
        pytest.skip("the capture carries a live PostgreSQL reading; "
                    "this test pins the blocked case")
    col = builder.TAB3_COLS + builder.TAB3_DX
    i = col.index("Dashboard vs Task Reconciliation")
    for row in tab3:
        assert "MIRROR NOT VERIFIED" in row[i]
        assert "has not loaded" not in row[i]


def test_tab1_row_count_matches_the_register_for_the_date(built):
    """Observed 2026-12-04: 10 + 8 + 11 = 29 rows in the Register."""
    _, tab1, _, _ = built
    assert len(tab1) == 29


# ------------------------------------------------------------- housekeeping

def _code_only(path: Path) -> str:
    """Source with the module docstring and comments stripped, so a string
    that documents a forbidden thing's absence is not mistaken for it."""
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text)
    doc = ast.get_docstring(tree) or ""
    return "\n".join(l for l in text.replace(doc, "").splitlines()
                     if not l.lstrip().startswith("#"))


def test_no_module_embeds_a_password_or_a_dsn():
    for path in sorted(AUTOMATION.glob("*.py")):
        code = _code_only(path)
        assert "ordermanagement.txt" not in code or path.name == \
            "pg_credential_gate.py", path.name
        assert "postgresql://" not in code, path.name


def test_the_sheet_mode_needs_no_firebase_credential():
    code = _code_only(AUTOMATION / "sheet_pg_source.py")
    assert "firestore_reader" not in code
    assert "service_account" not in code


def test_the_runner_refuses_a_config_with_no_named_approver():
    """The shipped config is now approved. The gate itself must still refuse
    an unapproved one - that is the invariant, not the file's current value."""
    ok, why = runner.operational_gate(
        {"approved_by": None, "approved_at": None})
    assert ok is False and "approved_by" in why
    ok2, _ = runner.operational_gate(
        {"approved_by": "", "approved_at": "2026-12-07"})
    assert ok2 is False


def test_the_shipped_config_is_now_approved_and_scoped():
    cfg = json.loads((PROJECT / "config" / "ah_morning_run.json")
                     .read_text(encoding="utf-8"))
    ok, why = runner.operational_gate(cfg)
    assert ok is True, why
    assert cfg["source_mode"] == "sheet+postgres"
    assert "Central Task Queue" in cfg["_approval_scope"]


# ------------------------------------- the development read path (Task 1.5)

def test_dev_path_refuses_without_a_stated_purpose():
    """It must not be reachable by accident from a production code path."""
    with pytest.raises(PermissionError) as exc:
        gate.dev_dsn()
    assert "integration testing only" in str(exc.value)


def test_dev_state_carries_no_secret():
    import re as _re
    blob = json.dumps(gate.dev_state())
    if not gate.LEGACY.is_file():
        pytest.skip("no development credential present")
    text = gate.LEGACY.read_text(encoding="utf-8", errors="replace")
    pw = next((m.group(2) for m in _re.finditer(
        r"([A-Za-z_ ]+?)\s*[-:=]\s*(.*?)\s*$", text, _re.M)
        if m.group(1).strip().lower() == "password"), "")
    if pw:
        assert pw not in blob


def test_the_session_is_set_read_only_at_session_level():
    """conn.read_only has no effect under autocommit - that was observed, and
    `show transaction_read_only` returned `off`. The session-level SET is what
    actually makes the server refuse writes."""
    code = (AUTOMATION / "sheet_pg_source.py").read_text(encoding="utf-8")
    assert "set session characteristics as " in code
    assert "transaction read only" in code
    assert "show transaction_read_only" in code


def test_no_secrets_file_is_inside_the_project():
    """Credential isolation: the store lives in the home directory."""
    assert ".eod_secrets" in str(gate.EXPECTED)
    assert str(PROJECT) not in str(gate.EXPECTED)
    assert not list(PROJECT.rglob("ah_omc.json"))


# ------------------------------------------- reconciliation causes (Task 2)

def test_the_mirror_status_vocabulary_is_mapped():
    """The mirror stores `processing`; the source writes `progress`. The
    missing entry produced two false SYNC_ERROR findings."""
    import reconcile_ah as rec
    assert rec.STATUS_EQUIV["processing"] == "progress"
    assert rec.STATUS_EQUIV["progress"] == "progress"
    assert rec.STATUS_EQUIV["in progress"] == "progress"


def _blk(rows, last_saved, block_hash="h1"):
    return {"rows": {t: {"status": s, "evidence": False, "account": False,
                         "hours": ""} for t, s in rows.items()},
            "last_saved": last_saved, "block_hash": block_hash}


def test_missing_rows_with_an_older_mirror_are_late_not_an_error():
    import reconcile_ah as rec
    sh = _blk({"AH001": "done", "AH002": "done"}, "2026-12-07 12:37")
    pg_day = {"task_ids": ["AH001"], "statuses": {"AH001": "done"},
              "tasks": 1, "done": 1, "loaded_at": "2026-12-06 20:00"}
    out = rec.classify("2026-12-04", "staff 176", sh, pg_day, {}, {})
    assert "LATE_MIRROR" in out["causes"]
    assert "SYNC_ERROR" not in out["causes"]
    assert out["only_in_register"] == ["AH002"]


def test_missing_rows_with_a_newer_mirror_are_a_real_sync_error():
    import reconcile_ah as rec
    sh = _blk({"AH001": "done", "AH002": "done"}, "2026-12-04 09:00")
    pg_day = {"task_ids": ["AH001"], "statuses": {"AH001": "done"},
              "tasks": 1, "done": 1, "loaded_at": "2026-12-06 20:00"}
    out = rec.classify("2026-12-04", "staff 176", sh, pg_day, {}, {})
    assert "SYNC_ERROR" in out["causes"]


def test_a_resave_is_not_reported_as_a_historical_edit():
    """`Last saved` moves for a whole block on every push, so a date later
    than the work date proves a re-push, not an edit."""
    import reconcile_ah as rec
    sh = _blk({"AH001": "done"}, "2026-12-07 12:37", "same-hash")
    pg_day = {"task_ids": ["AH001"], "statuses": {"AH001": "done"},
              "tasks": 1, "done": 1, "loaded_at": "2026-12-07 20:00"}
    ledger = {"documents": {"2026-12-04_staff 176":
                            {"update_time": "same-hash", "rows": 1}}}
    out = rec.classify("2026-12-04", "staff 176", sh, pg_day, {}, ledger)
    assert "BLOCK_RESAVED" in out["causes"]
    assert "HISTORICAL_EDIT" not in out["causes"]


def test_a_changed_block_hash_is_reported_as_a_historical_edit():
    import reconcile_ah as rec
    sh = _blk({"AH001": "done"}, "2026-12-07 12:37", "new-hash")
    pg_day = {"task_ids": ["AH001"], "statuses": {"AH001": "done"},
              "tasks": 1, "done": 1, "loaded_at": "2026-12-07 20:00"}
    ledger = {"documents": {"2026-12-04_staff 176":
                            {"update_time": "old-hash", "rows": 1}}}
    out = rec.classify("2026-12-04", "staff 176", sh, pg_day, {}, ledger)
    assert "HISTORICAL_EDIT" in out["causes"]
    assert "BLOCK_RESAVED" not in out["causes"]


def test_a_processing_status_is_not_a_mismatch():
    import reconcile_ah as rec
    sh = _blk({"MS001": "progress"}, "2026-12-05 10:00")
    pg_day = {"task_ids": ["MS001"], "statuses": {"MS001": "processing"},
              "tasks": 1, "done": 0, "loaded_at": "2026-12-06 20:00"}
    out = rec.classify("2026-12-04", "staff 30", sh, pg_day, {}, {})
    assert out["status_mismatches"] == []


def test_rows_only_in_the_mirror_are_a_sync_error():
    import reconcile_ah as rec
    sh = _blk({"AH001": "done"}, "2026-12-06 09:00")
    pg_day = {"task_ids": ["AH001", "AH009"],
              "statuses": {"AH001": "done", "AH009": "done"},
              "tasks": 2, "done": 2, "loaded_at": "2026-12-05 20:00"}
    out = rec.classify("2026-12-04", "staff 176", sh, pg_day, {}, {})
    assert "SYNC_ERROR" in out["causes"]
    assert out["only_in_mirror"] == ["AH009"]


# ------------------------------------------------ the refresh (Tasks 3, 4.6)

def test_the_refresh_clears_stale_rows_before_writing():
    """Observed: a shorter refresh left 10 old rows in TAB 01 and duplicated
    all five employees in TAB 03, because batchUpdate only overwrites."""
    code = (AUTOMATION / "publish_ah_workbook.py").read_text(encoding="utf-8")
    assert "values:batchClear" in code
    assert code.index("values:batchClear") < code.index("values:batchUpdate")


def test_the_refresh_still_refuses_a_workbook_that_is_not_ours():
    """The guard was RELAXED on 2026-12-07 and must still guard.

    It compared the workbook's tab list to ours for equality. That would have
    broken both schedulers the moment a tab was added - and two were, to the
    single Amazon workbook. So it now requires the tabs we write to be
    PRESENT, tolerating others. The thing it exists to prevent is unchanged:
    rewriting a workbook that is not ours. A workbook missing our tabs is
    still refused, and nothing is written when it is.
    """
    code = (AUTOMATION / "publish_ah_workbook.py").read_text(encoding="utf-8")
    assert "missing = [t for t in want if t not in have]" in code
    assert "if missing:" in code
    assert "REFUSED: the target workbook does not carry the tabs" in code
    assert "Nothing was written." in code
    # and the relaxation must NOT have become "write to anything"
    assert "if have != want" not in code
    assert "want = [name for name, _ in tabs]" in code, (
        "the guard must still be built from the tabs this script writes")


def test_the_publisher_picks_the_csv_set_matching_the_source():
    code = (AUTOMATION / "publish_ah_workbook.py").read_text(encoding="utf-8")
    assert ('tag = "sheetpg" if a.source == "sheet+postgres" else "firestore"'
            in code)
