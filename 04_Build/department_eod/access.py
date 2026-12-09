"""Who may see which department. Default deny.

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
DEPARTMENT = "DEPARTMENT"
ALL = "ALL"
NONE = "NONE"

VALID_SCOPES = (SELF, DEPARTMENT, ALL, NONE)


@dataclass(frozen=True)
class Scope:
    """What one signed-in user may see."""

    kind: str
    #: Department slugs this user may open. Empty for NONE.
    departments: tuple[str, ...] = ()
    #: Required by SELF, ignored otherwise.
    staff_id: str | None = None
    #: Why the scope is what it is - shown in the audit line on the page.
    reason: str = ""

    @property
    def allows_anything(self) -> bool:
        return self.kind != NONE and bool(self.departments)

    def may_open(self, slug: str) -> bool:
        return self.kind != NONE and slug in self.departments


def _known_slugs() -> tuple[str, ...]:
    from . import contracts
    return tuple(d.slug for d in contracts.DEPARTMENTS)


def resolve_scope(username: str, config: dict, *,
                  is_superuser: bool = False) -> Scope:
    """Return the `Scope` for `username`.

    `config` is the parsed access file: ``{"users": {"<username>": {"scope":
    "...", "departments": [...], "staff_id": "..."}}}``. Anything malformed
    is treated as no access, never as more access.
    """
    if is_superuser:
        return Scope(ALL, _known_slugs(),
                     reason="Django superuser - sees every department")

    entry = ((config or {}).get("users") or {}).get(username)
    if not isinstance(entry, dict):
        return Scope(NONE, reason=(
            f"no access entry for '{username}'; default is deny"))

    kind = entry.get("scope")
    if kind not in VALID_SCOPES or kind == NONE:
        return Scope(NONE, reason=(
            f"access entry for '{username}' names no usable scope "
            f"({kind!r}); default is deny"))

    known = _known_slugs()
    if kind == ALL:
        return Scope(ALL, known, reason="scope ALL in the access file")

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
        return Scope(SELF, allowed, staff_id=str(staff_id),
                     reason="scope SELF in the access file")

    return Scope(DEPARTMENT, allowed,
                 reason="scope DEPARTMENT in the access file")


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


def visible_departments(scope: Scope):
    """The departments to show in the navigation, in registry order."""
    from . import contracts
    return tuple(d for d in contracts.DEPARTMENTS if scope.may_open(d.slug))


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
