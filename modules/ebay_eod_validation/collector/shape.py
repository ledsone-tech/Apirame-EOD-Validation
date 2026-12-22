"""Pure row-shaping. No network, no database - so it is testable offline.

These functions turn API payloads into workbook rows. They never invent a value:
a column with no source stays empty, and an unknown field raises rather than
silently producing a blank that looks like data.
"""
from __future__ import annotations

from collections import Counter, defaultdict

from . import field_map as fm

TASK_URL = "https://ebay-dashboard.severdigitweb.uk/management/lod-tasks?task={id}"


def listing_or_sku(task: dict) -> str:
    for key in ("source_item_id", "published_listing_id", "source_sku"):
        value = (task.get(key) or "").strip() if isinstance(task.get(key), str) else task.get(key)
        if value:
            return str(value)
    return ""


def account_marketplace(task: dict) -> str:
    # The list endpoint sends the account's NAME as `account`; `seller_account`
    # is its numeric id. Reading only `seller_account_name` - which no payload
    # carries - silently produced "Germany" where "LEDSone DE / Germany" was
    # meant, losing which of the eight accounts the task belongs to.
    parts = [task.get("account") or task.get("seller_account_name"),
             task.get("marketplace_name")]
    return " / ".join(str(p).strip() for p in parts if p and str(p).strip())


def assigned_task_row(task: dict, snapshot_at: str) -> dict:
    """One Assigned Tasks row. snapshot_at is the collector's own run time."""
    computed = {
        "@listing_or_sku": listing_or_sku(task),
        "@account_marketplace": account_marketplace(task),
        "@snapshot_at": snapshot_at,
        "@task_url": TASK_URL.format(id=task.get("id")),
    }
    return _row(fm.ASSIGNED_TASKS, task, computed)


def reconciliation_row(task: dict, morning_ids: set) -> dict:
    computed = {
        "@in_0900_snapshot": "YES" if task.get("id") in morning_ids else "NO",
        "@has_activity": "YES" if task.get("state") not in (None, "", "NOT_STARTED") else "NO",
        "@coverage": _coverage(task),
        "@evidence": _evidence(task),
        "@task_url": TASK_URL.format(id=task.get("id")),
    }
    return _row(fm.TASK_RECONCILIATION, task, computed)


def _coverage(task: dict) -> str:
    """The engine checks that a field moved, never that the instruction was satisfied."""
    if task.get("verification_outcome") == "CHANGE_DETECTED":
        return "A listing change was observed. Instruction coverage NOT checked by the engine."
    return "Not established."


def _evidence(task: dict) -> str:
    kind = task.get("task_type")
    if kind == "OPTIMIZATION":
        return "Automated before/after comparison."
    if kind == "NEW_LISTING":
        got = (task.get("published_listing_id") or "").strip()
        return "Worker-entered listing ID %s; resolve against ebay_listing." % (got or "(absent)")
    if kind == "MANUAL":
        return "No automated evidence exists. Completion note only - REVIEW."
    return "Unknown task type %r." % kind


def daily_overview_rows(tasks: list[dict], workday: str) -> list[dict]:
    """One row per employee. Counts only; every EOD column stays empty."""
    by_person: dict = defaultdict(list)
    for t in tasks:
        by_person[(t.get("assignee_id"), t.get("assignee_name"))].append(t)

    rows = []
    for (person_id, name), owned in sorted(by_person.items(), key=lambda kv: str(kv[0][1] or "")):
        types = Counter(t.get("task_type") for t in owned)
        accounts = sorted({account_marketplace(t) for t in owned if account_marketplace(t)})
        computed = {
            "@workday": workday,
            "@assignee_name": name,
            "@accounts": "; ".join(accounts),
            "@assignment_check": "",  # no approved expected-task rule exists
            "@count_total": len(owned),
            "@count_optimization": types.get("OPTIMIZATION", 0),
            "@count_new_listing": types.get("NEW_LISTING", 0),
            "@count_manual": types.get("MANUAL", 0),
            "@count_claimed_done": sum(1 for t in owned if t.get("state") in fm.CLAIMED_DONE_STATES),
            "@count_verified": sum(1 for t in owned if t.get("verification_outcome") in fm.VERIFIED_OUTCOMES),
            "@count_pending_review": sum(
                1 for t in owned
                if t.get("verification_outcome") in fm.PENDING_REVIEW
                or t.get("state") == "NO_CHANGE_REVIEW_REQUIRED"
            ),
        }
        row = _row(fm.DAILY_OVERVIEW, {"assignee_id": person_id}, computed)
        rows.append(row)
    return rows


def activity_rows(tasks: list[dict], attempts: list[dict]) -> list[dict]:
    """Task-side activity, then AILA update-log evidence. EOD columns stay empty."""
    rows = []
    for t in tasks:
        computed = {
            "@source_kind": "ALL_TASKS",
            "@activity_id": "",
            "@action": t.get("state"),
            "@fingerprints": "",
            "@source_status": "SOURCE ERROR" if t.get("verification_outcome") == "DATA_UNAVAILABLE" else "",
        }
        rows.append(_row(fm.ACTIVITY_AND_EOD, t, computed))

    by_task = {t.get("id"): t for t in tasks}
    for a in attempts:
        task = by_task.get(a.get("task_id"), {})
        computed = {
            "@source_kind": "AILA_UPDATE_LOG",
            "@activity_id": a.get("id"),
            "@action": a.get("status"),
            "@fingerprints": "%s -> %s" % (a.get("from_fingerprint") or "", a.get("content_fingerprint") or ""),
            "@source_status": a.get("error_category") or "",
        }
        merged = dict(task)
        merged.update({k: v for k, v in a.items() if v is not None})
        rows.append(_row(fm.ACTIVITY_AND_EOD, merged, computed))
    return rows


def _row(spec, source: dict, computed: dict) -> dict:
    out = {}
    for header, field, _note in spec:
        if field is fm.NO_SOURCE:
            out[header] = ""
        elif field.startswith("@"):
            if field not in computed:
                raise KeyError("no computed value for %s (%s)" % (field, header))
            out[header] = computed[field]
        else:
            out[header] = source.get(field, "")
    return out
