"""Load the email -> staff_id registry that `publisher_identity` needs.

Where it lives, and why not in the repository
---------------------------------------------
    ~/.eod_secrets/team_publisher_identities.json
    (override: EOD_PUBLISHER_IDENTITIES_FILE)

CLAUDE.md line 24 forbids committing staff names, and a work email
contains one. So the file sits beside the other secrets, outside the
tree, exactly as `config/sheets.json` and the delivery pointers do. This
module reads it and never prints an address: `describe()` reports counts
and masked locals so a status command can prove the registry is loaded
without putting anybody's email in a terminal or a log.

What the file is for
--------------------
`publisher_identity.check` authorises the person who CLICKED Publish,
identified by the Google session email Apps Script captures. That email
has to become a canonical `staff_id`, and **no database table provides
it**: `ph_holder_staff_map` and `v_person_links` have no email column,
and `website_staff_sheet` has one but holds 7 rows and none of these
teams' people. The link is therefore declared, from a written
confirmation, and each entry records who confirmed it.

Shape
-----
    {
      "entries": [
        {
          "email": "...",
          "staff_id": 135,
          "team_key": "team19",
          "confirmed": true,
          "basis": "requester confirmation 2026-11-30",
          "confirmed_by": "...",
          "confirmed_at": "2026-11-30"
        }
      ]
    }

`confirmed: false` is honoured, not ignored: an unconfirmed entry is
loaded and then refused by `publisher_identity` with
`IDENTITY_NOT_CONFIRMED`. That is deliberate - a candidate is visible
rather than absent, so a reviewer can see who is waiting.

An entry missing `email`, `staff_id` or `team_key` is dropped, and a
duplicate email mapping to two staff ids is dropped by
`registry_from_rows`: two people behind one login is an identity defect,
and choosing either would attribute somebody's work to the wrong person.

This module grants nothing
--------------------------
It answers "who is this email". Whether that person may publish is
`task_queue.resolve_publisher` reading the team's own
`publishers.entries`, which is empty for teams 19, 22 and 23. A registry
entry alone cannot publish anything.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from . import publisher_identity as pi

REGISTRY_ENV = "EOD_PUBLISHER_IDENTITIES_FILE"
DEFAULT_REGISTRY = (Path.home() / ".eod_secrets"
                    / "team_publisher_identities.json")


class PublisherRegistryError(RuntimeError):
    """A registry that is present but unreadable. Never defaulted away."""


def registry_path(explicit: str | Path | None = None) -> Path:
    raw = explicit or os.environ.get(REGISTRY_ENV)
    return Path(raw).expanduser() if raw else DEFAULT_REGISTRY


def load(path: str | Path | None = None,
         *, team_key: str | None = None) -> dict[str, pi.Identity]:
    """The registry, or `{}` when the file does not exist.

    A MISSING file is not an error: it is the state of every team that
    has not been set up, and `publisher_identity` then refuses everybody
    with `EMAIL_NOT_IN_IDENTITY_REGISTRY`, which is correct. A file that
    exists and cannot be parsed IS an error - silently treating corrupt
    identity data as "no identities" would turn a mistake into a refusal
    that looks like policy.

    `team_key` narrows the result to one team, so a worker for team 19
    cannot authorise on an entry belonging to team 22 even if the file
    holds both.
    """
    target = registry_path(path)
    if not target.is_file():
        return {}
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PublisherRegistryError(
            f"{target} exists but could not be read: {exc}. Refusing to "
            f"treat unreadable identity data as 'no identities'") from exc

    rows = raw.get("entries") if isinstance(raw, dict) else raw
    if not isinstance(rows, list):
        raise PublisherRegistryError(
            f"{target}: expected an 'entries' list")

    usable = [r for r in rows
              if isinstance(r, dict) and r.get("email")
              and r.get("staff_id") is not None and r.get("team_key")]
    if team_key is not None:
        usable = [r for r in usable if r.get("team_key") == team_key]
    return pi.registry_from_rows(usable)


def _mask(email: str) -> str:
    """`th***@gmail.com`. Enough to recognise, not enough to publish."""
    local, _, domain = email.partition("@")
    if not domain:
        return "***"
    head = local[:2] if len(local) > 2 else local[:1]
    return f"{head}***@{domain}"


def describe(path: str | Path | None = None) -> dict:
    """Counts and masked addresses, for a `--status` command.

    No full address is ever returned, so a status output can be pasted
    into a ticket or a log without leaking a personal identifier.
    """
    target = registry_path(path)
    if not target.is_file():
        return {"path": str(target), "present": False, "entries": 0,
                "teams": {}, "note": "no registry: every publish request "
                                     "is refused for lack of identity"}
    reg = load(target)
    teams: dict[str, list[str]] = {}
    for ident in reg.values():
        teams.setdefault(ident.team_key or "(no team)", []).append(
            f"{_mask(ident.email)} -> staff {ident.staff_id}"
            f"{'' if ident.confirmed else '  [UNCONFIRMED]'}")
    return {"path": str(target), "present": True, "entries": len(reg),
            "teams": {k: sorted(v) for k, v in sorted(teams.items())}}
