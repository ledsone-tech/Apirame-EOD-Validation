"""Tests for source D, the DM Dashboard EOD reader and parser.

Every fixture here is SYNTHETIC. CLAUDE.md forbids committing staff names,
snapshots or employee content, so the fixtures reproduce the SHAPE observed
on the live source without reproducing anybody's report.

The shapes under test were all observed live on 2026-11-24:
  * a 5-cell row against a 4-column header, because the tier is written
    ``C | Operational Necessity``;
  * a reported total stated only in the text;
  * a flat evidence list that cannot be attributed per task;
  * em/en dashes in the body.
"""

from __future__ import annotations

import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "04_Build"))

from collector import dm_dashboard_eod as dd           # noqa: E402

SL = timezone(timedelta(hours=5, minutes=30))

# The live shape: five cells, tier split across two of them.
FIVE_CELL_REPORT = """# EOD — 2026-01-02

| # | Task | Time | Tier |
|---|------|------|------|
| 1 | Routine account duties | 3h 00m | C | Operational Necessity |
| 2 | Optimised a collection page | 0h 30m | B | Revenue-Support |
| 3 | Added alt text to four products | 0h 30m | B | Revenue-Support |

**Total time:** 4h 00m

## Evidence
- Routine account duties – 3 hours
- [https://example.invalid/collections/one](https://example.invalid/collections/one?utm_source=x)
- [https://example.invalid/products/two](https://example.invalid/products/two?utm_source=x)
"""

# The alternative shape a 4-column table would produce.
FOUR_CELL_REPORT = """| # | Task | Time | Tier |
|---|------|------|------|
| 1 | One thing | 1h 15m | A — Revenue-Direct |

**Total reported time:** 1h 15m
"""

MALFORMED_REPORT = """| # | Task | Time | Tier |
|---|------|------|------|
| 1 |  | about an hour | Z | Not A Tier |
| x | stray row | 0h 10m | B | Revenue-Support |
"""


def _row(content, status="submitted", provenance="dashboard",
         created=None, updated=None):
    created = created or datetime(2026, 1, 2, 17, 49, tzinfo=SL)
    return (3328, "MEMBER_X", "member_x", date(2026, 1, 2), status, content,
            182, "deadbeef", provenance, "member_x", created, updated or created)


# --------------------------------------------------------------------------
# duration parsing
# --------------------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("3h 00m", 180), ("0h 30m", 30), ("1h 15m", 75), ("45m", 45),
    ("2h", 120), ("  0h 05m ", 5),
])
def test_parse_minutes_reads_the_live_format(text, expected):
    assert dd.parse_minutes(text) == expected


@pytest.mark.parametrize("text", ["", "about an hour", "half a day", "-", "n/a"])
def test_parse_minutes_returns_none_rather_than_zero(text):
    """An unreadable duration must not become 0 - a zero would silently
    shrink the calculated total and make the report look consistent."""
    assert dd.parse_minutes(text) is None


def test_format_minutes_round_trip():
    assert dd.format_minutes(360) == "6h 00m"
    assert dd.format_minutes(75) == "1h 15m"
    assert dd.format_minutes(None) is None


# --------------------------------------------------------------------------
# the 5-cell hazard
# --------------------------------------------------------------------------

def test_five_cell_rows_keep_both_duration_and_tier():
    tasks, warnings = dd.parse_tasks(FIVE_CELL_REPORT)
    assert len(tasks) == 3
    assert [t.minutes for t in tasks] == [180, 30, 30]
    assert [t.tier_code for t in tasks] == ["C", "B", "B"]
    assert tasks[0].tier_description == "Operational Necessity"
    assert all(t.tier_recognised for t in tasks)


def test_five_cell_rows_are_warned_about_not_silently_accepted():
    _, warnings = dd.parse_tasks(FIVE_CELL_REPORT)
    assert any("against a 4-column header" in w for w in warnings)
    assert len([w for w in warnings if "4-column header" in w]) == 3


def test_four_cell_inline_tier_also_parses():
    tasks, warnings = dd.parse_tasks(FOUR_CELL_REPORT)
    assert len(tasks) == 1
    assert tasks[0].tier_code == "A"
    assert tasks[0].tier_description == "Revenue-Direct"
    assert tasks[0].minutes == 75
    assert not [w for w in warnings if "4-column header" in w]


def test_header_and_separator_rows_are_not_tasks():
    tasks, _ = dd.parse_tasks(FIVE_CELL_REPORT)
    assert all(t.description for t in tasks)
    assert "Task" not in [t.description for t in tasks]


# --------------------------------------------------------------------------
# malformed input is reported, never coerced
# --------------------------------------------------------------------------

def test_unrecognised_tier_is_flagged_not_mapped_to_a_neighbour():
    tasks, warnings = dd.parse_tasks(MALFORMED_REPORT)
    assert len(tasks) == 1                      # the 'x' row is refused
    assert tasks[0].tier_code is None
    assert tasks[0].tier_recognised is False
    assert any("non-numeric index" in w for w in warnings)
    assert any("unparseable duration" in w for w in warnings)
    assert any("empty task description" in w for w in warnings)


def test_no_tasks_for_empty_or_textual_content():
    for content in ("", "Nothing to report today.", None):
        tasks, _ = dd.parse_tasks(content)
        assert tasks == []


# --------------------------------------------------------------------------
# totals
# --------------------------------------------------------------------------

def test_reported_total_comes_from_the_text_because_no_column_holds_it():
    raw, mins = dd.parse_reported_total(FIVE_CELL_REPORT)
    assert raw == "4h 00m"
    assert mins == 240


def test_reported_total_accepts_the_other_wording():
    _, mins = dd.parse_reported_total(FOUR_CELL_REPORT)
    assert mins == 75


def test_absent_total_is_none_not_zero():
    assert dd.parse_reported_total(MALFORMED_REPORT) == (None, None)


def test_totals_agree_is_none_when_no_total_was_stated():
    """'Cannot be checked' must be distinguishable from 'disagrees'."""
    rep = dd.EodReport.from_row(_row(MALFORMED_REPORT), 0)
    assert rep.reported_total_minutes is None
    assert rep.totals_agree is None


def test_totals_agree_true_when_text_matches_the_rows():
    rep = dd.EodReport.from_row(_row(FIVE_CELL_REPORT), 0)
    assert rep.calculated_minutes == 240
    assert rep.totals_agree is True


def test_totals_disagree_is_detected():
    bad = FIVE_CELL_REPORT.replace("**Total time:** 4h 00m",
                                   "**Total time:** 7h 00m")
    rep = dd.EodReport.from_row(_row(bad), 0)
    assert rep.reported_total_minutes == 420
    assert rep.calculated_minutes == 240
    assert rep.totals_agree is False


# --------------------------------------------------------------------------
# evidence
# --------------------------------------------------------------------------

def test_evidence_is_deduplicated_across_label_and_href():
    ev = dd.parse_evidence(FIVE_CELL_REPORT)
    assert len(ev) == 2                     # two pages, each written twice
    assert {e.site for e in ev} == {"example.invalid"}


def test_evidence_count_is_not_a_per_task_mapping():
    """The list is flat, so evidence cannot be attributed per task. The
    parser must not pretend otherwise by returning task-indexed proof."""
    rep = dd.EodReport.from_row(_row(FIVE_CELL_REPORT), 0)
    assert len(rep.evidence) == 2
    assert rep.task_count == 3
    assert not hasattr(rep.evidence[0], "task_index")


def test_non_url_evidence_lines_are_not_counted_as_links():
    ev = dd.parse_evidence("- Routine account duties – 3 hours\n")
    assert ev == []


# --------------------------------------------------------------------------
# report-level facts
# --------------------------------------------------------------------------

def test_submitted_at_is_the_created_at_column():
    created = datetime(2026, 1, 2, 17, 49, 11, tzinfo=SL)
    rep = dd.EodReport.from_row(_row(FIVE_CELL_REPORT, created=created), 0)
    assert rep.submitted_at == created
    assert rep.edited_after_submission is False


def test_edit_after_submission_is_detected():
    created = datetime(2026, 1, 2, 17, 49, tzinfo=SL)
    rep = dd.EodReport.from_row(
        _row(FIVE_CELL_REPORT, created=created,
             updated=created + timedelta(hours=2)), 1)
    assert rep.edited_after_submission is True
    assert rep.version_count == 1


def test_leave_is_a_positive_status_not_an_absence():
    rep = dd.EodReport.from_row(_row("", status="leave"), 0)
    assert rep.is_leave is True
    assert rep.task_count == 0
    assert rep.status in dd.STATUSES


def test_provenance_distinguishes_dashboard_from_github_import():
    rep = dd.EodReport.from_row(
        _row(FIVE_CELL_REPORT, provenance="github_import"), 0)
    assert rep.provenance == "github_import"
    assert rep.provenance in dd.PROVENANCES


def test_tasks_without_duration_is_counted():
    rep = dd.EodReport.from_row(_row(MALFORMED_REPORT), 0)
    assert rep.tasks_without_duration == 1


# --------------------------------------------------------------------------
# the source contract
# --------------------------------------------------------------------------

def test_this_source_never_contributes_an_assigned_count():
    """Source D is a claim, like source C. If this flips to True, an
    employee's assigned-task count starts coming from their own report."""
    assert dd.CONTRIBUTES_ASSIGNED_COUNT is False


def test_source_name_is_stable():
    assert dd.DM_DASHBOARD_EOD == "DM_DASHBOARD_EOD"


def test_only_the_five_approved_tier_codes_are_recognised():
    assert dd.TIER_CODES == ("S", "A", "B", "C", "D")


def test_statuses_match_the_source_check_constraint():
    assert dd.STATUSES == ("submitted", "leave")


# --------------------------------------------------------------------------
# credential handling
# --------------------------------------------------------------------------

def test_load_params_handles_a_password_with_at_and_hash(tmp_path):
    """The live file's password contains @ # $ & !, so a URL parser resolves
    the wrong host. Greedy match to the LAST '@' is the fix."""
    f = tmp_path / "cred.txt"
    # Invented password. It exercises every character class that breaks URL
    # parsing (@ # $ & !) without resembling any real credential.
    fake = "Aa1#bB2@cC3$dD4&eE5!fF6"
    f.write_text("READONLY_DB_URL=postgresql://u:%s@10.0.0.1:5432/dm_dashboard\n"
                 % fake, encoding="utf-8")
    p = dd.load_params(f)
    assert p["host"] == "10.0.0.1"
    assert p["port"] == 5432
    assert p["dbname"] == "dm_dashboard"
    assert p["user"] == "u"
    assert p["password"] == fake
    assert "@" in p["password"] and "#" in p["password"]


def test_safe_target_never_contains_the_password(tmp_path):
    f = tmp_path / "cred.txt"
    f.write_text("READONLY_DB_URL=postgresql://u:s3cr3t-p4ss@h:5432/db\n",
                 encoding="utf-8")
    target = dd.safe_target(f)
    assert "s3cr3t-p4ss" not in target
    assert target == "u@h:5432/db"


def test_missing_credential_is_a_configuration_error_not_a_source_failure(tmp_path):
    with pytest.raises(dd.DmDashboardError) as e:
        dd.load_params(tmp_path / "absent.txt")
    assert "configuration gap" in str(e.value)


def test_unparseable_credential_is_refused_rather_than_guessed(tmp_path):
    f = tmp_path / "cred.txt"
    f.write_text("host=somewhere\nuser=someone\n", encoding="utf-8")
    with pytest.raises(dd.DmDashboardError):
        dd.load_params(f)


# --------------------------------------------------------------------------
# reader behaviour, with a stub driver
# --------------------------------------------------------------------------

class _StubCursor:
    def __init__(self, answers):
        self.answers = answers
        self.executed = []
        self._last = None

    def execute(self, sql, args=None):
        self.executed.append((" ".join(sql.split()), args))
        self._last = sql

    def fetchone(self):
        for pattern, value in self.answers:
            if pattern in " ".join(self._last.split()):
                return value
        return None

    def fetchall(self):
        return []

    def close(self):
        pass


class _StubConn:
    def __init__(self, answers):
        self.answers = answers
        self.readonly = None
        self.cursors = []

    def set_session(self, readonly=None, autocommit=None):
        self.readonly = readonly

    def cursor(self):
        c = _StubCursor(self.answers)
        self.cursors.append(c)
        return c

    def close(self):
        pass


class _StubPg:
    def __init__(self, answers):
        self.answers = answers
        self.kwargs = None
        self.conn = None

    def connect(self, **kwargs):
        self.kwargs = kwargs
        self.conn = _StubConn(self.answers)
        return self.conn


@pytest.fixture
def cred(tmp_path):
    f = tmp_path / "cred.txt"
    f.write_text("READONLY_DB_URL=postgresql://u:p@h:5432/dm_dashboard\n",
                 encoding="utf-8")
    return f


def test_reader_opens_the_session_read_only(cred):
    pg = _StubPg([])
    with dd.DmDashboardReader(cred, psycopg2_module=pg) as r:
        assert pg.conn.readonly is True
    assert pg.kwargs["sslmode"] == "require"
    assert pg.kwargs["dbname"] == "dm_dashboard"


def test_reader_sets_colombo_time_zone(cred):
    pg = _StubPg([])
    with dd.DmDashboardReader(cred, psycopg2_module=pg):
        pass
    stmts = [s for c in pg.conn.cursors for s, _ in c.executed]
    assert any("Asia/Colombo" in s for s in stmts)


def test_report_returns_none_for_no_row_and_says_nothing_about_compliance(cred):
    pg = _StubPg([("FROM eod.daily_reports", None)])
    with dd.DmDashboardReader(cred, psycopg2_module=pg) as r:
        assert r.report("MEMBER_X", "2026-01-03") is None


def test_report_is_parsed_and_version_counted(cred):
    pg = _StubPg([
        ("SELECT id, member_name", _row(FIVE_CELL_REPORT)),
        ("count(*) FROM eod.report_versions", (2,)),
    ])
    with dd.DmDashboardReader(cred, psycopg2_module=pg) as r:
        rep = r.report("MEMBER_X", "2026-01-02")
    assert rep.task_count == 3
    assert rep.version_count == 2
    assert rep.totals_agree is True
    assert rep.reported_total_raw == "4h 00m"


def test_queries_are_parameterised(cred):
    pg = _StubPg([("SELECT id, member_name", _row(FIVE_CELL_REPORT)),
                  ("count(*) FROM eod.report_versions", (1,))])
    with dd.DmDashboardReader(cred, psycopg2_module=pg) as r:
        r.report("MEMBER_X", "2026-01-02")
    report_calls = [(s, a) for c in pg.conn.cursors for s, a in c.executed
                    if "eod.daily_reports" in s]
    assert report_calls
    for sql, args in report_calls:
        assert "MEMBER_X" not in sql           # value never interpolated
        assert args == ("MEMBER_X", "2026-01-02")


def test_reader_issues_no_write_statement(cred):
    pg = _StubPg([("SELECT id, member_name", _row(FIVE_CELL_REPORT)),
                  ("count(*) FROM eod.report_versions", (0,))])
    with dd.DmDashboardReader(cred, psycopg2_module=pg) as r:
        r.report("MEMBER_X", "2026-01-02")
        r.member("MEMBER_X")
    # Match the statement's LEADING VERB, not a substring: the column
    # `updated_at` contains the word UPDATE and would fail a naive check.
    allowed_verbs = {"SELECT", "SET"}
    for c in pg.conn.cursors:
        for sql, _ in c.executed:
            verb = sql.strip().split(None, 1)[0].upper()
            assert verb in allowed_verbs, "non-read statement: %s" % sql
    # and no write verb appears as a standalone keyword anywhere
    banned = ("INSERT", "DELETE", "TRUNCATE", "CREATE", "DROP", "ALTER",
              "GRANT", "COMMIT")
    for c in pg.conn.cursors:
        for sql, _ in c.executed:
            tokens = set(re.findall(r"[A-Za-z_]+", sql.upper()))
            assert not (tokens & set(banned)), sql


def test_unreachable_source_raises_a_source_fault_not_a_zero(cred):
    class _Boom:
        def connect(self, **kwargs):
            raise OSError("connection refused")

    with pytest.raises(dd.DmDashboardError) as e:
        with dd.DmDashboardReader(cred, psycopg2_module=_Boom()):
            pass
    assert "SOURCE_UNAVAILABLE" in str(e.value)
    assert "never report zero work" in str(e.value)
