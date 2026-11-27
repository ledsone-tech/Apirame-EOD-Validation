"""The Digital Marketing roster, and the sheet each person's work is on.

Two files describe the sixteen people, and they are deliberately separate:

* `config/dm_pilot.json` is **tracked**. It holds staff ids, sub-teams and
  verification states - the things a reviewer has to be able to see in a
  diff. It holds no names, because CLAUDE.md forbids committing staff
  names.
* `config/dm_mywork_sources.json` is **git-ignored**. It holds the name and
  the My Work spreadsheet id for each staff id, which are exactly the two
  things that must not enter the repository.

Neither file is authoritative on its own, and that is the point of this
module: a roster whose names come from one file and whose ids come from
another can drift silently, so `load()` reconciles them and refuses rather
than guesses.

What "refuses" means
--------------------
An employee in the roster with no sheet entry is **not skipped**. The brief
is explicit: do not silently skip missing employees. They come back in
`RosterReport.unresolved` with a reason, the report's `is_complete` is
False, and a caller that wants to run anyway must look at the list to do
it. An employee in the sources file who is not in the roster is a harder
error - it is a sheet nobody on this team owns - and raises.

Where the values came from
--------------------------
`staging_ai.v_staff_directory`, department `Digital Marketing`, read
read-only on 2026-11-23: sixteen rows, sixteen staff ids. The sheet ids
come from `staging_ai.v_person_links.sheet_url`, which had a distinct
spreadsheet for every one of the sixteen. Both reads are recorded in
`09_Documentation/DM_SOURCE_INVESTIGATION.md`.

    python -m collector.dm_roster --check
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field
from pathlib import Path

from . import team_profile as tp

#: The number the brief states and the directory returned. A roster that
#: is not this size is not wrong by definition - people join and leave -
#: but it is a thing to say out loud rather than pass over.
EXPECTED_HEADCOUNT = 16


class DmRosterError(ValueError):
    """The roster files are missing, malformed, or contradict each other."""


@dataclass(frozen=True)
class DmMember:
    staff_id: int
    sub_team: str
    staff_level: str
    #: From the git-ignored sources file. Empty when that file has no row
    #: for this person, which is what `unresolved` is about.
    employee: str = ""
    #: The My Work spreadsheet. Empty when unresolved. Never logged.
    sheet_id: str = ""
    mapping_basis: str = ""
    mapping_confirmed: bool = False
    is_lead_candidate: bool = False
    #: What this person is called in the DM Dashboard's `eod.members`,
    #: when that differs from `employee`. From the same git-ignored
    #: sources file, and EXPLICIT: a human wrote it down.
    #:
    #: `_dm_eod_claims` matches on an exact, case-insensitive name and
    #: refuses to match fuzzily, because one EOD id already resolves to
    #: two different people in the older app. That rule is right, but
    #: nobody had supplied the aliases, so 10 of 15 DM employees were
    #: `IDENTITY_UNRESOLVED` and their dashboard EOD was never read -
    #: `Thasitha T` against `Thasitha`, `Thivajini` against `Thivagini`.
    #: An alias is a confirmed fact, not a near-miss.
    dashboard_member_name: str = ""
    dashboard_name_basis: str = ""

    @property
    def is_resolved(self) -> bool:
        return bool(self.sheet_id)

    @property
    def label(self) -> str:
        """A name for reports. Falls back to the id, never to a guess."""
        return self.employee or f"staff {self.staff_id}"


@dataclass(frozen=True)
class RosterReport:
    members: tuple[DmMember, ...]
    unresolved: tuple[tuple[int, str], ...] = ()
    #: Set when the sources file is absent altogether, which is the normal
    #: state of a fresh checkout and is not the same as a broken one.
    sources_present: bool = True
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def is_complete(self) -> bool:
        return bool(self.members) and not self.unresolved

    @property
    def resolved(self) -> tuple[DmMember, ...]:
        return tuple(m for m in self.members if m.is_resolved)

    def staff_ids(self) -> list[int]:
        """Every roster staff id, resolved or not.

        The database half of a checkpoint does not need a spreadsheet, so
        a person with no sheet still has their tasks counted. What they
        cannot have is an update read from a sheet nobody found.
        """
        return [m.staff_id for m in self.members]

    def by_staff_id(self) -> dict[int, DmMember]:
        return {m.staff_id: m for m in self.members}


def _read_json(path: Path, what: str) -> dict:
    if not path.is_file():
        raise DmRosterError(f"{what} not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise DmRosterError(f"unreadable {what} {path}: {exc!r}") from exc
    if not isinstance(data, dict):
        raise DmRosterError(f"{path}: {what} must be a JSON object")
    return data


def _roster_entries(cfg: dict, source: Path) -> list[dict]:
    roster = cfg.get("roster")
    if not isinstance(roster, dict) or not isinstance(
            roster.get("members"), list):
        raise DmRosterError(
            f"{source}: `roster.members` is missing or is not a list")
    return roster["members"]


def load(profile: tp.TeamProfile | None = None) -> RosterReport:
    """Build the roster, reconciling the tracked file with the ignored one."""
    profile = profile or tp.get_profile("dm")
    cfg = _read_json(profile.config_file, "DM configuration")
    entries = _roster_entries(cfg, profile.config_file)

    sources_path = profile.sources_file
    sources_present = sources_path.is_file()
    by_id: dict[int, dict] = {}
    if sources_present:
        raw = _read_json(sources_path, "DM My Work sources")
        rows = raw.get("sources")
        if not isinstance(rows, list):
            raise DmRosterError(
                f"{sources_path}: `sources` is missing or is not a list")
        for row in rows:
            try:
                sid = int(row["staff_id"])
            except (KeyError, TypeError, ValueError) as exc:
                raise DmRosterError(
                    f"{sources_path}: a source row has no usable "
                    f"staff_id ({exc!r})") from exc
            if sid in by_id:
                raise DmRosterError(
                    f"{sources_path}: staff_id {sid} appears twice")
            by_id[sid] = row

    members: list[DmMember] = []
    unresolved: list[tuple[int, str]] = []
    seen: set[int] = set()
    for entry in entries:
        try:
            sid = int(entry["staff_id"])
            sub_team = str(entry.get("sub_team") or "")
            level = str(entry.get("staff_level") or "")
        except (KeyError, TypeError, ValueError) as exc:
            raise DmRosterError(
                f"{profile.config_file}: malformed roster entry "
                f"{entry!r} ({exc!r})") from exc
        if sid in seen:
            raise DmRosterError(
                f"{profile.config_file}: staff_id {sid} appears twice")
        seen.add(sid)

        src = by_id.pop(sid, None)
        sheet_id = str((src or {}).get("sheet_id") or "").strip()
        # The shipped template carries a placeholder so that a half-filled
        # file is visible rather than silently read as a spreadsheet id.
        if sheet_id.upper().startswith("PASTE_"):
            sheet_id = ""
        if not sources_present:
            unresolved.append((sid, f"no sources file at {sources_path.name}"))
        elif src is None:
            unresolved.append((sid, "no row in the My Work sources file"))
        elif not sheet_id:
            unresolved.append((sid, "sources row has no sheet_id"))

        members.append(DmMember(
            staff_id=sid, sub_team=sub_team, staff_level=level,
            employee=str((src or {}).get("employee") or ""),
            sheet_id=sheet_id,
            mapping_basis=str(entry.get("mapping_basis") or ""),
            mapping_confirmed=bool(entry.get("mapping_confirmed")),
            is_lead_candidate=bool(entry.get("is_lead_candidate")),
            dashboard_member_name=str(
                (src or {}).get("dashboard_member_name") or ""),
            dashboard_name_basis=str(
                (src or {}).get("dashboard_name_basis") or ""),
        ))

    if by_id:
        raise DmRosterError(
            f"{sources_path}: staff ids {sorted(by_id)} have a My Work "
            f"sheet but are not on the Digital Marketing roster in "
            f"{profile.config_file.name}. A sheet belonging to nobody on "
            f"this team is not something to read past.")

    notes: list[str] = []
    if len(members) != EXPECTED_HEADCOUNT:
        notes.append(
            f"roster holds {len(members)} people; the brief and the "
            f"directory reading of 2026-11-23 both say "
            f"{EXPECTED_HEADCOUNT}")
    sheets = [m.sheet_id for m in members if m.sheet_id]
    if len(set(sheets)) != len(sheets):
        raise DmRosterError(
            "two Digital Marketing employees are mapped to the same My "
            "Work spreadsheet; one of them would be reported with the "
            "other's work")
    if not any(m.mapping_confirmed for m in members):
        notes.append(
            "no roster mapping is human-confirmed: every member has "
            "mapping_confirmed false, so these mappings may be used for "
            "READING and not to authorise any identity-dependent action")

    return RosterReport(members=tuple(members),
                        unresolved=tuple(unresolved),
                        sources_present=sources_present,
                        notes=tuple(notes))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true",
                    help="print the roster and its unresolved records")
    ap.parse_args()
    report = load()
    print(f"Digital Marketing roster: {len(report.members)} people, "
          f"{len(report.resolved)} with a My Work sheet")
    for m in report.members:
        mark = "sheet" if m.is_resolved else "NO SHEET"
        print(f"  staff {m.staff_id:>4}  {m.sub_team:<16} "
              f"{m.staff_level:<12} {mark}")
    for sid, why in report.unresolved:
        print(f"  UNRESOLVED staff {sid}: {why}")
    for note in report.notes:
        print(f"  NOTE: {note}")
    print(f"complete: {report.is_complete}")


if __name__ == "__main__":
    main()
