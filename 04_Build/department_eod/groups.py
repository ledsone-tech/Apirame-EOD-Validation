"""The eight groups, as the repository actually describes them.

Why this module exists
----------------------
A brief asked for "four team groups". The repository and the live board both
say eight, and three of the eight are absent from that brief. Rather than
hard-code either answer, this module reads the eight `config/*_pilot.json`
files and reports what each one really contains.

The important thing it reports is **readiness**, and it is deliberately
pessimistic. A pilot file existing proves that somebody wrote a pilot file.
It does not prove there is a dashboard, a reachable source, an approved
cutoff or a verified roster. `DASHBOARD_READY` is therefore earned by one
group only - the one with a Sheet-backed page that has been built and
tested - and every other group is `CONFIG_ONLY` or `SOURCE_BLOCKED` until
its own source is wired and verified.

Nothing here invents a person, a count, a verdict or a decision. Where two
files disagree, both numbers are reported and the disagreement is named; it
is not silently resolved in favour of whichever was read last.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

#: A group whose dashboard is built, wired to a verified source, and tested.
DASHBOARD_READY = "DASHBOARD_READY"
#: Configuration exists and the roster is readable, but no dashboard reads it.
CONFIG_ONLY = "CONFIG_ONLY"
#: Configuration exists and the source of record is known to be unreachable.
SOURCE_BLOCKED = "SOURCE_BLOCKED"
#: The pilot file is missing or unreadable.
NOT_CONFIGURED = "NOT_CONFIGURED"

#: The eight pilot files, in the order a navigation list should show them:
#: the five PH teams, then the three departments that are not PH teams.
PILOT_FILES = (
    ("team18", "team18_pilot.json"),
    ("team19", "team19_pilot.json"),
    ("team20", "team20_pilot.json"),
    ("team22", "team22_pilot.json"),
    ("team23", "team23_pilot.json"),
    ("dm", "dm_pilot.json"),
    ("ebay", "ebay_pilot.json"),
    ("ah", "ah_pilot.json"),
)

#: The one group with a built, tested, Sheet-backed dashboard. Keeping this
#: an explicit tuple rather than a flag in the JSON is on purpose: a group
#: must not be able to promote itself to READY by editing its own config.
BUILT_DASHBOARDS = ("team18",)

#: Where the PH dashboard for a built group lives.
DASHBOARD_SLUG = {"team18": "ph-utharsika"}


@dataclass(frozen=True)
class Group:
    """One group, exactly as its pilot file describes it."""

    key: str
    name: str
    team_id: int | None
    roster_size: int
    staff_ids: tuple
    eod_checkpoint: str | None
    reconciliation_cutoff: str | None
    publisher_count: int
    source_kind: str
    readiness: str
    slug: str | None
    notes: tuple = field(default_factory=tuple)

    @property
    def is_ph_team(self) -> bool:
        """True for the five PH Dashboard teams, which carry a numeric id."""
        return self.team_id is not None

    @property
    def has_dashboard(self) -> bool:
        return self.readiness == DASHBOARD_READY and self.slug is not None


def config_dir() -> Path:
    """Where the pilot files live.

    `DEPARTMENT_EOD_CONFIG_DIR` wins, so a deployment that relocates config
    does not need a code change. Otherwise walk up from this file looking
    for a directory that actually holds a pilot file - which works whether
    the module is imported from `04_Build` locally or from a bundle root on
    a serverless host, without either path being written down here.
    """
    override = os.environ.get("DEPARTMENT_EOD_CONFIG_DIR")
    if override:
        return Path(override)
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "config"
        if (candidate / "team18_pilot.json").is_file():
            return candidate
    return here.parent / "config"


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:                                  # noqa: BLE001
        return {}


def _roster_of(doc: dict) -> tuple:
    """The staff ids this group's own pilot file names."""
    roster = doc.get("roster")
    members = []
    if isinstance(roster, dict):
        members = roster.get("members") or roster.get("entries") or []
    elif isinstance(roster, list):
        members = roster
    ids = []
    for entry in members if isinstance(members, list) else []:
        if isinstance(entry, dict):
            value = (entry.get("staff_id") or entry.get("canonical_staff_id")
                     or entry.get("id"))
            if value is not None:
                ids.append(value)
    return tuple(ids)


def _publisher_count(doc: dict) -> int:
    publishers = doc.get("publishers")
    if not isinstance(publishers, dict):
        return 0
    entries = publishers.get("entries")
    if isinstance(entries, (list, tuple)):
        return len(entries)
    if isinstance(entries, dict):
        return len(entries)
    return 0


def _source_kind(doc: dict) -> tuple:
    """What this group's records actually come from, and whether it is read.

    Returns ``(kind, notes)``. The AH file is the one that matters: it
    records that the Google Sheet is a *downstream copy* and the origin is
    a Firestore collection for which no service credential exists. A
    dashboard that read the sheet and called it the source would be wrong
    about where its own numbers came from.
    """
    sor = doc.get("source_of_record")
    if not isinstance(sor, dict):
        return "GOOGLE_SHEET_ASSUMED", ()

    notes = []
    store = sor.get("authoritative_store")
    kind = "UNKNOWN"
    if isinstance(store, dict):
        kind = (store.get("kind") or "UNKNOWN").upper()
        if store.get("credential") is None:
            notes.append(
                "The authoritative store has no service credential, so no "
                "scheduled job can read it.")
    if sor.get("submission_event") is None and "submission_event" in sor:
        notes.append(
            "No submission event is recorded by the source application, so "
            "'EOD submitted at' cannot be read from any layer - it can only "
            "be defined by management as a rule.")
    vocabulary = sor.get("status_vocabulary")
    if isinstance(vocabulary, dict) and vocabulary.get("blocked") is None \
            and "blocked" in vocabulary:
        notes.append(
            "The source has no BLOCKED status, so a blocked count does not "
            "exist and must never be reported as zero.")
    return kind, tuple(notes)


def _readiness(key: str, staff_ids: tuple, source_kind: str,
               source_notes: tuple) -> tuple:
    """How far this group actually is, and why."""
    notes = list(source_notes)

    if not staff_ids:
        notes.append("No staff id is readable from the pilot file.")

    if source_notes and source_kind not in ("GOOGLE_SHEET_ASSUMED",):
        return SOURCE_BLOCKED, tuple(notes)

    if key in BUILT_DASHBOARDS:
        return DASHBOARD_READY, tuple(notes)

    notes.append(
        "Configuration only. No dashboard reads this group yet: its source "
        "tabs, column mapping and roster have not been verified the way "
        "Team 18's were.")
    return CONFIG_ONLY, tuple(notes)


@lru_cache(maxsize=1)
def all_groups() -> tuple:
    """Every configured group, in navigation order."""
    directory = config_dir()
    groups = []
    for key, filename in PILOT_FILES:
        doc = _read(directory / filename)
        if not doc:
            groups.append(Group(
                key=key, name=key, team_id=None, roster_size=0, staff_ids=(),
                eod_checkpoint=None, reconciliation_cutoff=None,
                publisher_count=0, source_kind="UNKNOWN",
                readiness=NOT_CONFIGURED, slug=None,
                notes=(f"{filename} is missing or unreadable.",)))
            continue

        staff_ids = _roster_of(doc)
        source_kind, source_notes = _source_kind(doc)
        readiness, notes = _readiness(key, staff_ids, source_kind,
                                      source_notes)

        reconciliation = doc.get("reconciliation_checkpoint")
        cutoff = None
        if isinstance(reconciliation, dict):
            cutoff = reconciliation.get("time")
            if reconciliation.get("value_state", "").startswith("INHERITED"):
                notes = notes + (
                    "The reconciliation cutoff is inherited from Team 18 and "
                    "was never measured for this group, so a LATE verdict "
                    "here is not independently justified.",)
            if reconciliation.get("management_signoff") == "PENDING":
                notes = notes + (
                    "Management sign-off for this cutoff is PENDING.",)
        elif reconciliation is None:
            notes = notes + (
                "No reconciliation checkpoint is configured for this group.",)

        team_id = doc.get("team_id")
        groups.append(Group(
            key=key,
            name=doc.get("team_name") or key,
            team_id=team_id if isinstance(team_id, int) else None,
            roster_size=len(staff_ids),
            staff_ids=staff_ids,
            eod_checkpoint=doc.get("eod_checkpoint"),
            reconciliation_cutoff=cutoff,
            publisher_count=_publisher_count(doc),
            source_kind=source_kind,
            readiness=readiness,
            slug=DASHBOARD_SLUG.get(key),
            notes=notes))
    return tuple(groups)


def group(key: str):
    """One group by key, or None."""
    for item in all_groups():
        if item.key == key:
            return item
    return None


def ready_groups() -> tuple:
    """Only the groups that actually have a dashboard to open."""
    return tuple(g for g in all_groups() if g.has_dashboard)


def roster_disagreements() -> tuple:
    """Where `teams.json` and a team's own pilot file disagree on headcount.

    Reported rather than resolved. Two files disagreeing about who is on a
    team is a question for the people who own them, and a dashboard that
    quietly picked one number would hide it.
    """
    directory = config_dir()
    doc = _read(directory / "teams.json")
    declared = {}
    for team in doc.get("teams") or []:
        if isinstance(team, dict) and isinstance(team.get("team_id"), int):
            members = team.get("members") or []
            declared[team["team_id"]] = len(members)

    out = []
    for item in all_groups():
        if item.team_id is None or item.team_id not in declared:
            continue
        in_teams_json = declared[item.team_id]
        if in_teams_json != item.roster_size:
            out.append((item.key, item.name, in_teams_json, item.roster_size))
    return tuple(out)


def summary(groups=None) -> dict:
    """Counts for a page header. Readiness, never a score.

    `groups` narrows the counts to a given subset. The page passes the
    list it is actually showing, because a header reading "8 configured
    groups covering 24 people" above two visible rows reports the whole
    company's headcount to someone who may read one team of it.
    """
    groups = all_groups() if groups is None else tuple(groups)
    return {
        "groups": len(groups),
        "ph_teams": sum(1 for g in groups if g.is_ph_team),
        "departments": sum(1 for g in groups if not g.is_ph_team),
        "people_configured": sum(g.roster_size for g in groups),
        "dashboards_ready": sum(1 for g in groups if g.has_dashboard),
        "config_only": sum(1 for g in groups if g.readiness == CONFIG_ONLY),
        "source_blocked": sum(1 for g in groups
                              if g.readiness == SOURCE_BLOCKED),
        "roster_disagreements": sum(
            1 for d in roster_disagreements()
            if any(g.key == d[0] for g in groups)),
    }
