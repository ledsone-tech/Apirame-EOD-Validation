"""Task-wise EOD evidence, built from the All Tasks "View" panel.

The View button on /management/lod-tasks calls GET /lod/tasks/{id}. That payload is
the richest task-wise evidence the Dashboard exposes: the before/after diff, the
verification timeline, the checklist, the baseline provenance and the task's
exceptions. This module fetches it read-only and evaluates four SEPARATE dimensions.

Nothing here invents evidence. A field the source does not provide is reported as
absent, never filled.

  python -m collector.evidence snapshots/2026-12-03/0900.json
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

from .api_client import ApiError, DashboardClient, load_credentials

# --- dimension A: work state ------------------------------------------------------------------
TERMINAL = ("COMPLETED", "LISTED", "CANCELLED", "SKIPPED")
CLAIMED_DONE = ("WORK_SUBMITTED", "COMPLETED", "LISTED")

# --- dimension B: evidence state --------------------------------------------------------------
VERIFIED = "VERIFIED"
MISSING = "MISSING"
INSUFFICIENT = "INSUFFICIENT"
NOT_AUTO = "NOT_AUTOMATICALLY_VERIFIABLE"
REVIEW = "REVIEW"
PENDING = "PENDING"
NOT_ASSESSED = "NOT_ASSESSED"

# --- instruction coverage ---------------------------------------------------------------------
#: Words a person might write in an instruction -> the snapshot field they mean.
#: Longest phrases first so "item specifics" is not eaten by "item".
INSTRUCTION_FIELDS: list[tuple[str, str]] = [
    (r"item\s*specific|specifics|attribute", "item_specifics"),
    (r"description|desc\b", "description_text"),
    (r"image|photo|picture|pic\b", "images"),
    (r"sub\s*title|subtitle", "subtitle"),
    (r"categor", "category"),
    (r"\btitle", "title"),
    (r"price|pricing", "price"),
    (r"ship", "shipping"),
    (r"return", "returns"),
    (r"promotion|promo\b", "promotion"),
    (r"quantity|stock", "quantity_available"),
]
CHANGED_STATES = ("changed", "added", "removed")


def requested_fields(instruction: str) -> list[str]:
    text = (instruction or "").lower()
    if not text.strip():
        return []
    found = []
    for pattern, field in INSTRUCTION_FIELDS:
        if re.search(pattern, text) and field not in found:
            found.append(field)
    return found


def changed_fields(diff: dict) -> list[str]:
    if not diff or not diff.get("available"):
        return []
    return [
        f.get("field")
        for f in diff.get("fields") or []
        if str(f.get("state", "")).lower() in CHANGED_STATES and f.get("is_configuration")
    ]


def coverage(instruction: str, diff: dict) -> tuple[str, str]:
    """Compare what was ASKED FOR with what actually MOVED.

    Heuristic text matching, used only to route a task to REVIEW - never to fail
    anybody. 'Text similarity alone must not be treated as proof of work' cuts both
    ways: it is evidence of a question, not of an answer.
    """
    asked = requested_fields(instruction)
    moved = changed_fields(diff)

    if not (instruction or "").strip():
        return "NO_INSTRUCTION", "No instruction was recorded on the task."
    if not asked:
        return "NOT_PARSEABLE", "Instruction %r names no listing field this check understands." % instruction
    if not diff or not diff.get("available"):
        return "NO_DIFF", "No before/after comparison is available for this task."
    if not diff.get("comparable", True):
        return "NOT_COMPARABLE", diff.get("note") or "The before/after pair could not be compared."

    hit = [f for f in asked if f in moved]
    miss = [f for f in asked if f not in moved]
    extra = [f for f in moved if f not in asked]

    detail = "asked: %s | changed: %s" % (", ".join(asked) or "-", ", ".join(moved) or "none")
    if extra:
        detail += " | also changed: %s" % ", ".join(extra)

    if not miss:
        return "MATCH", detail
    if hit:
        return "PARTIAL", "not changed: %s. %s" % (", ".join(miss), detail)
    return "MISMATCH", "none of the requested fields changed (%s). %s" % (", ".join(miss), detail)


# --- the evaluation ----------------------------------------------------------------------------

def evaluate(detail: dict) -> dict:
    """Four separate dimensions, never inferred from one another."""
    task = detail.get("task") or {}
    diff = detail.get("diff") or {}
    ver = detail.get("verification") or {}
    kind = task.get("task_type")
    state = task.get("state")

    # A - work state, straight from the source
    work_state = state

    # B - evidence state
    outcome = task.get("verification_outcome")
    if outcome == "DATA_UNAVAILABLE":
        evidence, why = REVIEW, "Verification could not read the listing. Our outage, not the worker's inactivity."
    elif kind == "MANUAL":
        evidence, why = NOT_AUTO, "Manual/Other work has no automated evidence; the completion note is the only record."
    elif kind == "NEW_LISTING":
        pid = (task.get("published_listing_id") or "").strip()
        if state == "LISTED" and pid:
            evidence, why = NOT_AUTO, "Listing id %s was entered by the worker; no automated creation evidence exists." % pid
        elif state == "LISTED":
            evidence, why = MISSING, "Marked LISTED with no published listing id."
        else:
            evidence, why = NOT_ASSESSED, "Not finished yet."
    elif state not in TERMINAL and state != "WORK_SUBMITTED":
        evidence, why = NOT_ASSESSED, "Not finished yet."
    elif ver.get("awaiting"):
        evidence, why = PENDING, "Submitted; the marketplace has not yet been observed to agree."
    elif outcome == "CHANGE_DETECTED" and diff.get("available"):
        evidence, why = VERIFIED, "%d material change(s) observed in the before/after pair." % (diff.get("material_changes") or 0)
    elif outcome in ("NO_CHANGE", "REOPENED") or state == "NO_CHANGE_REVIEW_REQUIRED":
        evidence, why = INSUFFICIENT, "No material change was observed."
    elif outcome == "ADMIN_APPROVED":
        evidence, why = REVIEW, "Passed by administrator decision, not by observation."
    elif not diff.get("available"):
        evidence, why = MISSING, diff.get("reason") or "No before/after comparison exists."
    else:
        evidence, why = REVIEW, "Verification outcome %r needs a human reading." % outcome

    # C - deadline state, the Dashboard's OWN verdict. Never recomputed.
    deadline_state = task.get("deadline_outcome") or "UNKNOWN"

    # D - instruction coverage
    cov, cov_detail = coverage(task.get("instruction") or "", diff)

    # E - PROVISIONAL QA. No approved criteria exist, so no FAIL is ever emitted.
    qa, qa_reason = _provisional_qa(work_state, evidence, deadline_state, cov, cov_detail, kind)

    return {
        "work_state": work_state,
        "evidence_state": evidence,
        "evidence_reason": why,
        "deadline_state": deadline_state,
        "coverage": cov,
        "coverage_detail": cov_detail,
        "qa_provisional": qa,
        "qa_reason": qa_reason,
        "requested_fields": requested_fields(task.get("instruction") or ""),
        "changed_fields": changed_fields(diff),
        "material_changes": diff.get("material_changes"),
        "business_state_changes": diff.get("business_state_changes"),
        "diff_available": bool(diff.get("available")),
        "diff_comparable": diff.get("comparable"),
        "before_provenance": diff.get("before_provenance"),
        "after_provenance": diff.get("after_provenance"),
        "verification_checks": ver.get("checks"),
        "verification_observations": ver.get("observations"),
        "verification_window_hours": ver.get("window_hours"),
        "not_verifiable_fields": ver.get("not_verifiable_fields"),
        "baseline_captured_at": (detail.get("baseline") or {}).get("captured_at"),
        "checklist_ready": (detail.get("checklist") or {}).get("ready"),
        "checklist_missing": (detail.get("checklist") or {}).get("missing"),
        "exception_count": len(detail.get("exceptions") or []),
        "listing_stage": (detail.get("listing") or {}).get("stage_label"),
        "pre_work_change": bool((detail.get("pre_work_change") or {}).get("changed")),
    }


def _provisional_qa(work_state, evidence, deadline_state, cov, cov_detail, kind):
    """PROVISIONAL ONLY. No approved QA criteria exist, so FAIL is never emitted."""
    if work_state not in CLAIMED_DONE:
        if deadline_state == "OVERDUE_NO_REASON":
            return REVIEW, "Past its deadline, not finished, and no reason was filed."
        return NOT_ASSESSED, "Work is not finished; nothing to assess yet."
    if evidence == REVIEW:
        return REVIEW, "Evidence needs a human reading."
    if evidence in (MISSING, INSUFFICIENT):
        return REVIEW, "Evidence is %s." % evidence.lower()
    if evidence == PENDING:
        return NOT_ASSESSED, "Awaiting verification."
    if evidence == NOT_AUTO:
        return REVIEW, "No automated evidence exists for %s work." % kind
    if cov == "MISMATCH":
        return REVIEW, "A change was verified, but not in the requested field(s). " + cov_detail
    if cov == "PARTIAL":
        return REVIEW, "Only some requested fields changed. " + cov_detail
    if cov in ("NO_INSTRUCTION", "NOT_PARSEABLE"):
        return REVIEW, "Cannot compare requested work with actual: " + cov_detail
    if cov == "MATCH" and deadline_state in ("ON_TIME", "EXCEPTION_APPROVED"):
        return "PASS", "Requested fields changed, verified, and within the task's own deadline."
    if cov == "MATCH":
        return REVIEW, "Requested fields changed and verified, but deadline state is %s." % deadline_state
    return REVIEW, "Unclassified; review by hand."


# --- collection --------------------------------------------------------------------------------

def collect(snapshot_path: str, pause: float = 0.25, *,
            only: "set[int] | None" = None, out_name: str = "details.json") -> int:
    """Fetch the View payload for a snapshot's tasks and evaluate each one.

    `only` restricts the fetch to those task ids - the evening pass asks for the
    frozen baseline ids and nothing else, which is both what the requirement
    says and a quarter of the API calls.

    `out_name` keeps the evening's evidence in its own file. The morning's
    details.json is a snapshot of what the board looked like then and is never
    overwritten by a later pass.
    """
    snap = json.loads(Path(snapshot_path).read_text(encoding="utf-8"))
    tasks = snap["tasks"]
    if only is not None:
        wanted = {int(i) for i in only}
        tasks = [t for t in tasks if int(t["id"]) in wanted]
        missing = sorted(wanted - {int(t["id"]) for t in tasks})
        if missing:
            print("note: %d baseline task(s) absent from this board: %s"
                  % (len(missing), ", ".join(str(m) for m in missing)))
    print("snapshot %s  %s  %d tasks" % (snap["workday"], snap["checkpoint"], len(tasks)))

    client = DashboardClient()
    me = client.login(load_credentials())
    if me.get("role") not in ("ADMIN", "SUPERADMIN"):
        print("BLOCKED: need Admin or Super Admin; this account is %s" % me.get("role"), file=sys.stderr)
        return 2
    print("authenticated as role=%s" % me.get("role"))

    details, failures = {}, []
    for i, t in enumerate(tasks, 1):
        tid = t["id"]
        try:
            details[str(tid)] = client.task_detail(tid)
        except ApiError as exc:
            failures.append({"task_id": tid, "status": exc.status, "request_id": exc.request_id})
            print("  task %s FAILED: %s" % (tid, exc), file=sys.stderr)
        if i % 10 == 0:
            print("  %d/%d" % (i, len(tasks)))
        time.sleep(pause)
    client.logout()

    evaluations = {tid: evaluate(d) for tid, d in details.items()}

    out = Path(snapshot_path).parent / out_name
    payload = {
        "source_snapshot": str(Path(snapshot_path).name),
        "workday": snap["workday"],
        "checkpoint": snap["checkpoint"],
        "source_captured_at_colombo": snap["captured_at_colombo"],
        "details_captured_at_colombo": _now(),
        "endpoint": "GET /api/v1/lod/tasks/{id}  (the All Tasks View button)",
        "requested": len(tasks),
        "retrieved": len(details),
        "failures": failures,
        "details": details,
        "evaluations": evaluations,
        "eod_submissions": None,
        "eod_note": "The Dashboard records no daily EOD submission. Task-wise evidence only.",
    }
    out.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print("wrote %s  (%d of %d retrieved)" % (out, len(details), len(tasks)))
    return 0


def _now() -> str:
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Asia/Colombo")).isoformat()


if __name__ == "__main__":
    raise SystemExit(collect(sys.argv[1]))
