"""Four id spaces, one person, and the join that must never be written.

The problem, concretely
----------------------
The PH Dashboard's Daily Task Register stores `employeeId`, and that is
`ph_allocation_employee.id`. The EOD engine works in
`staging_ai` `staff_id`. They are different numbers for the same person,
and for Team 18 they overlap in the worst possible way:

    daily_task."employeeId" = 153   is the team lead
    staging_ai  staff_id    = 153   is the Operations Manager

Of the five Team 18 `employeeId` values - 150, 151, 152, 153, 166 - only
153 exists as a `staff_id` at all. So

    JOIN staging_ai.person_board_post p ON p.staff_id = dt."employeeId"

drops four of the five employees and files the lead's end-of-day
submissions under the Operations Manager. It raises nothing. It returns
rows. A report built on it looks complete and is wrong about every
person in it.

The bridge
----------
`staffUserId` is the only id that appears in both systems:

    daily_task."employeeId"
      -> ph_allocation_employee.id              (ph_dashboard)
      -> ph_allocation_employee."staffUserId"
      -> staging_ai.ph_holder_staff_map.ph_staff_user_id
      -> .staff_id                              (order_management_copy)

Verified for all five Team 18 members on 2026-11-24:

    alloc 150 -> staffUser  94 -> staff 122
    alloc 151 -> staffUser  74 -> staff  85
    alloc 152 -> staffUser 230 -> staff 325
    alloc 153 -> staffUser 109 -> staff 136
    alloc 166 -> staffUser 254 -> staff 356

Note that `ph_holder_staff_map.ph_employee_id` is a FIFTH number (77, 86,
87, 101, 114) and is **not** the allocation id. It is not part of this
bridge and joining on it would fail differently.

What this module refuses to do
------------------------------
* **Guess.** An id that does not resolve is reported `UNRESOLVED`, with
  the step it failed at. It is never passed through, never matched on
  name, and never silently dropped - a person missing from a report is
  indistinguishable from a person with no work.
* **Authorise.** Every row of `ph_holder_staff_map` has
  `confirmed_at IS NULL` (B-07). These mappings may be used for READING
  and must not decide a notification, a write or a publish.
* **Hold a connection.** It takes rows that a caller fetched. Nothing
  here opens a database.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass

#: Resolution outcomes. A report prints these, so they are words.
RESOLVED = "RESOLVED"
UNRESOLVED_NO_ALLOC = "UNRESOLVED_NOT_IN_PH_ALLOCATION"
UNRESOLVED_NO_STAFF_USER = "UNRESOLVED_ALLOC_HAS_NO_STAFF_USER_ID"
UNRESOLVED_NO_MAP = "UNRESOLVED_NO_STAFF_MAP_FOR_STAFF_USER_ID"
AMBIGUOUS = "AMBIGUOUS_MORE_THAN_ONE_MATCH"

#: The id that joins the two databases. Named because the whole module
#: exists to stop anyone using a different one.
BRIDGE_COLUMN = "staffUserId"


class IdentityBridgeError(ValueError):
    """The bridge inputs are malformed. Refused rather than guessed."""


@dataclass(frozen=True)
class Identity:
    """One person, in every id space that names them."""

    #: `ph_allocation_employee.id`, which is `daily_task."employeeId"`.
    alloc_employee_id: int | None
    #: The bridge.
    staff_user_id: int | None
    #: `staging_ai` staff_id. None when unresolved.
    staff_id: int | None
    state: str
    #: Why, when `state` is not RESOLVED.
    detail: str = ""
    #: From `ph_holder_staff_map.match_basis`. Recorded, never trusted
    #: as authorisation.
    match_basis: str = ""
    #: True only when a human has signed the mapping off. B-07: nobody
    #: has, on any row, so this is False everywhere today.
    mapping_confirmed: bool = False
    #: `ph_allocation_employee.name` - the LIVE allocation's own spelling.
    #:
    #: A DISPLAY value and nothing else. It is never matched on, never
    #: bridged on and never used to resolve anybody: resolution goes
    #: through `staffUserId` alone, because a name match is how one EOD
    #: was already attributed to the wrong person. It is carried because
    #: a report has an `Employee Name` column and the only other source
    #: of a name is each team's git-ignored registry - which can fall
    #: behind the allocation. Team 19's had: on 2026-12-02 it listed 4 of
    #: that team's 6 live members, so two people were reported as
    #: `staff 135` and `staff 134` while filing work every day.
    alloc_name: str = ""

    @property
    def is_resolved(self) -> bool:
        return self.state == RESOLVED and self.staff_id is not None

    def as_cells(self) -> dict:
        """The identity columns a report shows."""
        return {
            "Staff ID": self.staff_id if self.is_resolved
            else "NOT_VERIFIABLE",
            "PH Employee ID": (self.alloc_employee_id
                               if self.alloc_employee_id is not None
                               else "NOT_VERIFIABLE"),
            "Staff User ID": (self.staff_user_id
                              if self.staff_user_id is not None
                              else "NOT_VERIFIABLE"),
            "Identity State": self.state,
            "Mapping Basis": self.match_basis or "NOT_VERIFIABLE",
            "Mapping Confirmed": "YES" if self.mapping_confirmed else "NO",
        }


# ---------------------------------------------------------------------------
# The two queries the caller runs. Parameterised, read-only.
# ---------------------------------------------------------------------------

#: ph_dashboard. Bind %(team_id)s.
ALLOC_SQL = """
SELECT e.id   AS alloc_employee_id,
       e."staffUserId" AS staff_user_id,
       e.name AS alloc_name
  FROM ph_allocation_employee e
 WHERE e.team_id = %(team_id)s
 ORDER BY e.id
"""

#: order_management_copy. Bind %(staff_user_ids)s.
MAP_SQL = """
SELECT m.ph_staff_user_id AS staff_user_id,
       m.staff_id,
       m.staff_name,
       m.match_basis,
       m.confirmed_at
  FROM staging_ai.ph_holder_staff_map m
 WHERE m.ph_staff_user_id = ANY(%(staff_user_ids)s)
"""


def build(alloc_rows: list[dict] | None,
          map_rows: list[dict] | None,
          *, superseded_ids: dict | None = None) -> dict[int, Identity]:
    """`{alloc_employee_id: Identity}` from the two readings.

    **None means the source did not answer**, and is not the same as an
    empty list. A failed read gives every person `UNRESOLVED` with a
    reason naming the source, so the caller reports NOT_VERIFIABLE
    rather than a roster of people who appear to have no identity.

    `superseded_ids` is `{live staff_user_id: [older ids]}` for people
    whose PH Dashboard id has been reissued and whose
    `ph_holder_staff_map` row still carries the old one. It is consulted
    ONLY when the live id matches nothing, and it supplies no identity of
    its own: the `staff_id` still comes from the map ROW found under the
    older id, so configuration can say "these two ids are one person"
    and can never say who that person is. A map row reached this way is
    marked in `match_basis`, so nothing downstream can mistake it for a
    direct hit.

    Thuwaraga is the case this exists for: `ph_allocation_employee` 144
    carries `staffUserId` 229, her only map row carries the superseded
    122, and she was therefore dropped from every Team 19 report while
    filing 294 work cards.
    """
    if alloc_rows is None:
        raise IdentityBridgeError(
            "ph_allocation_employee could not be read, so no identity can "
            "be resolved. A source that did not answer is not an empty "
            "team.")

    by_staff_user: dict[int, list[dict]] = {}
    if map_rows is not None:
        for row in map_rows:
            try:
                suid = int(row["staff_user_id"])
            except (KeyError, TypeError, ValueError):
                continue
            by_staff_user.setdefault(suid, []).append(row)

    out: dict[int, Identity] = {}
    for row in alloc_rows:
        try:
            alloc_id = int(row["alloc_employee_id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise IdentityBridgeError(
                f"allocation row {row!r} has no usable id ({exc!r})"
            ) from exc

        raw_suid = row.get("staff_user_id")
        if raw_suid is None:
            out[alloc_id] = Identity(
                alloc_employee_id=alloc_id, staff_user_id=None,
                staff_id=None, state=UNRESOLVED_NO_STAFF_USER,
                detail=f"ph_allocation_employee {alloc_id} has no "
                       f"{BRIDGE_COLUMN}, so there is nothing to bridge on")
            continue
        suid = int(raw_suid)

        if map_rows is None:
            out[alloc_id] = Identity(
                alloc_employee_id=alloc_id, staff_user_id=suid,
                staff_id=None, state=UNRESOLVED_NO_MAP,
                detail="ph_holder_staff_map could not be read; the "
                       "staff_id is unknown, not absent")
            continue

        matches = by_staff_user.get(suid, [])
        via = None
        if not matches:
            #: Only now, and only for an id the operator has recorded as
            #: the same person's older one.
            for older in (superseded_ids or {}).get(suid, ()) or ():
                found = by_staff_user.get(int(older), [])
                if found:
                    matches, via = found, int(older)
                    break
        if not matches:
            out[alloc_id] = Identity(
                alloc_employee_id=alloc_id, staff_user_id=suid,
                staff_id=None, state=UNRESOLVED_NO_MAP,
                detail=f"no ph_holder_staff_map row for "
                       f"{BRIDGE_COLUMN} {suid}")
            continue
        if len({int(m["staff_id"]) for m in matches}) > 1:
            out[alloc_id] = Identity(
                alloc_employee_id=alloc_id, staff_user_id=suid,
                staff_id=None, state=AMBIGUOUS,
                detail=f"{BRIDGE_COLUMN} {suid} maps to staff ids "
                       f"{sorted({int(m['staff_id']) for m in matches})}; "
                       f"refusing to choose one")
            continue

        m = matches[0]
        basis = str(m.get("match_basis") or "")
        if via is not None:
            #: Say so, every time it is read. `staff_user_id` stays the
            #: LIVE id, because that is what the allocation says today.
            basis = (f"{basis or 'UNSTATED'} via superseded "
                     f"{BRIDGE_COLUMN} {via}")
        out[alloc_id] = Identity(
            alloc_employee_id=alloc_id, staff_user_id=suid,
            staff_id=int(m["staff_id"]), state=RESOLVED,
            match_basis=basis,
            detail=("" if via is None else
                    f"resolved through the recorded superseded "
                    f"{BRIDGE_COLUMN} {via}; the staff_id came from that "
                    f"map row, not from configuration"),
            mapping_confirmed=m.get("confirmed_at") is not None)

    #: One pass, after the loop, so the display name reaches every
    #: identity above - resolved, unresolved and ambiguous alike - without
    #: being threaded through six construction sites where it could be
    #: forgotten on exactly the branch that needs it most.
    names = {}
    for row in alloc_rows:
        try:
            names[int(row["alloc_employee_id"])] = str(
                row.get("alloc_name") or "").strip()
        except (KeyError, TypeError, ValueError):
            continue
    for alloc_id, ident in list(out.items()):
        name = names.get(alloc_id, "")
        if name:
            out[alloc_id] = dataclasses.replace(ident, alloc_name=name)
    return out


def by_staff_id(identities: dict[int, Identity]) -> dict[int, Identity]:
    """Reverse the map, for a caller working in `staff_id`.

    Raises on a collision rather than letting one person's work land
    under another's row.
    """
    out: dict[int, Identity] = {}
    for ident in identities.values():
        if not ident.is_resolved:
            continue
        if ident.staff_id in out:
            raise IdentityBridgeError(
                f"staff_id {ident.staff_id} is claimed by allocation ids "
                f"{out[ident.staff_id].alloc_employee_id} and "
                f"{ident.alloc_employee_id}; one person's work would be "
                f"reported under the other's name")
        out[ident.staff_id] = ident
    return out


def unresolved(identities: dict[int, Identity]) -> list[Identity]:
    """Everyone the bridge could not resolve. Never silently dropped."""
    return [i for i in identities.values() if not i.is_resolved]


def assert_no_naive_join(alloc_employee_ids, staff_ids) -> None:
    """Shout if someone treats an allocation id as a staff id.

    Called by the tests with the real Team 18 values. `employeeId` 153
    IS a valid `staff_id` - belonging to somebody else - so a naive join
    produces rows and no error, and this is the only place that can say
    so out loud.
    """
    overlap = sorted(set(map(int, alloc_employee_ids))
                     & set(map(int, staff_ids)))
    if overlap:
        raise IdentityBridgeError(
            f"allocation ids {overlap} are ALSO valid staff ids belonging "
            f"to other people. Joining daily_task.\"employeeId\" to "
            f"staff_id would attribute their work to whoever holds that "
            f"staff id. Use the {BRIDGE_COLUMN} bridge.")
