"""Who a Central Task Queue row is actually assigned to.

The queue tab's `Assigned To` column holds **a name typed by a lead** and
no id of any kind. So for a queue row a name is not a convenience, it is
the only key there is - and until 2026-12-03 nothing resolved it:

  * `run_three_source_checkpoint._collect` read the queue through
    `rlc.operational_sheet_id()` without rebinding `rlc`'s own globals, so
    **every team read TEAM 18's queue tab** - measured, not inferred;
  * `mine_queue` then filtered on `assigned_to` being merely NON-EMPTY,
    never on it being *this* employee; and
  * `source_reconcile.reconcile` defaulted
    `staff_id=row.get("staff_id", staff_id)` to **whichever employee was
    being processed**, and the queue has no `staff_id` column, so that
    default always fired.

Together: one queue row was attributed to every member of every team.
`BP-479516` has exactly one owner yet appeared on all five workbooks under
five different people.

WHAT THIS MODULE WILL NOT DO
----------------------------
`identity_bridge.Identity.alloc_name` carries a hard-won warning: a name
is "never matched on, never bridged on and never used to resolve
anybody... because a name match is how one EOD was already attributed to
the wrong person". That rule is about bridging **id spaces** - a person
who already has an `alloc_employee_id` must be resolved through
`staffUserId`, never by spelling. It is not about this column, which has
no id to bridge from.

This module therefore resolves names, and it keeps that warning by being
deliberately unclever:

  * matching is **exact on a normalised string**. There is no fuzzy
    matching, no edit distance, no prefix or substring rule, and no
    initial expansion. Two members of *different* teams in the live
    roster have normalised names where one is a strict substring of the
    other (they differ only by a leading syllable), so any substring or
    near-match rule would silently swap two real people the moment a row
    were read against the wrong team's roster - which is precisely the
    bug being fixed.
  * normalisation is limited to what cannot change identity: Unicode
    NFKC, non-breaking and zero-width space removal, whitespace
    collapse, and case folding. **Punctuation is not stripped**, because
    `X (Jaf)` and `X Jaffna` are not the same string and pretending
    otherwise is a guess; a real abbreviation is declared as an alias by
    a human instead.
  * every alias is **explicit and declared**, keyed to a `staff_id` and
    not to another name, so an alias can never point at two people.
  * more than one candidate is `AMBIGUOUS` and resolves to **nobody**.
    The first match is never taken.
  * a name absent from the team's roster is `NOT_ON_TEAM` and resolves to
    nobody, however confident it looks.
  * an empty cell is `NO_NAME` and resolves to nobody. There is **no
    fallback to the employee being processed**, which was the defect.

An unresolved row is reported, not dropped and not reassigned: the caller
renders it `NOT_VERIFIABLE` and the verdict column says `REVIEW`.

Ids are a **check, not the key** (requirement 10): once a name resolves,
`verify_against_roster` confirms the staff id it produced is one this
team's registry actually lists. A mismatch downgrades the result to
unresolved rather than overriding the name.

THE ROSTER
----------
`ph_allocation_employee WHERE team_id = N` is the authority for
membership, and each team's git-ignored `config/<team>_mywork_sources.json`
is the verified cache of it. Both carry names, so neither is committed and
neither is quoted in this file. Aliases live in a git-ignored file too;
see `config/queue_assignee_aliases.example.json`.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------------------
# states
# ---------------------------------------------------------------------------

RESOLVED = "RESOLVED"
NO_NAME = "UNRESOLVED_NO_NAME_IN_QUEUE_ROW"
NOT_ON_TEAM = "UNRESOLVED_NAME_NOT_ON_THIS_TEAM"
AMBIGUOUS = "UNRESOLVED_AMBIGUOUS_NAME"
ID_CONFLICT = "UNRESOLVED_NAME_AND_ID_DISAGREE"

#: Declaration order is report order, and the tests pin it.
STATES: tuple = (RESOLVED, NO_NAME, NOT_ON_TEAM, AMBIGUOUS, ID_CONFLICT)

NOT_VERIFIABLE = "NOT_VERIFIABLE"

#: Spaces that are not spaces, and marks that carry no identity.
_BLANKS = {
    " ": " ",      # no-break space
    " ": " ",      # figure space
    " ": " ",      # narrow no-break space
    "​": "",       # zero-width space
    "‌": "",       # zero-width non-joiner
    "‍": "",       # zero-width joiner
    "﻿": "",       # BOM / zero-width no-break
}

_WS = re.compile(r"\s+")


def normalise(name) -> str:
    """The comparison form of a typed name.

    Case, surrounding and repeated whitespace, exotic spaces and Unicode
    composition differences are harmless: they cannot make one person into
    another. Everything else is left alone on purpose - see the module
    docstring on why punctuation survives.
    """
    text = "" if name is None else str(name)
    text = unicodedata.normalize("NFKC", text)
    for bad, good in _BLANKS.items():
        text = text.replace(bad, good)
    return _WS.sub(" ", text).strip().casefold()


# ---------------------------------------------------------------------------
# roster
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Member:
    """One person on one team, as the verified registry lists them."""

    staff_id: int
    employee: str                      #: display only, never compared raw
    team_key: str
    team_id: int | None = None
    alloc_employee_id: int | None = None
    staff_user_id: int | None = None
    mapping_state: str = ""
    mapping_confirmed: bool = False

    @property
    def norm(self) -> str:
        return normalise(self.employee)


@dataclass(frozen=True)
class Assignment:
    """The outcome of resolving one queue row's `Assigned To`."""

    raw_name: str
    state: str
    member: Member | None = None
    detail: str = ""
    #: every candidate considered, when the answer was AMBIGUOUS
    candidates: tuple = field(default_factory=tuple)
    #: True when an explicit alias, not the roster spelling, matched
    via_alias: bool = False

    @property
    def is_resolved(self) -> bool:
        return self.state == RESOLVED and self.member is not None

    @property
    def staff_id(self):
        """The staff id, or None. Never a fallback, never a guess."""
        return self.member.staff_id if self.is_resolved else None

    @property
    def cell(self) -> str:
        """What a report shows for the assignee."""
        if self.is_resolved:
            return self.member.employee
        return NOT_VERIFIABLE

    def note(self) -> str:
        """One line of why, for the log and the verdict reason."""
        if self.is_resolved:
            return (f"assigned to staff {self.member.staff_id}"
                    f"{' via declared alias' if self.via_alias else ''}")
        return f"{self.state}: {self.detail}" if self.detail else self.state


def members_from_sources(registry: dict, team_key: str) -> list[Member]:
    """The team's roster, from its own verified `*_mywork_sources.json`.

    `sources` is the list each entry of which was checked against
    `ph_allocation_employee` and `ph_holder_staff_map` when the file was
    built. `unresolved_members` are people the registry knows it could not
    map; they are NOT roster entries here, because giving them a staff id
    is the guess this module refuses to make.
    """
    out = []
    for row in (registry.get("sources") or []):
        sid = row.get("staff_id")
        name = str(row.get("employee") or "").strip()
        if sid is None or not name:
            continue
        out.append(Member(
            staff_id=int(sid),
            employee=name,
            team_key=team_key,
            team_id=registry.get("team_id"),
            alloc_employee_id=row.get("alloc_employee_id"),
            staff_user_id=row.get("staff_user_id"),
            mapping_state=str(row.get("mapping_state") or ""),
            mapping_confirmed=bool(row.get("mapping_confirmed")),
        ))
    return out


# ---------------------------------------------------------------------------
# aliases
# ---------------------------------------------------------------------------

def load_aliases(path: Path | None, team_key: str) -> dict[str, int]:
    """Declared spellings for one team: normalised name -> staff_id.

    Keyed to a staff id rather than to another name, so an alias cannot
    chain, cannot loop and cannot resolve to two people. A missing file
    means no aliases, which is a safe state: unmatched spellings become
    `NOT_ON_TEAM` and are reported for a human to declare.
    """
    if path is None or not Path(path).is_file():
        return {}
    blob = json.loads(Path(path).read_text(encoding="utf-8"))
    team = (blob.get("teams") or {}).get(team_key) or {}
    out = {}
    for spelling, sid in (team.get("aliases") or {}).items():
        if sid is None:
            continue
        out[normalise(spelling)] = int(sid)
    return out


# ---------------------------------------------------------------------------
# the resolution
# ---------------------------------------------------------------------------

class Resolver:
    """Name -> member, for ONE team. Built once per run, per team."""

    def __init__(self, members, aliases: dict | None = None,
                 *, team_key: str = ""):
        self.team_key = team_key
        self.members = tuple(members)
        self.by_staff_id = {m.staff_id: m for m in self.members}

        #: A normalised name can map to more than one member, and that is
        #: a state to report, not something to resolve by picking one.
        self.by_name: dict[str, list] = {}
        for m in self.members:
            self.by_name.setdefault(m.norm, []).append(m)

        #: An alias pointing at a staff id this team does not have is a
        #: configuration error, kept visible rather than silently obeyed.
        self.aliases: dict[str, int] = {}
        self.bad_aliases: dict[str, int] = {}
        for norm, sid in (aliases or {}).items():
            if sid in self.by_staff_id:
                self.aliases[norm] = sid
            else:
                self.bad_aliases[norm] = sid

    @property
    def _label(self) -> str:
        return self.team_key or "this team"

    @property
    def duplicate_names(self) -> dict:
        """Normalised names held by more than one member of this team."""
        return {n: tuple(ms) for n, ms in self.by_name.items()
                if len(ms) > 1}

    def resolve(self, assigned_to) -> Assignment:
        """Resolve one `Assigned To` cell. Never raises, never guesses."""
        raw = "" if assigned_to is None else str(assigned_to).strip()
        norm = normalise(raw)

        if not norm:
            return Assignment(
                raw, NO_NAME,
                detail="the queue row names nobody, and the employee "
                       "being processed is not a substitute")

        hits = self.by_name.get(norm) or []
        if len(hits) > 1:
            return Assignment(
                raw, AMBIGUOUS,
                detail=(f"{len(hits)} members of {self._label} share "
                        f"this name; a verified identity mapping is "
                        f"needed to tell them apart"),
                candidates=tuple(hits))
        if len(hits) == 1:
            return Assignment(raw, RESOLVED, member=hits[0])

        #: Not the roster spelling. Only a DECLARED alias may stand in.
        sid = self.aliases.get(norm)
        if sid is not None:
            return Assignment(raw, RESOLVED,
                              member=self.by_staff_id[sid], via_alias=True)

        if norm in self.bad_aliases:
            return Assignment(
                raw, NOT_ON_TEAM,
                detail=(f"an alias declares this spelling as staff "
                        f"{self.bad_aliases[norm]}, who is not on "
                        f"{self._label}"))

        return Assignment(
            raw, NOT_ON_TEAM,
            detail=(f"no member of {self._label} is recorded under this "
                    f"name, and no alias declares it"))

    def verify_against_roster(self, found: Assignment,
                              row_staff_id=None) -> Assignment:
        """Ids as a CHECK on a resolved name, never as the key.

        The queue tab carries no staff id today, so `row_staff_id` is
        normally None and this is a no-op. If one is ever added, a
        disagreement downgrades the result instead of letting either side
        win silently.
        """
        if not found.is_resolved or row_staff_id in (None, ""):
            return found
        try:
            given = int(row_staff_id)
        except (TypeError, ValueError):
            return Assignment(
                found.raw_name, ID_CONFLICT, detail=(
                    f"the row carries staff id {row_staff_id!r}, which is "
                    f"not a number"))
        if given == found.member.staff_id:
            return found
        return Assignment(
            found.raw_name, ID_CONFLICT, detail=(
                f"the name resolves to staff {found.member.staff_id} but "
                f"the row carries staff id {given}; neither is trusted "
                f"over the other"))


def build(registry: dict, team_key: str,
          alias_path: Path | None = None) -> Resolver:
    """A resolver for one team, from its own verified registry."""
    return Resolver(members_from_sources(registry, team_key),
                    load_aliases(alias_path, team_key),
                    team_key=team_key)
