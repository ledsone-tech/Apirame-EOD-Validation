"""
Deliver a Central Task Queue task into the right employee's My Work sheet.

The pathway, traced read-only against the live database on 2026-11-16 and
documented in `09_Documentation/TEAM18_DELIVERY_PATHWAY.md`:

    Central Task Queue (Google Sheet)
        |  a publisher submits a structured task
        v
    staging_ai.fn_task_submit(p_staff_id, p_text, p_detail, p_priority,
                              p_due_on, p_value_gbp_week, p_bot,
                              p_author_llm, p_source_ref,
                              p_objective, p_objective_how) -> jsonb
        |  "MDI-20261031-16 (MD 31 Oct 2026): ALL staff tasks come through
        |   Prime. This is the door." One row into person_board_post.
        v
    BEFORE INSERT triggers - the Prime gate
        trg_board_post_a_two_objectives   Q19 objective, Q20 held sender
        trg_board_post_content_gate       MD-067 Q1-Q4 + content holds
        ... plus staff_guard, author, owner_bot, rule_approval, one_file
        |  a refused task is still INSERTed but closed immediately with
        |  close_note 'QUALITY_HOLD%' or 'HELD_BY_PRIME_GATE%', so it gets a
        |  post_id and never reaches the person. SAVED is not DELIVERED.
        v
    staging_ai.task_gate_log  (verdict, rule, reason)
        v
    staging_ai.fn_job_person_sheet_feed_v2(p_only, p_dry)
        |  job PERSON_SHEET_FEED, ~every 40 minutes, builds one CSV per
        |  person and maintains ph_sheet_link(feed_key, sheet_id)
        v
    Supabase edge function  ph-sheet-feed?k=<feed_key>
        v
    IMPORTDATA in the employee's My Work sheet -> the task is visible

This module never writes. It validates a task against the gate's own rules
*before* submission, builds the exact call, and verifies delivery after. The
submission itself needs explicit approval, because `fn_task_submit` writes
to production `person_board_post`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# --- delivery states ------------------------------------------------------
CREATED = "CREATED"                 # validated in the queue, not submitted
SAVED = "SAVED"                     # fn_task_submit returned a post_id
FEED_PUBLISHED = "FEED_PUBLISHED"   # the feed job included it
SHEET_VISIBLE = "SHEET_VISIBLE"     # read back in the employee's own sheet
FAILED = "FAILED"

STATES = (CREATED, SAVED, FEED_PUBLISHED, SHEET_VISIBLE, FAILED)

# --- the gate's own thresholds, read from engine_config on 2026-11-16 -----
# They are configuration, not constants: a preflight should re-read them
# when it has a connection. These are the values in force when this was
# written, used as defaults so the preflight works offline.
GATE_DEFAULTS = {
    "quality_min_why_chars": 80,
    "quality_max_same_text_people": 3,
    "quality_tasks_per_person_day": 100000,
    "two_objectives_gate": "HOLD",
    "sheet_band_cap_red": 10,
    "sheet_band_cap_light_red": 10,
    "sheet_band_cap_amber": 10,
}

#: Priorities the gate applies MD-067 and MD-094 to. The existing kinds are
#: URGENT / TASK / NOTICE / INFO - not P0-P3, which remains unapproved.
GATED_PRIORITIES = ("TASK", "URGENT")
VALID_PRIORITIES = ("TASK", "URGENT", "NOTICE", "INFO")

VALID_OBJECTIVES = ("OBJ-1", "OBJ-2", "BOTH")
MIN_OBJECTIVE_HOW = 20

#: engine_config.quality_action_regex - a task must ask for an action.
ACTION_RE = re.compile(
    r"\b(check|verify|update|fix|create|add|remove|pause|stop|change|review|"
    r"send|upload|confirm|reply|answer|complete|finish|order|list|edit|set|"
    r"reduce|increase|raise|lower|prepare|write|call|contact|follow up|"
    r"investigate|correct|delete|approve|submit|publish|move|transfer|"
    r"resolve)\b", re.I)

#: The Q2 escape hatches the gate accepts instead of a GBP value.
VALUE_TEXT_RE = re.compile(
    r"(NOT_MEASURED|not measured|\d+\s*(min|mins|minutes|hour|hours|hrs)\b|"
    r"time sav|saves you)", re.I)

#: engine_config.quality_system_language_regex, trimmed to the parts a
#: hand-written task is likely to trip: internal identifiers and jargon.
SYSTEM_LANGUAGE_RE = re.compile(
    r"(≠|IF_DO|IF_DONT|MYWORK_30S|\[OM PASS\]|\bstaff_id\b|\bpost_id\b|"
    r"\{[^}]*\}|\b(staging_ai|registry|local_ai|bot_discord|discord_relay|"
    r"supplier|listing_generator|blos|public|pc_sync|tech_team_outputs)\."
    r"[A-Za-z_]+|\bMDI?-[0-9]{3}[0-9-]*)")

HELD_PREFIXES = ("QUALITY_HOLD", "HELD_BY_PRIME_GATE")


@dataclass
class GateFinding:
    rule: str
    detail: str
    blocking: bool = True

    def as_dict(self) -> dict:
        return {"rule": self.rule, "detail": self.detail,
                "blocking": self.blocking}


@dataclass
class Submission:
    """A task ready to hand to fn_task_submit."""

    staff_id: int
    text: str
    detail: str
    objective: str
    objective_how: str
    priority: str = "TASK"
    due_on: str | None = None
    value_gbp_week: float | None = None
    #: `person_board_post.owner_bot`. NO DEFAULT, and that is the fix.
    #:
    #: It defaulted to `"TEAM18_QUEUE"`, so a submission built without one
    #: was silently recorded as Utharsika's. Declared `None` only because
    #: a dataclass cannot put a mandatory field after optional ones;
    #: `__post_init__` makes it mandatory in fact.
    bot: str | None = None
    author_llm: str = "CLAUDE"
    source_ref: str | None = None

    def __post_init__(self) -> None:
        if not str(self.bot or "").strip():
            raise ValueError(
                "a Submission must name the bot it is sent by "
                "(person_board_post.owner_bot); there is no default, "
                "because the only default available is another team's")

    def call_sql(self) -> str:
        """The exact statement a submission would run.

        Returned as text so it can be reviewed and approved before anyone
        executes it. Parameters are placeholders, never interpolated: the
        caller binds them.
        """
        return (
            "SELECT staging_ai.fn_task_submit("
            "p_staff_id => %(staff_id)s, "
            "p_text => %(text)s, "
            "p_detail => %(detail)s, "
            "p_priority => %(priority)s, "
            "p_due_on => %(due_on)s, "
            "p_value_gbp_week => %(value_gbp_week)s, "
            "p_bot => %(bot)s, "
            "p_author_llm => %(author_llm)s, "
            "p_source_ref => %(source_ref)s, "
            "p_objective => %(objective)s, "
            "p_objective_how => %(objective_how)s) AS result"
        )

    def params(self) -> dict:
        return {
            "staff_id": self.staff_id, "text": self.text,
            "detail": self.detail, "priority": self.priority,
            "due_on": self.due_on, "value_gbp_week": self.value_gbp_week,
            "bot": self.bot, "author_llm": self.author_llm,
            "source_ref": self.source_ref, "objective": self.objective,
            "objective_how": self.objective_how,
        }


@dataclass
class Preflight:
    """What the gate would do to this task, worked out before submitting."""

    ok: bool
    findings: list[GateFinding] = field(default_factory=list)
    needs_live_check: list[str] = field(default_factory=list)
    submission: Submission | None = None

    def blocking(self) -> list[GateFinding]:
        return [f for f in self.findings if f.blocking]

    def message(self) -> str:
        if self.ok and not self.needs_live_check:
            return "would pass the gate"
        parts = [f"{f.rule}: {f.detail}" for f in self.blocking()]
        if self.needs_live_check:
            parts.append("needs a live check: "
                         + "; ".join(self.needs_live_check))
        return " | ".join(parts) or "would pass the gate"


def preflight(draft: dict, *, roster: dict[int, str],
              config: dict | None = None) -> Preflight:
    """Check a draft against the Prime gate's rules before submitting.

    This mirrors `fn_person_board_content_gate` and
    `fn_board_post_two_objectives`. It cannot replace them - they run in the
    database and have the last word - but it stops a task being submitted
    that would be silently held, which is the failure mode that matters:
    a held task gets a post_id and never reaches the person.

    Two rules need the database and are reported as `needs_live_check`
    rather than guessed: Q3 copy-paste (how many other people got the same
    text today) and Q20 (whether this sender is currently held).
    """
    cfg = {**GATE_DEFAULTS, **(config or {})}
    findings: list[GateFinding] = []
    live: list[str] = []

    staff_id = draft.get("staff_id")
    text = (draft.get("text") or "").strip()
    detail = (draft.get("detail") or "").strip()
    priority = (draft.get("priority") or "TASK").strip().upper()
    objective = (draft.get("objective") or "").strip().upper()
    how = (draft.get("objective_how") or "").strip()
    value = draft.get("value_gbp_week")

    # --- routing -----------------------------------------------------------
    if staff_id is None:
        findings.append(GateFinding("ROUTING", "no assignee staff id"))
    elif staff_id not in roster:
        findings.append(GateFinding(
            "ROUTING",
            f"staff {staff_id} is not one of the five Team 18 members. "
            f"fn_task_submit would also refuse an id missing from "
            f"v_person_canonical."))

    # --- priority ----------------------------------------------------------
    if priority not in VALID_PRIORITIES:
        findings.append(GateFinding(
            "PRIORITY",
            f"{priority!r} is not one of {', '.join(VALID_PRIORITIES)}. The "
            f"existing vocabulary is a kind, not a P0-P3 ladder."))

    # --- the task line -----------------------------------------------------
    if not text:
        findings.append(GateFinding("TEXT", "the task line is empty"))
    elif not ACTION_RE.search(text):
        findings.append(GateFinding(
            "ACTION",
            "the task line asks for no action. engine_config."
            "quality_action_regex expects a verb such as check, update, "
            "fix or confirm.", blocking=False))
    if text and SYSTEM_LANGUAGE_RE.search(text):
        findings.append(GateFinding(
            "SYSTEM_LANGUAGE",
            "the task line contains internal wording staff should not see "
            "(an identifier, a table name or an MD reference)."))

    gated = priority in GATED_PRIORITIES

    # --- Q1 WHY ------------------------------------------------------------
    if gated:
        need = int(cfg["quality_min_why_chars"])
        if len(detail) < need:
            findings.append(GateFinding(
                "Q1",
                f"the detail is {len(detail)} characters; MD-067 needs at "
                f"least {need}, explaining what was found, what it costs or "
                f"unlocks, and why this person."))

        # --- Q2 VALUE ------------------------------------------------------
        has_value = value is not None and float(value) > 0
        has_text = bool(VALUE_TEXT_RE.search(f"{detail} {text}"))
        if not has_value and not has_text:
            findings.append(GateFinding(
                "Q2",
                "no value: give value_gbp_week above zero, state the "
                "minutes or hours saved, or write an honest NOT_MEASURED."))

        # --- Q19 objective -------------------------------------------------
        if objective not in VALID_OBJECTIVES:
            findings.append(GateFinding(
                "Q19",
                f"objective must be one of {', '.join(VALID_OBJECTIVES)} "
                f"(OBJ-1 saves staff time, OBJ-2 raises value per hour). "
                f"two_objectives_gate is "
                f"{cfg['two_objectives_gate']!r}."))
        if len(how) < MIN_OBJECTIVE_HOW:
            findings.append(GateFinding(
                "Q19",
                f"objective_how is {len(how)} characters; at least "
                f"{MIN_OBJECTIVE_HOW} are needed."))

        # --- the two that need the database --------------------------------
        live.append(
            f"Q3 copy-paste - count how many other people already have this "
            f"exact task text today; {cfg['quality_max_same_text_people']} "
            f"or more and it is held")
        live.append(
            "Q20 held sender - check task_objective_map for a live hold on "
            "this bot or source_ref")

    # A draft with no bot is a draft nobody can say the origin of. It was
    # filled in as `TEAM18_QUEUE`, which answered the question with another
    # team's identity; it is now a blocking finding, so the publisher
    # refuses the row and names the reason instead of mislabelling the task.
    bot = str(draft.get("bot") or "").strip()
    if not bot:
        findings.append(GateFinding(
            "OWNER_BOT",
            "the draft names no bot, so person_board_post.owner_bot cannot "
            "be set; there is no default because the only default available "
            "is another team's"))

    ok = not any(f.blocking for f in findings)
    sub = None
    if ok and staff_id is not None:
        sub = Submission(
            staff_id=staff_id, text=text, detail=detail,
            objective=objective or "BOTH", objective_how=how,
            priority=priority, due_on=draft.get("due_on"),
            value_gbp_week=value,
            bot=bot,
            author_llm=draft.get("author_llm") or "CLAUDE",
            source_ref=draft.get("source_ref"))
    return Preflight(ok=ok, findings=findings, needs_live_check=live,
                     submission=sub)


# ---------------------------------------------------------------------------
# Reading fn_task_submit's answer
# ---------------------------------------------------------------------------

@dataclass
class SubmitOutcome:
    """What fn_task_submit returned, interpreted."""

    state: str
    post_id: int | None
    bp_ref: str | None
    outcome: str
    rule: str | None
    reason: str | None

    @property
    def delivered_so_far(self) -> str:
        return self.state


def read_submit_result(result: dict | None) -> SubmitOutcome:
    """Turn fn_task_submit's jsonb into a delivery state.

    `{"outcome":"REFUSED", ...}`      -> FAILED, no row written
    `{"outcome":"NOT_WRITTEN", ...}`  -> FAILED, a guard refused the row
    `{"post_id":n, "outcome":...}`    -> SAVED, but see verify_saved(): a
                                        held row also has a post_id.
    """
    if not result:
        return SubmitOutcome(FAILED, None, None, "NO_RESULT", None,
                             "fn_task_submit returned nothing")
    outcome = str(result.get("outcome") or "").upper()
    post_id = result.get("post_id")
    if outcome in ("REFUSED", "NOT_WRITTEN") or post_id is None:
        return SubmitOutcome(
            FAILED, None, None, outcome or "UNKNOWN",
            result.get("rule"), result.get("reason"))
    return SubmitOutcome(
        SAVED, int(post_id), f"BP-{int(post_id)}", outcome or "SENT",
        result.get("rule"), result.get("reason"))


#: The read-only statement that tells you whether a saved task was held.
VERIFY_SAVED_SQL = """
SELECT p.post_id,
       p.staff_id,
       p.closed_at IS NULL                                   AS still_open,
       coalesce(p.close_note, '')                            AS close_note,
       -- Doubled on purpose. This statement binds a parameter, so every
       -- literal percent sign must be escaped; a single one is read as a
       -- placeholder and the driver refuses the whole statement. That
       -- applies inside SQL comments too, so this note spells out no
       -- percent signs of its own.
       (coalesce(p.close_note,'') LIKE 'QUALITY_HOLD%%'
        OR coalesce(p.close_note,'') LIKE 'HELD_BY_PRIME_GATE%%') AS held,
       p.priority, p.due_on, p.value_gbp_week, p.objective,
       g.verdict, g.rule, g.reason
  FROM staging_ai.person_board_post p
  LEFT JOIN staging_ai.task_gate_log g ON g.post_id = p.post_id
 WHERE p.post_id = %(post_id)s
"""


# ---------------------------------------------------------------------------
# Idempotency: has this queue row already been submitted?
# ---------------------------------------------------------------------------
#
# `fn_task_submit` has no idempotency of its own. Call it twice with the same
# arguments and it writes two rows, and the employee sees the same task
# twice. The only thing tying a post back to the queue row that created it is
# `source_ref`, which this project sets to `TEAM18-QUEUE-<TMP id>`.
#
# So that column is the idempotency key, and this is the query that reads it.
# Both scheduled passes run it *before* submitting, which is what makes
# "never insert the same task twice" true rather than hoped for.

#: Read-only. Every post this queue row has ever created, oldest first.
FIND_BY_SOURCE_REF_SQL = """
SELECT p.post_id,
       p.staff_id,
       p.closed_at IS NULL                                   AS still_open,
       coalesce(p.close_note, '')                            AS close_note,
       -- Doubled: this statement binds a parameter, so a single percent
       -- sign would be read as a placeholder. See VERIFY_SAVED_SQL.
       (coalesce(p.close_note,'') LIKE 'QUALITY_HOLD%%'
        OR coalesce(p.close_note,'') LIKE 'HELD_BY_PRIME_GATE%%') AS held,
       p.created_at,
       p.source_ref
  FROM staging_ai.person_board_post p
 WHERE p.source_ref = %(source_ref)s
 ORDER BY p.post_id
"""

#: Outcomes of the duplicate check.
NOT_SUBMITTED = "NOT_SUBMITTED"
ALREADY_SUBMITTED = "ALREADY_SUBMITTED"
ALREADY_DUPLICATED = "ALREADY_DUPLICATED"
DUPLICATE_UNPROVEN = "DUPLICATE_UNPROVEN"


@dataclass
class DuplicateCheck:
    """Whether a queue row has already reached `person_board_post`."""

    state: str
    reason: str
    post_id: int | None = None
    bp_ref: str | None = None
    post_ids: tuple[int, ...] = ()
    row: dict | None = None

    @property
    def may_submit(self) -> bool:
        """Only one answer permits a submission, and it is the negative one.

        An unprovable answer is never treated as "no row exists". A lookup
        that could not run means we do not know, and submitting on a guess
        is exactly the duplicate this check exists to prevent.
        """
        return self.state == NOT_SUBMITTED


def existing_submission(rows: list[dict] | None, *,
                        source_ref: str | None = None,
                        lookup_failed: str | None = None) -> DuplicateCheck:
    """Interpret what FIND_BY_SOURCE_REF_SQL returned.

    `lookup_failed` carries the reason the query could not be run at all -
    no connection, no such column, a writer that cannot search. It takes
    precedence over everything, because an unknown answer must block.
    """
    label = source_ref or "this queue row"
    if lookup_failed:
        return DuplicateCheck(
            DUPLICATE_UNPROVEN,
            f"cannot prove {label} has not already been submitted "
            f"({lookup_failed}); refusing to submit rather than risk a "
            f"second task for the same queue row")
    rows = list(rows or [])
    if not rows:
        return DuplicateCheck(
            NOT_SUBMITTED,
            f"no person_board_post row carries source_ref {label}")
    ids = tuple(int(r["post_id"]) for r in rows if r.get("post_id") is not None)
    if len(ids) > 1:
        return DuplicateCheck(
            ALREADY_DUPLICATED,
            f"{label} has already produced {len(ids)} posts "
            f"({', '.join(f'BP-{i}' for i in ids)}). This needs a human: "
            f"nothing further is submitted and no reference is written "
            f"back, because the queue row cannot name one task.",
            post_ids=ids)
    first = rows[0]
    pid = int(first["post_id"])
    return DuplicateCheck(
        ALREADY_SUBMITTED,
        f"{label} was already submitted as BP-{pid}; recovering that "
        f"reference instead of submitting again",
        post_id=pid, bp_ref=f"BP-{pid}", post_ids=ids, row=first)


@dataclass
class DeliveryCheck:
    state: str
    reason: str
    bp_ref: str | None = None
    intended_staff_id: int | None = None
    actual_staff_id: int | None = None
    findings: list[dict] = field(default_factory=list)

    def as_row(self) -> dict:
        return {
            "Task ID": self.bp_ref or "",
            "Intended Staff": self.intended_staff_id or "",
            "Actual Staff": self.actual_staff_id or "",
            "State": self.state,
            "Reason": self.reason,
            "Findings": "; ".join(f["code"] for f in self.findings),
        }


def verify_saved(row: dict | None, *, intended_staff_id: int,
                 bp_ref: str) -> DeliveryCheck:
    """Was the saved task actually accepted, and routed to the right person?

    A held task is the important case: it has a post_id, so a naive check
    calls it delivered, but its `closed_at` is already set and the feed will
    never carry it.
    """
    if row is None:
        return DeliveryCheck(
            FAILED, f"{bp_ref} is not in person_board_post", bp_ref,
            intended_staff_id, None,
            [{"code": "ROW_MISSING", "detail": "no row for this post id"}])

    findings = []
    actual = row.get("staff_id")
    if actual is not None and int(actual) != int(intended_staff_id):
        findings.append({
            "code": "WRONG_EMPLOYEE_ROUTING",
            "detail": f"the task was written against staff {actual} but was "
                      f"meant for staff {intended_staff_id}"})
        return DeliveryCheck(
            FAILED, "the task reached the wrong employee", bp_ref,
            intended_staff_id, actual, findings)

    if row.get("held"):
        note = str(row.get("close_note") or "")
        findings.append({"code": "HELD_BY_GATE", "detail": note[:300]})
        return DeliveryCheck(
            FAILED,
            f"the Prime gate held this task, so it will never reach the "
            f"employee: {note[:200]}",
            bp_ref, intended_staff_id, actual, findings)

    if not row.get("still_open"):
        findings.append({
            "code": "CLOSED_BEFORE_DELIVERY",
            "detail": str(row.get("close_note") or "")[:300]})
        return DeliveryCheck(
            FAILED, "the task was closed before it could be delivered",
            bp_ref, intended_staff_id, actual, findings)

    return DeliveryCheck(
        SAVED, "saved, open, and routed to the intended employee; awaiting "
               "the feed job", bp_ref, intended_staff_id, actual, findings)


def verify_sheet_visible(sheet, *, bp_ref: str,
                         intended_staff_id: int) -> DeliveryCheck:
    """Confirm the task is readable in the intended employee's own sheet.

    `sheet` is a `mywork_sheet.MyWorkSheet`. This is the only check that
    may produce SHEET_VISIBLE, and therefore the only basis for a delivery
    acknowledgement. Nothing earlier in the chain proves the person can see
    the task.
    """
    if sheet is None:
        return DeliveryCheck(
            FAILED, "no My Work sheet was read for this employee", bp_ref,
            intended_staff_id, None,
            [{"code": "NO_SOURCE", "detail": "sheet not supplied"}])

    if not sheet.usable:
        return DeliveryCheck(
            FEED_PUBLISHED,
            f"delivery cannot be confirmed: the employee's feed was "
            f"unreadable at the time of checking ({sheet.detail}). This is "
            f"a source fault, not a failed delivery - re-check when the "
            f"feed recovers.",
            bp_ref, intended_staff_id, sheet.staff_id,
            [{"code": "FEED_UNAVAILABLE", "detail": sheet.detail}])

    if int(sheet.staff_id) != int(intended_staff_id):
        return DeliveryCheck(
            FAILED, "the sheet checked belongs to a different employee",
            bp_ref, intended_staff_id, sheet.staff_id,
            [{"code": "WRONG_SHEET", "detail":
              f"read staff {sheet.staff_id}, expected "
              f"{intended_staff_id}"}])

    task = sheet.by_ref().get(bp_ref)
    if task is None:
        return DeliveryCheck(
            FEED_PUBLISHED,
            f"{bp_ref} is not on the employee's sheet yet. The feed job "
            f"PERSON_SHEET_FEED runs about every 40 minutes and IMPORTDATA "
            f"refreshes after it; re-check before calling this a failure. "
            f"A colour band that is already full can also keep a task off "
            f"the sheet.",
            bp_ref, intended_staff_id, sheet.staff_id,
            [{"code": "NOT_YET_VISIBLE", "detail":
              "absent from the rendered feed"}])

    return DeliveryCheck(
        SHEET_VISIBLE,
        f"{bp_ref} is on {sheet.employee}'s own My Work sheet at row "
        f"{task.row_number}, kind {task.row_kind}, due "
        f"{task.due_label or 'unstated'}. Delivery confirmed by reading the "
        f"intended employee's sheet.",
        bp_ref, intended_staff_id, sheet.staff_id)


# ---------------------------------------------------------------------------
# The five-employee delivery matrix
# ---------------------------------------------------------------------------

@dataclass
class DeliveryMatrix:
    """One row per employee, tracking how far a test task got."""

    rows: list[dict] = field(default_factory=list)

    def add(self, *, staff_id: int, employee: str, bp_ref: str | None,
            state: str, reason: str, blocked_by: str | None = None) -> None:
        self.rows.append({
            "Staff ID": staff_id, "Employee": employee,
            "Task ID": bp_ref or "(not submitted)",
            "CREATED": "yes" if state in STATES else "",
            "SAVED": "yes" if state in (SAVED, FEED_PUBLISHED,
                                        SHEET_VISIBLE) else "",
            "FEED_PUBLISHED": "yes" if state in (FEED_PUBLISHED,
                                                 SHEET_VISIBLE) else "",
            "SHEET_VISIBLE": "yes" if state == SHEET_VISIBLE else "",
            "FAILED": "yes" if state == FAILED else "",
            "Furthest State": state,
            "Reason": reason,
            "Blocked By": blocked_by or "",
        })

    def counts(self) -> dict[str, int]:
        out = {s: 0 for s in STATES}
        for r in self.rows:
            out[r["Furthest State"]] = out.get(r["Furthest State"], 0) + 1
        return out

    def acknowledged(self) -> list[str]:
        """Only a SHEET_VISIBLE row may be acknowledged as delivered."""
        return [r["Task ID"] for r in self.rows
                if r["Furthest State"] == SHEET_VISIBLE]
