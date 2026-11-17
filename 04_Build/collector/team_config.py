"""
Team configuration: which PH team a run is for, and who is in it.

Replaces the single-team constants that used to live in extract.py.
Adding a team means adding one entry to config/teams.json - no code change.

    python -m collector.team_config --list
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

#: collector/ lives at <project>/04_Build/collector, so the project root is
#: two levels up and the config folder is <project>/config.
ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "config" / "teams.json"


class TeamConfigError(ValueError):
    """Raised when teams.json is malformed or a team id is unknown."""


@dataclass(frozen=True)
class Member:
    alloc_emp_id: int
    name: str
    staff_user_id: int
    is_lead: bool


@dataclass(frozen=True)
class Team:
    team_id: int
    name: str
    sub_team: str | None
    #: staff_id -> name, from the original handover; None when not known.
    expected_staff_ids: dict[int, str] | None
    members: tuple[Member, ...]

    @property
    def lead(self) -> Member:
        return next(m for m in self.members if m.is_lead)

    @property
    def staff_user_ids(self) -> list[int]:
        return [m.staff_user_id for m in self.members]


def _parse_team(raw: dict) -> Team:
    try:
        tid = int(raw["team_id"])
        members = tuple(Member(int(m["alloc_emp_id"]), str(m["name"]),
                               int(m["staff_user_id"]), bool(m["is_lead"]))
                        for m in raw["members"])
        expected = raw.get("expected_staff_ids")
        team = Team(
            team_id=tid, name=str(raw["name"]), sub_team=raw.get("sub_team"),
            expected_staff_ids=({int(k): v for k, v in expected.items()}
                                if expected else None),
            members=members)
    except (KeyError, TypeError, ValueError) as exc:
        raise TeamConfigError(f"malformed team entry: {exc!r}") from exc

    if not members:
        raise TeamConfigError(f"team {tid} has no members")
    leads = [m for m in members if m.is_lead]
    if len(leads) != 1:
        raise TeamConfigError(
            f"team {tid} must have exactly one lead, found {len(leads)}")
    if len({m.staff_user_id for m in members}) != len(members):
        raise TeamConfigError(f"team {tid} repeats a staff_user_id")
    return team


def load_teams(path: Path | None = None) -> dict[int, Team]:
    """Load and validate every team, keyed by team id."""
    path = Path(path) if path else CONFIG_PATH
    if not path.is_file():
        raise TeamConfigError(f"team config not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = data["teams"]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise TeamConfigError(f"unreadable team config {path}: {exc!r}") from exc

    teams: dict[int, Team] = {}
    seen_users: dict[int, int] = {}
    for raw in entries:
        team = _parse_team(raw)
        if team.team_id in teams:
            raise TeamConfigError(f"duplicate team id {team.team_id}")
        for m in team.members:
            if m.staff_user_id in seen_users:
                raise TeamConfigError(
                    f"staff_user_id {m.staff_user_id} is in teams "
                    f"{seen_users[m.staff_user_id]} and {team.team_id}")
            seen_users[m.staff_user_id] = team.team_id
        teams[team.team_id] = team
    return teams


def default_team_id(path: Path | None = None) -> int:
    """The team a run uses when no --team is given (config `default_team_id`)."""
    path = Path(path) if path else CONFIG_PATH
    teams = load_teams(path)
    declared = json.loads(path.read_text(encoding="utf-8")).get(
        "default_team_id")
    chosen = int(declared) if declared is not None else next(iter(teams))
    if chosen not in teams:
        raise TeamConfigError(
            f"default_team_id {chosen} is not a configured team")
    return chosen


def get_team(team_id: int, path: Path | None = None) -> Team:
    teams = load_teams(path)
    if team_id not in teams:
        raise TeamConfigError(
            f"unknown team id {team_id}; configured: {sorted(teams)}")
    return teams[team_id]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--list", action="store_true", help="list configured teams")
    args = ap.parse_args()
    teams = load_teams()
    if args.list:
        for t in teams.values():
            print(f"{t.team_id:>3}  {t.name:<16} lead {t.lead.name:<10} "
                  f"{len(t.members)} members")
        print(f"{len(teams)} teams, "
              f"{sum(len(t.members) for t in teams.values())} people")


if __name__ == "__main__":
    main()
