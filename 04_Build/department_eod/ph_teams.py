"""The five PH teams, their rosters, and whether each can actually be opened.

Everything here is read from approved configuration. Nothing is invented:
the rosters come from `config/teams.json`, the workbook from
`sheet_registry`, and the field contract from `collector.queue_validation`.

The rule that shapes this module
--------------------------------
**Never show one team's data under another team's label.** Only Team 18 has
a workbook id (pinned in `ph_sheet.SHEET_ID`); `config/sheets.json` is absent
from this checkout, so the other four have none. They are reported
`NOT_CONFIGURED` and their pages open with the roster visible and the data
panes empty, rather than borrowing Team 18's workbook - which is the only id
there would be to borrow.

A team's roster existing is not the same as its workbook being reachable,
and the two are reported separately for that reason.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from . import sheet_registry

#: The five PH teams, in the order the brief lists them. The lead's name is
#: part of the team's name in `config/teams.json`, which is why the label is
#: read from there rather than written here.
PH_TEAM_IDS = (18, 19, 20, 22, 23)

READY = "READY"
NOT_CONFIGURED = "NOT_CONFIGURED"
NO_ROSTER = "NO_ROSTER"


def config_dir() -> Path:
    override = os.environ.get("DEPARTMENT_EOD_CONFIG_DIR")
    if override:
        return Path(override)
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "config"
        if candidate.is_dir():
            return candidate
    return Path("config")


@dataclass(frozen=True)
class Member:
    staff_id: str
    name: str

    @property
    def initials(self) -> str:
        """Two letters for an avatar. A name is not always two words."""
        parts = [p for p in self.name.replace("-", " ").split() if p]
        if not parts:
            return "?"
        if len(parts) == 1:
            return parts[0][:2].upper()
        return (parts[0][0] + parts[-1][0]).upper()


@dataclass(frozen=True)
class Team:
    team_id: int
    key: str
    name: str
    members: tuple = ()
    status: str = NOT_CONFIGURED
    reason: str = ""
    sheet_configured: bool = False
    sheet_origin: str = ""
    #: The team's approved canonical staff ids, when they are known.
    #:
    #: Known for Team 18 only. `config/teams.json` says so in its own
    #: provenance note: "sub_team and expected_staff_ids are only known
    #: for team 18 ... For the other teams they are null until checked
    #: against staging_ai". An empty tuple therefore means **not
    #: established**, not "nobody" - and the report must not filter rows
    #: against a roster it does not have, nor invent one.
    expected_staff_ids: tuple = ()

    @property
    def slug(self) -> str:
        return f"team{self.team_id}"

    @property
    def short_name(self) -> str:
        """'Utharsika Team' -> 'Utharsika'. The lead's name is the label."""
        return self.name.replace(" Team", "").strip() or self.name

    @property
    def roster_size(self) -> int:
        return len(self.members)

    @property
    def can_open(self) -> bool:
        return self.status == READY

    @property
    def pill(self) -> str:
        return {READY: "pill-ok"}.get(self.status, "pill-muted")


def _load_teams_file() -> list:
    path = config_dir() / "teams.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:                                  # noqa: BLE001
        return []
    teams = payload.get("teams")
    return teams if isinstance(teams, list) else []


def _members(block: dict) -> tuple:
    out = []
    for entry in block.get("members") or ():
        if isinstance(entry, dict):
            name = str(entry.get("name") or entry.get("employee") or "").strip()
            staff = str(entry.get("staff_id") or entry.get("id") or "").strip()
        else:
            name, staff = str(entry).strip(), ""
        if name:
            out.append(Member(staff_id=staff, name=name))
    return tuple(out)


def _expected_ids(block: dict) -> tuple:
    """The team's approved canonical staff ids, as integers.

    `expected_staff_ids` is null for every team but 18, and an empty
    tuple is the honest answer for those: the ids have not been checked
    against `staging_ai` yet. Anything unreadable is dropped rather than
    guessed.
    """
    raw = block.get("expected_staff_ids")
    if not isinstance(raw, dict):
        return ()
    out = []
    for key in raw:
        try:
            out.append(int(str(key).strip()))
        except (TypeError, ValueError):
            continue
    return tuple(sorted(out))


@lru_cache(maxsize=1)
def all_teams() -> tuple:
    """Every PH team, with its roster and whether it can be opened."""
    blocks = {int(b.get("team_id")): b for b in _load_teams_file()
              if isinstance(b, dict) and str(b.get("team_id", "")).isdigit()}
    registry = sheet_registry.load()

    teams = []
    for team_id in PH_TEAM_IDS:
        block = blocks.get(team_id) or {}
        name = str(block.get("name") or f"Team {team_id}").strip()
        members = _members(block)
        entry = registry.get(f"team{team_id}")
        configured = bool(entry and entry.usable)

        if not members:
            status, reason = NO_ROSTER, (
                f"No roster is configured for team {team_id} in "
                f"config/teams.json, so there is nobody to show.")
        elif not configured:
            status, reason = NOT_CONFIGURED, (
                entry.reason if entry else
                f"No workbook is configured for team {team_id}.")
        else:
            status, reason = READY, "roster and workbook both configured."

        teams.append(Team(
            team_id=team_id, key=f"team{team_id}", name=name,
            members=members, status=status, reason=reason,
            sheet_configured=configured,
            sheet_origin=(entry.origin if entry else ""),
            expected_staff_ids=_expected_ids(block)))
    return tuple(teams)


def team(team_id) -> Team | None:
    try:
        wanted = int(team_id)
    except (TypeError, ValueError):
        return None
    for item in all_teams():
        if item.team_id == wanted:
            return item
    return None


def by_slug(slug: str) -> Team | None:
    for item in all_teams():
        if item.slug == str(slug).strip().lower():
            return item
    return None


def default_team() -> Team:
    """The team a visitor lands on: the first that can actually be opened."""
    teams = all_teams()
    for item in teams:
        if item.can_open:
            return item
    return teams[0]


def summary() -> dict:
    teams = all_teams()
    return {
        "teams": len(teams),
        "ready": sum(1 for t in teams if t.can_open),
        "people": sum(t.roster_size for t in teams),
        "not_configured": sum(1 for t in teams
                              if t.status == NOT_CONFIGURED),
    }
