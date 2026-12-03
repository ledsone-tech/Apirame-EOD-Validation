"""Was the person who CLICKED Publish actually the approved publisher?

The policy
----------
Decided 2026-11-30: on PH teams 19, 22 and 23 the **team lead publishes
tasks for any member of their own team**. A member does not publish.
Cross-team publishing is refused. That is the existing
approved-publisher model, so `task_queue.resolve_publisher` stays
exactly as it is and nothing here replaces it.

What this adds, and why it is needed
------------------------------------
`run_queue_publisher.publisher_check` authorises **the name in the
`Publisher` column**. It resolves that label to a `staff_id` and asks
`resolve_publisher`. The label is a **spreadsheet cell**, editable by
everyone who can edit the sheet - so any member can type the lead's name
into it and publish as her. The task would be attributed to the lead and
land on a member's My Work sheet, with nothing in the record showing who
actually clicked.

That is acceptable on Team 18, where the three approved publishers are
the only names that work and all three are senior. It is not acceptable
as the authorisation for a queue a whole team edits.

So this module answers a different question: not *"is this name allowed
to publish"* but *"is the person who clicked the one that name belongs
to"*. Both must hold.

| Signal | Trust | Why |
|---|---|---|
| `Publisher` cell | **NO** | editable by anyone with sheet access |
| `Assigned To` cell | **NO** | same |
| `Requested By` on `Publish Requests` | **YES** | written by Apps Script from `Session.getActiveUser().getEmail()` when the member clicks, not read from a cell |

`team<N>_queue_request.gs` already captures it:

    try { who = Session.getActiveUser().getEmail() || ''; } catch (e) { who = ''; }

Nothing on the sheet can change that value. It is the only identity in
the path a member cannot forge, so it is the only one accepted here.

**An empty string is a refusal, not a default.** `getActiveUser()`
returns `''` when the script cannot see the user, and "we could not tell
who you are" must never resolve to "allow".

The missing data, and it is a data problem not a code one
---------------------------------------------------------
This needs an authoritative **email -> staff_id** mapping. As at
2026-11-30 **none exists** for any member or lead of these three teams:

* `staging_ai.ph_holder_staff_map` - no email column at all;
* `staging_ai.v_person_links` - no email column;
* `staging_ai.website_staff_sheet` - has one, holds 7 rows, and none of
  the 11 members of these teams.

So the registry is an argument. Handed an empty one this refuses
everybody, which is the correct behaviour today and the reason nothing
here activates anything. Under the chosen policy only **three** people
need an entry - one lead per team - not all eleven.

`staff_id` versus `ph_staff_user_id`
------------------------------------
`staff_id` is canonical and is what attribution uses.
`ph_staff_user_id` identifies a person inside the PH Dashboard only. The
two numeric values are **never** equated, and this module consumes
`staff_id` exclusively. The trap is live: `122` is both the team 19
lead's STALE `ph_staff_user_id` and a Team 18 member's `staff_id`.

Team 18 is unaffected
---------------------
Nothing calls this for Team 18. Its publisher check is unchanged, and
`require_session_identity` is opt-in per team.
"""

from __future__ import annotations

from dataclasses import dataclass

#: The clicker is a confirmed, approved publisher for this team.
OK = "OK"
#: Apps Script could not see who clicked. Refused, never defaulted.
NO_SESSION_IDENTITY = "NO_SESSION_IDENTITY"
#: The email is not linked to a canonical staff_id by any authoritative
#: source. An email is not an identity until something says whose it is.
EMAIL_NOT_REGISTERED = "EMAIL_NOT_IN_IDENTITY_REGISTRY"
#: Linked, but only as a candidate - a name match, `confirmed_by NULL`.
#: "A name match does not authorise publishing" (B-07) applies here too.
IDENTITY_NOT_CONFIRMED = "IDENTITY_NOT_CONFIRMED"
#: A confirmed person who is not an approved publisher for this team.
NOT_APPROVED_PUBLISHER = "NOT_AN_APPROVED_PUBLISHER_FOR_THIS_TEAM"
#: The clicker is approved, but the `Publisher` cell names somebody else.
#: Refused rather than silently preferring one: the two disagree about
#: who is sending work to an employee, and that needs a human.
CELL_DISAGREES = "PUBLISHER_CELL_NAMES_SOMEBODY_ELSE"


@dataclass(frozen=True)
class Identity:
    """One person as an authoritative registry states them."""

    email: str
    staff_id: int
    team_key: str
    confirmed: bool
    basis: str = ""


@dataclass(frozen=True)
class Decision:
    allowed: bool
    code: str
    reason: str
    #: Who to attribute the submission to. Set only when `allowed`, so a
    #: refusal cannot be read for an id.
    publisher_staff_id: int | None = None


def _norm(email: str | None) -> str:
    return str(email or "").strip().lower()


def registry_from_rows(rows: list[dict]) -> dict[str, Identity]:
    """Build the email lookup, lower-cased.

    A duplicate email mapping to two different staff ids is DROPPED, not
    resolved: two people behind one login is an identity defect, and
    picking either would attribute somebody's work to the wrong person.
    """
    seen: dict[str, Identity] = {}
    clashes: set[str] = set()
    for r in rows:
        email = _norm(r.get("email"))
        if not email or r.get("staff_id") is None:
            continue
        ident = Identity(email=email, staff_id=int(r["staff_id"]),
                         team_key=str(r.get("team_key") or ""),
                         confirmed=bool(r.get("confirmed")),
                         basis=str(r.get("basis") or ""))
        if email in seen and seen[email].staff_id != ident.staff_id:
            clashes.add(email)
            continue
        seen[email] = ident
    for email in clashes:
        seen.pop(email, None)
    return seen


def check(*,
          team_key: str,
          requester_email: str | None,
          registry: dict[str, Identity],
          approved_staff_ids: frozenset[int],
          publisher_cell_staff_id: int | None = None) -> Decision:
    """May the person who clicked publish on this team's queue?

    Checked in a fixed order, and a refusal names the FIRST thing wrong -
    a bare "blocked" is what makes somebody try a different name.

    `approved_staff_ids` comes from the team's own configuration via
    `task_queue.authorised_publishers`, so this never decides WHO is
    approved; it only decides whether the clicker is one of them.

    `publisher_cell_staff_id` is the `Publisher` column resolved to an
    id, passed only to be CROSS-CHECKED. It is never the basis of the
    decision, and a disagreement is refused rather than resolved.
    """
    email = _norm(requester_email)
    if not email:
        return Decision(
            False, NO_SESSION_IDENTITY,
            "the publish request carries no session identity. Apps Script "
            "writes Session.getActiveUser().getEmail() when the lead "
            "clicks; an empty value means it could not tell who they "
            "were, which is a refusal and never a default")

    who = registry.get(email)
    if who is None:
        return Decision(
            False, EMAIL_NOT_REGISTERED,
            f"{email} is not linked to a canonical staff_id by any "
            f"authoritative source, so there is nobody to attribute this "
            f"submission to. Guessing from the name is forbidden")

    if not who.confirmed:
        return Decision(
            False, IDENTITY_NOT_CONFIRMED,
            f"{email} maps to staff {who.staff_id} only as a CANDIDATE "
            f"({who.basis or 'unconfirmed'}). A name match does not "
            f"authorise publishing; confirm the mapping first")

    if who.team_key and who.team_key != team_key:
        return Decision(
            False, NOT_APPROVED_PUBLISHER,
            f"staff {who.staff_id} belongs to {who.team_key}, not to "
            f"{team_key}; one team's lead may not publish into another "
            f"team's queue")

    if who.staff_id not in approved_staff_ids:
        return Decision(
            False, NOT_APPROVED_PUBLISHER,
            f"staff {who.staff_id} is not an approved publisher for "
            f"{team_key}. On this team the lead publishes; a member "
            f"clicking Publish is refused even on their own task")

    if (publisher_cell_staff_id is not None
            and publisher_cell_staff_id != who.staff_id):
        return Decision(
            False, CELL_DISAGREES,
            f"staff {who.staff_id} clicked Publish, but the Publisher "
            f"cell names staff {publisher_cell_staff_id}. The two "
            f"disagree about who is sending this work, so nothing is "
            f"published - correct the cell rather than the click")

    return Decision(
        True, OK,
        f"staff {who.staff_id} is an approved publisher for {team_key} "
        f"and is the person who clicked",
        publisher_staff_id=who.staff_id)
