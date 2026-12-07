"""Which team a publish request belongs to, and everything that follows.

The Team 18 publishing pipeline is proven. `TMP-18-0007` became
`BP-337896`: `fn_task_submit` saved it, the gate said `SENT`, and
`person_sheet_position` showed it on the employee's My Work sheet 23
minutes later. None of that logic needs rewriting for a second team -
but five values in it name Team 18, and a second team using them would
be indistinguishable from the first in the one table that matters.

The five, and what each would cost if shared
--------------------------------------------
* `source_ref` prefix - **the load-bearing one.** `TEAM18-QUEUE-<Task
  ID>` is looked up in `person_board_post` before every submission to
  decide whether a task already exists. Two teams sharing the prefix
  with overlapping task-id sequences would each find the other's post
  and conclude the work was already done.
* `bot` - `person_board_post.owner_bot`. It is how a report says where
  a task came from, and `task_objective_map` can hold a live gate block
  against a bot. One bot for two teams means a hold on one silently
  stops the other.
* the worker log and heartbeat - a health check reading one file for two
  workers cannot tell which is down.
* the pilot configuration - where publisher approvals live. One file
  would mean approving a publisher for one team approves them for both.

So they move here, once. **Team 18's values are reproduced exactly**;
`06_QA/tests/test_publish_profile.py` fails if any of them drifts, and
`queue_reconcile.source_ref_for` with no profile still returns exactly
what it returned before this module existed.

What this module does NOT do
----------------------------
It grants nothing. A profile says which namespace a team publishes
under; whether anybody may publish is still `task_queue.resolve_publisher`
reading that team's own configuration, and for Digital Marketing the
answer is nobody.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from . import team_profile as tp

#: Delivery is NOT the same thing as submission, and this module keeps
#: the two words apart because the pipeline does.
#:
#: `fn_task_submit` returning a post_id means the task is in the
#: database. It does **not** mean the employee can see it: a separate
#: feed writes `person_sheet_position` and renders the My Work sheet,
#: and on the three Team 18 tasks traced on 2026-11-23 that took 7, 23
#: and several minutes respectively. A worker that reported DELIVERED on
#: a successful submit would be claiming something it had not checked.
SUBMITTED = "SUBMITTED"              #: in the database, post_id known
DELIVERED = "DELIVERED_TO_MY_WORK"   #: seen in person_sheet_position
NOT_YET_DELIVERED = "SUBMITTED_NOT_YET_ON_SHEET"
DELIVERY_UNKNOWN = "DELIVERY_NOT_VERIFIABLE"


class PublishProfileError(ValueError):
    """An unknown team, or a profile two teams would corrupt."""


@dataclass(frozen=True)
class PublishProfile:
    """The publishing identity of one team."""

    team_key: str
    #: Prefixed onto every `source_ref`. The duplicate guard.
    queue_ref_prefix: str
    #: `person_board_post.owner_bot` for tasks this team publishes.
    bot: str
    log_name: str
    heartbeat_name: str
    log_env: str
    heartbeat_env: str
    #: The standing publisher approval, outside the repository.
    #:
    #: PER TEAM, and that is not tidiness. `_overlay_approvals` keys on
    #: LABEL, and both teams name a publisher "Sathees" - so one shared
    #: overlay approving Sathees would approve them for Utharsika and
    #: Digital Marketing at once, from a single line nobody wrote twice.
    overlay_name: str
    overlay_env: str

    # -- derived ---------------------------------------------------------

    @property
    def team(self) -> tp.TeamProfile:
        return tp.get_profile(self.team_key)

    @property
    def task_id_prefix(self) -> str:
        """Task ids this team's queue issues, for the shape check.

        Read from the team's approved configuration, not held here. It was
        held here, as the literal `DM-TSK-`, and `dm_queue.py` and the
        generated `dm_queue_validation.gs` each held a different opinion
        about the same value - see `collector.task_id_namespace` and
        `CONTRACT.md` §1.7. A property that raises on an unapproved
        namespace is the point: there is no prefix to fall back to, because
        the one fallback available is Team 18's.
        """
        from . import task_id_namespace as tin
        return tin.namespace(self.team_key).prefix

    @property
    def declared_task_id_prefix(self) -> str:
        """The prefix this team DECLARES, approved or not.

        For the collision check only, never for issuing an id.
        `task_id_prefix` above raises on an unapproved namespace, which is
        right at the point of issuing and wrong here: a team whose
        namespace is still PROPOSED would make the isolation check raise
        instead of run, and one unapproved team would stop the check from
        covering the six approved ones. That is exactly the defect
        `task_id_namespace.declared_namespaces` was added to fix, and the
        remedy is the same - read the declaration, enforce approval only
        where an id is actually issued.
        """
        from . import task_id_namespace as tin
        return tin.declared_namespaces()[self.team_key].prefix

    @property
    def config_file(self) -> Path:
        """Where this team's publisher approvals live."""
        return self.team.config_file

    @property
    def log_path(self) -> Path:
        override = os.environ.get(self.log_env)
        if override:
            return Path(override)
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        return Path(base) / self.log_name

    @property
    def overlay_path(self) -> Path:
        override = os.environ.get(self.overlay_env)
        if override:
            return Path(override)
        return Path.home() / ".eod_secrets" / self.overlay_name

    @property
    def heartbeat_path(self) -> Path:
        override = os.environ.get(self.heartbeat_env)
        if override:
            return Path(override)
        return Path.home() / ".eod_secrets" / self.heartbeat_name

    def source_ref_for(self, task_id: str) -> str:
        """`<PREFIX><Task ID>`. The one place the prefix is applied.

        **Tolerant of an empty id, deliberately.** The first version
        raised, which looked like the safer choice and was not:
        `queue_reconcile.reconcile` calls this for every row in order to
        CLASSIFY it, and a row whose Task ID is blank is exactly the
        shape of a row a lead has just typed. It is supposed to come
        back `NEEDS_HUMAN`, with the empty field named, so somebody
        fixes it. Raising here turned that into a traceback and took the
        whole morning reconciliation down with it - a stricter function
        that reports less.

        The guard belongs where a submission is actually built, and
        `dm_queue.source_ref_for` has it: there, an empty key really
        would match every row and guard none.
        """
        return f"{self.queue_ref_prefix}{(task_id or '').strip()}"


#: Team 18. EVERY VALUE IS THE VALUE THE LIVE PIPELINE ALREADY USES.
TEAM18 = PublishProfile(
    team_key="team18",
    queue_ref_prefix="TEAM18-QUEUE-",
    bot="TEAM18_QUEUE",
    log_name="team18_publish_worker.log",
    heartbeat_name="team18_publish_worker_heartbeat.json",
    log_env="EOD_PUBLISH_WORKER_LOG",
    heartbeat_env="EOD_PUBLISH_WORKER_HEARTBEAT",
    overlay_name="team18_publishers.json",
    overlay_env="EOD_TEAM18_PUBLISHERS_FILE",
)

#: Digital Marketing. Distinct on sight as well as in code, so a human
#: reading `person_board_post.source_ref` can tell the teams apart
#: without consulting a mapping.
DM = PublishProfile(
    team_key="dm",
    queue_ref_prefix="DM-QUEUE-",
    bot="DM_QUEUE",
    log_name="dm_publish_worker.log",
    heartbeat_name="dm_publish_worker_heartbeat.json",
    log_env="EOD_DM_PUBLISH_WORKER_LOG",
    heartbeat_env="EOD_DM_PUBLISH_WORKER_HEARTBEAT",
    overlay_name="dm_publishers.json",
    overlay_env="EOD_DM_PUBLISHERS_FILE",
)

#: PH teams 19, 22 and 23, added 2026-11-30.
#:
#: **A PROFILE GRANTS NOTHING.** It says which namespace a team would
#: publish under; whether anybody may publish is still
#: `task_queue.resolve_publisher` reading that team's own configuration.
#:
#: This paragraph used to end "and `publishers.entries` is `[]` in all
#: three pilot configs - so the answer for these teams is nobody". That
#: stopped being true on 2026-12-01, when the requester authorised the
#: three leads and each pilot config gained its entry; team 20 followed on
#: 2026-12-02. The statement it was making still holds - a profile grants
#: nothing - but the fact it rested on has changed, so it is corrected
#: here rather than left to mislead the next reader.
#:
#: The isolation checks in
#: `load_profiles()` are the reason they are declared together: they fail
#: the import if any two teams would be indistinguishable in
#: `person_board_post`.
#:
#: Why add them before publishing is approved: without a profile
#: `get_profile("team19")` RAISES `unknown team`, so
#: `publish_request_worker.py --team team19` died with a traceback
#: instead of reporting "no approved publisher". Fail-closed either way,
#: but one of those is a diagnosis and the other is a crash. Registering
#: the profile moves the refusal to the authorisation gate, where it
#: belongs and where it is logged.
TEAM19 = PublishProfile(
    team_key="team19",
    queue_ref_prefix="TEAM19-QUEUE-",
    bot="TEAM19_QUEUE",
    log_name="team19_publish_worker.log",
    heartbeat_name="team19_publish_worker_heartbeat.json",
    log_env="EOD_TEAM19_PUBLISH_WORKER_LOG",
    heartbeat_env="EOD_TEAM19_PUBLISH_WORKER_HEARTBEAT",
    overlay_name="team19_publishers.json",
    overlay_env="EOD_TEAM19_PUBLISHERS_FILE",
)

#: Renuha Team, added 2026-12-02 when the requester authorised Team 20
#: publishing. Unlike 19/22/23 at their creation, this profile is declared
#: together with a real publisher entry and a real approval overlay, so
#: `resolve_publisher` answers staff 114 rather than nobody. The gates
#: still decide: see `config/team20_pilot.json` and CONTRACT.md §1.15.
TEAM20 = PublishProfile(
    team_key="team20",
    queue_ref_prefix="TEAM20-QUEUE-",
    bot="TEAM20_QUEUE",
    log_name="team20_publish_worker.log",
    heartbeat_name="team20_publish_worker_heartbeat.json",
    log_env="EOD_TEAM20_PUBLISH_WORKER_LOG",
    heartbeat_env="EOD_TEAM20_PUBLISH_WORKER_HEARTBEAT",
    overlay_name="team20_publishers.json",
    overlay_env="EOD_TEAM20_PUBLISHERS_FILE",
)

TEAM22 = PublishProfile(
    team_key="team22",
    queue_ref_prefix="TEAM22-QUEUE-",
    bot="TEAM22_QUEUE",
    log_name="team22_publish_worker.log",
    heartbeat_name="team22_publish_worker_heartbeat.json",
    log_env="EOD_TEAM22_PUBLISH_WORKER_LOG",
    heartbeat_env="EOD_TEAM22_PUBLISH_WORKER_HEARTBEAT",
    overlay_name="team22_publishers.json",
    overlay_env="EOD_TEAM22_PUBLISHERS_FILE",
)

TEAM23 = PublishProfile(
    team_key="team23",
    queue_ref_prefix="TEAM23-QUEUE-",
    bot="TEAM23_QUEUE",
    log_name="team23_publish_worker.log",
    heartbeat_name="team23_publish_worker_heartbeat.json",
    log_env="EOD_TEAM23_PUBLISH_WORKER_LOG",
    heartbeat_env="EOD_TEAM23_PUBLISH_WORKER_HEARTBEAT",
    overlay_name="team23_publishers.json",
    overlay_env="EOD_TEAM23_PUBLISHERS_FILE",
)

DEFAULT_TEAM_KEY = "team18"

#: The eBay team, added 2026-12-04. Shaped like Digital Marketing and not
#: like teams 19-23: `ph_allocation_team` holds no eBay row, so there is no
#: `team_id`, and the namespace token is a word rather than a number.
#:
#: REGISTERING THIS GRANTS NOTHING. `task_id_prefix` reads
#: `config/ebay_pilot.json`, where the namespace is still PROPOSED, so the
#: property RAISES and no submission can be built. `publishers.entries` is
#: `[]`, so `task_queue.resolve_publisher` answers nobody. The profile
#: exists so the worker can IDENTIFY an eBay request instead of refusing it
#: with `unknown team 'ebay'` - which is what teams 19-23 spent a month
#: doing, and what left Team 20's `Publish Requests` tab unable to hold a
#: single row.
EBAY = PublishProfile(
    team_key="ebay",
    queue_ref_prefix="EBAY-QUEUE-",
    bot="EBAY_QUEUE",
    log_name="ebay_publish_worker.log",
    heartbeat_name="ebay_publish_worker_heartbeat.json",
    log_env="EOD_EBAY_PUBLISH_WORKER_LOG",
    heartbeat_env="EOD_EBAY_PUBLISH_WORKER_HEARTBEAT",
    overlay_name="ebay_publishers.json",
    overlay_env="EOD_EBAY_PUBLISHERS_FILE",
)

_PROFILES: tuple[PublishProfile, ...] = (TEAM18, DM, TEAM19, TEAM20, TEAM22,
                                         TEAM23, EBAY)


def load_profiles() -> dict[str, PublishProfile]:
    """Every profile, after the isolation checks."""
    out: dict[str, PublishProfile] = {}
    for p in _PROFILES:
        if p.team_key in out:
            raise PublishProfileError(f"duplicate team {p.team_key!r}")
        out[p.team_key] = p

    # `task_id_prefix` is deliberately NOT in this list. It is a property
    # that reads the team's configuration file, and `load_profiles()` runs
    # on every `get_profile()` call: making it read two JSON files would
    # put a file read, and a possible refusal, in front of every caller
    # that only wants to know a log path. The same isolation check for
    # namespaces is `task_id_namespace.assert_isolated()`, with its own
    # test.
    for field in ("queue_ref_prefix", "bot", "log_name",
                  "heartbeat_name", "log_env", "heartbeat_env",
                  "overlay_name", "overlay_env"):
        seen: dict[object, str] = {}
        for p in out.values():
            value = getattr(p, field)
            if value in seen:
                raise PublishProfileError(
                    f"teams {seen[value]!r} and {p.team_key!r} share "
                    f"{field}={value!r}; their submissions would be "
                    f"indistinguishable")
            seen[value] = p.team_key

    # A prefix that is a prefix of another is as bad as sharing one: a
    # LIKE or startswith lookup on the shorter would match the longer.
    prefixes = {p.team_key: p.queue_ref_prefix for p in out.values()}
    for a, pa in prefixes.items():
        for b, pb in prefixes.items():
            if a != b and pb.startswith(pa):
                raise PublishProfileError(
                    f"{b!r}'s source_ref prefix {pb!r} starts with "
                    f"{a!r}'s {pa!r}; a prefix search for one would find "
                    f"the other's posts")
    return out


def get_profile(key: str | None = None) -> PublishProfile:
    profiles = load_profiles()
    chosen = (key or DEFAULT_TEAM_KEY).strip().lower()
    if chosen not in profiles:
        raise PublishProfileError(
            f"unknown team {chosen!r}; configured: {sorted(profiles)}")
    return profiles[chosen]


def profile_for_source_ref(source_ref: str | None) -> PublishProfile:
    """Whose namespace this `source_ref` is in. Raises if nobody's.

    The inverse of `source_ref_for`, and the point of having it is that a
    submission can be asked to name its own team instead of being trusted
    about it. `load_profiles` already refuses a registry in which one
    prefix starts with another, so at most one profile can match.

    An unrecognised prefix raises. It has to: a `source_ref` that belongs
    to no configured team cannot be checked against any roster, and
    "cannot be checked" must never read as "checked and fine".
    """
    ref = (source_ref or "").strip()
    if not ref:
        raise PublishProfileError(
            "this submission carries no source_ref, so there is no "
            "idempotency key and no team namespace to verify it against")
    for key in sorted(load_profiles()):
        prof = get_profile(key)
        if ref.startswith(prof.queue_ref_prefix):
            return prof
    raise PublishProfileError(
        f"source_ref {ref!r} is in no configured team's namespace "
        f"({', '.join(sorted(p.queue_ref_prefix for p in load_profiles().values()))}); "
        f"refusing to submit a task whose origin cannot be named")


def assert_identity(*, source_ref: str | None, bot: str | None,
                    staff_id: int | None) -> PublishProfile:
    """The one cross-team gate, run before every submission.

    Three facts decide which team a task was sent by, and before this
    function they were decided in three places that never compared notes:
    the `source_ref` prefix (the queue reader), `owner_bot` (the queue
    reader), and whose roster the assignee is on (the pilot config the
    runner loaded). BP-589157 is what that costs. Its `source_ref` said
    Team 18, its `owner_bot` said Team 18, and its assignee was Dilaksi,
    staff 51 - Digital Marketing. Every individual check passed, because
    no check ever held two of the three facts at once.

    So: the `source_ref` names the team, `owner_bot` must be that team's
    bot, and the assignee must be on that team's roster. Any disagreement
    raises, and `sync_one` turns that into a refusal to submit rather than
    a traceback. Returns the profile, so the caller can report it.
    """
    profile = profile_for_source_ref(source_ref)
    actual_bot = (bot or "").strip()
    if actual_bot != profile.bot:
        raise PublishProfileError(
            f"this submission's source_ref {source_ref!r} is in "
            f"{profile.team_key!r}'s namespace but its owner_bot is "
            f"{actual_bot or '(unset)'!r}, not {profile.bot!r}. A task must "
            f"not be recorded as coming from one team's queue under "
            f"another team's reference")
    assert_on_roster(staff_id, profile)
    return profile


# ---------------------------------------------------------------------------
# Who a task may be assigned to
# ---------------------------------------------------------------------------

def roster_staff_ids(profile: PublishProfile) -> list[int]:
    """The staff ids this team may publish to.

    Read from the team's own configuration, so a DM request naming a
    Team 18 staff id is refused by the roster check rather than by
    nothing at all.
    """
    import json
    path = profile.config_file
    if not path.is_file():
        raise PublishProfileError(
            f"team {profile.team_key!r} has no configuration at {path}, "
            f"so there is no roster to check an assignee against")
    cfg = json.loads(path.read_text(encoding="utf-8"))
    members = cfg.get("roster", {}).get("members", [])
    ids = []
    for m in members:
        try:
            ids.append(int(m["staff_id"]))
        except (KeyError, TypeError, ValueError):
            continue
    if not ids:
        raise PublishProfileError(
            f"{path} lists no roster staff id for {profile.team_key!r}")
    return ids


def assert_on_roster(staff_id: int | None,
                     profile: PublishProfile) -> int:
    """Refuse an assignee who is not on this team. Returns the id.

    This is the cross-team guard at the publishing layer. Without it a
    DM publish request could name staff 325 - a Team 18 employee - and
    the submission would succeed, putting a Digital Marketing task on
    an Utharsika board with a `DM-QUEUE-` reference nobody would think
    to look for.
    """
    if staff_id is None:
        raise PublishProfileError(
            f"no staff id resolved for this request; "
            f"{profile.team_key!r} publishes to a verified roster only")
    ids = roster_staff_ids(profile)
    if int(staff_id) not in ids:
        other = []
        for key, p in load_profiles().items():
            if key == profile.team_key:
                continue
            try:
                if int(staff_id) in roster_staff_ids(p):
                    other.append(key)
            except PublishProfileError:
                continue
        if other:
            raise PublishProfileError(
                f"staff {staff_id} is on team {other[0]!r}, not "
                f"{profile.team_key!r}. Refusing to publish a "
                f"{profile.team_key} task onto another team's board.")
        raise PublishProfileError(
            f"staff {staff_id} is not on the {profile.team_key!r} "
            f"roster ({len(ids)} members), so this request names "
            f"somebody this team may not assign work to")
    return int(staff_id)


# ---------------------------------------------------------------------------
# Delivery, which is not submission
# ---------------------------------------------------------------------------

#: Was a submitted post actually rendered onto the employee's sheet?
#: Bind %(staff_id)s and %(item_id)s.
DELIVERY_SQL = """
SELECT sp.staff_id, sp.item_id, sp.pos, sp.first_shown_at
  FROM staging_ai.person_sheet_position sp
 WHERE sp.staff_id = %(staff_id)s
   AND sp.item_id  = %(item_id)s
 ORDER BY sp.first_shown_at DESC
 LIMIT 1
"""


def delivery_state(rows: list[dict] | None, *, post_id: int | None,
                   staff_id: int | None) -> tuple[str, str]:
    """`(state, why)` for a submitted task's My Work delivery.

    `rows` is what `DELIVERY_SQL` returned, or **None** when the lookup
    could not be made. None is not emptiness: an unanswered query means
    `DELIVERY_NOT_VERIFIABLE`, never "not delivered". Reporting a
    employee as not having been given their task, on the strength of a
    query that failed, is the 2026-11-18 mistake in another costume.
    """
    if post_id is None:
        return DELIVERY_UNKNOWN, "no post_id, so nothing to look for"
    if rows is None:
        return (DELIVERY_UNKNOWN,
                "person_sheet_position could not be read; a source that "
                "did not answer is not a sheet without the task on it")
    if not rows:
        return (NOT_YET_DELIVERED,
                f"BP-{post_id} is in the database and not yet in "
                f"person_sheet_position. The feed renders the sheet "
                f"separately and has taken 7-23 minutes on observed "
                f"Team 18 tasks, so this is normal shortly after a "
                f"submission and a problem an hour later")
    row = rows[0]
    return (DELIVERED,
            f"BP-{post_id} first shown on staff {staff_id}'s sheet at "
            f"{row.get('first_shown_at')} in position {row.get('pos')}")
