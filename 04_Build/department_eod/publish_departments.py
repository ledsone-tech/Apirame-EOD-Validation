"""Which departments may enrol a saved task for publication, and why not.

`publish_enroll` writes the PUBLISH_REQUESTED row. This module decides
whether it is allowed to, per department, from facts that already exist
elsewhere in the codebase rather than from a list typed here.

The instruction was to extend automatic enrolment to all five PH teams
and every other supported department, using each one's verified
publishing contract, and to leave a department DISABLED with its exact
blocker where that contract is not verified - not marked enabled.

So this module is deliberately a set of GATES, not a roster. Adding a
department is not an edit here: it is approving that department's Task
ID namespace for automatic issuing and arming its own switch. Nothing
below can be satisfied by editing this file.

THE GATES, and why each one is load-bearing

1. A publishing contract must exist. `publish_profile` has to know the
   department, which gives its bot identity and its `source_ref` prefix.
   Without those two there is no way to write a request the worker can
   act on, and no way for `existing_submission` to recognise the task
   again afterwards.

2. The Task ID namespace must be AUTOMATIC. This is the gate that
   actually stops six of the seven, and it is not a technicality. A
   publish request is keyed on a Task ID; the worker rejects a queue row
   without one; and the dashboard cannot issue one, because
   `sheet_writer.PROTECTED_COLUMNS` forbids it. Under MANUAL_ONLY the
   issuer writes no cell at all and exits 3 - by approval, per team,
   on a dated written instruction. A department whose namespace is
   MANUAL_ONLY therefore has no route from "task saved on the dashboard"
   to "task has an id", and enrolling it would produce a request the
   worker must refuse.

   Flipping MANUAL_ONLY to AUTOMATIC is a decision about who may mint
   identifiers in a shared board, taken per team and recorded with its
   approver. It is NOT implied by approval to publish automatically, and
   this module will not infer it.

3. The department's OWN switch must be armed. Approving one department
   does not approve the next: the whole point of a per-department switch
   is that a mistake in one department's mapping cannot reach another's
   board. The legacy global switch arms team18 only, because that is the
   department it was introduced for and the one it is already set for in
   production.

What this module does NOT gate on, and why: worker liveness. A request
for a department whose worker is stopped is not wrong, it is waiting -
the row is durable, and the worker picks it up when it next runs. Making
liveness a gate would mean refusing to record intent during a restart.
`publish_enroll.worker_health` reports it instead, and the page says so.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from collector import task_id_namespace as tn

try:  # the publishing contract; absent in a few unit contexts
    from collector import publish_profile as pp
except Exception:  # pragma: no cover - exercised by the import test
    pp = None


#: The global switch, kept for the deployment that already has it set.
#: It arms team18 and nothing else - see gate 3.
GLOBAL_SWITCH = "DEPARTMENT_EOD_ENROL_PUBLISH"

#: The department whose switch the global one stands in for.
GLOBAL_SWITCH_TEAM = "team18"

#: Per-department switch, e.g. DEPARTMENT_EOD_ENROL_PUBLISH_TEAM19.
SWITCH_PREFIX = "DEPARTMENT_EOD_ENROL_PUBLISH_"

_ON = ("1", "true", "yes", "on")

#: Readiness states.
READY = "READY"
NO_CONTRACT = "NO_CONTRACT"
NAMESPACE_MANUAL = "NAMESPACE_MANUAL"
NOT_ARMED = "NOT_ARMED"
UNKNOWN = "UNKNOWN"

#: Human labels, so the page does not have to spell them.
LABEL = {
    "team18": "Team 18 / Utharsika",
    "team19": "Team 19 / Thuwaraga",
    "team20": "Team 20 / Renuha",
    "team22": "Team 22 / Jubista",
    "team23": "Team 23 / Jasmini",
    "dm": "Digital Marketing",
    "ebay": "eBay",
}


def switch_for(key: str) -> str:
    """The environment variable that arms this one department."""
    return SWITCH_PREFIX + str(key).strip().upper()


def is_armed(key: str) -> bool:
    """True when this department's own switch is set to an on-value.

    The global switch counts for team18 only. A department that has
    never been approved must not become armed because someone set the
    original flag for a different team.
    """
    key = str(key).strip().lower()
    if os.environ.get(switch_for(key), "").strip().lower() in _ON:
        return True
    if key == GLOBAL_SWITCH_TEAM:
        return os.environ.get(GLOBAL_SWITCH, "").strip().lower() in _ON
    return False


@dataclass(frozen=True)
class Readiness:
    """Whether one department may enrol, and the exact reason if not."""

    key: str
    label: str
    state: str
    reason: str
    switch: str
    armed: bool = False
    has_contract: bool = False
    queue_ref_prefix: str = ""
    bot: str = ""
    namespace_prefix: str = ""
    issuing: str = ""
    approval: str = ""
    approved_by: str = ""

    @property
    def enrollable(self) -> bool:
        """Only READY may write a request. Every other state is a no."""
        return self.state == READY

    @property
    def blocker(self) -> str:
        """The reason, or an empty string when there is nothing owed."""
        return "" if self.enrollable else self.reason


def known_departments() -> tuple:
    """Every department with a publishing contract, in a stable order."""
    if pp is None:
        return ()
    try:
        keys = sorted(pp.load_profiles())
    except Exception:
        return ()
    # PH teams first in team order, then the rest alphabetically: the
    # page reads as the organisation does, not as ASCII does.
    teams = sorted(k for k in keys if k.startswith("team"))
    return tuple(teams + sorted(k for k in keys if not k.startswith("team")))


def readiness(key: str) -> Readiness:
    """Judge one department against the three gates, in order."""
    key = str(key).strip().lower()
    label = LABEL.get(key, key)
    switch = switch_for(key)

    # Gate 1 - a publishing contract.
    profile = None
    if pp is not None:
        try:
            profile = pp.get_profile(key)
        except Exception:
            profile = None
    if profile is None:
        return Readiness(
            key=key, label=label, state=NO_CONTRACT, switch=switch,
            armed=is_armed(key),
            reason=("No publishing contract: `publish_profile` has no "
                    "entry for this department, so there is no bot "
                    "identity and no source_ref prefix to write a "
                    "request with, and nothing could recognise the task "
                    "again afterwards."))

    prefix = getattr(profile, "queue_ref_prefix", "") or ""
    bot = getattr(profile, "bot", "") or ""

    # Gate 2 - the Task ID namespace must issue automatically.
    try:
        ns = tn.namespace(key)
    except Exception as exc:
        return Readiness(
            key=key, label=label, state=UNKNOWN, switch=switch,
            armed=is_armed(key), has_contract=True,
            queue_ref_prefix=prefix, bot=bot,
            reason=(f"Task ID namespace could not be read "
                    f"({type(exc).__name__}), so whether this department "
                    f"can issue an id automatically is unknown. Unknown "
                    f"is not treated as permission."))

    common = dict(
        key=key, label=label, switch=switch, armed=is_armed(key),
        has_contract=True, queue_ref_prefix=prefix, bot=bot,
        namespace_prefix=ns.prefix, issuing=ns.issuing,
        approval=ns.state, approved_by=ns.approved_by or "")

    if ns.issuing != tn.AUTOMATIC:
        return Readiness(
            state=NAMESPACE_MANUAL,
            reason=(f"Task ID namespace {ns.prefix} is {ns.issuing}, not "
                    f"{tn.AUTOMATIC} ({ns.state}"
                    + (f" by {ns.approved_by}" if ns.approved_by else "")
                    + f"). Under {ns.issuing} the issuer writes no cell, "
                    f"so a task saved on the dashboard never receives a "
                    f"Task ID - and a publish request is keyed on one. "
                    f"Automatic enrolment needs this namespace approved "
                    f"for automatic issuing first; that is a decision "
                    f"about who may mint ids on a shared board, and it "
                    f"is not implied by approval to publish."),
            **common)

    # Gate 3 - this department's own switch.
    if not is_armed(key):
        return Readiness(
            state=NOT_ARMED,
            reason=(f"Contract and namespace are both in order; the "
                    f"department is not armed. Set {switch} to arm it. "
                    f"Approving one department does not arm another, so "
                    f"a wrong mapping in one cannot reach another's "
                    f"board."),
            **common)

    return Readiness(
        state=READY,
        reason=(f"Armed. A confirmed save writes one PUBLISH_REQUESTED "
                f"row for {bot}, keyed {prefix}<Task ID>."),
        **common)


def all_readiness() -> dict:
    """Every known department judged, for the page and the report."""
    return {k: readiness(k) for k in known_departments()}


def enrolled_departments() -> tuple:
    """Just the keys that may write a request right now."""
    return tuple(k for k, r in all_readiness().items() if r.enrollable)


def blockers() -> dict:
    """Department -> exact blocker, for every department that has one."""
    return {k: r.reason for k, r in all_readiness().items()
            if not r.enrollable}
