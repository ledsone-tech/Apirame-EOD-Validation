"""
Per-team summary from an MCP snapshot (grouped, read-only query results).

The full collector (extract.py) needs a direct database connection. When only
the read-only MCP bridge is available, a snapshot file holds the same tasks
grouped by what the rules engine reads (closure note, closure flags, the
latest own column-A value, proof present) with a task count per group. Each
group goes through the real rules in rules.py, once, and its verdict is
counted `n` times - so the verdicts are the engine's, not a re-implementation.

What a snapshot cannot do (stated on the report): listing outcome checks and
EOD timeliness need row-level data and are not computed.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from . import rules

#: closure classes appended as text so the rules read the same note they
#: would read from the full close_note (the snapshot truncates it to 40 chars).
_FLAG_TEXT = (("link", " https://"), ("withdrawn", " WITHDRAWN"),
              ("rejected", " REJECTED BY LEAD"),
              ("approved", " LEAD_DECIDED APPROVED"))

_FIELDS = ("staff_id", "note", "link", "withdrawn", "rejected", "approved",
           "closed", "closed_today", "mirror", "assigned", "has_event",
           "progress", "has_proof", "n")


def load_snapshot(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def parse_groups(snapshot: dict) -> list[dict]:
    """Decode the pipe-delimited group lines.

    `closed_today` is NULL (and so dropped by the query) for a task that is
    still open; such a line has 13 fields and the value is 0. Anything else
    is refused rather than guessed.
    """
    groups = []
    for line in snapshot["groups"]:
        parts = line.split("|")
        if len(parts) == 13:
            if parts[6] != "0":
                raise ValueError(f"13-field group that is not open: {line!r}")
            parts.insert(7, "0")
        if len(parts) != len(_FIELDS):
            raise ValueError(f"malformed group line: {line!r}")
        g = dict(zip(_FIELDS, parts))
        for key in ("staff_id", "link", "withdrawn", "rejected", "approved",
                    "closed", "closed_today", "mirror", "assigned",
                    "has_event", "has_proof", "n"):
            g[key] = int(g[key])
        groups.append(g)
    return groups


def judge_group(g: dict) -> dict:
    """Run the real rules engine on one group of identical tasks."""
    note = g["note"]
    for flag, text in _FLAG_TEXT:
        if g[flag]:
            note += text
    closure = rules.classify_closure(note, True if g["closed"] else None)
    claim = rules.normalise_claim(g["progress"] if g["progress"].strip()
                                  else None)
    verdict = rules.classify_task(
        claim=claim["claim"], proof="proof" if g["has_proof"] else None,
        closure_class=closure["closure_class"],
        outcome_state=rules.OUTCOME_UNAVAILABLE,
        claim_channel_readable=bool(g["has_event"]))
    return {"closure": closure["closure_class"], "claim": claim["claim"],
            "validation": verdict["validation"],
            "verified": verdict["counts_as_verified_completion"]}


def summarise_staff(groups: list[dict]) -> dict:
    """Counts for one person, shaped like extract.py's per-employee counts."""
    c: Counter = Counter()
    breakdown: Counter = Counter()
    channel = False
    for g in groups:
        j = judge_group(g)
        n = g["n"]
        if g["mirror"]:
            c["lead_mirror_tasks"] += n
            continue
        c["tasks_in_scope"] += n
        channel = channel or bool(g["has_event"])
        breakdown[j["validation"]] += n
        if g["assigned"]:
            c["assigned_today"] += n
        if not g["assigned"] and not g["closed"]:
            c["carried_forward_open"] += n
        if g["closed_today"]:
            c["closed_today"] += n
        if j["claim"] == rules.CLAIM_DONE:
            c["claimed_completed"] += n
        if j["verified"]:
            c["verified_completed"] += n
        if j["closure"] in rules.EXCLUDED_FROM_ACHIEVEMENT:
            c["system_closed_excluded"] += n
        v = j["validation"]
        for key, val in (("in_progress", rules.V_IN_PROGRESS),
                         ("blocked", rules.V_BLOCKED),
                         ("evidence_missing", rules.V_COMPLETED_NO_EVIDENCE),
                         ("proof_unverified",
                          rules.V_COMPLETED_PROOF_UNVERIFIED),
                         ("ambiguous", rules.V_AMBIGUOUS),
                         ("not_verified", rules.V_NOT_VERIFIED)):
            if v == val:
                c[key] += n
    keys = ("tasks_in_scope", "assigned_today", "lead_mirror_tasks",
            "carried_forward_open", "closed_today", "claimed_completed",
            "verified_completed", "system_closed_excluded", "in_progress",
            "blocked", "evidence_missing", "proof_unverified", "ambiguous",
            "not_verified")
    return {"counts": {k: c[k] for k in keys},
            "validation_breakdown": dict(breakdown),
            "claim_channel_readable": channel}


def summarise_team(snapshot: dict, team, groups: list[dict]) -> dict:
    """One team's report, with every member listed (mapped or not)."""
    bridge = {b["uid"]: b for b in snapshot["bridge"]}
    by_staff: dict[int, list[dict]] = {}
    for g in groups:
        by_staff.setdefault(g["staff_id"], []).append(g)

    employees = []
    for m in team.members:
        b = bridge.get(m.staff_user_id)
        base = {"name": m.name, "is_lead": m.is_lead,
                "staff_user_id": m.staff_user_id}
        if b is None:
            employees.append({
                **base, "staff_id": None, "mapping": "UNMAPPED",
                "match_basis": None, "event_rows": None,
                "claim_channel_readable": False, "counts": None,
                "validation_breakdown": {},
                "note": ("no staff_id bridge row in "
                         "staging_ai.ph_holder_staff_map - nothing can be "
                         "read for this person, which is not the same as "
                         "zero work"),
                "score": rules.employee_score({})["display"]})
            continue
        s = summarise_staff(by_staff.get(b["staff_id"], []))
        employees.append({
            **base, "staff_id": b["staff_id"],
            "mapping": "DERIVED_NOT_CONFIRMED" if not b["confirmed"]
            else "CONFIRMED",
            "match_basis": b["match_basis"], "event_rows": b["event_rows"],
            **s, "note": None,
            "score": rules.employee_score(s["counts"])["display"]})

    total: Counter = Counter()
    breakdown: Counter = Counter()
    for e in employees:
        if e["counts"]:
            total.update(e["counts"])
            breakdown.update(e["validation_breakdown"])
    return {
        "team_id": team.team_id, "team_name": team.name,
        "lead": team.lead.name, "members": len(team.members),
        "mapped": sum(1 for e in employees if e["staff_id"] is not None),
        "claim_channels_readable": sum(
            1 for e in employees if e["claim_channel_readable"]),
        "totals": dict(total), "validation_breakdown": dict(breakdown),
        "employees": employees,
    }


def summarise_all(snapshot: dict, teams: dict) -> list[dict]:
    groups = parse_groups(snapshot)
    return [summarise_team(snapshot, t, groups) for t in teams.values()]
