"""
The Team 18 operational Google Sheet: eight tabs, built from the database.

The requirements document asks for an .xlsx workbook; the development brief
of 2026-11-16 overrides that and makes Google Sheets the final operational
output. This module follows the brief and keeps the requirements' worksheet
list and minimum columns, so the two agree on content even though they
differ on container. That deviation is recorded in
`09_Documentation/TEAM18_ARCHITECTURE.md`.

Tabs:

  1 Central Task Queue      every task in scope, priority ordered
  2 Employee Task Updates   one row per task per employee update
  3 09:00 Assignment QA     the morning check
  4 15:00 EOD Validation    the afternoon check
  5 Priority Task Summary   P0/P1 exposure per person
  6 Escalation History      what would be escalated, and to whom
  7 Validation Errors       integrity and source findings
  8 Daily Archive Index     one immutable row per published run

Two design rules, both of which exist because of defects found earlier:

* **No tab is cleared.** `WritePlan` emits a bounded A1 range per tab plus an
  explicit trailing blank-out of only the rows the previous run wrote. A lead
  who types a note in column Z keeps it, and the archive tab is append-only
  so a historical report is never overwritten. This is the direct answer to
  `ws.clear()` in the existing publisher.
* **Every row carries its BP task id.** Row position means nothing (F-12).
  Sorting or filtering the sheet cannot move a status onto another task.

Nothing here talks to Google. It produces values and a write plan; the
caller decides whether to apply them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from . import checks_0900 as c09
from . import checks_1500 as c15
from . import task_queue as tq

TAB_QUEUE = "Central Task Queue"
TAB_UPDATES = "Employee Task Updates"
TAB_QA0900 = "09-00 Assignment QA"
TAB_EOD1500 = "15-00 EOD Validation"
TAB_PRIORITY = "Priority Task Summary"
TAB_ESCALATION = "Escalation History"
TAB_ERRORS = "Validation Errors"
TAB_ARCHIVE = "Daily Archive Index"

TABS = (TAB_QUEUE, TAB_UPDATES, TAB_QA0900, TAB_EOD1500, TAB_PRIORITY,
        TAB_ESCALATION, TAB_ERRORS, TAB_ARCHIVE)

#: Shown on every tab, above the header. The sheet must never imply that a
#: green cell is an approval or that a DONE claim is verified work.
DISCLAIMER = (
    "NOT VERIFIED. This sheet reports what could be evidenced from the task "
    "records at the stated as-of time. A DONE claim is not verified work. "
    "'Nothing to review' is not an approval. A source failure is never a "
    "finding about an employee. No score or PASS threshold is issued."
)

HEADERS: dict[str, list[str]] = {
    TAB_QUEUE: [
        "Task ID", "External BP Ref", "Assigned To", "Created By", "Title",
        "Deliverable", "Acceptance Criteria", "Priority", "Queue Rank",
        "Assigned At", "Due At", "Status", "Structured", "Last Update",
    ],
    TAB_UPDATES: [
        "Task ID", "Employee", "Status", "Category", "Evidence",
        "Work Notes", "Proof Link", "Updated At", "Age (days)", "Late",
        "Update Source",
    ],
    TAB_QA0900: [
        "Date", "Employee", "Result", "Reason", "New today",
        "Open actionable", "Open overdue", "Structured", "Unstructured",
        "Highest priority", "Work on first", "Feed", "Errors",
    ],
    TAB_EOD1500: [
        "Date", "Employee", "Decision", "Reason", "Tasks in scope",
        "Claimed done", "Evidence provided", "Evidence checked",
        "Verified completed", "Partial", "Blocked", "Not done", "No update",
        "Source unavailable", "System closed", "Unresolved P0/P1", "Feed",
    ],
    TAB_PRIORITY: [
        "Employee", "P0 open", "P1 open", "P2 open", "P3 open", "Unranked",
        "Oldest overdue", "Next task", "Unresolved P0/P1",
    ],
    TAB_ESCALATION: [
        "Work date", "Trigger", "Task ID", "Employee", "Tier", "Recipient",
        "Reason", "State", "Attempts", "Created at", "Sent at",
        "Acknowledged at", "Resolved at", "Blocker",
    ],
    TAB_ERRORS: [
        "Error ID", "Task ID", "Rule", "Source", "Detail", "Severity",
        "Owner", "Resolution",
    ],
    TAB_ARCHIVE: [
        "Run key", "Work date", "Checkpoint", "Generated at", "Snapshot ID",
        "People", "Tasks", "Status", "Report link",
    ],
}


def _banner(work_date: str, generated_at: str, checkpoint: str,
            snapshot_id: str | None, width: int) -> list[list]:
    """Three rows above every header: as-of, disclaimer, spacer."""
    line1 = (f"Team 18 - Utharsika Team | work date {work_date} | "
             f"{checkpoint} | generated {generated_at}"
             + (f" | snapshot {snapshot_id}" if snapshot_id else ""))
    pad = [""] * (width - 1)
    return [[line1] + pad, [DISCLAIMER] + pad, [""] * width]


def _grid(header: list[str], rows: list[dict]) -> list[list]:
    out = [header]
    for r in rows:
        out.append([_cell(r.get(h, "")) for h in header])
    return out


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "yes" if v else ""
    return v


# ---------------------------------------------------------------------------
# Tab builders
# ---------------------------------------------------------------------------

def queue_rows(tasks: list[dict], cfg: tq.PilotConfig) -> list[dict]:
    ranks = {(r["assignee_staff_id"], r["bp_ref"]): r["queue_rank"]
             for r in tq.assign_queue_ranks(tasks, cfg)}
    rows = []
    for t in tq.order_queue(tasks, cfg):
        sid = t.get("assignee_staff_id")
        ref = t.get("external_bp_ref")
        missing = tq.structure_errors(t, cfg)
        rows.append({
            "Task ID": ref,
            "External BP Ref": ref,
            "Assigned To": cfg.name(sid),
            "Created By": (cfg.name(t["created_by_staff_id"])
                           if t.get("created_by_staff_id")
                           else (t.get("created_by") or "")),
            "Title": t.get("task_title") or "",
            "Deliverable": t.get("deliverable") or "",
            "Acceptance Criteria": t.get("acceptance_criteria") or "",
            "Priority": t.get("priority_code") or "",
            "Queue Rank": ranks.get((sid, ref), ""),
            "Assigned At": t.get("assigned_at") or "",
            "Due At": t.get("due_at") or "",
            "Status": t.get("current_status") or "",
            "Structured": "" if missing else "yes",
            "Last Update": t.get("last_update_at") or "",
        })
    return rows


def update_rows(eod: c15.EodReport, tasks_by_ref: dict[str, dict]
                ) -> list[dict]:
    rows = []
    for r in eod.results:
        for o in r.outcomes:
            t = tasks_by_ref.get(o.bp_ref, {})
            rows.append({
                "Task ID": o.bp_ref,
                "Employee": r.person,
                "Status": o.status,
                "Category": o.category,
                "Evidence": o.evidence,
                "Work Notes": (t.get("last_note") or "")[:300],
                "Proof Link": t.get("evidence_url") or "",
                "Updated At": o.last_update_at or "",
                "Age (days)": "" if o.event_age_days is None
                              else o.event_age_days,
                "Late": "yes" if o.late else "",
                "Update Source": t.get("update_source") or "person_board_event",
            })
    return rows


def priority_rows(tasks: list[dict], cfg: tq.PilotConfig,
                  eod: c15.EodReport | None = None) -> list[dict]:
    by_person: dict[int, list[dict]] = {}
    for t in tasks:
        by_person.setdefault(t.get("assignee_staff_id"), []).append(t)
    unresolved = {r.staff_id: r.unresolved_priority
                  for r in (eod.results if eod else [])}
    rows = []
    for sid in sorted(cfg.roster):
        own = [t for t in by_person.get(sid, [])
               if t.get("current_status") not in (
                   tq.CANCELLED, tq.SYSTEM_CLOSED, tq.VERIFIED_COMPLETED)]
        counts = {c: 0 for c in ("P0", "P1", "P2", "P3")}
        unranked = 0
        for t in own:
            code = t.get("priority_code")
            if code in counts:
                counts[code] += 1
            else:
                unranked += 1
        ordered = tq.order_queue(own, cfg)
        overdue = sorted(
            (t.get("due_at") for t in own if t.get("due_at")), key=str)
        rows.append({
            "Employee": cfg.name(sid),
            "P0 open": counts["P0"], "P1 open": counts["P1"],
            "P2 open": counts["P2"], "P3 open": counts["P3"],
            "Unranked": unranked,
            "Oldest overdue": overdue[0] if overdue else "",
            "Next task": (ordered[0].get("external_bp_ref")
                          if ordered else ""),
            "Unresolved P0/P1": ", ".join(unresolved.get(sid, [])),
        })
    return rows


def error_rows(*, integrity: list[dict], incidents: list[dict],
               qa_findings: list[dict]) -> list[dict]:
    rows = []
    n = 0
    for f in integrity:
        n += 1
        rows.append({
            "Error ID": f"E{n:04d}", "Task ID": f.get("bp_ref") or "",
            "Rule": f.get("code", ""), "Source": "task identity (F-12)",
            "Detail": f.get("detail", ""), "Severity": "HIGH",
            "Owner": "Developer", "Resolution": "",
        })
    for i in incidents:
        n += 1
        rows.append({
            "Error ID": f"E{n:04d}", "Task ID": "",
            "Rule": i.get("code", "F-10"),
            "Source": f"mywork_sheet_state ({i.get('state', '')})",
            "Detail": f"{i.get('person', '')}: {i.get('detail', '')}",
            "Severity": "HIGH", "Owner": "Upstream feed owner",
            "Resolution": "",
        })
    for f in qa_findings:
        n += 1
        rows.append({
            "Error ID": f"E{n:04d}", "Task ID": f.get("bp_ref") or "",
            "Rule": f.get("code", ""),
            "Source": f"{f.get('checkpoint', '')} assignment check",
            "Detail": f"{f.get('person', '')}: {f.get('detail', '')}",
            "Severity": "MEDIUM", "Owner": "Assigner", "Resolution": "",
        })
    return rows


# ---------------------------------------------------------------------------
# Write plan
# ---------------------------------------------------------------------------

def _a1_col(n: int) -> str:
    s = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


@dataclass
class TabWrite:
    """One tab's generated block, and only that block."""

    title: str
    values: list[list]
    append_only: bool = False
    start_cell: str = "A1"
    blank_rows_after: int = 0

    @property
    def width(self) -> int:
        return max((len(r) for r in self.values), default=1)

    @property
    def range(self) -> str:
        end_col = _a1_col(self.width)
        end_row = len(self.values)
        return f"{self.start_cell}:{end_col}{end_row}"

    def trailing_blank(self, previous_rows: int) -> list[list] | None:
        """Rows to blank because the last run wrote further down.

        Returns None when nothing needs clearing. This is what replaces
        `ws.clear()`: only the rows this report previously occupied are
        emptied, and only within its own column width.
        """
        extra = previous_rows - len(self.values)
        if extra <= 0:
            return None
        return [[""] * self.width for _ in range(extra)]


@dataclass
class WritePlan:
    spreadsheet_title: str
    work_date: str
    generated_at: str
    tabs: list[TabWrite] = field(default_factory=list)

    def tab(self, title: str) -> TabWrite | None:
        return next((t for t in self.tabs if t.title == title), None)

    def summary(self) -> dict:
        return {t.title: {"rows": len(t.values), "cols": t.width,
                          "range": t.range, "append_only": t.append_only}
                for t in self.tabs}


def build_write_plan(*, cfg: tq.PilotConfig, work_date: str,
                     generated_at: datetime,
                     tasks: list[dict],
                     assignment: c09.AssignmentCheckReport | None = None,
                     eod: c15.EodReport | None = None,
                     escalations: list[dict] | None = None,
                     archive_row: dict | None = None,
                     snapshot_id: str | None = None,
                     checkpoint: str = "") -> WritePlan:
    """Build every tab's values. Nothing is sent anywhere."""
    gen = generated_at.isoformat(timespec="seconds")
    tasks_by_ref = {t.get("external_bp_ref"): t for t in tasks}
    plan = WritePlan(spreadsheet_title=f"Team 18 Task Queue - {work_date}",
                     work_date=work_date, generated_at=gen)

    def add(title: str, rows: list[dict], *, append_only: bool = False):
        header = HEADERS[title]
        grid = _banner(work_date, gen, checkpoint or title, snapshot_id,
                       len(header)) + _grid(header, rows)
        if append_only:
            grid = _grid(header, rows)
        plan.tabs.append(TabWrite(title=title, values=grid,
                                  append_only=append_only))

    add(TAB_QUEUE, queue_rows(tasks, cfg))

    add(TAB_UPDATES,
        update_rows(eod, tasks_by_ref) if eod else [])

    qa_rows = []
    if assignment:
        qa_rows = [{"Date": work_date, **r} for r in assignment.rows()]
    add(TAB_QA0900, qa_rows)

    eod_rows = []
    if eod:
        eod_rows = [{"Date": work_date, **r} for r in eod.rows()]
    add(TAB_EOD1500, eod_rows)

    add(TAB_PRIORITY, priority_rows(tasks, cfg, eod))
    add(TAB_ESCALATION, list(escalations or []))

    add(TAB_ERRORS, error_rows(
        integrity=(eod.integrity if eod else []),
        incidents=((eod.incidents if eod else [])
                   or (assignment.incidents if assignment else [])),
        qa_findings=(assignment.findings() if assignment else [])))

    add(TAB_ARCHIVE, [archive_row] if archive_row else [],
        append_only=True)
    return plan


def render_preview(plan: WritePlan) -> str:
    """A local HTML preview of every tab, for a dry run."""
    def esc(v):
        return (str(v).replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;"))
    out = ["<!doctype html><html><head><meta charset='utf-8'>",
           f"<title>{esc(plan.spreadsheet_title)}</title>",
           "<style>body{font:13px system-ui,sans-serif;margin:24px;"
           "background:#fff;color:#111}h2{margin:28px 0 8px;font-size:15px}"
           "table{border-collapse:collapse;margin-bottom:8px}"
           "td,th{border:1px solid #ccc;padding:3px 7px;text-align:left;"
           "vertical-align:top;max-width:340px;overflow:hidden}"
           "tr:first-child td{background:#f3f4f6;font-weight:600}"
           ".m{color:#666;font-size:12px}</style></head><body>",
           f"<h1>{esc(plan.spreadsheet_title)}</h1>",
           f"<p class='m'>Work date {esc(plan.work_date)} &middot; "
           f"generated {esc(plan.generated_at)} &middot; "
           f"{len(plan.tabs)} tabs &middot; dry run, nothing written to "
           f"Google.</p>"]
    for t in plan.tabs:
        out.append(f"<h2>{esc(t.title)} "
                   f"<span class='m'>{t.range}"
                   f"{' &middot; append-only' if t.append_only else ''}"
                   f"</span></h2>")
        if len(t.values) <= 1:
            out.append("<p class='m'>no rows</p>")
            continue
        out.append("<table>")
        for row in t.values[:60]:
            out.append("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in row)
                       + "</tr>")
        out.append("</table>")
        if len(t.values) > 60:
            out.append(f"<p class='m'>... {len(t.values) - 60} more rows"
                       f"</p>")
    out.append("</body></html>")
    return "\n".join(out)
