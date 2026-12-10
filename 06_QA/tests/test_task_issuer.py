"""`department_eod.task_issuer`: one row, one id, and nothing else.

The property these tests exist for is the third one down:
`issue_for_row` is handed a tab that has several rows owed an id, and it
must write exactly one cell - the row the caller named. The live Team 18
queue carries rows left over from weeks ago, so a planner run over the
whole tab returns decisions for them too, and writing those would queue
historical tasks for publication. That is the `TMP-18-0005` mistake, and
it is the reason this module takes a row number at all.
"""

import pathlib
import sys
import types

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from department_eod import task_issuer as tis      # noqa: E402

COL = "Task ID"
HEADERS = [COL, "Assigned To", "Task Title"]


class FakeReader:
    """Just enough of `GoogleQueueReader` for the issuer seam."""

    COL_TASK_ID = COL

    def __init__(self, data, first_row=5):
        self.data = [list(r) for r in data]
        self.first_row = first_row
        self.grids_read = 0

    def _grid(self):
        self.grids_read += 1
        return list(HEADERS), [list(r) for r in self.data], self.first_row

    def _cell(self, row, headers, column):
        return row[headers.index(column)]

    # The fake issuer writes through this, so a test can see the effect.
    def _set(self, row_number, value):
        self.data[row_number - self.first_row][0] = value


def decision(row_hint, temp_ref, writes=True):
    return types.SimpleNamespace(
        row_hint=row_hint, temp_ref=temp_ref, writes=writes)


def fake_issuer(decisions, *, automatic=True, writes_cells=True,
                plan_raises=None, apply_raises=None):
    """A stand-in for `automation/issue_task_ids.py`."""
    ns = types.SimpleNamespace(
        issues_automatically=automatic,
        issuing="AUTOMATIC" if automatic else "MANUAL_ONLY",
        team_key="team18", token="18")

    seen = {"applied": None}

    def plan(headers, data, first_row, *, team=None):
        if plan_raises:
            raise plan_raises
        return [], list(decisions), []

    def apply_to_sheet(reader, ds, *, ns=None):
        if apply_raises:
            raise apply_raises
        if ns is not None and not ns.issues_automatically:
            raise RuntimeError("MANUAL_ONLY queue: writes no cell")
        seen["applied"] = list(ds)
        out = []
        for d in ds:
            if writes_cells:
                reader._set(d.row_hint, d.temp_ref)
                out.append({"row": d.row_hint, "temp_ref": d.temp_ref,
                            "result": "WRITTEN"})
            else:
                out.append({"row": d.row_hint, "temp_ref": d.temp_ref,
                            "result": "SKIPPED: the row now reads 'X'"})
        return out

    return types.SimpleNamespace(
        namespace=lambda team: ns, plan=plan,
        apply_to_sheet=apply_to_sheet, seen=seen)


# --- the one that matters -------------------------------------------------

def test_only_the_named_row_is_issued_an_id():
    """Three rows owed an id; the caller names one; one cell changes."""
    reader = FakeReader([["", "Jathisha", "old row from 20 Nov"],
                         ["", "Kajan", "another old row"],
                         ["", "Utharsika", "the row just saved"]])
    issuer = fake_issuer([decision(5, "TMP-18-0005"),
                          decision(6, "TMP-18-0006"),
                          decision(7, "TMP-18-0011")])

    out = tis.issue_for_row(reader, team="team18", row_number=7,
                            commit=True, issuer=issuer)

    assert out.state == tis.ID_ISSUED
    assert out.temp_ref == "TMP-18-0011"
    # Exactly one decision reached the writer, and it was row 7's.
    assert [d.row_hint for d in issuer.seen["applied"]] == [7]
    # The two historical rows are still blank.
    assert reader.data[0][0] == ""
    assert reader.data[1][0] == ""
    assert reader.data[2][0] == "TMP-18-0011"


def test_a_historical_row_is_never_reachable_even_if_named_first():
    """Naming row 7 cannot write row 5, whatever order the planner used."""
    reader = FakeReader([["", "Jathisha", "URGENT, 20 Nov, never promoted"],
                         ["", "Utharsika", "today"]])
    issuer = fake_issuer([decision(5, "TMP-18-0005"),
                          decision(6, "TMP-18-0012")])

    tis.issue_for_row(reader, team="team18", row_number=6,
                      commit=True, issuer=issuer)

    assert reader.data[0][0] == "", "TMP-18-0005 was written"


# --- states ---------------------------------------------------------------

def test_a_row_that_already_reads_an_id_is_left_alone():
    reader = FakeReader([["TMP-18-0009", "Utharsika", "saved earlier"]])
    issuer = fake_issuer([])                      # planner offers nothing

    out = tis.issue_for_row(reader, team="team18", row_number=5,
                            commit=True, issuer=issuer)

    assert out.state == tis.ALREADY_HAS_ID
    assert out.temp_ref == "TMP-18-0009"
    assert out.ok


def test_a_row_the_planner_does_not_offer_is_not_owed():
    reader = FakeReader([["", "Utharsika", "incomplete row"]])
    out = tis.issue_for_row(reader, team="team18", row_number=5,
                            commit=True, issuer=fake_issuer([]))
    assert out.state == tis.NOT_OWED
    assert not out.ok


def test_a_manual_only_team_is_refused_and_no_cell_is_written():
    reader = FakeReader([["", "Dilaksi", "DM row"]])
    issuer = fake_issuer([decision(5, "TMP-DM-0001")], automatic=False)

    out = tis.issue_for_row(reader, team="dm", row_number=5,
                            commit=True, issuer=issuer)

    assert out.state == tis.MANUAL_ONLY
    assert "typed by a human" in out.reason
    assert issuer.seen["applied"] is None, "the writer was reached"
    assert reader.data[0][0] == ""


def test_without_commit_nothing_is_written():
    reader = FakeReader([["", "Utharsika", "today"]])
    issuer = fake_issuer([decision(5, "TMP-18-0011")])

    out = tis.issue_for_row(reader, team="team18", row_number=5,
                            commit=False, issuer=issuer)

    assert out.state == tis.DRY_RUN
    assert out.temp_ref == "TMP-18-0011"
    assert issuer.seen["applied"] is None
    assert reader.data[0][0] == ""


def test_a_missing_row_number_is_a_failure_not_a_guess():
    out = tis.issue_for_row(FakeReader([]), team="team18",
                            row_number=None, commit=True,
                            issuer=fake_issuer([]))
    assert out.state == tis.FAILED
    assert "no row number" in out.reason


def test_a_write_that_reports_no_cell_written_is_a_failure():
    reader = FakeReader([["", "Utharsika", "today"]])
    issuer = fake_issuer([decision(5, "TMP-18-0011")], writes_cells=False)

    out = tis.issue_for_row(reader, team="team18", row_number=5,
                            commit=True, issuer=issuer)

    assert out.state == tis.FAILED
    assert not out.ok


def test_an_id_that_does_not_read_back_is_a_failure():
    """The request is keyed on this value, so an unconfirmed id is no id."""
    reader = FakeReader([["", "Utharsika", "today"]])

    issuer = fake_issuer([decision(5, "TMP-18-0011")])
    real_apply = issuer.apply_to_sheet

    def apply_but_write_something_else(rdr, ds, *, ns=None):
        out = real_apply(rdr, ds, ns=ns)
        rdr._set(5, "TMP-18-9999")               # somebody else's id
        return out

    issuer.apply_to_sheet = apply_but_write_something_else

    out = tis.issue_for_row(reader, team="team18", row_number=5,
                            commit=True, issuer=issuer)

    assert out.state == tis.FAILED
    assert "TMP-18-9999" in out.reason
    assert "No publish request was made." in out.reason


def test_a_planner_failure_is_reported_without_a_traceback():
    out = tis.issue_for_row(
        FakeReader([["", "U", "t"]]), team="team18", row_number=5,
        commit=True, issuer=fake_issuer([], plan_raises=RuntimeError("x")))
    assert out.state == tis.FAILED
    assert "RuntimeError" in out.reason


def test_a_write_failure_is_reported_without_a_traceback():
    out = tis.issue_for_row(
        FakeReader([["", "U", "t"]]), team="team18", row_number=5,
        commit=True,
        issuer=fake_issuer([decision(5, "TMP-18-0011")],
                           apply_raises=RuntimeError("quota")))
    assert out.state == tis.FAILED
    assert "RuntimeError" in out.reason


def test_the_reason_never_carries_an_exception_message():
    """Only the type. A Google error can quote a URL with a token in it."""
    out = tis.issue_for_row(
        FakeReader([["", "U", "t"]]), team="team18", row_number=5,
        commit=True,
        issuer=fake_issuer([decision(5, "TMP-18-0011")],
                           apply_raises=RuntimeError("key=AIzaSECRET")))
    assert "AIza" not in out.reason


# --- the seam itself ------------------------------------------------------

def test_the_issuer_is_found_in_the_repository():
    found = tis.helper_dir()
    assert found is not None
    assert (found / tis.HELPER_FILE).exists()


def test_the_approved_issuer_is_the_one_imported():
    """Not a copy of the rules: the module the scheduled job also uses."""
    iti = tis._import_issuer()
    for name in ("namespace", "plan", "apply_to_sheet"):
        assert callable(getattr(iti, name)), name


def _code_without_docstrings(path):
    """The module's executable code, with every docstring removed.

    Naming a thing in prose to rule it out is not using it, so the
    source-level assertions below read the code and not the comments.
    """
    import ast
    tree = ast.parse(pathlib.Path(path).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if (isinstance(node, (ast.Module, ast.ClassDef,
                              ast.FunctionDef, ast.AsyncFunctionDef))
                and ast.get_docstring(node) is not None):
            node.body = node.body[1:]
    return ast.unparse(tree)


MODULE = ROOT / "04_Build/department_eod/task_issuer.py"


def test_this_module_holds_no_prefix_or_sequence_rule():
    code = _code_without_docstrings(MODULE)
    for token in ("TMP-", "prefix", "sequence"):
        assert token not in code, (
            f"task_issuer uses {token!r}; the namespace rules belong to "
            f"collector.task_id_namespace, not to this seam")


def test_it_writes_nothing_to_postgresql():
    """Checked against the code, not the prose.

    An earlier version of this test read the whole file and failed on
    `open_reader`'s own docstring, which explains *why* importing
    `sync_queue_to_board` reaches no database. Naming a thing in order to
    rule it out is not using it, so the executable tokens are what to
    assert on.
    """
    code = _code_without_docstrings(MODULE)
    for token in ("fn_task_submit", "psycopg", "dbname=", "INSERT",
                  "execute", "cursor"):
        assert token not in code, f"task_issuer uses {token!r}"


@pytest.mark.parametrize("state,ok", [
    (tis.ID_ISSUED, True), (tis.ALREADY_HAS_ID, True),
    (tis.DRY_RUN, False), (tis.NOT_OWED, False),
    (tis.MANUAL_ONLY, False), (tis.NOT_AVAILABLE, False),
    (tis.FAILED, False)])
def test_ok_means_an_id_is_in_the_cell(state, ok):
    assert tis.Issued(state).ok is ok
