"""Who may see which department and which team. Default deny.

The three approved roles
------------------------
Confirmed by the requester 2026-12-10, and these three only:

``MAIN_ADMIN``       every department and every team.
``DEPARTMENT_HEAD``  one or more whole departments, and every team inside
                     them.
``TEAM_LEADER``      named teams only, and **no department page at all** -
                     see `TEAM` below for why that is not an oversight.

No Employee, QA Validator or Supervisor role is implemented; the requester
ruled all three out. The older `SELF` scope predates that decision and is
still honoured so that a redeploy cannot lock out whoever holds it today -
it is **not** one of the three roles, it grants strictly less than any of
them, and `06_QA/tests/test_access_roles.py` pins that it can never widen.
Whether it should be withdrawn is the requester's call, not an engineering
one, and it is recorded as owed in CONTRACT.md.

A role is written in the access file as ``"role": "TEAM_LEADER"``. The
older ``"scope": "..."`` spelling still works, because the live file uses
it. When an entry carries both and they disagree, the entry is **denied**
rather than resolved: two answers about someone's access is a question for
a human, and picking either one silently is how the wrong person gets in.

Why this and not Django groups, yet
-----------------------------------
Groups would be the right home for this, but creating them is an operational
act on the production database, and the production database is in a state
that has to be repaired first: on 2026-12-08 `auth_permission` held **no row
at all** for the six app labels the deployed code checks, so every
`@signed_in('<label>.<codename>')` fails for every non-superuser and only the
shared `admin` account can reach any page. Until that is approved and fixed,
a module that gated on a Django permission would gate on nothing.

So scope is configuration, read from a file, and the module is written so the
switch to groups later changes this file only. Three properties hold either
way, and the tests pin all three:

* **Default deny.** A user with no entry sees no department. Not all of
  them, not one of them - none.
* **A scope is explicit.** `SELF` needs a staff_id; without one it degrades
  to no access rather than to department-wide access.
* **Superuser is not a scope.** It is handled by the caller, declared at the
  call site, so reading this file never leaves you wondering who else got in.

The config file carries usernames and staff ids, so it is **git-ignored**.
`config/department_eod_access.example.json` is the tracked template.
"""

from __future__ import annotations

from dataclasses import dataclass

SELF = "SELF"
TEAM = "TEAM"
DEPARTMENT = "DEPARTMENT"
ALL = "ALL"
NONE = "NONE"

VALID_SCOPES = (SELF, TEAM, DEPARTMENT, ALL, NONE)

#: The three approved roles, widest first.
MAIN_ADMIN = "MAIN_ADMIN"
DEPARTMENT_HEAD = "DEPARTMENT_HEAD"
TEAM_LEADER = "TEAM_LEADER"

ROLES = (MAIN_ADMIN, DEPARTMENT_HEAD, TEAM_LEADER)

#: Role -> the scope that enforces it. The roles are the vocabulary the
#: requester approved; the scopes are what the code has always checked, so
#: this mapping is the whole of the translation and there is no second
#: enforcement path to keep in step.
ROLE_SCOPE = {
    MAIN_ADMIN: ALL,
    DEPARTMENT_HEAD: DEPARTMENT,
    TEAM_LEADER: TEAM,
}

#: The reverse, for showing a scope under its approved name.
SCOPE_ROLE = {v: k for k, v in ROLE_SCOPE.items()}


@dataclass(frozen=True)
class Scope:
    """What one signed-in user may see."""

    kind: str
    #: Department slugs this user may open. Empty for NONE, and empty for
    #: TEAM - a team leader gets their team's workspace, not the
    #: department page, because every department page is department-wide
    #: or another team's roster. See `resolve_scope`.
    departments: tuple[str, ...] = ()
    #: Team keys this user may open, spelled as the registry spells them
    #: (`team18` ... `team23`). Default deny: a key absent from here is
    #: refused even when the user may open the department around it.
    teams: tuple[str, ...] = ()
    #: Required by SELF, ignored otherwise.
    staff_id: str | None = None
    #: Why the scope is what it is - shown in the audit line on the page.
    reason: str = ""

    @property
    def role(self) -> str:
        """The approved role name for this scope, or "" when it has none.

        `SELF` has none on purpose: it is not one of the three roles, so
        naming it like one on a page would misreport what was approved.
        """
        return SCOPE_ROLE.get(self.kind, "")

    @property
    def allows_anything(self) -> bool:
        # `or self.teams` is what makes TEAM usable: a team leader holds no
        # department at all, and without this a page that asks this
        # question first would treat them as having no access.
        return self.kind != NONE and bool(self.departments or self.teams)

    def may_open(self, slug: str) -> bool:
        return self.kind != NONE and slug in self.departments

    def may_open_team(self, key) -> bool:
        """Whether this user may open team `key`. Default deny.

        Deliberately NOT derived from `may_open`: the whole point of the
        team role is that holding a department is not the same as holding
        every team inside it, and the five PH teams each have their own
        workbook. A falsy or unknown key is refused.
        """
        return self.kind != NONE and bool(key) and str(key) in self.teams


def _known_slugs() -> tuple[str, ...]:
    from . import contracts
    return tuple(d.slug for d in contracts.DEPARTMENTS)


def ph_team_keys() -> tuple[str, ...]:
    """The PH team keys, from the team registry rather than a literal.

    `ph_teams.PH_TEAM_IDS` is the approved list of PH teams; spelling them
    again here is how the two would drift apart on the day a sixth team is
    added, with the new team silently unreachable by any role.
    """
    from .ph_teams import PH_TEAM_IDS
    return tuple(f"team{n}" for n in PH_TEAM_IDS)


#: The department the five PH teams sit under. One spelling, imported by
#: `views.py` rather than repeated there.
PH_DEPARTMENT_SLUG = "ph-utharsika"


def department_teams() -> dict:
    """Department slug -> the team keys inside it.

    Only PH has a team registry, so only PH has teams. An empty tuple
    means "this department has no team-level pages", NOT "this department
    is empty": a department head of eBay holds eBay in full and simply has
    no team pages to be narrowed to. It also means a `TEAM_LEADER` can be
    assigned nowhere but PH, which is correct - there is nowhere else a
    team could be checked against a registry, and inferring one from a job
    name or a person's name is exactly what the requester ruled out.
    """
    teams = {slug: () for slug in _known_slugs()}
    if PH_DEPARTMENT_SLUG in teams:
        teams[PH_DEPARTMENT_SLUG] = ph_team_keys()
    return teams


def _known_team_keys() -> tuple[str, ...]:
    return ph_team_keys()


def teams_of(slugs) -> tuple[str, ...]:
    """Every team inside any of `slugs`, in registry order, no duplicates."""
    mapping = department_teams()
    out = []
    for slug in slugs:
        for key in mapping.get(slug, ()):
            if key not in out:
                out.append(key)
    return tuple(out)


def departments_of(team_keys) -> tuple[str, ...]:
    """Every department that owns any of `team_keys`, in registry order."""
    mapping = department_teams()
    return tuple(slug for slug, keys in mapping.items()
                 if any(k in keys for k in team_keys))


#: A "group" is the key `groups.py` and the schedule snapshot already
#: share: five PH teams plus three departments. Mapping the three to
#: their department slug here is what lets the group overview and the
#: schedule monitor be narrowed without either page inventing a second
#: idea of who owns a job.
GROUP_DEPARTMENT = {
    "dm": "digital-marketing",
    "ebay": "ebay",
    "ah": "amazon-ah",
}


def may_open_group(scope, key) -> bool:
    """Whether `scope` may see the group (team or department) `key`.

    A group this build cannot place - `group_of` returns "" for a job
    whose name matches no team and no department - is shown only to a
    MAIN_ADMIN. Fail closed: an unplaceable job is either
    infrastructure-wide or misnamed, and neither is a department head's
    to read.
    """
    key = str(key or "")
    if not key:
        return scope.kind == ALL
    if key in _known_team_keys():
        return scope.may_open_team(key)
    slug = GROUP_DEPARTMENT.get(key)
    return bool(slug) and scope.may_open(slug)


def covers_ph(scope) -> bool:
    """Whether this scope reaches any PH team at all.

    Asked before offering a link to the PH Workspace. A link to a page
    that will 404 is worse than no link, and a department head of eBay
    must not be offered one.
    """
    return any(scope.may_open_team(k) for k in ph_team_keys())


def _kind_of(entry: dict, username: str):
    """The scope kind this entry asks for, as ``(kind, deny_reason)``.

    Reads the approved `role` spelling first and the older `scope` one
    second. When both are present and disagree, this denies: two different
    answers about one person's access is a question for a human, and
    quietly taking either one is how the wrong person gets in. It does not
    take the narrower of the two either - a typo in the wider field would
    then pass unnoticed for as long as nobody checked.
    """
    raw_role = entry.get("role")
    raw_scope = entry.get("scope")

    from_role = None
    if raw_role is not None:
        if raw_role not in ROLE_SCOPE:
            return None, (
                f"access entry for '{username}' names an unknown role "
                f"({raw_role!r}); the three are "
                f"{', '.join(ROLES)}; default is deny")
        from_role = ROLE_SCOPE[raw_role]

    from_scope = None
    if raw_scope is not None:
        if raw_scope not in VALID_SCOPES or raw_scope == NONE:
            return None, (
                f"access entry for '{username}' names no usable scope "
                f"({raw_scope!r}); default is deny")
        from_scope = raw_scope

    if from_role is not None and from_scope is not None:
        if from_role != from_scope:
            return None, (
                f"access entry for '{username}' carries role {raw_role!r} "
                f"and scope {raw_scope!r}, which do not agree. Two answers "
                f"about one person's access is a question for a human, so "
                f"this entry grants nothing until it is corrected.")
        return from_role, ""

    if from_role is not None:
        return from_role, ""
    if from_scope is not None:
        return from_scope, ""
    return None, (
        f"access entry for '{username}' names neither a role nor a scope; "
        f"default is deny")


def resolve_scope(username: str, config: dict, *,
                  is_superuser: bool = False) -> Scope:
    """Return the `Scope` for `username`.

    `config` is the parsed access file: ``{"users": {"<username>": {"role":
    "...", "departments": [...], "teams": [...], "staff_id": "..."}}}``.
    Anything malformed is treated as no access, never as more access.
    """
    if is_superuser:
        return Scope(ALL, _known_slugs(), teams=_known_team_keys(),
                     reason="Django superuser - sees every department")

    # `users` is checked for its type, not merely for truthiness. A
    # string or a list there raised `AttributeError` on `.get`, which is
    # a 500 on every page for every user - the access file is read on
    # each request - rather than the deny this module promises. It was
    # never a way in, but "malformed input grants nothing" has to mean
    # the dashboard stays up and says so.
    users = (config or {}).get("users") if isinstance(config, dict) else None
    entry = users.get(username) if isinstance(users, dict) else None
    if not isinstance(entry, dict):
        return Scope(NONE, reason=(
            f"no access entry for '{username}'; default is deny"))

    kind, denial = _kind_of(entry, username)
    if kind is None:
        return Scope(NONE, reason=denial)

    known = _known_slugs()
    if kind == ALL:
        return Scope(ALL, known, teams=_known_team_keys(),
                     reason="role MAIN_ADMIN in the access file")

    # --- TEAM: named teams, and no department page -----------------------
    #
    # A team leader holds no department slug, and that is the point rather
    # than an omission. Every department page is either department-wide or
    # narrowed to ONE team's roster - `ph-utharsika` is narrowed to team
    # 18's five people - so handing the PH department page to the leader of
    # team 23 would show them team 18's rows. The workspace, which is
    # per-team and per-workbook, is what they get.
    if kind == TEAM:
        requested = entry.get("teams") or []
        if not isinstance(requested, list):
            return Scope(NONE, reason=(
                f"access entry for '{username}' has a malformed teams "
                f"list; default is deny"))
        known_teams = _known_team_keys()
        allowed = tuple(str(k) for k in requested if str(k) in known_teams)
        if not allowed:
            return Scope(NONE, reason=(
                f"access entry for '{username}' is role TEAM_LEADER but "
                f"names no team this build knows (the teams are "
                f"{', '.join(known_teams)}); default is deny"))
        return Scope(TEAM, (), teams=allowed,
                     reason="role TEAM_LEADER in the access file")

    requested = entry.get("departments") or []
    if not isinstance(requested, list):
        return Scope(NONE, reason=(
            f"access entry for '{username}' has a malformed departments "
            f"list; default is deny"))

    # An unknown slug is dropped, not honoured and not fatal: a renamed tab
    # must not silently widen or crash anyone's access.
    allowed = tuple(s for s in requested if s in known)
    if not allowed:
        return Scope(NONE, reason=(
            f"access entry for '{username}' names no department this build "
            f"knows; default is deny"))

    if kind == SELF:
        staff_id = entry.get("staff_id")
        if not staff_id:
            # Degrade downwards. The alternative - treating a SELF entry with
            # no staff_id as department-wide - would hand an employee their
            # colleagues' rows because a field was left blank.
            return Scope(NONE, reason=(
                f"access entry for '{username}' is scope SELF with no "
                f"staff_id, so no row can be matched; default is deny"))
        # Only the teams whose APPROVED roster actually contains this
        # person. Not every team in their department: the workspace shows
        # a team's roster and its workbook title in the page shell before
        # any row filter applies, so a PH employee handed all five team
        # keys could read four other teams' rosters. Where a roster is
        # not established the team is excluded, never assumed - see
        # `teams_for_staff`.
        return Scope(SELF, allowed,
                     teams=teams_for_staff(staff_id, allowed),
                     staff_id=str(staff_id),
                     reason="scope SELF in the access file")

    return Scope(DEPARTMENT, allowed, teams=teams_of(allowed),
                 reason="role DEPARTMENT_HEAD in the access file")


def filter_rows(scope: Scope, rows):
    """Narrow `rows` to what `scope` may see.

    Only `SELF` narrows: `DEPARTMENT` and `ALL` have already been narrowed by
    which tab the user was allowed to open.
    """
    if scope.kind == NONE:
        return ()
    if scope.kind == SELF:
        return tuple(r for r in rows if str(r.staff_id) == scope.staff_id)
    return tuple(rows)


def teams_for_staff(staff_id, slugs) -> tuple[str, ...]:
    """The teams inside `slugs` whose approved roster names `staff_id`.

    `Team.expected_staff_ids` is the approved roster and it is **empty for
    every team but 18**, because `config/teams.json` says so in its own
    provenance note. An empty roster therefore means *not established*,
    not *nobody*, and a team with one is left out rather than guessed at.
    That is the difference between an employee reaching their own team and
    an employee reaching all five.
    """
    from . import ph_teams
    wanted = str(staff_id)
    inside = teams_of(slugs)
    out = []
    for team in ph_teams.all_teams():
        if team.key not in inside:
            continue
        if any(str(sid) == wanted for sid in team.expected_staff_ids):
            out.append(team.key)
    return tuple(out)


def visible_departments(scope: Scope):
    """The departments to show in the navigation, in registry order.

    Two filters, and they answer different questions. `scope.may_open`
    is "is this yours"; `contracts.hidden_departments()` is "has this
    department started". A department that has not started is hidden
    from everyone, including an admin who may open everything, because
    an empty tab reads as a team that did nothing rather than as a team
    that has not begun.

    The hidden list is read from the store rather than from this file:
    which departments have started is a business switch, and D7 does
    not allow one to be written into code. The registry's `visible`
    flags are its documented default.

    Hidden is not denied: the list governs what is shown, and
    `may_open` still governs what is served, so a direct URL continues
    to work for whoever is authorised. That is deliberate - the team
    needs to be able to look at their own tab while setting it up.
    """
    from . import contracts
    hidden = contracts.hidden_departments()
    return tuple(d for d in contracts.DEPARTMENTS
                 if d.slug not in hidden and scope.may_open(d.slug))


def visible_teams(scope: Scope):
    """The teams to offer in the workspace switcher, in registry order.

    The switcher is cosmetic - `views.ph_workspace` refuses an
    unauthorised `?team=` on the server whatever is drawn here - but a
    switcher listing teams that answer 404 is its own kind of wrong.
    """
    from . import ph_teams
    return tuple(t for t in ph_teams.all_teams() if scope.may_open_team(t.key))


def default_team_for(scope: Scope):
    """The team to open when the URL names none, or None.

    Without this the workspace lands every user on the registry's default
    team, which is team 18: the leader of team 23 would open `/ph/` and be
    refused on their own home page.
    """
    allowed = visible_teams(scope)
    return allowed[0] if allowed else None


def filter_teams(scope: Scope, team_keys) -> tuple[str, ...]:
    """Narrow a sequence of team keys to the ones `scope` may open.

    Used by the pages that list work per team - the group overview and the
    schedule monitor - so that neither has to re-implement the check.
    """
    return tuple(k for k in team_keys if scope.may_open_team(k))


def load_config(path=None) -> dict:
    """Read the access file. A missing or malformed file grants nothing.

    Three sources, in order:

    1. an explicit ``path``;
    2. ``DEPARTMENT_EOD_ACCESS_JSON`` - the config **inline** in the
       environment. A platform with an ephemeral filesystem (Render Free
       among them) loses an uploaded file on every restart, and a lost
       access file means default-deny: everyone locked out after a redeploy
       with nothing in the logs to say why. An environment variable survives
       the restart;
    3. ``DEPARTMENT_EOD_ACCESS_FILE``, else
       ``config/department_eod_access.json`` relative to the host project.

    The config carries usernames and staff ids either way, so the file is
    git-ignored and the variable must be a secret. The tracked template is
    ``config/department_eod_access.example.json``.

    Malformed input grants nothing - never more.
    """
    import json
    import os
    from pathlib import Path

    if path is None:
        inline = os.environ.get("DEPARTMENT_EOD_ACCESS_JSON")
        if inline:
            try:
                data = json.loads(inline)
            except Exception:                      # noqa: BLE001
                return {}
            return data if isinstance(data, dict) else {}

    if path is None:
        override = os.environ.get("DEPARTMENT_EOD_ACCESS_FILE")
        path = Path(override) if override else (
            Path("config") / "department_eod_access.json")
    path = Path(path)

    try:
        if not path.is_file():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:                              # noqa: BLE001
        return {}
    return data if isinstance(data, dict) else {}
