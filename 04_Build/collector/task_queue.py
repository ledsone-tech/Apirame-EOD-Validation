"""
The Team 18 central task queue: Route A, an additive extension.

Route A, recommended by the Phase 0 investigation and adopted here as the
development candidate, keeps `staging_ai.person_board_post` as the one write
authority and adds a single 1:1 table, `ph_team18_task_ext`, holding only the
fields the requirements ask for that have nowhere to live today. History
reuses `person_board_event`. No second queue is created, so the twenty-five
existing bot producers keep working untouched and an employee still sees one
list on one My Work sheet.

What this module is
-------------------
The domain layer: publisher authorisation, structured-task validation,
deterministic priority ordering, the employee status machine, and optimistic
concurrency. It is pure Python over plain dicts and `TaskRecord`s, so every
rule is testable without a database and without Google.

What this module is not
-----------------------
It does not connect to anything. Persisting a draft is the caller's job, and
the migration that creates the extension table is in
`04_Build/migrations/`. Nothing in this file may run against production: the
publisher gate refuses every identity that Suman has not signed off, which is
all of them today.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path

from . import checkpoints
from .task_identity import TaskRecord, format_ref

#: The one configured zone (config/team18_pilot.json), never a
#: second opinion about where this team works.
SL = checkpoints.settings().tz
ROOT = Path(__file__).resolve().parents[2]
PILOT_CONFIG = ROOT / "config" / "team18_pilot.json"

#: A STANDING publisher approval, kept outside the repository.
#:
#: `config/team18_pilot.json` is tracked, and
#: `test_the_shipped_configuration_approves_nobody` exists so that cloning
#: this repository never hands anyone the right to publish. That rule is
#: right and stays. But a standing approval has to live somewhere, and
#: until now the only way to grant one was to edit the tracked file,
#: publish, and edit it back - which is why publishing one task took a
#: human in the loop every time. The per-task friction was never a
#: requirement; it was the absence of this file.
#:
#: So the approval goes where the DSN already goes: a protected file on the
#: operator's own PC, never committed, never synced. The overlay may ONLY
#: fill in `approved_by` and `approved_at` for a publisher the shipped
#: config already names. It cannot introduce a publisher, cannot set a
#: `staff_id`, and cannot turn a `candidate_staff_id` into a real one - so
#: it can never be used to invent an identity, which is the actual content
#: of finding B-07. An entry with no `staff_id` stays unauthorised however
#: the overlay is written, because `Publisher.authorised` demands one.
PUBLISHER_OVERLAY = Path(
    os.environ.get("EOD_TEAM18_PUBLISHERS_FILE")
    or Path.home() / ".eod_secrets" / "team18_publishers.json")


def _overlay_approvals(path: Path | None = None) -> dict:
    """label -> {approved_by, approved_at, note} from the protected file.

    Missing or unreadable is not an error: the shipped configuration
    approves nobody, and that is a safe state to fall back to.
    """
    p = Path(path or PUBLISHER_OVERLAY)
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for entry in raw.get("publishers", []):
        label = entry.get("label")
        if not label:
            continue
        # The Google account(s) this person clicks Publish from. Carried
        # whether or not the approval beside it is complete, so a half
        # written entry produces the exact refusal "X is named as a
        # publisher but is not approved" rather than the vaguer "that
        # address is not registered". It authorises nothing either way:
        # `approved_by` and `approved_at` are set below only when BOTH
        # are present, and `Publisher.authorised` reads only those.
        out[label] = {"note": entry.get("note", ""),
                      "session_emails": _emails(entry.get("session_emails"))}
        if not entry.get("approved_by") or not entry.get("approved_at"):
            continue
        out[label].update(approved_by=str(entry["approved_by"]),
                          approved_at=str(entry["approved_at"]))
    return out


def normalise_email(raw: object) -> str:
    """One spelling of an address, for comparing two of them.

    Google reports the signed-in account with whatever case the person
    typed when they signed in, and a sheet cell can pick up a leading
    space. Comparing the raw strings would refuse the right person for a
    capital letter, which is the kind of refusal an operator fixes by
    turning the check off.
    """
    return str(raw or "").strip().lower()


def _emails(raw: object) -> tuple[str, ...]:
    """A publisher's registered addresses, de-duplicated, blanks dropped."""
    if raw is None:
        return ()
    values = raw if isinstance(raw, (list, tuple)) else [raw]
    out: list[str] = []
    for v in values:
        e = normalise_email(v)
        if e and e not in out:
            out.append(e)
    return tuple(out)

# ---------------------------------------------------------------------------
# Statuses (requirements section 7)
# ---------------------------------------------------------------------------

ASSIGNED = "ASSIGNED"
ACKNOWLEDGED = "ACKNOWLEDGED"
IN_PROGRESS = "IN_PROGRESS"
PARTIAL = "PARTIAL"
BLOCKED = "BLOCKED"
DONE_CLAIMED = "DONE_CLAIMED"
NOT_DONE = "NOT_DONE"
VERIFIED_COMPLETED = "VERIFIED_COMPLETED"
REVIEW_REQUIRED = "REVIEW_REQUIRED"
CANCELLED = "CANCELLED"
SYSTEM_CLOSED = "SYSTEM_CLOSED"

#: Statuses an employee may set on their own task.
EMPLOYEE_STATUSES = frozenset({
    ACKNOWLEDGED, IN_PROGRESS, PARTIAL, BLOCKED, DONE_CLAIMED, NOT_DONE})

#: Statuses only an authorised verifier may set. An assignee may never issue
#: one of these on their own task, however the request is shaped.
VERIFIER_STATUSES = frozenset({VERIFIED_COMPLETED, REVIEW_REQUIRED})

#: Statuses that close a task without crediting the employee.
NOT_CREDITED = frozenset({CANCELLED, SYSTEM_CLOSED})

#: Statuses whose meaning is incomplete without a written explanation.
EXPLANATION_REQUIRED = frozenset({PARTIAL, BLOCKED, NOT_DONE})

_TRANSITIONS: dict[str, frozenset[str]] = {
    ASSIGNED: frozenset({ACKNOWLEDGED, IN_PROGRESS, BLOCKED, NOT_DONE,
                         CANCELLED, SYSTEM_CLOSED}),
    ACKNOWLEDGED: frozenset({IN_PROGRESS, BLOCKED, PARTIAL, DONE_CLAIMED,
                             NOT_DONE, CANCELLED, SYSTEM_CLOSED}),
    IN_PROGRESS: frozenset({PARTIAL, BLOCKED, DONE_CLAIMED, NOT_DONE,
                            CANCELLED, SYSTEM_CLOSED}),
    PARTIAL: frozenset({IN_PROGRESS, BLOCKED, DONE_CLAIMED, NOT_DONE,
                        CANCELLED, SYSTEM_CLOSED}),
    BLOCKED: frozenset({IN_PROGRESS, PARTIAL, DONE_CLAIMED, NOT_DONE,
                        CANCELLED, SYSTEM_CLOSED}),
    DONE_CLAIMED: frozenset({VERIFIED_COMPLETED, REVIEW_REQUIRED,
                             CANCELLED, SYSTEM_CLOSED}),
    REVIEW_REQUIRED: frozenset({IN_PROGRESS, PARTIAL, DONE_CLAIMED,
                                VERIFIED_COMPLETED, CANCELLED, SYSTEM_CLOSED}),
    NOT_DONE: frozenset({IN_PROGRESS, DONE_CLAIMED, CANCELLED, SYSTEM_CLOSED}),
    VERIFIED_COMPLETED: frozenset({REVIEW_REQUIRED}),
    CANCELLED: frozenset(),
    SYSTEM_CLOSED: frozenset(),
}

ALL_STATUSES = frozenset(_TRANSITIONS)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Publisher:
    label: str
    staff_id: int | None
    candidate_staff_id: int | None
    resolution: str
    approved_by: str | None
    approved_at: str | None
    blocker: str | None = None
    #: The Google account(s) this publisher clicks Publish from, lowercased.
    #:
    #: Supplied by the standing overlay only, never by the tracked config:
    #: an address is a staff name plus a live credential, and CLAUDE.md
    #: forbids committing either. It can only ever NARROW what a publisher
    #: may do - `authorised` deliberately does not consult it, so a
    #: registered address grants nothing on its own and an unregistered
    #: publisher keeps whatever the scheduled passes already allowed.
    session_emails: tuple[str, ...] = ()

    @property
    def authorised(self) -> bool:
        """Both an identity and a human approval, or nothing."""
        return (self.staff_id is not None and bool(self.approved_by)
                and bool(self.approved_at))

    def owns_session(self, email: str) -> bool:
        return normalise_email(email) in self.session_emails


@dataclass(frozen=True)
class PriorityLevel:
    code: str
    rank: int
    label: str
    requires_justification: bool = False


@dataclass(frozen=True)
class PilotConfig:
    #: The PH allocation team this queue belongs to, or None.
    #:
    #: Team 18 has 18. Digital Marketing has NONE:
    #: `ph_dashboard.ph_allocation_team` holds five teams and DM is not
    #: one of them, so a number here would be invented. The roster is
    #: what identifies who may be assigned work, not this.
    team_id: int | None
    roster: dict[int, str]
    subleader_staff_id: int | None
    publishers: tuple[Publisher, ...]
    priorities: tuple[PriorityLevel, ...]
    priority_approved: bool
    tie_break: tuple[str, ...]
    feed_stale_minutes: int
    treat_loading_as_unavailable: bool
    escalation: dict
    event_cutoff_rule: str
    #: The checkpoint times and reporting windows from the same file, so a
    #: caller holding a `PilotConfig` never has to go looking for a second
    #: object to find out when 09:00 is. `collector.checkpoints` is still
    #: the only parser and validator of them.
    windows: checkpoints.CheckpointConfig = field(
        default_factory=checkpoints.settings, repr=False)
    raw: dict = field(default_factory=dict, repr=False)

    def priority(self, code: str | None) -> PriorityLevel | None:
        for p in self.priorities:
            if p.code == code:
                return p
        return None

    def is_member(self, staff_id: int | None) -> bool:
        return staff_id in self.roster

    def name(self, staff_id: int | None) -> str:
        return self.roster.get(staff_id, f"staff {staff_id}")


def load_pilot_config(path: Path | None = None, *,
                      overlay: Path | None = None,
                      use_overlay: bool = True) -> PilotConfig:
    """The pilot configuration, plus any standing approval on this PC.

    `use_overlay=False` reads the shipped file alone. The guard tests use
    it, because what must approve nobody is the file in the repository.
    """
    raw = json.loads(Path(path or PILOT_CONFIG).read_text(encoding="utf-8"))
    approvals = _overlay_approvals(overlay) if use_overlay else {}
    members = raw["roster"]["members"]
    # `label` is a display name and is OPTIONAL. The Team 18 roster
    # carries one for each of its five; the Digital Marketing roster
    # deliberately carries none, because CLAUDE.md forbids committing
    # staff names and DM's names live in the git-ignored sources file.
    #
    # Falling back to `staff <id>` rather than requiring the key keeps
    # that rule and this loader compatible. Requiring it raised
    # `KeyError: 'label'` the first time the worker was pointed at DM -
    # on `--status`, which is the one command an operator runs to find
    # out whether publishing is safe.
    roster = {int(m["staff_id"]): (m.get("label")
                                   or f"staff {int(m['staff_id'])}")
              for m in members}
    sub = next((int(m["staff_id"]) for m in members
                if m.get("is_subleader")), None)
    # The overlay fills approved_by/approved_at and NOTHING else. staff_id
    # still comes from the shipped file, so a standing approval can never
    # conjure the identity it approves.
    pubs = tuple(
        Publisher(label=p["label"], staff_id=p.get("staff_id"),
                  candidate_staff_id=p.get("candidate_staff_id"),
                  resolution=p.get("resolution", ""),
                  approved_by=(approvals.get(p["label"], {}).get("approved_by")
                               or p.get("approved_by")),
                  approved_at=(approvals.get(p["label"], {}).get("approved_at")
                               or p.get("approved_at")),
                  blocker=p.get("blocker"),
                  # Overlay only. The tracked file may not carry an
                  # address: CLAUDE.md forbids committing staff names,
                  # and an address is a name plus a live credential.
                  session_emails=approvals.get(p["label"], {})
                  .get("session_emails", ()))
        for p in raw["publishers"]["entries"])
    prio = tuple(
        PriorityLevel(code=p["code"], rank=int(p["rank"]), label=p["label"],
                      requires_justification=bool(
                          p.get("requires_justification")))
        for p in raw["priority"]["levels"])
    return PilotConfig(
        team_id=(int(raw["team_id"])
                 if raw.get("team_id") is not None else None),
        roster=roster, subleader_staff_id=sub,
        publishers=pubs, priorities=prio,
        priority_approved=bool(raw["priority"].get("approved_by")),
        tie_break=tuple(raw["priority"].get("tie_break", [])),
        feed_stale_minutes=int(raw["feed_health"]["stale_minutes"]),
        treat_loading_as_unavailable=bool(
            raw["feed_health"].get("treat_loading_as_unavailable", True)),
        escalation=raw["escalation"], raw=raw,
        event_cutoff_rule=raw["event_cutoff_rule"]["rule"],
        windows=checkpoints.load(path) if path else checkpoints.settings())


# ---------------------------------------------------------------------------
# Publisher authorisation (requirements section 3, T01)
# ---------------------------------------------------------------------------

class NotAuthorised(PermissionError):
    """A publish attempt that must be refused and audited."""


@dataclass(frozen=True)
class AuthDecision:
    allowed: bool
    publisher: Publisher | None
    reason: str

    def audit_event(self, *, actor_staff_id: int | None,
                    at: str) -> dict:
        return {
            "event_type": "PUBLISH_DENIED" if not self.allowed
                          else "PUBLISH_AUTHORISED",
            "actor_staff_id": actor_staff_id,
            "actor_role": self.publisher.label if self.publisher else None,
            "note": self.reason,
            "occurred_at": at,
            "origin": "MANUAL",
        }


def resolve_publisher(cfg: PilotConfig, staff_id: int | None) -> AuthDecision:
    """May this staff id publish a Team 18 task?

    The answer is no unless the configuration names them *and* records a
    human approval. A candidate identity never authorises anything: that is
    the whole of finding B-07 and Phase 0 question Q3.
    """
    if staff_id is None:
        return AuthDecision(False, None, "no publisher identity supplied")
    for p in cfg.publishers:
        if p.staff_id == staff_id:
            if p.authorised:
                return AuthDecision(True, p,
                                    f"{p.label} authorised by {p.approved_by} "
                                    f"on {p.approved_at}")
            return AuthDecision(
                False, p,
                f"{p.label} is named as a publisher but is not approved: "
                f"{p.blocker or 'no approval recorded'}")
        if p.candidate_staff_id == staff_id:
            return AuthDecision(
                False, p,
                f"staff {staff_id} is only a candidate for '{p.label}' "
                f"({p.resolution}); a name match does not authorise "
                f"publishing")
    return AuthDecision(
        False, None,
        f"staff {staff_id} is not one of the three permitted publishers")


def authorised_publishers(cfg: PilotConfig) -> list[Publisher]:
    return [p for p in cfg.publishers if p.authorised]


# ---------------------------------------------------------------------------
# Who clicked Publish
# ---------------------------------------------------------------------------
#
# `resolve_publisher` answers "may this staff id publish". It is the right
# question for the 17:45 and 08:30 schedules, which have no human in them
# and read the staff id out of the queue row's `Publisher` column.
#
# It is NOT the whole question for the button. The Apps Script records
# `Session.getActiveUser().getEmail()` in `Requested By`, and until now
# nothing read it: the worker logged the address and then authorised the
# row's `Publisher` cell instead. So anybody with edit access to the
# workbook could type an approved publisher's name into that cell, click
# Publish, and send a task to an employee under somebody else's authority
# - and the only trace would be an address in an audit line nothing
# compared against anything.
#
# These two functions close that. They can only ever REFUSE: every gate
# that already applies still applies afterwards.

#: Why a click was refused. Reported verbatim so the sheet dialog, the
#: request tab's `Detail` column and the audit line all agree.
SESSION_OK = "OK"
SESSION_BLANK = "BLANK_SESSION_IDENTITY"
SESSION_UNREGISTERED = "UNREGISTERED_SESSION_IDENTITY"
SESSION_UNAPPROVED = "SESSION_IDENTITY_NOT_APPROVED"
SESSION_UNCONFIRMED = "UNCONFIRMED_SESSION_IDENTITY"
SESSION_MISMATCHED = "SESSION_IDENTITY_MISMATCHED"


@dataclass(frozen=True)
class SessionDecision:
    """May the person who clicked Publish publish this row?"""

    allowed: bool
    state: str
    publisher: Publisher | None
    reason: str

    def audit_event(self, *, email: str, at: str) -> dict:
        return {
            "event_type": "PUBLISH_CLICK_AUTHORISED" if self.allowed
                          else "PUBLISH_CLICK_DENIED",
            "session_email": normalise_email(email),
            "session_state": self.state,
            "actor_role": self.publisher.label if self.publisher else None,
            "actor_staff_id": self.publisher.staff_id if self.publisher
                              else None,
            "note": self.reason,
            "at": at,
        }


def resolve_session_email(cfg: PilotConfig, email: object) -> SessionDecision:
    """Which approved publisher owns this Google account, if any.

    Fails closed in all four ways the requirement names: a blank address
    (Apps Script returns '' when it cannot see the account), one no
    publisher has registered, one belonging to a publisher whose approval
    is absent, and one belonging to a named publisher with no address on
    file at all - the last reported as UNCONFIRMED rather than
    UNREGISTERED, because the two need different fixes.
    """
    e = normalise_email(email)
    if not e:
        return SessionDecision(
            False, SESSION_BLANK, None,
            "the Publish click carried no Google account. Apps Script "
            "returns a blank address when it cannot see the signed-in "
            "user, so nothing here can say who asked; nothing was "
            "published.")

    owner = next((p for p in cfg.publishers if p.owns_session(e)), None)
    if owner is None:
        named = [p.label for p in cfg.publishers if not p.session_emails]
        return SessionDecision(
            False, SESSION_UNREGISTERED, None,
            f"{e} is not registered as a publishing account for this "
            f"team. Registering one is a human act in the standing "
            f"approval file outside the repository."
            + (f" Named publishers with no account on file: "
               f"{', '.join(named)}." if named else ""))

    if not owner.authorised:
        return SessionDecision(
            False, SESSION_UNAPPROVED, owner,
            f"{e} belongs to {owner.label}, who is named as a publisher "
            f"but is not approved: "
            f"{owner.blocker or 'no approval recorded'}")

    return SessionDecision(
        True, SESSION_OK, owner,
        f"{e} is {owner.label} (staff {owner.staff_id}), approved by "
        f"{owner.approved_by} on {owner.approved_at}")


def authorise_click(cfg: PilotConfig, *, session_email: object,
                    row_publisher: object) -> SessionDecision:
    """The button's full authorisation: who asked, and on whose authority.

    The row's `Publisher` cell says under whose authority the task goes
    out, and it is what `sync_one` will check. If the person who clicked
    is not that publisher, the two disagree about who is sending the
    work, and the honest answer is to publish nothing rather than pick
    one of them.
    """
    decision = resolve_session_email(cfg, session_email)
    if not decision.allowed:
        return decision

    wanted = str(row_publisher or "").strip()
    if not wanted:
        return SessionDecision(
            False, SESSION_UNCONFIRMED, decision.publisher,
            f"the queue row names no Publisher, so there is no authority "
            f"to check {decision.publisher.label}'s click against.")

    if not _names_publisher(wanted, decision.publisher):
        return SessionDecision(
            False, SESSION_MISMATCHED, decision.publisher,
            f"the click came from {decision.publisher.label} but the "
            f"queue row is published under {wanted!r}. A publisher may "
            f"not send a task on another publisher's authority; correct "
            f"the Publisher column or let {wanted} click Publish.")

    return decision


def _names_publisher(cell: str, publisher: Publisher) -> bool:
    """Does the queue row's `Publisher` cell mean this publisher?

    The label as the sheet spells it, case and surrounding space
    ignored - or the bare staff id. The id is accepted because
    `run_queue_publisher.publisher_check` already resolves a digits-only
    cell that way, and a rule that read the cell differently here would
    authorise and refuse on two different readings of the same value.
    """
    if cell.casefold() == publisher.label.casefold():
        return True
    return cell.isdigit() and int(cell) == publisher.staff_id


# ---------------------------------------------------------------------------
# Structured task validation (requirements section 6, T02 and T03)
# ---------------------------------------------------------------------------

REQUIRED_FIELDS = (
    "assignee_staff_id", "task_title", "task_description", "deliverable",
    "acceptance_criteria", "priority_code", "due_at", "created_by_staff_id",
    "assigned_at",
)

REJECTED_AS_UNSTRUCTURED = "REJECTED_AS_UNSTRUCTURED"
ACCEPTED = "ACCEPTED"

_MIN_TITLE = 5
_MIN_TEXT = 10
_ISO_DT = re.compile(
    r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?(\.\d+)?"
    r"(Z|[+-]\d{2}:?\d{2})?$")


@dataclass
class ValidationResult:
    status: str
    errors: list[dict] = field(default_factory=list)
    normalised: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status == ACCEPTED

    def error_codes(self) -> list[str]:
        return [e["field"] for e in self.errors]

    def message(self) -> str:
        if self.ok:
            return "accepted"
        return "; ".join(f"{e['field']}: {e['detail']}" for e in self.errors)


def _err(field_name: str, detail: str) -> dict:
    return {"field": field_name, "detail": detail}


def _parse_dt(value) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str) or not _ISO_DT.match(value.strip()):
        return None
    try:
        return datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def validate_task(draft: dict, cfg: PilotConfig, *,
                  existing_refs: set[str] | None = None,
                  now: datetime | None = None) -> ValidationResult:
    """Check one proposed task against the structured-task rules.

    A draft that fails is REJECTED_AS_UNSTRUCTURED with every missing or
    invalid field named, never silently enqueued and never half-accepted.
    """
    errors: list[dict] = []
    now = now or datetime.now(SL)

    for name in REQUIRED_FIELDS:
        value = draft.get(name)
        if value is None or (isinstance(value, str) and not value.strip()):
            errors.append(_err(name, "required field is missing or empty"))

    title = (draft.get("task_title") or "").strip()
    if title and len(title) < _MIN_TITLE:
        errors.append(_err("task_title",
                           f"must be at least {_MIN_TITLE} characters"))
    for name in ("task_description", "deliverable", "acceptance_criteria"):
        text = (draft.get(name) or "").strip()
        if text and len(text) < _MIN_TEXT:
            errors.append(_err(
                name, f"must be at least {_MIN_TEXT} characters to be "
                      f"actionable"))

    # T02: the assignee must be one of the five pilot members.
    assignee = draft.get("assignee_staff_id")
    if assignee is not None and not cfg.is_member(assignee):
        errors.append(_err(
            "assignee_staff_id",
            f"staff {assignee} is not a member of "
            f"{('team ' + str(cfg.team_id)) if cfg.team_id is not None else 'this roster'}"))

    # T01: the publisher must be authorised. Checked here too, so a draft
    # cannot reach storage by skipping the gate.
    creator = draft.get("created_by_staff_id")
    decision = resolve_publisher(cfg, creator)
    if not decision.allowed:
        errors.append(_err("created_by_staff_id", decision.reason))

    code = draft.get("priority_code")
    level = cfg.priority(code)
    if code is not None and level is None:
        errors.append(_err(
            "priority_code",
            f"{code!r} is not one of "
            f"{', '.join(p.code for p in cfg.priorities)}"))
    elif level is not None and level.requires_justification:
        if not (draft.get("priority_justification") or "").strip():
            errors.append(_err(
                "priority_justification",
                f"{level.code} ({level.label}) requires a written "
                f"justification"))

    due = _parse_dt(draft.get("due_at"))
    if draft.get("due_at") is not None and due is None:
        errors.append(_err("due_at", "not a readable ISO timestamp"))
    assigned = _parse_dt(draft.get("assigned_at"))
    if draft.get("assigned_at") is not None and assigned is None:
        errors.append(_err("assigned_at", "not a readable ISO timestamp"))
    if due is not None and assigned is not None and due < assigned:
        errors.append(_err("due_at", "deadline is before the assignment time"))

    ref = draft.get("external_bp_ref")
    if ref is not None and existing_refs and ref in existing_refs:
        errors.append(_err("external_bp_ref",
                           f"{ref} is already in the queue"))

    if errors:
        return ValidationResult(REJECTED_AS_UNSTRUCTURED, errors)

    normalised = {
        "external_bp_ref": ref,
        "assignee_staff_id": int(assignee),
        "created_by_staff_id": int(creator),
        "task_title": title,
        "task_description": draft["task_description"].strip(),
        "deliverable": draft["deliverable"].strip(),
        "acceptance_criteria": draft["acceptance_criteria"].strip(),
        "priority_code": code,
        "priority_rank": level.rank,
        "priority_justification":
            (draft.get("priority_justification") or "").strip() or None,
        "due_at": due.isoformat(),
        "assigned_at": assigned.isoformat(),
        "current_status": ASSIGNED,
        "is_structured": True,
        "version": 1,
        "team_id": cfg.team_id,
    }
    return ValidationResult(ACCEPTED, [], normalised)


def publish_task(draft: dict, cfg: PilotConfig, *,
                 existing_refs: set[str] | None = None,
                 now: datetime | None = None) -> tuple[ValidationResult, dict]:
    """Validate a draft and build the audit event that records the attempt.

    Returns the result and the event. Storage is the caller's concern; this
    returns a rejection as data rather than raising, because a rejection must
    reach the assigner with its reasons, not vanish into a traceback.
    """
    now = now or datetime.now(SL)
    result = validate_task(draft, cfg, existing_refs=existing_refs, now=now)
    decision = resolve_publisher(cfg, draft.get("created_by_staff_id"))
    event = decision.audit_event(
        actor_staff_id=draft.get("created_by_staff_id"), at=now.isoformat())
    if not result.ok:
        event["event_type"] = "PUBLISH_REJECTED"
        event["note"] = result.message()
        event["metadata_json"] = {"errors": result.errors}
    return result, event


# ---------------------------------------------------------------------------
# Priority ordering (requirements section 6, T04)
# ---------------------------------------------------------------------------

_FAR_FUTURE = "9999-12-31T23:59:59"


def queue_sort_key(task: dict | TaskRecord, cfg: PilotConfig) -> tuple:
    """A total order: priority, then deadline, then assignment, then id.

    Unranked tasks sort after every ranked one rather than jumping to the
    front, and a missing deadline sorts last within its priority. The final
    `post_id` term makes the order total, so two runs over the same tasks
    always agree - the property test T04 relies on.
    """
    if isinstance(task, TaskRecord):
        code, rank = task.priority_code, task.priority_rank
        due, assigned, tid = task.due_at, task.assigned_at, task.post_id
    else:
        code = task.get("priority_code")
        rank = task.get("priority_rank")
        due, assigned = task.get("due_at"), task.get("assigned_at")
        tid = task.get("post_id") or task.get("task_id") or 0
    if rank is None:
        level = cfg.priority(code)
        rank = level.rank if level else None
    unranked = rank is None
    return (
        1 if unranked else 0,
        rank if rank is not None else 0,
        str(due or _FAR_FUTURE),
        str(assigned or _FAR_FUTURE),
        int(tid) if str(tid).isdigit() else 0,
    )


def order_queue(tasks: list, cfg: PilotConfig) -> list:
    """Tasks in the order the employee should work them."""
    return sorted(tasks, key=lambda t: queue_sort_key(t, cfg))


def queue_for_person(tasks: list, cfg: PilotConfig, staff_id: int) -> list:
    own = [t for t in tasks
           if (t.staff_id if isinstance(t, TaskRecord)
               else t.get("assignee_staff_id")) == staff_id]
    return order_queue(own, cfg)


def assign_queue_ranks(tasks: list, cfg: PilotConfig) -> list[dict]:
    """Per-assignee 1-based queue positions, for display only."""
    out = []
    by_person: dict[int, list] = {}
    for t in tasks:
        sid = (t.staff_id if isinstance(t, TaskRecord)
               else t.get("assignee_staff_id"))
        by_person.setdefault(sid, []).append(t)
    for sid in sorted(by_person, key=lambda v: (v is None, v)):
        for i, t in enumerate(order_queue(by_person[sid], cfg), start=1):
            ref = (t.bp_ref if isinstance(t, TaskRecord)
                   else t.get("external_bp_ref"))
            out.append({"assignee_staff_id": sid, "bp_ref": ref,
                        "queue_rank": i})
    return out


def change_priority(task: dict, *, new_code: str, actor_staff_id: int,
                    reason: str, cfg: PilotConfig,
                    now: datetime | None = None) -> tuple[dict, dict]:
    """Change a task's priority, with the audit event that justifies it.

    An override without an approver and a reason is refused: requirements
    section 6 makes both mandatory.
    """
    now = now or datetime.now(SL)
    level = cfg.priority(new_code)
    if level is None:
        raise ValueError(f"unknown priority {new_code!r}")
    if not (reason or "").strip():
        raise ValueError("a priority change requires a written reason")
    decision = resolve_publisher(cfg, actor_staff_id)
    if not decision.allowed:
        raise NotAuthorised(decision.reason)
    before = task.get("priority_code")
    updated = dict(task, priority_code=level.code, priority_rank=level.rank,
                   version=int(task.get("version", 1)) + 1)
    event = {
        "event_type": "PRIORITY_CHANGED",
        "task_ref": task.get("external_bp_ref"),
        "actor_staff_id": actor_staff_id,
        "actor_role": decision.publisher.label if decision.publisher else None,
        "previous_status": before, "new_status": level.code,
        "note": reason.strip(), "occurred_at": now.isoformat(),
        "origin": "MANUAL",
    }
    return updated, event


# ---------------------------------------------------------------------------
# Employee status updates (requirements section 7, T07 and T08)
# ---------------------------------------------------------------------------

class TransitionError(ValueError):
    """A status change that the state machine refuses."""


@dataclass
class StatusUpdate:
    task_ref: str
    staff_id: int
    new_status: str
    note: str = ""
    evidence_url: str = ""
    occurred_at: str | None = None
    actor_is_verifier: bool = False
    expected_version: int | None = None


def apply_status_update(task: dict, update: StatusUpdate, cfg: PilotConfig,
                        *, now: datetime | None = None) -> tuple[dict, dict]:
    """Apply one status update, or refuse it with a reason.

    The rules enforced here, in order:

    * an employee may update only their own task;
    * DONE_CLAIMED, and every other employee status, may only be set by the
      assignee - VERIFIED_COMPLETED and REVIEW_REQUIRED only by a verifier
      who is not the assignee, so a claim can never certify itself (T08);
    * PARTIAL, BLOCKED and NOT_DONE need an explanation;
    * the transition must be one the state machine allows;
    * `expected_version` must still match, or the update is a lost-update
      conflict and is refused (T15).
    """
    now = now or datetime.now(SL)
    current = task.get("current_status", ASSIGNED)
    target = update.new_status

    if target not in ALL_STATUSES:
        raise TransitionError(f"{target!r} is not a known status")

    owner = task.get("assignee_staff_id")
    if target in EMPLOYEE_STATUSES and update.staff_id != owner:
        raise NotAuthorised(
            f"staff {update.staff_id} may not update a task assigned to "
            f"staff {owner}")

    if target in VERIFIER_STATUSES:
        if not update.actor_is_verifier:
            raise NotAuthorised(
                f"{target} may only be set by an authorised verifier")
        if update.staff_id == owner:
            raise NotAuthorised(
                "the assignee may not verify their own task; an assigner "
                "must not silently certify the same task as independently "
                "verified")

    if target in EXPLANATION_REQUIRED and not (update.note or "").strip():
        raise TransitionError(
            f"{target} requires an explanation of what remains or what is "
            f"blocking")

    allowed = _TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise TransitionError(
            f"{current} -> {target} is not an allowed transition "
            f"(allowed: {', '.join(sorted(allowed)) or 'none'})")

    version = int(task.get("version", 1))
    if (update.expected_version is not None
            and update.expected_version != version):
        raise TransitionError(
            f"version conflict: the task is at version {version}, the update "
            f"was written against version {update.expected_version}; "
            f"re-read the task and apply the change again")

    updated = dict(task, current_status=target, version=version + 1,
                   last_update_at=update.occurred_at or now.isoformat())
    if update.evidence_url:
        updated["evidence_url"] = update.evidence_url
    event = {
        "event_type": "STATUS_UPDATED",
        "task_ref": update.task_ref,
        "actor_staff_id": update.staff_id,
        "actor_role": "VERIFIER" if update.actor_is_verifier else "ASSIGNEE",
        "previous_status": current, "new_status": target,
        "note": (update.note or "").strip(),
        "evidence_url": update.evidence_url or None,
        "occurred_at": update.occurred_at or now.isoformat(),
        "recorded_at": now.isoformat(),
        "origin": "MANUAL",
    }
    return updated, event


def allowed_transitions(current: str) -> frozenset[str]:
    return _TRANSITIONS.get(current, frozenset())


def is_credited(status: str) -> bool:
    """Does this status count as the employee completing work?

    Only VERIFIED_COMPLETED. A DONE claim is a claim; a system closure is the
    system's doing, never the employee's achievement (T09).
    """
    return status == VERIFIED_COMPLETED


# ---------------------------------------------------------------------------
# Mapping the legacy claim vocabulary onto the new statuses
# ---------------------------------------------------------------------------

#: `rules.normalise_claim` already reads the column-A vocabulary employees
#: type today. This maps those onto the new statuses *for reading only*. No
#: historical row is rewritten: the mapping is applied when a legacy task is
#: presented in the new queue, and the original text travels with it.
_CLAIM_TO_STATUS = {
    "DONE": DONE_CLAIMED,
    "IN_PROGRESS": IN_PROGRESS,
    "BLOCKED": BLOCKED,
    "ACKNOWLEDGED": ACKNOWLEDGED,
    "ON_HOLD": BLOCKED,
    "DISPUTED": REVIEW_REQUIRED,
    "CHALLENGED": REVIEW_REQUIRED,
}


def status_from_legacy_claim(claim: str | None, *, closed: bool = False,
                             system_closed: bool = False) -> str:
    """Read a legacy claim as a new status, without rewriting history."""
    if system_closed:
        return SYSTEM_CLOSED
    if claim in _CLAIM_TO_STATUS:
        return _CLAIM_TO_STATUS[claim]
    if claim in (None, "NO_CLAIM", "UNPARSEABLE"):
        return ASSIGNED
    return ASSIGNED


def task_from_record(rec: TaskRecord, cfg: PilotConfig,
                     claim: str | None = None,
                     system_closed: bool = False) -> dict:
    """Present an existing `person_board_post` task as a queue task."""
    return {
        "external_bp_ref": rec.bp_ref,
        "post_id": rec.post_id,
        "assignee_staff_id": rec.staff_id,
        "created_by_staff_id": rec.created_by_staff_id,
        "created_by": rec.created_by,
        "task_title": rec.title,
        "deliverable": rec.deliverable,
        "acceptance_criteria": rec.acceptance_criteria,
        "priority_code": rec.priority_code,
        "priority_rank": rec.priority_rank,
        "due_at": rec.due_at,
        "assigned_at": rec.assigned_at,
        "current_status": status_from_legacy_claim(
            claim, closed=rec.closed, system_closed=system_closed),
        "is_structured": bool(rec.title and rec.deliverable
                              and rec.acceptance_criteria
                              and rec.priority_code and rec.due_at),
        "evidence_url": rec.proof or None,
        "version": rec.version,
        "legacy_progress": rec.progress,
    }


def structure_errors(task: dict, cfg: PilotConfig) -> list[str]:
    """Which structured fields an existing task is missing."""
    missing = []
    for name, label in (("task_title", "title"),
                        ("deliverable", "deliverable"),
                        ("acceptance_criteria", "acceptance criteria"),
                        ("priority_code", "priority"),
                        ("due_at", "deadline")):
        value = task.get(name)
        if value is None or (isinstance(value, str) and not value.strip()):
            missing.append(label)
    return missing


def workday(d: date) -> bool:
    return d.weekday() < 5


def cutoff(work_date: date, at: time) -> datetime:
    """A wall-clock time on the work date, in the configured zone."""
    return datetime.combine(work_date, at, tzinfo=SL)
