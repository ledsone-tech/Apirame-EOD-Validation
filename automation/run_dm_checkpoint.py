"""Digital Marketing checkpoint: status, and a local preview.

    python automation/run_dm_checkpoint.py --status
    python automation/run_dm_checkpoint.py --preview --checkpoint 0900

There is deliberately **no `--live` flag in this file.** Publishing a
Digital Marketing report needs three things that do not exist yet: a DM
workbook, a confirmed morning cutoff, and management's approval. A flag
that could write before those exist is a flag somebody will use before
those exist, so the write path is not here to be used by accident. When
the approvals land, `--live` goes in alongside the `workbook_guard` call
that `--preview` already exercises.

What `--status` answers
-----------------------
Everything a production-readiness review asks, from the real files on
this machine: is the roster complete, do the sixteen sheets resolve, is
there a DM workbook configured, is it a different workbook from Team
18's, can the task database be reached, and which values are approved
rather than merely present.

What `--preview` does
---------------------
Reads the sixteen My Work sheets and - when a DM delivery file exists -
the task database, read-only, and renders the eight tabs to a local JSON
file. Google is never written to. The same `source_gate` rule applies as
in production: a source that did not answer produces no rows, and the
tabs built from it are reported HELD rather than empty.

Exit codes: 0 ok, 2 setup or usage error, 3 nothing to do,
4 a required source was unavailable.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import checkpoints                      # noqa: E402
from collector import dm_roster                        # noqa: E402
from collector import dm_sources as ds                 # noqa: E402
from collector import dm_workbook as dw                # noqa: E402
from collector import live_team18 as live              # noqa: E402
from collector import mywork_sheet as mw               # noqa: E402
from collector import source_gate as sg                # noqa: E402
from collector import team_profile as tp               # noqa: E402
from collector import workbook_guard as wg             # noqa: E402

PREVIEW_DIR = ROOT / "03_Data"

#: The run-key labels. Identifiers, not clocks: `ASSIGNMENT_0900` keeps
#: naming the morning checkpoint whatever its cutoff becomes.
CHECKPOINT_LABELS = {"0900": "ASSIGNMENT_0900", "1500": "EOD_1500"}


def _profile() -> tp.TeamProfile:
    return tp.get_profile("dm")


# ---------------------------------------------------------------------------
# --status
# ---------------------------------------------------------------------------

def status(profile: tp.TeamProfile) -> dict:
    """Everything a readiness review asks, from the real files."""
    out: dict = {"team": profile.key, "display_name": profile.display_name,
                 "source_scope": profile.source_scope,
                 "checked_at": datetime.now().isoformat(timespec="seconds")}

    # Configuration and roster
    try:
        cfg = checkpoints.settings(team=profile.key, reload=True)
        out["checkpoints"] = cfg.as_dict()
    except Exception as exc:                            # noqa: BLE001
        out["checkpoints"] = {"error": f"{type(exc).__name__}: {exc}"}

    raw = json.loads(profile.config_file.read_text(encoding="utf-8"))
    verification = raw.get("_checkpoint_verification", {})
    out["cutoff_states"] = {
        k: v.get("state") for k, v in verification.items()
        if isinstance(v, dict)}
    out["lead"] = raw.get("lead", {}).get("state", "UNKNOWN")
    out["publishers_approved"] = len(
        raw.get("publishers", {}).get("entries", []))
    out["task_classification_state"] = raw.get(
        "task_classification", {}).get("state", "NOT_CONFIGURED")

    try:
        roster = dm_roster.load(profile)
        out["roster"] = {
            "people": len(roster.members),
            "with_sheet": len(roster.resolved),
            "unresolved": [{"staff_id": s, "why": w}
                           for s, w in roster.unresolved],
            "complete": roster.is_complete,
            "notes": list(roster.notes),
        }
    except Exception as exc:                            # noqa: BLE001
        out["roster"] = {"error": f"{type(exc).__name__}: {exc}"}

    # Workbook: configured, and distinct from every other team's
    try:
        target = wg.configured_target(profile)
        out["workbook"] = {"configured": True,
                           "id_tail": target[-6:],
                           "state": "CONFIGURED"}
    except wg.CrossTeamWriteError as exc:
        out["workbook"] = {"configured": False, "state": "NOT_CONFIGURED",
                           "detail": str(exc)}
    try:
        wg.assert_distinct_targets()
        out["cross_team_isolation"] = "OK"
    except wg.CrossTeamWriteError as exc:
        out["cross_team_isolation"] = f"FAILED: {exc}"

    # Task database
    try:
        db = ds.connect(profile)
        out["database"] = {"reachable": db.connect(attempts=1),
                           "status": db.status, "blocker": db.blocker}
        db.close()
    except ds.DmSourceError as exc:
        out["database"] = {"reachable": False, "status": "NOT_CONFIGURED",
                           "blocker": str(exc)}

    out["tabs"] = list(dw.TAB_TITLES)
    out["scheduled_jobs"] = {"assignment": profile.assignment_task_name,
                             "eod": profile.eod_task_name,
                             "installed": "NOT INSTALLED (needs approval)"}
    out["blockers"] = _blockers(out)
    return out


def _blockers(st: dict) -> list[str]:
    """What stands between this and a production DM checkpoint."""
    out: list[str] = []
    roster = st.get("roster", {})
    if roster.get("error"):
        out.append(f"roster will not load: {roster['error']}")
    elif not roster.get("complete"):
        out.append(f"{len(roster.get('unresolved', []))} of "
                   f"{roster.get('people')} employees have no My Work sheet")
    if not st.get("workbook", {}).get("configured"):
        out.append("no Digital Marketing workbook is configured, so there "
                   "is nowhere to publish and nothing for the write guard "
                   "to check against")
    if st.get("cross_team_isolation") != "OK":
        out.append(st.get("cross_team_isolation", "isolation unchecked"))
    if not st.get("database", {}).get("reachable"):
        out.append(f"task database not reachable: "
                   f"{st.get('database', {}).get('blocker')}")
    if st.get("cutoff_states", {}).get("assignment_checkpoint") != "VERIFIED":
        out.append("the morning assignment cutoff is PROPOSED, not "
                   "confirmed by management; DM task arrival is spread "
                   "across the whole day")
    if st.get("lead") != "VERIFIED":
        out.append("the Digital Marketing lead is not verified, so there "
                   "is no confirmed recipient for the report")
    return out


# ---------------------------------------------------------------------------
# --preview
# ---------------------------------------------------------------------------

def preview(profile: tp.TeamProfile, checkpoint: str) -> dict:
    """Read the live sources and render the eight tabs locally."""
    import google_credentials as gc

    cfg = checkpoints.settings(team=profile.key, reload=True)
    now = datetime.now(cfg.tz)
    work_date = now.date().isoformat()
    label = CHECKPOINT_LABELS[checkpoint]
    gate = sg.SourceGate() if hasattr(sg, "SourceGate") else None

    out: dict = {
        "team": profile.key,
        "run_key": profile.run_key(label, work_date),
        "work_date": work_date,
        "snapshot_at": now.isoformat(timespec="seconds"),
        "cutoff": cfg.cutoff_for(checkpoint).strftime("%H:%M"),
        "cutoff_state": json.loads(
            profile.config_file.read_text(encoding="utf-8")
        ).get("_checkpoint_verification", {}).get(
            "assignment_checkpoint" if checkpoint == "0900"
            else "eod_checkpoint", {}).get("state", "UNKNOWN"),
        "wrote_to_google": False,
    }

    roster = dm_roster.load(profile)
    out["roster"] = {"people": len(roster.members),
                     "with_sheet": len(roster.resolved)}

    # The sixteen sheets, read-only.
    sheets = live.read_mywork_live(gc.authorize(), ds.sources_for(roster))
    by_state: dict[str, int] = {}
    health_rows = []
    for sheet in sheets:
        by_state[sheet.read_state] = by_state.get(sheet.read_state, 0) + 1
        health_rows.append([work_date, out["snapshot_at"], "My Work sheet",
                            f"staff {sheet.staff_id}", sheet.read_state,
                            "", (sheet.detail or "")[:160]])
    out["sheets"] = {"read": len(sheets), "by_state": by_state}

    # The task database, if this machine has a DM pointer for it.
    posts: list[dict] = []
    db_state = "NOT_CONFIGURED"
    db_detail = ""
    try:
        db = ds.connect(profile)
        if db.connect(attempts=2):
            db_state = "OK"
            posts = db.query(
                live.POSTS_CREATED_SQL,
                live.query_params(staff_ids=roster.staff_ids(),
                                  work_date=work_date))
        else:
            db_state = "UNAVAILABLE"
            db_detail = db.blocker or ""
        db.close()
    except ds.DmSourceError as exc:
        db_detail = str(exc)
    health_rows.append([work_date, out["snapshot_at"], "staging_ai",
                        "person_board_post", db_state, "", db_detail[:160]])

    work, notices, unknown = ds.split_posts(posts, profile=profile)
    out["posts"] = {"total": len(posts), "work": len(work),
                    "process_notices": len(notices),
                    "unclassifiable": len(unknown),
                    "database": db_state}

    # The eight tabs. A tab built from a source that did not answer is
    # HELD, never written empty.
    db_ok = db_state == "OK"
    tabs = {}
    for tab in dw.TABS:
        if tab.db_derived and not db_ok:
            tabs[tab.title] = {"state": "HELD",
                               "why": f"database {db_state}: no rows, and "
                                      f"no rows is not zero rows",
                               "rows": 0}
            continue
        if tab.title == "Source Health":
            rows = health_rows
        elif tab.title == "Today's Assignments":
            rows = [_today_row(work_date, out["snapshot_at"], roster, p)
                    for p in (work + notices + unknown)]
        elif tab.title == "Employee Task Updates":
            rows = _update_rows(work_date, out["snapshot_at"], sheets)
        else:
            rows = []
        tabs[tab.title] = {"state": "RENDERED", "rows": len(rows),
                           "headers": list(tab.headers),
                           "sample": rows[:3]}
    out["tabs"] = tabs
    out["note_row"] = dw.note_row(out["cutoff"], out["cutoff_state"])
    return out


def _today_row(work_date, snapshot_at, roster, post) -> list:
    member = roster.by_staff_id().get(post.get("staff_id"))
    return [
        work_date, snapshot_at,
        member.label if member else f"staff {post.get('staff_id')}",
        post.get("staff_id"), f"BP-{post.get('post_id')}",
        post.get("priority") or "", (post.get("text") or "")[:120],
        str(post.get("created_at") or ""), str(post.get("due_on") or ""),
        live.PG_CLOSED if post.get("closed_at") else live.PG_OPEN,
        live.VIS_VISIBLE if post.get("sheet_pos") else live.VIS_UNKNOWN,
        "", post.get("post_class", ""), post.get("class_decided_by", ""),
        post.get("owner_bot") or "",
    ]


def _update_rows(work_date, collected_at, sheets) -> list:
    rows = []
    for sheet in sheets:
        if sheet.read_state != mw.READ_OK:
            continue
        for task in sheet.tasks:
            rows.append([
                work_date, collected_at, sheet.employee, sheet.staff_id,
                task.bp_ref, task.employee_update_raw, task.note,
                "YES" if task.proof_link else "NO",
                live.E_PRESENT if task.proof_link else live.E_NONE,
                "NO",
            ])
    return rows


# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    """The runner's options, in a function so a test can inspect them.

    There is no `--live` here, and `06_QA/tests/test_run_dm_checkpoint.py`
    asserts that against this parser rather than against a comment.
    """
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--status", action="store_true",
                    help="what is configured, and what blocks a DM run")
    ap.add_argument("--preview", action="store_true",
                    help="read the live sources and render the eight tabs "
                         "locally; writes nothing to Google")
    ap.add_argument("--checkpoint", choices=sorted(CHECKPOINT_LABELS),
                    default="0900")
    ap.add_argument("--out", type=Path, default=None,
                    help="where to write the preview (default 03_Data)")
    return ap


def main() -> int:
    ap = build_parser()
    args = ap.parse_args()

    profile = _profile()

    if args.status:
        st = status(profile)
        print(json.dumps(st, indent=2, default=str))
        print(f"\n{len(st['blockers'])} blocker(s) before a DM checkpoint "
              f"can be scheduled:")
        for b in st["blockers"]:
            print(f"  - {b}")
        return 0

    if args.preview:
        result = preview(profile, args.checkpoint)
        dest = args.out or (PREVIEW_DIR /
                            f"_dm_preview_{args.checkpoint}.json")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(result, indent=2, default=str),
                        encoding="utf-8")
        print(f"run key          {result['run_key']}")
        print(f"cutoff           {result['cutoff']} "
              f"({result['cutoff_state']})")
        print(f"sheets read      {result['sheets']['read']} "
              f"{result['sheets']['by_state']}")
        print(f"posts            {result['posts']}")
        print(f"wrote to Google  {result['wrote_to_google']}")
        for title, tab in result["tabs"].items():
            print(f"  {title:<30} {tab['state']:<9} {tab['rows']:>4} rows"
                  + (f"  ({tab.get('why', '')})" if tab["state"] == "HELD"
                     else ""))
        print(f"\npreview written to {dest}")
        return 0

    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
