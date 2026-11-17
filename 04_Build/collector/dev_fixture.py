"""
A synthetic Team 18 dataset, for development and tests.

Entirely invented. No row here comes from the production database, no real
task text is reproduced, and the five names are the pilot roster labels that
already sit in `config/team18_pilot.json`. It exists so the queue, the two
checkpoints, the escalation engine and the sheet builder can be exercised
end to end without touching anything live.

The fixture is built to contain, on purpose, one example of every case the
QA acceptance tests ask about (requirements section 11):

  T02  a task assigned to somebody outside the team
  T03  a task missing deliverable and acceptance criteria
  T04  two tasks at the same priority with different deadlines
  T05  a member with no task at all, and a member with a no-task declaration
  T06  a member with tasks and no update
  T07  a PARTIAL with a reason and a BLOCKED with a reason
  T08  a DONE claim with no proof, and one with an unchecked proof link
  T09  a system-closed task
  T12  a duplicate BP reference
  T14  a member whose feed is LOADING
  T15  two updates written against the same version

Use `build()` for the whole set, or the individual builders in a test that
needs one shape.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import feed_health as fh
from . import task_queue as tq

SL = ZoneInfo("Asia/Colombo")

#: Roster of the pilot, mirroring config/team18_pilot.json.
UTHARSIKA = 136
ARUDCHELVI = 85
ABINAYA = 122
JATHISHA = 325
YATHUSHAN = 356
OUTSIDER = 999

WORK_DATE = "2026-11-16"


def _dt(day: str, hhmm: str) -> str:
    h, m = hhmm.split(":")
    return datetime(*(int(x) for x in day.split("-")), int(h), int(m),
                    tzinfo=SL).isoformat()


def task(post_id: int, staff_id: int, *, status=tq.ASSIGNED,
         priority="P2", title="Check the listing images are present",
         deliverable="A note on each SKU stating whether images are present",
         acceptance="Every SKU in the list has a yes or no recorded",
         due="17:00", assigned="08:30", day=WORK_DATE,
         evidence=None, note="", last_update=None, version=1,
         created_by_staff_id=UTHARSIKA, **over) -> dict:
    """One queue task. Every field can be overridden."""
    t = {
        "external_bp_ref": f"BP-{post_id}",
        "post_id": post_id,
        "assignee_staff_id": staff_id,
        "created_by_staff_id": created_by_staff_id,
        "task_title": title,
        "task_description": "Work through the list and record the outcome.",
        "deliverable": deliverable,
        "acceptance_criteria": acceptance,
        "priority_code": priority,
        "priority_rank": {"P0": 0, "P1": 1, "P2": 2, "P3": 3}.get(priority),
        "due_at": _dt(day, due) if due else None,
        "assigned_at": _dt(day, assigned) if assigned else None,
        "current_status": status,
        "evidence_url": evidence,
        "last_note": note,
        "last_update_at": _dt(day, last_update) if last_update else None,
        "version": version,
    }
    t.update(over)
    return t


def tasks(day: str = WORK_DATE) -> list[dict]:
    """The full synthetic queue."""
    return [
        # --- Utharsika: a clean P0, and a P1 claimed with unchecked proof ---
        task(9001, UTHARSIKA, priority="P0", due="11:00", day=day,
             status=tq.VERIFIED_COMPLETED, last_update="10:40",
             evidence="https://example.invalid/proof/9001",
             title="Confirm the morning assignment list is published"),
        task(9002, UTHARSIKA, priority="P1", due="16:00", day=day,
             status=tq.DONE_CLAIMED, last_update="14:10",
             evidence="https://example.invalid/proof/9002",
             title="Review the overdue queue for the team"),

        # --- Arudchelvi: T04 tie-break, same priority, different deadlines --
        task(9003, ARUDCHELVI, priority="P2", due="12:00", day=day,
             status=tq.IN_PROGRESS, last_update="11:00",
             title="Update the first batch of listing titles"),
        task(9004, ARUDCHELVI, priority="P2", due="16:30", day=day,
             status=tq.PARTIAL, last_update="14:30",
             note="Half the batch is done; the rest needs new photographs.",
             title="Update the second batch of listing titles"),
        # T08: a DONE claim with no proof at all.
        task(9005, ARUDCHELVI, priority="P3", due="17:00", day=day,
             status=tq.DONE_CLAIMED, last_update="14:50", evidence=None,
             title="Tidy the spreadsheet of completed SKUs"),

        # --- Abinaya: has tasks, but her feed is down (T14) -----------------
        task(9006, ABINAYA, priority="P1", due="15:00", day=day,
             status=tq.ASSIGNED, title="Re-check the flagged SKU list"),
        task(9007, ABINAYA, priority="P2", due="17:00", day=day,
             status=tq.ASSIGNED, title="Record the supplier responses"),

        # --- Jathisha: T03 unstructured, T07 blocked, T09 system closed -----
        task(9008, JATHISHA, priority="P2", due="16:00", day=day,
             deliverable="", acceptance="",
             title="Look at the returns", status=tq.ASSIGNED),
        task(9009, JATHISHA, priority="P1", due="13:00", day=day,
             status=tq.BLOCKED, last_update="12:15",
             note="Waiting for the supplier to send the replacement codes.",
             title="Replace the discontinued SKU codes"),
        task(9010, JATHISHA, priority="P3", due="17:00", day=day,
             status=tq.SYSTEM_CLOSED, last_update="09:05",
             title="Duplicate of an earlier task, closed automatically"),

        # --- Yathushan: T06 no update at all on an open task ----------------
        task(9011, YATHUSHAN, priority="P1", due="15:00", day=day,
             status=tq.ASSIGNED,
             title="Complete the weekly stock reconciliation"),
        # An overdue carried-forward task from an earlier day.
        task(9012, YATHUSHAN, priority="P0", due="17:00", day="2026-11-12",
             assigned="09:00", status=tq.IN_PROGRESS, last_update=None,
             title="Clear the critical pricing backlog"),
    ]


def duplicate_ref_tasks(day: str = WORK_DATE) -> list[dict]:
    """T12: the same BP reference twice, which must be reported."""
    return [task(9020, ARUDCHELVI, day=day),
            task(9020, ARUDCHELVI, day=day, title="A second row, same ref")]


def outsider_task(day: str = WORK_DATE) -> dict:
    """T02: an assignee who is not on the team."""
    return task(9030, OUTSIDER, day=day)


def no_task_declaration(staff_id: int = JATHISHA, *,
                        by: int = UTHARSIKA) -> dict:
    """T05: an explicit no-task declaration, needing an authorised publisher."""
    return {"declared_by_staff_id": by,
            "reason": "on approved leave for the day"}


def tasks_by_staff(day: str = WORK_DATE) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {}
    for t in tasks(day):
        out.setdefault(t["assignee_staff_id"], []).append(t)
    return out


def feed_rows(day: str = WORK_DATE, *, as_of: str = "09:00") -> list[dict]:
    """Monitor rows: three healthy, one LOADING, one stale-but-OK.

    The live monitor re-reads every few minutes, so a healthy feed's
    `last_ok_at` tracks the clock. `as_of` is the checkpoint time, and the
    healthy rows are stamped a few minutes before it; otherwise every feed
    would age past the staleness threshold by the afternoon run and the
    fixture would say the whole team's sheets were broken.
    """
    hh, mm = (int(x) for x in as_of.split(":"))
    recent = max(0, hh * 60 + mm - 10)
    ok = _dt(day, f"{recent // 60:02d}:{recent % 60:02d}")
    stale = _dt(day, "02:00")
    loading_from = _dt(day, f"{max(0, recent - 5) // 60:02d}:"
                            f"{max(0, recent - 5) % 60:02d}")
    return [
        {"staff_id": UTHARSIKA, "read_state": "OK",
         "last_read_status": "OK UPDATE@A REF@C RIGHT@O",
         "last_read_at": ok, "last_ok_at": ok, "down_since": None,
         "key_ok": True},
        {"staff_id": ARUDCHELVI, "read_state": "OK",
         "last_read_status": "OK UPDATE@A REF@C RIGHT@O",
         "last_read_at": ok, "last_ok_at": ok, "down_since": None,
         "key_ok": True},
        # T14: the F-10 symptom, exactly as the live monitor writes it.
        {"staff_id": ABINAYA, "read_state": "LOADING",
         "last_read_status": "LOADING 1/3 (retried)",
         "last_read_at": ok, "last_ok_at": loading_from,
         "down_since": loading_from, "key_ok": True},
        {"staff_id": JATHISHA, "read_state": "OK",
         "last_read_status": "OK UPDATE@A REF@C RIGHT@O",
         "last_read_at": ok, "last_ok_at": ok, "down_since": None,
         "key_ok": True},
        # Reports OK but has not succeeded since 02:00: stale, so unusable.
        {"staff_id": YATHUSHAN, "read_state": "OK",
         "last_read_status": "OK UPDATE@A REF@C",
         "last_read_at": ok, "last_ok_at": stale,
         "down_since": None, "key_ok": True},
    ]


def health(cfg: tq.PilotConfig, *, at: datetime | None = None,
           day: str = WORK_DATE) -> dict[int, fh.FeedHealth]:
    at = at or datetime.fromisoformat(_dt(day, "09:00"))
    return fh.classify_all(
        feed_rows(day, as_of=at.strftime("%H:%M")), sorted(cfg.roster),
        now=at, stale_minutes=cfg.feed_stale_minutes,
        treat_loading_as_unavailable=cfg.treat_loading_as_unavailable)


def updates(day: str = WORK_DATE) -> list[dict]:
    """Employee updates, including two that do not line up (F-12)."""
    return [
        {"item_id": "BP-9002", "staff_id": UTHARSIKA,
         "at": _dt(day, "14:10"), "progress": "DONE"},
        {"item_id": "BP-9004", "staff_id": ARUDCHELVI,
         "at": _dt(day, "14:30"), "progress": "PARTIAL"},
        # Attached to a task that belongs to somebody else.
        {"item_id": "BP-9011", "staff_id": ARUDCHELVI,
         "at": _dt(day, "14:35"), "progress": "DONE"},
        # References a task that is not in scope at all.
        {"item_id": "BP-7777", "staff_id": JATHISHA,
         "at": _dt(day, "13:00"), "progress": "DONE"},
        # Not a BP reference.
        {"item_id": "row 14", "staff_id": JATHISHA,
         "at": _dt(day, "13:05"), "progress": "DONE"},
    ]


def approved_config(cfg: tq.PilotConfig, *,
                    publisher_label: str = "Utharsika") -> tq.PilotConfig:
    """A copy of the config with one publisher approved, for tests only.

    Production approval is a human act recorded in the config file. This
    helper fakes it inside a test so the authorised path can be exercised;
    it never writes to the real configuration.
    """
    pubs = []
    for p in cfg.publishers:
        if p.label == publisher_label:
            pubs.append(tq.Publisher(
                label=p.label, staff_id=p.staff_id or UTHARSIKA,
                candidate_staff_id=p.candidate_staff_id,
                resolution=p.resolution, approved_by="TEST FIXTURE",
                approved_at="2026-11-16T00:00:00+05:30", blocker=None))
        else:
            pubs.append(p)
    return tq.PilotConfig(
        team_id=cfg.team_id, roster=cfg.roster,
        subleader_staff_id=cfg.subleader_staff_id, publishers=tuple(pubs),
        priorities=cfg.priorities, priority_approved=True,
        tie_break=cfg.tie_break, feed_stale_minutes=cfg.feed_stale_minutes,
        treat_loading_as_unavailable=cfg.treat_loading_as_unavailable,
        escalation=cfg.escalation, event_cutoff_rule=cfg.event_cutoff_rule,
        raw=cfg.raw)


def approved_escalation(cfg: tq.PilotConfig) -> tq.PilotConfig:
    """A config whose escalation chain is approved and resolved, for tests."""
    esc = dict(cfg.escalation)
    esc["send_enabled"] = True
    esc["approved_by"] = "TEST FIXTURE"
    esc["approved_at"] = "2026-11-16T00:00:00+05:30"
    esc["tiers"] = [
        dict(t, staff_id=t.get("staff_id") or (1000 + int(t["tier"])),
             sla_minutes=60)
        for t in cfg.escalation["tiers"]]
    return tq.PilotConfig(
        team_id=cfg.team_id, roster=cfg.roster,
        subleader_staff_id=cfg.subleader_staff_id, publishers=cfg.publishers,
        priorities=cfg.priorities, priority_approved=cfg.priority_approved,
        tie_break=cfg.tie_break, feed_stale_minutes=cfg.feed_stale_minutes,
        treat_loading_as_unavailable=cfg.treat_loading_as_unavailable,
        escalation=esc, event_cutoff_rule=cfg.event_cutoff_rule, raw=cfg.raw)


def build(cfg: tq.PilotConfig, *, day: str = WORK_DATE) -> dict:
    """Everything a checkpoint run needs, in one dict."""
    at09 = datetime.fromisoformat(_dt(day, "09:00"))
    at15 = datetime.fromisoformat(_dt(day, "15:00"))
    return {
        "work_date": day,
        "tasks": tasks(day),
        "tasks_by_staff": tasks_by_staff(day),
        "updates": updates(day),
        "health_0900": health(cfg, at=at09, day=day),
        "health_1500": health(cfg, at=at15, day=day),
        "at_0900": at09,
        "at_1500": at15,
    }
