"""Digital Marketing's sources, and the one thing about them that differs.

Almost nothing here is new. The sixteen Digital Marketing employees write
into the same `staging_ai.person_board_post`, carry the same `BP-<n>`
references, and keep the same My Work sheet layout as Team 18, so the
readers in `collector.live_team18` and `collector.mywork_sheet` are reused
unchanged rather than copied. What this module adds is:

1. the roster -> sources bridge, so `read_mywork_live` gets the shape it
   already expects (`collector.dm_roster` builds the roster);
2. the DM connection, which is the same database behind a different
   credential file, so one team's pointer can never be read as the other's;
3. **the one real difference: a large share of what lands on a DM board is
   a notice about the process, not work.**

Why (3) matters more than it sounds
-----------------------------------
Over the 21 days to 2026-11-23, 102 of the posts on these sixteen boards
were created by `EOD sheet deadline (MD-064)` and say "EOD not delivered by
15:00 today (0 of 3 items updated)". That is the EOD alarm. If an EOD
checker counts it as an assignment then:

* every employee who was late gains an extra "task" for being late;
* closing the alarm reads as completing work;
* and on a bad day the checker's own numbers improve the worse the team
  did, because the alarm fires more often.

A second family, 62 posts from `Sheet redirect (MD 28 Oct) from Prime Bot`,
says "your sheet has an error since 11:50" - a SOURCE FAULT notice, which
this project already holds must never become a finding about a person.

So DM posts are classified before they are counted. The classification is
**by `created_by`, a source field**, never by reading the wording of a
task, and the list of notice-producing creators is configuration
(`dm_pilot.json` -> `task_classification`), not a literal in this file.

Everything not named is WORK
----------------------------
The default is deliberate and is the safe direction. A creator nobody has
classified yet produces work, and work is counted, reported and judged. The
failure mode of the other default - treating an unknown creator as a notice
- is that real assignments quietly leave the report, and a person is
reported as having nothing to do when they had six things to do.

Nothing here is approved
------------------------
`task_classification.state` in the configuration is `PROPOSED`. The
classification is applied and every classified post is reported WITH its
class and the creator that decided it, so a reviewer can see each call and
overturn it. No post is dropped silently.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from . import dm_roster
from . import live_team18 as live
from . import team_profile as tp

#: What a post can be. `WORK` is the only class that is an assignment.
WORK = "WORK"
EOD_PROCESS_NOTICE = "EOD_PROCESS_NOTICE"
SHEET_FAULT_NOTICE = "SHEET_FAULT_NOTICE"
NOTICE_CLASSES = (EOD_PROCESS_NOTICE, SHEET_FAULT_NOTICE)

#: Returned when a row carries no `created_by` at all. It is not WORK and
#: it is not a notice: it is a row we cannot classify, and the project rule
#: for that is to say so rather than to pick a side.
UNCLASSIFIABLE = "NOT_VERIFIABLE_NO_CREATOR"


class DmSourceError(RuntimeError):
    """A DM source is missing or misconfigured. The message is safe to show."""


# ---------------------------------------------------------------------------
# Roster -> the shape `live_team18.read_mywork_live` already reads
# ---------------------------------------------------------------------------

def sources_for(report: dm_roster.RosterReport) -> list[dict]:
    """The resolved members, as `read_mywork_live` wants them.

    Only members with a sheet are returned, because a sheet id is what
    that reader opens. The members without one are not forgotten: they are
    in `report.unresolved`, and a caller that drops them from a report
    without saying so has made the mistake the brief names.
    """
    return [{"staff_id": m.staff_id, "employee": m.label,
             "sheet_id": m.sheet_id}
            for m in report.resolved]


#: A member with a mapping whose `dashboard_name` is null has NO DM
#: Dashboard account. That is a different thing from an identity we could
#: not resolve, and the two must not be reported the same way: one is a
#: fact about the set-up, the other is a gap in our own matching.
NO_DASHBOARD_MEMBER = "NO_DASHBOARD_MEMBER"


def dashboard_names(profile: tp.TeamProfile | None = None) -> dict:
    """staff_id -> the name that member goes by in the DM Dashboard.

    The DM Dashboard and the employment directory spell several people
    differently: one system drops a letter, another uses a single given
    name where the directory holds the full one. Matching on the
    directory name alone left eleven of sixteen unresolved, which made
    every EOD column on the 15:00 tab read NOT VERIFIED for them. The
    pairs themselves are in the git-ignored config, not here.

    The mapping is READ, never guessed. A near-name match already
    resolved one EOD to the wrong person in this project, so the
    resolver still demands an exact hit; this file is where a human
    records what the exact hit should be.

    Returns `{staff_id: name_or_None}`. `None` means the member has no
    DM Dashboard account at all.
    """
    import json

    profile = profile or tp.get_profile("dm")
    path = profile.sources_file
    if not path.exists():
        return {}
    block = json.loads(path.read_text(encoding="utf-8")).get(
        "dashboard_names") or {}
    out = {}
    for sid, entry in (block.get("members") or {}).items():
        try:
            out[int(sid)] = (entry or {}).get("dashboard_name") or None
        except (TypeError, ValueError):
            continue
    return out


# ---------------------------------------------------------------------------
# The database: same server, its own pointer
# ---------------------------------------------------------------------------

def delivery_file(profile: tp.TeamProfile | None = None) -> Path:
    """Where this team's DSN and workbook id live. Env var wins."""
    import os
    profile = profile or tp.get_profile("dm")
    override = os.environ.get(profile.delivery_env)
    return Path(override) if override else profile.delivery_file


def read_dsn(profile: tp.TeamProfile | None = None) -> str:
    """The DM DSN. Returned, never logged - a DSN carries a password.

    Digital Marketing reads the SAME database as Team 18. It still gets
    its own file, because the file also carries the operational workbook
    id, and a single shared file is how one team's report ends up written
    into the other team's workbook.
    """
    profile = profile or tp.get_profile("dm")
    path = delivery_file(profile)
    if not path.is_file():
        raise DmSourceError(
            f"Digital Marketing has no delivery file at {path}. It needs "
            f"a JSON object with 'dsn' (the read-only task database) and "
            f"'spreadsheet_id' (the DM workbook, which must NOT be the "
            f"Team 18 workbook). Set {profile.delivery_env} to point "
            f"somewhere else.")
    return live.read_dsn(path)


def operational_sheet_id(profile: tp.TeamProfile | None = None) -> str:
    """The DM workbook id. Never committed; read from outside the repo."""
    profile = profile or tp.get_profile("dm")
    path = delivery_file(profile)
    if not path.is_file():
        raise DmSourceError(
            f"no Digital Marketing spreadsheet id: {path} does not exist")
    sid = json.loads(path.read_text(encoding="utf-8")).get("spreadsheet_id")
    if not sid:
        raise DmSourceError(f"no 'spreadsheet_id' key in {path}")
    return str(sid)


def connect(profile: tp.TeamProfile | None = None) -> live.LiveDb:
    """A READ ONLY session for DM, through the shared guarded reader."""
    return live.LiveDb(read_dsn(profile))


#: The employment directory's own name for a staff id.
DIRECTORY_SQL = """
SELECT staff_id, name
  FROM staging_ai.v_staff_directory
 WHERE staff_id = ANY(%(staff_ids)s)
"""


def display_names(db, staff_ids: list[int]) -> dict:
    """`{staff_id: name}` read live from the employment directory.

    Why live and not from a file. Names are NOT in the repository -
    CLAUDE.md forbids committing them - and `config/dm_mywork_sources.json`
    is git-ignored and currently holds one employee, so a roster label
    falls back to `staff 358` for everyone else. Reading the directory at
    run time resolves all sixteen, commits nothing, and writes a name only
    into the team's own workbook, which is what that workbook is for.

    This is a DISPLAY name and nothing more. It is not a confirmed
    identity mapping: `mapping_confirmed` is false for every DM member and
    this function does not change that. Nothing that authorises a write, a
    notification or a submission may key off it.

    A staff id the directory does not carry is simply absent from the
    result, so a caller falls back rather than inventing a name.
    """
    if not staff_ids:
        return {}
    rows = db.query(DIRECTORY_SQL, {"staff_ids": list(staff_ids)})
    return {r["staff_id"]: str(r["name"]).strip()
            for r in rows if str(r.get("name") or "").strip()}


#: A hold stamped by the task gates. The post is accepted into
#: `person_board_post` and closed in the same instant, so nothing fails
#: loudly and the employee never sees it.
HOLD_PREFIX = "QUALITY_HOLD"


def is_held_or_undelivered(post: dict) -> bool:
    """Was this post never actually given to the employee?

    Two shapes, both observed live:

    * **Held by a gate** - `close_note` starts `QUALITY_HOLD`. MD-067,
      MD-094 and the send permit all stamp it.
    * **Closed in the same instant it was created, and never rendered** -
      no row in `person_sheet_position`, so `first_shown_at` is NULL.

    `coalesce` is done in Python here for the same reason the SQL needs it:
    an open post has a NULL `close_note`, and comparing NULL gives neither
    True nor False. Getting that wrong once reported 367 actionable tasks
    and 0 overdue for an employee who had 9 and 8.

    A post that reached the sheet and was later closed is NOT this: it was
    delivered, and whether it was completed is a different question.
    Conflating them would quietly drop real completed work.

    It lives here rather than in a runner because three callers need it -
    the 09:00 QA rows, the 15:00 EOD rows and the task-wise report - and
    three copies would disagree on the first change.
    """
    note = (post.get("close_note") or "").strip().upper()
    if note.startswith(HOLD_PREFIX):
        return True
    created, closed = post.get("created_at"), post.get("closed_at")
    if created and closed and post.get("first_shown_at") is None:
        try:
            if abs((closed - created).total_seconds()) < 1:
                return True
        except TypeError:
            return False
    return False


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Classification:
    """How a post was classified, and what decided it."""

    post_class: str
    #: The `created_by` value that matched, so a reviewer can check the
    #: call against the source row rather than against this code.
    decided_by: str
    #: PROPOSED until management approves the list.
    state: str

    @property
    def is_work(self) -> bool:
        return self.post_class == WORK

    @property
    def is_notice(self) -> bool:
        return self.post_class in NOTICE_CLASSES


@dataclass(frozen=True)
class ClassificationRules:
    """The configured creator -> class map, loaded once per run."""

    by_creator: dict[str, str]
    state: str
    source: Path

    def classify(self, row: dict) -> Classification:
        creator = (row.get("created_by") or "").strip()
        if not creator:
            return Classification(UNCLASSIFIABLE, "", self.state)
        cls = self.by_creator.get(creator, WORK)
        return Classification(cls, creator, self.state)


#: The classification the configuration gets when it says nothing. Empty,
#: so a DM run against a configuration with no `task_classification` block
#: counts every post as work - visible over-counting rather than invisible
#: under-counting.
_EMPTY_RULES_STATE = "NOT_CONFIGURED"


def load_rules(profile: tp.TeamProfile | None = None) -> ClassificationRules:
    """Read `task_classification` from the team's configuration file."""
    profile = profile or tp.get_profile("dm")
    path = profile.config_file
    if not path.is_file():
        raise DmSourceError(f"DM configuration not found: {path}")
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise DmSourceError(f"unreadable {path}: {exc!r}") from exc

    block = cfg.get("task_classification")
    if not isinstance(block, dict):
        return ClassificationRules({}, _EMPTY_RULES_STATE, path)

    by_creator: dict[str, str] = {}
    for cls in NOTICE_CLASSES:
        creators = block.get(cls, [])
        if not isinstance(creators, list):
            raise DmSourceError(
                f"{path}: task_classification.{cls} must be a list of "
                f"created_by values")
        for creator in creators:
            creator = str(creator).strip()
            if not creator:
                raise DmSourceError(
                    f"{path}: task_classification.{cls} holds an empty "
                    f"created_by; an empty creator would match every "
                    f"unattributed row")
            if creator in by_creator and by_creator[creator] != cls:
                raise DmSourceError(
                    f"{path}: created_by {creator!r} is classified both "
                    f"{by_creator[creator]} and {cls}")
            by_creator[creator] = cls

    return ClassificationRules(by_creator, str(block.get("state") or
                                               "PROPOSED"), path)


def split_posts(rows: list[dict],
                rules: ClassificationRules | None = None,
                profile: tp.TeamProfile | None = None
                ) -> tuple[list[dict], list[dict], list[dict]]:
    """`(work, notices, unclassifiable)`, each row carrying its class.

    Every input row comes back in exactly one of the three lists with two
    extra keys - `post_class` and `class_decided_by` - so a report can
    show why a row was not counted. Nothing is discarded.
    """
    rules = rules or load_rules(profile)
    work: list[dict] = []
    notices: list[dict] = []
    unknown: list[dict] = []
    for row in rows:
        verdict = rules.classify(row)
        tagged = dict(row)
        tagged["post_class"] = verdict.post_class
        tagged["class_decided_by"] = verdict.decided_by
        tagged["class_state"] = verdict.state
        if verdict.is_work:
            work.append(tagged)
        elif verdict.is_notice:
            notices.append(tagged)
        else:
            unknown.append(tagged)
    return work, notices, unknown
