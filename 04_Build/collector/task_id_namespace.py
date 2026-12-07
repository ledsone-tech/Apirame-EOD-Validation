"""Which Task ID namespace a team's Central Task Queue uses, and who mints one.

Two values, read from the team's own approved configuration file and from
nowhere else:

* the **prefix** - `TMP-18-` for Team 18, `TMP-DM-` for Digital Marketing,
* the **issuing mode** - whether the queue pass writes an id into an empty
  Task ID cell, or whether a human types every one.

Why this is configuration and not a constant
--------------------------------------------
It was a constant, in three places that disagreed, and the disagreement was
invisible because nothing ever exercised the DM side:

* `dm_queue.TASK_ID_PREFIX` said `DM-TSK-`,
* `task_identity._TMP` matched neither `DM-TSK-0001` nor anything else DM
  could have issued,
* the generated `dm_queue_validation.gs` carried **Team 18's** task-id
  pattern verbatim, because the generator substitutes `TMP-18-` and the
  pattern string contains `TMP-` without the `18`.

So DM's declared prefix was invalid to DM's own validator, and
`issue_task_ids.py` - whose team number comes from `team18_pilot.json` and
whose `--team-id` is typed `int` - could only ever have stamped `TMP-18-`
ids on a DM row. A value that three files hold three opinions about is not a
constant; it is configuration that was never given a home. `CONTRACT.md`
§1.7 is the record, and `dm.task_id_prefix` is its `blos_keys` key.

What this module refuses
------------------------
An **unapproved** namespace, and it refuses by raising rather than by
falling back. There is deliberately no default: the one thing a DM queue must
never do is quietly use `TMP-18-`, and `x or default()` in a lookup like this
is how the 2026-11-25 DSN incident connected a job to the wrong database.

Nothing here grants permission to publish. A namespace says what a task id
looks like; whether anybody may submit one is still
`task_queue.resolve_publisher`, and for Digital Marketing the answer is
nobody.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache

from . import task_identity as ti
from . import team_profile as tp

#: The key inside a team's pilot JSON.
CONFIG_KEY = "task_id_prefix"

#: The queue pass fills an empty Task ID cell itself. Team 18.
AUTOMATIC = "AUTOMATIC"
#: Every Task ID is typed by a human; the queue pass writes no cell. The
#: Digital Marketing decision of 2026-11-27, `CONTRACT.md` §1.7.
MANUAL_ONLY = "MANUAL_ONLY"
#: BOTH: a typed id is accepted and kept, an empty cell is filled.
#:
#: The two are ONE sequence, not two. A typed id raises the high-water
#: mark in `task_id_sequence` (`observe`), so the next automatic id comes
#: after it instead of colliding with it when the counter catches up.
#: That shared mark is the whole difference between this mode and simply
#: switching a queue to AUTOMATIC.
#:
#: Declared here so the mechanism can be built and tested. **No team is
#: in this mode.** Teams 19/22/23 remain `MANUAL_ONLY` until the
#: `management_signoff: PENDING` in their pilot configs is resolved;
#: moving a team here is a policy change, not a code change.
MANUAL_OR_AUTOMATIC = "MANUAL_OR_AUTOMATIC"
ISSUING_MODES = (AUTOMATIC, MANUAL_ONLY, MANUAL_OR_AUTOMATIC)

#: In force because it is the value the live pipeline already uses, and
#: changing it would rename production task ids. Team 18.
INHERITED = "INHERITED"
#: In force because a named person approved it at a recorded time.
APPROVED = "APPROVED"
#: Written down, not in force. The code refuses to act on it.
PROPOSED = "PROPOSED"
STATES = (INHERITED, APPROVED, PROPOSED)


class TaskIdNamespaceError(ValueError):
    """A namespace that is missing, malformed, unapproved or shared."""


@dataclass(frozen=True)
class Namespace:
    """One team's approved Task ID namespace."""

    team_key: str
    #: `TMP-DM-`. Always `TMP-<token>-`, so one pattern covers every team.
    prefix: str
    #: `18`, `DM`. Canonical, upper-cased.
    token: str
    issuing: str
    state: str
    approved_by: str
    approved_at: str
    management_signoff: str

    @property
    def issues_automatically(self) -> bool:
        """May a pass FILL an empty Task ID cell on this queue?

        True for `AUTOMATIC` and for `MANUAL_OR_AUTOMATIC`. Every existing
        caller asks this question to decide whether it may write, so
        adding the dual mode here is what makes it work - and is why no
        team is put in that mode by this change.
        """
        return self.issuing in (AUTOMATIC, MANUAL_OR_AUTOMATIC)

    @property
    def accepts_manual(self) -> bool:
        """May a human type an id on this queue and have it kept?

        True for `MANUAL_ONLY` and `MANUAL_OR_AUTOMATIC` - and also for
        `AUTOMATIC`, which is not a slip: `plan_id_issue` rule 1 keeps an
        id a human typed exactly as it keeps one it issued, because it
        has no way to tell them apart and must not acquire one. Team 18
        has always behaved this way.
        """
        return True

    @property
    def uses_sequence_store(self) -> bool:
        """Does this team allocate from `task_id_sequence`?

        Only the teams listed in that module's `STORE_TEAMS`. Team 18
        keeps taking the next id from the highest on the tab, because its
        behaviour is proven in production and must not change.
        """
        from . import task_id_sequence as seq
        return self.team_key in seq.STORE_TEAMS

    def format(self, seq: int) -> str:
        """`TMP-DM-0001`, built by the one id formatter there is."""
        return ti.format_temp_ref(self.token, seq)

    def owns(self, ref: str | None) -> bool:
        """True when `ref` is a temporary id of THIS team."""
        if not ti.is_temp_ref(ref):
            return False
        return ti.parse_temp_ref(ref)[0] == self.token

    def as_dict(self) -> dict:
        return {"team_key": self.team_key, "prefix": self.prefix,
                "token": self.token, "issuing": self.issuing,
                "state": self.state, "approved_by": self.approved_by,
                "approved_at": self.approved_at,
                "management_signoff": self.management_signoff}


def _token_of(prefix: str) -> str:
    """The team token inside `TMP-<token>-`.

    Validated through `task_identity` rather than by a second regex here:
    a prefix this module accepted and that module's pattern rejected would
    give a team ids that nothing downstream could read.
    """
    value = str(prefix or "").strip()
    if not value.startswith("TMP-") or not value.endswith("-"):
        raise TaskIdNamespaceError(
            f"a Task ID prefix is TMP-<token>-, for example TMP-DM-; got "
            f"{prefix!r}")
    token = value[len("TMP-"):-1]
    try:
        canonical = ti.team_token(token)
    except ti.TaskRefError as exc:
        raise TaskIdNamespaceError(f"{prefix!r}: {exc}") from exc
    probe = f"TMP-{canonical}-0001"
    if not ti.is_temp_ref(probe):
        raise TaskIdNamespaceError(
            f"{prefix!r} would produce {probe}, which task_identity does "
            f"not recognise as a task id")
    return canonical


def _read(team_key: str, *, require_approval: bool = True) -> Namespace:
    """The team's namespace as its configuration declares it.

    `require_approval=False` reads the DECLARED prefix without insisting
    the namespace is approved. It exists for `assert_isolated`, which asks
    a different question from `namespace()`: not "may this team issue ids"
    but "would two teams' ids be indistinguishable". A prefix collides
    whether or not anybody has approved it, and before 2026-12-04 a single
    unapproved team made the collision check raise for every approved team
    as well - so the check was blind exactly when a new team was being
    added, which is the only time a collision can be introduced.

    It is never a way to publish under an unapproved namespace: `namespace`
    and `_cached` keep the gate, and nothing else calls this with False.
    """
    profile = tp.get_profile(team_key)
    path = profile.config_file
    if not path.is_file():
        raise TaskIdNamespaceError(
            f"team {profile.key!r} has no configuration at {path}, so it "
            f"has no approved Task ID namespace")
    raw = json.loads(path.read_text(encoding="utf-8"))
    block = raw.get(CONFIG_KEY)
    if not isinstance(block, dict):
        raise TaskIdNamespaceError(
            f"{path.name} has no {CONFIG_KEY!r} block; a Task ID namespace "
            f"is a business-configuration value (CONTRACT.md 1.7) and is "
            f"never defaulted in code")

    state = str(block.get("state") or "").strip().upper()
    if state not in STATES:
        raise TaskIdNamespaceError(
            f"{path.name}: {CONFIG_KEY}.state is {block.get('state')!r}; "
            f"expected one of {list(STATES)}. A key's state is part of the "
            f"key")

    approved_by = str(block.get("approved_by") or "").strip()
    approved_at = str(block.get("approved_at") or "").strip()
    if state == PROPOSED and require_approval:
        raise TaskIdNamespaceError(
            f"{path.name}: {CONFIG_KEY} is PROPOSED, not approved. Nothing "
            f"issues, validates against or publishes under an unapproved "
            f"Task ID namespace")
    if state == APPROVED and require_approval and not (approved_by and approved_at):
        raise TaskIdNamespaceError(
            f"{path.name}: {CONFIG_KEY} claims APPROVED with approved_by="
            f"{approved_by!r} and approved_at={approved_at!r}; both must "
            f"name a person and a time. Clearing either withdraws the "
            f"approval, which is the intended way to withdraw it")

    issuing = str(block.get("issuing") or "").strip().upper()
    if issuing not in ISSUING_MODES:
        raise TaskIdNamespaceError(
            f"{path.name}: {CONFIG_KEY}.issuing is {block.get('issuing')!r}; "
            f"expected one of {list(ISSUING_MODES)}")

    prefix = str(block.get("value") or "").strip()
    token = _token_of(prefix)
    return Namespace(
        team_key=profile.key, prefix=f"TMP-{token}-", token=token,
        issuing=issuing, state=state, approved_by=approved_by,
        approved_at=approved_at,
        management_signoff=str(block.get("management_signoff") or "").strip(),
    )


@lru_cache(maxsize=None)
def _cached(team_key: str) -> Namespace:
    return _read(team_key)


@lru_cache(maxsize=None)
def _cached_declared(team_key: str) -> Namespace:
    return _read(team_key, require_approval=False)


def namespace(team_key: str | None = None, *, reload: bool = False) \
        -> Namespace:
    """The approved namespace for a team, or raise.

    Cached, because a queue pass asks per row and the answer is a file.
    `reload=True` re-reads, which is what a test editing the file needs.
    """
    key = (team_key or tp.DEFAULT_TEAM_KEY).strip().lower()
    if reload:
        _cached.cache_clear()
    return _cached(key)


def all_namespaces(*, reload: bool = False) -> dict[str, Namespace]:
    if reload:
        _cached.cache_clear()
    return {p.key: _cached(p.key) for p in tp.load_profiles().values()}


def declared_namespaces(*, reload: bool = False) -> dict[str, Namespace]:
    """Every team's DECLARED namespace, approved or not.

    Use this only to compare prefixes. `Namespace.state` says whether the
    team may actually issue anything, and `namespace()` is the gate.
    """
    if reload:
        _cached_declared.cache_clear()
    return {p.key: _cached_declared(p.key) for p in tp.load_profiles().values()}


def assert_isolated(*, reload: bool = False) -> dict[str, Namespace]:
    """No two teams share a namespace, and none is a prefix of another.

    A shared token would let one team's queue issue an id the other's queue
    has already given to a different task, and the two would then collide in
    `person_board_post.source_ref` - the failure `publish_profile` exists to
    prevent, checked here because the prefix now lives in configuration and
    configuration can be edited without touching code.

    The prefix check matters as well as the equality one: a `startswith`
    lookup for the shorter prefix would find the longer one's ids.

    This reads DECLARED prefixes, so a team whose namespace is still
    `PROPOSED` is checked for collision too. That is the point: a collision
    is introduced when a team is ADDED, which is precisely when its
    namespace has not been approved yet. Approval is still what decides
    whether a team may issue an id - `namespace()` - and this function
    grants nothing.
    """
    spaces = declared_namespaces(reload=reload)
    by_token: dict[str, str] = {}
    for key, ns in sorted(spaces.items()):
        if ns.token in by_token:
            raise TaskIdNamespaceError(
                f"teams {by_token[ns.token]!r} and {key!r} both issue "
                f"TMP-{ns.token}- ids; their task ids would be "
                f"indistinguishable")
        by_token[ns.token] = key
    for a, na in sorted(spaces.items()):
        for b, nb in sorted(spaces.items()):
            if a != b and nb.prefix.startswith(na.prefix):
                raise TaskIdNamespaceError(
                    f"{b!r}'s Task ID prefix {nb.prefix!r} starts with "
                    f"{a!r}'s {na.prefix!r}; a prefix search for one would "
                    f"find the other's ids")
    return spaces


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--team")
    args = ap.parse_args(argv)
    keys = [args.team] if args.team else sorted(tp.load_profiles())
    rc = 0
    for key in keys:
        try:
            ns = namespace(key, reload=True)
        except (TaskIdNamespaceError, tp.TeamProfileError) as exc:
            print(f"{key:<8} REFUSED: {exc}")
            rc = 2
            continue
        print(f"{key:<8} {ns.prefix:<10} {ns.issuing:<12} {ns.state:<10} "
              f"by {ns.approved_by or '-'} at {ns.approved_at or '-'}")
    try:
        assert_isolated(reload=True)
    except TaskIdNamespaceError as exc:
        print(f"ISOLATION REFUSED: {exc}")
        rc = 2
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
