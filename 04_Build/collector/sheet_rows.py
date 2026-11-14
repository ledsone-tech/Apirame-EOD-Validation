"""
Sheet validation rows: one row per person, ready to paste into a My Work sheet.

For each person of a team this checks what their My Work entries (column A
status, J note, K proof, as stored in person_board_event) say against the
task records, using the same rules engine as the rest of the tool, and
reports a validation status with the reason.

    python -m collector.sheet_rows                    # default team
    python -m collector.sheet_rows --team 19
    python -m collector.sheet_rows --all-teams --anonymise

Statuses (never PASS: a pass needs an independent outcome check, which the
snapshot cannot run):
  NOT VERIFIED     nothing can be read for the person (no staff_id link, or no
                   sheet update on any task in scope). Not the same as zero.
  REVIEW           the entries need a human look: a DONE claim with no proof,
                   a proof link not yet checked, an unreadable column A, or a
                   blocked task.
  NOTHING TO REVIEW  updates are readable and none of the above applies.
"""

from __future__ import annotations

import argparse
import csv
import io
from pathlib import Path

from . import mcp_summary, team_config
from .team_report import anonymise, newest_snapshot

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "03_Data"

NOT_VERIFIED = "NOT VERIFIED"
REVIEW = "REVIEW"
NOTHING = "NOTHING TO REVIEW"

COLUMNS = ["Team", "Person", "Validation (col A)", "Why (col J)",
           "Evidence (col K)", "Tasks in scope", "Claimed DONE",
           "DONE with proof (unchecked)", "DONE with no proof",
           "Blocked", "Unreadable status", "Closed by system (not credited)"]


def person_verdict(e: dict) -> tuple[str, str]:
    """(status, reason) for one person, from their summary entry."""
    if e["mapping"] == "UNMAPPED":
        return NOT_VERIFIED, ("no staff_id link, so no sheet entry can be "
                              "read. Not zero work.")
    c = e["counts"]
    sysclosed = (f"{c['system_closed_excluded']} of {c['tasks_in_scope']} "
                 "tasks closed by the system, not credited")
    if not e["claim_channel_readable"]:
        return NOT_VERIFIED, (
            f"no sheet update found on any of {c['tasks_in_scope']} tasks in "
            f"scope; cannot verify. {sysclosed}.")
    parts = []
    if c["evidence_missing"]:
        parts.append(f"{c['evidence_missing']} DONE with no proof in col K")
    if c["proof_unverified"]:
        parts.append(f"{c['proof_unverified']} DONE with a proof link not "
                     "yet checked")
    if c["ambiguous"]:
        parts.append(f"{c['ambiguous']} col A values unreadable")
    if c["blocked"]:
        parts.append(f"{c['blocked']} blocked")
    # F-01: a task with no readable update for this work date, and a task the
    # employee has reported as still running, are both unresolved. Neither may
    # be silently dropped, or a person with nothing verified reads as green.
    if c["not_verified"]:
        parts.append(f"{c['not_verified']} of {c['tasks_in_scope']} tasks "
                     "have no readable update for this work date")
    if c["in_progress"]:
        parts.append(f"{c['in_progress']} still in progress")
    if parts:
        return REVIEW, "; ".join(parts) + f". {sysclosed}."
    return NOTHING, (f"updates readable; nothing unresolved: no "
                     f"DONE-without-proof, unchecked proof, unreadable, "
                     f"blocked, in-progress or unverified entries. "
                     f"{sysclosed}.")


def build_rows(summaries: list[dict], snapshot: dict) -> list[dict]:
    meta = snapshot["meta"]
    ref = (f"snapshot {meta['work_date']} {meta['captured_at_sl'][11:16]} SL; "
           "04_Build/collector/mcp_snapshot_queries.sql; rules.py")
    rows = []
    for s in summaries:
        for e in s["employees"]:
            status, why = person_verdict(e)
            c = e["counts"] or {}
            rows.append({
                "Team": s["team_name"], "Person": e["name"],
                "Validation (col A)": status, "Why (col J)": why,
                "Evidence (col K)": ref,
                "Tasks in scope": c.get("tasks_in_scope", ""),
                "Claimed DONE": c.get("claimed_completed", ""),
                "DONE with proof (unchecked)": c.get("proof_unverified", ""),
                "DONE with no proof": c.get("evidence_missing", ""),
                "Blocked": c.get("blocked", ""),
                "Unreadable status": c.get("ambiguous", ""),
                "Closed by system (not credited)":
                    c.get("system_closed_excluded", ""),
            })
    return rows


def to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def to_markdown(rows: list[dict]) -> str:
    def cell(v):
        return str(v).replace("|", "/")
    lines = ["| " + " | ".join(COLUMNS) + " |",
             "|" + "|".join("---" for _ in COLUMNS) + "|"]
    lines += ["| " + " | ".join(cell(r[c]) for c in COLUMNS) + " |"
              for r in rows]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--team", type=int, help="PH team id from config/teams.json")
    ap.add_argument("--all-teams", action="store_true")
    ap.add_argument("--snapshot", type=Path)
    ap.add_argument("--anonymise", action="store_true",
                    help="hide names, team names and staff ids")
    args = ap.parse_args()
    if args.team and args.all_teams:
        raise SystemExit("use either --team or --all-teams, not both")

    path = args.snapshot or newest_snapshot()
    snapshot = mcp_summary.load_snapshot(path)
    teams = team_config.load_teams()
    if not args.all_teams:
        team = team_config.get_team(args.team or team_config.default_team_id())
        teams = {team.team_id: team}
    summaries = mcp_summary.summarise_all(snapshot, teams)
    if args.anonymise:
        summaries = anonymise(summaries)
    rows = build_rows(summaries, snapshot)

    day = snapshot["meta"]["work_date"]
    tag = "all" if args.all_teams else f"t{next(iter(teams))}"
    suffix = "_anon" if args.anonymise else ""
    stem = DATA / f"sheet_rows_{tag}_{day}{suffix}"
    Path(f"{stem}.csv").write_text(to_csv(rows), encoding="utf-8-sig")
    Path(f"{stem}.md").write_text(to_markdown(rows), encoding="utf-8")
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["Validation (col A)"]] = counts.get(
            r["Validation (col A)"], 0) + 1
    print(f"{len(rows)} rows -> {stem}.csv / .md")
    print(", ".join(f"{k}: {v}" for k, v in sorted(counts.items())))


if __name__ == "__main__":
    main()
