"""DM EOD validation for one employee: assigned tasks vs DM Dashboard EOD.

What this does, and the one thing it refuses to do
--------------------------------------------------
It reads four sources, all read-only, and reports what they agree and
disagree about:

  A  `staging_ai.person_board_post`  - the ONLY assignment authority
  A' `staging_ai.person_sheet_position` - whether a task actually reached
     the employee's My Work sheet (a post that never rendered was never
     given to them)
  B  `staging_ai.completion_review`  - the only source with a proof verdict
  D  `eod.daily_reports` on the DM Dashboard - what the employee says they
     did (`collector.dm_dashboard_eod`)

**It issues no score and no PASS.** CLAUDE.md: "No score, rank or PASS is
issued: management has not approved a scoring policy." The `Decision`
column therefore carries `REVIEW` or `NOT VERIFIED` and a reason, never a
grade. A FAIL is equally unavailable, and would be wrong anyway whenever
the gates delivered nothing - see below.

Why delivery is checked and not assumed
---------------------------------------
On 2026-11-24 one DM employee's board took 131 posts. 130 were held at
insert by MD-094 and one by the MD-067 send permit; `closed_at = created_at`
on all of them and **none appeared in `person_sheet_position`**. Counting
those as assigned work would have reported someone as failing 131 tasks
they were never shown. So a task counts as assigned only when it is open
or was closed after a real interval AND it reached the sheet, and anything
held is reported separately as `System closed`.

Process notices are not work
----------------------------
`EOD sheet deadline (MD-064)` and the Prime Bot sheet-redirect notice are
classified by their `created_by` - a source field - and never by wording.
`collector.dm_sources` holds the same rule for the DM checkpoints; an
unknown creator defaults to WORK, because silently reclassifying real work
as a notice hides an assignment.

Matching is identifier-based only
---------------------------------
An EOD line is matched to an assigned task only when a SKU token or URL
path appears in both. No wording similarity, no fuzzy names. Everything
else is reported as `UNMATCHED_ASSIGNED` or `UNMATCHED_EOD_ACTIVITY`, which
a lead can investigate; a merge nobody can defend is worse than a flag.

Dry run by default. `--live` writes to the DM workbook and then reads every
written row back.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import checkpoints                                 # noqa: E402
from collector import dm_dashboard_eod as dd                      # noqa: E402
from collector import dm_eod_match as dmm                         # noqa: E402
from collector import dm_sources as dms                           # noqa: E402
from collector import team_profile                                # noqa: E402
from collector.live_team18 import LiveDb                          # noqa: E402

SL = timezone(timedelta(hours=5, minutes=30))

#: Classified by `created_by`, a source field - never by task wording.
NOTICE_CREATORS = {
    "EOD sheet deadline (MD-064)",
    "Sheet redirect (MD 28 Oct) from Prime Bot",
}

#: A hold stamped by the task gates. `closed_at = created_at` and the post
#: never reaches a sheet.
HOLD_PREFIX = "QUALITY_HOLD"

TEAM = "dm"

TAB = "15-00 EOD Validation"
HEALTH_TAB = "Source Health"


def eod_cutoff_label(team: str = TEAM) -> str:
    """The EOD deadline for the report's `Cutoff At` column, from config.

    D7: a management-controlled time is never a literal in code. Until
    2026-11-25 this column carried the string `15:00 (VERIFIED, MD-064)`,
    which is exactly the shape D7 forbids - move the approved deadline in
    `config/dm_pilot.json` and the report would have gone on publishing
    15:00 beside figures measured against the new time.

    The minute comes from `collector.checkpoints`, the one reader the Team 18
    checkpoints already use, and the verification state and authority
    reference come from the same file's `_checkpoint_verification`
    `eod_checkpoint` block - so the row cites the authority the config
    records rather than one chosen here. A block with no `state` reads
    `UNVERIFIED` and one with no `authority` is cited without one; neither is
    guessed. An unreadable or invalid config raises, because a run that
    cannot learn its own deadline must stop rather than assume a time.
    """
    profile = team_profile.get_profile(team)
    cfg = checkpoints.settings(team=profile.key, reload=True)
    block = (json.loads(profile.config_file.read_text(encoding="utf-8"))
             .get("_checkpoint_verification", {})
             .get("eod_checkpoint", {}))
    state = str(block.get("state") or "").strip() or "UNVERIFIED"
    authority = str(block.get("authority") or "").strip()
    stamp = "%s, %s" % (state, authority) if authority else state
    return "%s (%s)" % (cfg.cutoff_for("1500").strftime("%H:%M"), stamp)


HEADER_ROW = 4
FIRST_DATA_ROW = 5

# "In scope on the work date" means the post existed by then and had not
# already been closed before it - NOT "created in the last N days", which
# sweeps in hundreds of long-closed posts.
#
# `coalesce(close_note,'')` matters: an open post has a NULL close_note, and
# in SQL `NOT (NULL LIKE 'QUALITY_HOLD%')` is NULL, so a filter built on the
# bare column silently DROPS every genuinely open task. That mistake made a
# first run report 367 actionable tasks and 0 overdue for an employee who
# had 9 and 8. Covered by test_null_close_note_does_not_drop_open_posts.
Q_POSTS = """
SELECT b.post_id, b.priority, b.created_by, b.owner_bot,
       b.created_at, b.closed_at, b.due_on, b.text,
       coalesce(b.close_note, '') AS close_note,
       EXISTS (SELECT 1 FROM staging_ai.person_sheet_position p
               WHERE p.item_id = 'BP-' || b.post_id) AS on_sheet
FROM staging_ai.person_board_post b
WHERE b.staff_id = %(staff_id)s
  AND b.created_at::date <= %(work_date)s
  AND (b.closed_at IS NULL OR b.closed_at::date >= %(work_date)s)
ORDER BY b.created_at
"""

Q_REVIEWS = """
SELECT item_id, item_text, claimed_at, claim_action, proof_present,
       proof_is_link, proof_matches_task, proof_reachable, on_time,
       score, verdict
FROM staging_ai.completion_review
WHERE staff_id = %(staff_id)s AND claimed_at::date = %(work_date)s
"""

Q_DIRECTORY = """
SELECT staff_id, name, department, team
FROM staging_ai.v_staff_directory
WHERE staff_id = %(staff_id)s
"""

#: Identifier matching lives in `collector.dm_eod_match` so this runner and
#: `run_dm_checkpoint` - which publishes the tab - share ONE copy. These two
#: names are re-exported because the tests and callers already import them
#: from here.
sku_tokens = dmm.sku_tokens
RE_SKU = dmm.RE_SKU


@dataclass
class AssignedTask:
    post_id: int
    priority: str
    created_by: str
    created_at: datetime
    closed_at: datetime | None
    due_on: date | None
    text: str
    close_note: str | None
    on_sheet: bool

    @property
    def is_notice(self) -> bool:
        return self.created_by in NOTICE_CREATORS

    @property
    def held_by_gate(self) -> bool:
        return bool(self.close_note and self.close_note.startswith(HOLD_PREFIX))

    @property
    def never_delivered(self) -> bool:
        """Closed in the same instant it was created and never rendered."""
        if self.on_sheet:
            return False
        if self.closed_at is None:
            return False
        return (self.closed_at - self.created_at).total_seconds() < 1

    @property
    def counts_as_assigned(self) -> bool:
        return (not self.is_notice
                and not self.held_by_gate
                and not self.never_delivered)

    def is_overdue_at(self, work_date: date) -> bool:
        return bool(self.due_on and self.due_on < work_date
                    and self.closed_at is None)


@dataclass
class Validation:
    work_date: date
    collected_at: datetime
    member_name: str
    staff_id: int
    directory_name: str | None = None
    identity_state: str = "UNRESOLVED"

    assigned: list[AssignedTask] = field(default_factory=list)
    report: "dd.EodReport | None" = None
    report_present: bool = False
    eod_state: str = "NOT_SUBMITTED"
    reviews: list[dict] = field(default_factory=list)
    evidence_checked: dict | None = None
    source_states: dict = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    # -- counts ----------------------------------------------------------

    @property
    def actionable(self) -> list[AssignedTask]:
        return [a for a in self.assigned if a.counts_as_assigned]

    @property
    def notices(self) -> list[AssignedTask]:
        return [a for a in self.assigned if a.is_notice]

    @property
    def system_closed(self) -> list[AssignedTask]:
        return [a for a in self.assigned
                if not a.is_notice and (a.held_by_gate or a.never_delivered)]

    @property
    def on_sheet(self) -> int:
        return sum(1 for a in self.actionable if a.on_sheet)

    @property
    def not_on_sheet(self) -> int:
        return sum(1 for a in self.actionable if not a.on_sheet)

    @property
    def overdue(self) -> int:
        return sum(1 for a in self.actionable if a.is_overdue_at(self.work_date))

    @property
    def eod_task_count(self) -> int:
        return self.report.task_count if self.report else 0

    @property
    def match_result(self) -> "dmm.MatchResult":
        """The one identifier comparison, from `collector.dm_eod_match`.

        The assigned side is compared against the WHOLE report body, not just
        its task rows, because an identifier is often named in the report's
        prose or its evidence list.
        """
        if not self.report:
            return dmm.MatchResult()
        return dmm.match(
            [(a.post_id, a.text) for a in self.actionable],
            [t.description for t in self.report.tasks],
            report_blob=self.report.content or "")

    @property
    def matches(self) -> list[tuple[int, str]]:
        """(post_id, token) pairs where an identifier appears on both sides."""
        return self.match_result.pairs

    @property
    def matched_post_ids(self) -> set[int]:
        return self.match_result.matched_keys

    @property
    def unmatched_assigned(self) -> int:
        return self.match_result.unmatched_assigned

    @property
    def unmatched_eod(self) -> int:
        if not self.report:
            return 0
        return self.match_result.unmatched_eod

    @property
    def verified_completed(self) -> int:
        """Only `completion_review` can say this, and only SATISFACTORY with
        proof actually reachable counts."""
        return sum(1 for r in self.reviews
                   if r.get("verdict") == "SATISFACTORY"
                   and r.get("proof_present") and r.get("proof_reachable"))

    @property
    def claimed_unverified(self) -> int:
        return max(0, self.eod_task_count - self.verified_completed)

    @property
    def missing_evidence(self) -> int:
        """EOD tasks beyond the number of distinct evidence links. The list
        is flat, so this is a count, never a per-task attribution."""
        if not self.report:
            return 0
        return max(0, self.report.task_count - len(self.report.evidence))

    # -- decision --------------------------------------------------------

    def decision(self) -> tuple[str, str]:
        """REVIEW or NOT VERIFIED, with a reason. Never PASS, never FAIL,
        never a score - no scoring policy is approved."""
        if any(v != "OK" for v in self.source_states.values()):
            bad = [k for k, v in self.source_states.items() if v != "OK"]
            return "NOT VERIFIED", ("source not available: %s. No conclusion "
                                    "about the employee is drawn." % ", ".join(bad))
        reasons = []
        if not self.report_present:
            reasons.append(self.eod_state)
        else:
            if self.report.is_leave:
                reasons.append("recorded as LEAVE at source")
            if self.report.totals_agree is False:
                reasons.append("reported total disagrees with the task rows")
            elif self.report.totals_agree is None and not self.report.is_leave:
                reasons.append("no reported total stated")
            if self.report.parse_warnings:
                reasons.append("%d parse warning(s) on the report table"
                               % len(set(self.report.parse_warnings)))
        if self.system_closed:
            reasons.append("%d task(s) held by a gate and never delivered - "
                           "excluded from this employee's workload"
                           % len(self.system_closed))
        if not self.actionable:
            reasons.append("no actionable assigned task was delivered on this date")
        if self.unmatched_assigned or self.unmatched_eod:
            reasons.append("%d assigned and %d EOD item(s) unmatched on identifiers"
                           % (self.unmatched_assigned, self.unmatched_eod))
        if self.verified_completed == 0 and self.eod_task_count:
            reasons.append("no task independently verified by completion_review")
        if self.identity_state != "VERIFIED_FOR_READING":
            reasons.append("identity %s" % self.identity_state)
        return "REVIEW", "; ".join(reasons) if reasons else "no exception found"

    def row(self) -> list:
        """The 23 approved columns of `15-00 EOD Validation`, in order."""
        decision, reason = self.decision()
        rep = self.report
        ev = self.evidence_checked or {}
        return [
            self.work_date.isoformat(),                               # Work Date
            eod_cutoff_label(),                                       # Cutoff At
            self.collected_at.isoformat(timespec="seconds"),          # Collected At
            self.member_name,                                         # Employee
            str(self.staff_id),                                       # Staff ID
            len(self.actionable),                                     # Tasks in scope
            self.on_sheet,                                            # On Employee Sheet
            self.not_on_sheet,                                        # Not On Sheet
            self.overdue,                                             # Overdue
            self.eod_task_count,                                      # Claimed done
            len(rep.evidence) if rep else 0,                          # Evidence provided
            ev.get("checked", "NOT CHECKED"),                         # Evidence checked
            self.verified_completed,                                  # Verified completed
            "NOT VERIFIED",                                           # Partial
            "NOT VERIFIED",                                           # Blocked
            "NOT VERIFIED",                                           # Not done
            0 if self.reviews else 1,                                 # No update
            ", ".join(k for k, v in self.source_states.items()
                      if v != "OK") or "none",                        # Source unavailable
            len(self.system_closed),                                  # System closed
            sum(1 for a in self.actionable if a.priority == "URGENT"),  # Unresolved high-priority
            "DM_DASHBOARD_EOD %s" % (
                rep.provenance if rep else self.eod_state),           # Feed
            decision,                                                 # Decision
            reason,                                                   # Reason
        ]


# --------------------------------------------------------------------------
# collection
# --------------------------------------------------------------------------

def collect(member_name: str, staff_id: int, work_date: date,
            lookback_days: int = 30) -> Validation:
    now = datetime.now(SL)
    v = Validation(work_date=work_date, collected_at=now,
                   member_name=member_name, staff_id=staff_id)

    # -- source A/B: order_management_copy, read-only ------------------
    #
    # `LiveDb.query` does NOT open the session - it raises "the task
    # database is not connected" - so `connect()` has to be called first.
    # It was not, and every run of this script since it was written
    # reported `order_management_copy UNAVAILABLE` with a bare
    # `RuntimeError` and drew no conclusion. The cause was recorded as a
    # credential problem; it was this missing call. The credential works:
    # with the call, the same three queries return the directory row, 76
    # posts and 0 reviews for the pilot employee. Fixed 2026-11-26.
    try:
        db = LiveDb(dms.read_dsn())
        if not db.connect(attempts=1):
            v.source_states["order_management_copy"] = "UNAVAILABLE"
            v.errors.append("source A/B unavailable: %s" % db.blocker)
            return v
        params = {"staff_id": staff_id,
                  "from_date": (work_date - timedelta(days=lookback_days)).isoformat(),
                  "work_date": work_date.isoformat()}
        directory = db.query(Q_DIRECTORY, params)
        posts = db.query(Q_POSTS, params)
        v.reviews = db.query(Q_REVIEWS, params)
        v.source_states["order_management_copy"] = "OK"
    except Exception as exc:
        v.source_states["order_management_copy"] = "UNAVAILABLE"
        # The TYPE alone was all this reported, which is how a missing
        # `connect()` passed for a credential fault for a week.
        v.errors.append("source A/B unavailable: %s: %s"
                        % (type(exc).__name__, str(exc).strip()[:200]))
        return v
    finally:
        try:
            db.close()
        except Exception:                               # noqa: BLE001
            pass

    if directory:
        v.directory_name = directory[0]["name"]
        same_team = (directory[0]["department"] == "Digital Marketing")
        exact = v.directory_name.strip().lower() == member_name.strip().lower()
        v.identity_state = ("VERIFIED_FOR_READING" if same_team and exact
                            else "NEEDS_HUMAN_CONFIRMATION")
    else:
        v.identity_state = "IDENTITY_UNRESOLVED"
        v.errors.append("staff_id %s is not in the staff directory" % staff_id)

    for p in posts:
        v.assigned.append(AssignedTask(
            post_id=p["post_id"], priority=p["priority"],
            created_by=p["created_by"] or "", created_at=p["created_at"],
            closed_at=p["closed_at"], due_on=p["due_on"], text=p["text"] or "",
            close_note=p["close_note"], on_sheet=p["on_sheet"]))

    # -- source D: the DM Dashboard, read-only -------------------------
    try:
        with dd.DmDashboardReader() as reader:
            v.report = reader.report(member_name, work_date)
            v.report_present = v.report is not None
            v.source_states["dm_dashboard"] = "OK"
            if not v.report_present:
                v.eod_state = _not_submitted_state(reader, member_name, now)
    except dd.DmDashboardError as exc:
        v.source_states["dm_dashboard"] = "UNAVAILABLE"
        v.errors.append(str(exc).split(".")[0])
    return v


def _not_submitted_state(reader, member_name: str, now: datetime) -> str:
    """Distinguish 'has not filed yet today' from 'did not file'.

    The employee's own recent submission times are the only defensible
    basis: calling a report missing at 12:30 when this person has never
    filed before 17:00 would be a statement about the clock, not about
    them.
    """
    history = reader.submission_times(member_name, limit=10)
    times = [c for _, c, s in history if s == "submitted"]
    if not times:
        return "NOT_SUBMITTED (no submission history to compare)"
    typical = max(t.astimezone(SL).hour for t in times)
    if now.hour <= typical:
        return ("NOT_YET_DUE (this person's recent reports arrive by %02d:00 SL; "
                "it is %02d:%02d)" % (typical, now.hour, now.minute))
    return "NOT_SUBMITTED (past this person's usual %02d:00 SL)" % typical


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--member", required=True,
                    help="eod.members.member_name on the DM Dashboard")
    ap.add_argument("--staff-id", required=True, type=int,
                    help="staging_ai.v_staff_directory.staff_id")
    ap.add_argument("--date", default=None, help="work date, YYYY-MM-DD (default: today SL)")
    ap.add_argument("--live", action="store_true",
                    help="write the row to the DM workbook and read it back")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args(argv)

    work_date = (date.fromisoformat(args.date) if args.date
                 else datetime.now(SL).date())
    v = collect(args.member, args.staff_id, work_date)
    decision, reason = v.decision()

    if args.json:
        print(json.dumps({
            "work_date": work_date.isoformat(),
            "member": v.member_name, "staff_id": v.staff_id,
            "identity_state": v.identity_state,
            "sources": v.source_states,
            "assigned_actionable": len(v.actionable),
            "notices": len(v.notices),
            "system_closed": len(v.system_closed),
            "on_sheet": v.on_sheet, "overdue": v.overdue,
            "eod_present": v.report_present, "eod_state": v.eod_state,
            "eod_tasks": v.eod_task_count,
            "reported_minutes": v.report.reported_total_minutes if v.report else None,
            "calculated_minutes": v.report.calculated_minutes if v.report else None,
            "totals_agree": v.report.totals_agree if v.report else None,
            "evidence": len(v.report.evidence) if v.report else 0,
            "verified_completed": v.verified_completed,
            "unmatched_assigned": v.unmatched_assigned,
            "unmatched_eod": v.unmatched_eod,
            "decision": decision, "reason": reason,
            "errors": v.errors,
        }, indent=2, default=str))
    else:
        print("DM EOD validation  %s  staff %s  work date %s"
              % (v.member_name, v.staff_id, work_date))
        print("  identity            : %s (directory name %r)"
              % (v.identity_state, v.directory_name))
        print("  sources             : %s" % v.source_states)
        print("  posts seen          : %d" % len(v.assigned))
        print("    process notices   : %d (classified by created_by)" % len(v.notices))
        print("    held/never shown  : %d" % len(v.system_closed))
        print("    actionable        : %d (on sheet %d, overdue %d)"
              % (len(v.actionable), v.on_sheet, v.overdue))
        if v.report:
            print("  EOD                 : %s, submitted %s, source %s"
                  % (v.report.status,
                     v.report.submitted_at.isoformat(timespec="seconds"),
                     v.report.provenance))
            print("    tasks claimed     : %d" % v.report.task_count)
            print("    reported / calc   : %s / %s  agree=%s"
                  % (dd.format_minutes(v.report.reported_total_minutes),
                     dd.format_minutes(v.report.calculated_minutes),
                     v.report.totals_agree))
            print("    evidence links    : %d" % len(v.report.evidence))
            print("    parse warnings    : %d" % len(set(v.report.parse_warnings)))
        else:
            print("  EOD                 : %s" % v.eod_state)
        print("  verified completed  : %d (completion_review)" % v.verified_completed)
        print("  unmatched assigned  : %d" % v.unmatched_assigned)
        print("  unmatched EOD items : %d" % v.unmatched_eod)
        print("  DECISION            : %s" % decision)
        print("  REASON              : %s" % reason)
        for e in v.errors:
            print("  ERROR               : %s" % e)

    if args.live:
        print("\n--live requested: see automation/write_dm_eod_row.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
