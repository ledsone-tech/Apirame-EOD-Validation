"""One team, one workbook, checked before anything is written.

Why a guard rather than care
----------------------------
Every path that could write a Digital Marketing report into the Utharsika
workbook goes through a spreadsheet id that came from a file, an
environment variable or a command-line flag. All three are a string, and a
wrong string here does not fail: it succeeds, quietly, against the wrong
team's live workbook, overwriting a report a lead reads.

The existing engine already protects a tab from stale data and a run key
from being spent twice. Neither of those notices that the whole workbook
is the wrong one, because by the time they run the workbook is simply
"the book". So the check happens before the writer exists, once, against
the identity the team's own credential file declares.

What it refuses
---------------
* A workbook that is not this team's configured workbook, full stop.
* And where that workbook is **another configured team's**, it says so in
  those words, because that is the mistake worth naming. "Refusing to
  write the Digital Marketing report into the Utharsika Team workbook" is
  a sentence an operator can act on; "id mismatch" is not.
* Two teams configured with the same workbook id. That is not a run-time
  accident to be caught per run, it is a configuration that cannot be
  correct, and `assert_distinct_targets` is called by the tests and by
  `--status` rather than waiting for the day both teams run.

What it does NOT do
-------------------
It does not grant anything. Passing the guard means the target is the
right workbook; whether this run may write at all is still `--live`, the
run key, the source gate and the user's go-ahead.
"""

from __future__ import annotations

from . import team_profile as tp


class CrossTeamWriteError(RuntimeError):
    """A write was aimed at a workbook that is not this team's.

    Raised before any write. The message is safe to show: it carries
    team keys and a truncated id, never a credential.
    """


def _short(sheet_id: str) -> str:
    """Enough of an id to recognise, not enough to paste somewhere.

    Spreadsheet ids are not secrets in the way a password is, but
    CLAUDE.md forbids committing them and an error message ends up in a
    log file, so the message carries a stub.
    """
    sid = str(sheet_id or "")
    return f"{sid[:8]}...{sid[-4:]}" if len(sid) > 14 else sid or "(empty)"


def book_id(book_or_id) -> str:
    """The spreadsheet id, whether given a gspread book or the id itself."""
    if isinstance(book_or_id, str):
        return book_or_id.strip()
    for attr in ("id", "spreadsheet_id"):
        value = getattr(book_or_id, attr, None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    raise CrossTeamWriteError(
        f"cannot establish the spreadsheet id of {type(book_or_id).__name__}; "
        f"refusing to write to a workbook that cannot identify itself")


def configured_target(profile: tp.TeamProfile) -> str:
    """This team's own workbook id, from its own credential file.

    Read here rather than passed in, so that the identity the guard
    checks against cannot be supplied by the same caller that supplied
    the target.
    """
    import json
    path = profile.delivery_file
    import os
    override = os.environ.get(profile.delivery_env)
    if override:
        path = type(path)(override)
    if not path.is_file():
        raise CrossTeamWriteError(
            f"team {profile.key!r} has no delivery file at {path}, so its "
            f"own workbook id is unknown and no write can be checked "
            f"against it")
    sid = json.loads(path.read_text(encoding="utf-8")).get("spreadsheet_id")
    if not sid:
        raise CrossTeamWriteError(
            f"no 'spreadsheet_id' in {path}; team {profile.key!r} has no "
            f"declared workbook")
    return str(sid).strip()


def other_team_targets(profile: tp.TeamProfile) -> dict[str, str]:
    """Every OTHER configured team's workbook id, where it is readable.

    A team whose delivery file is absent on this machine contributes
    nothing: an id we cannot read is not an id we can collide with, and
    the primary check (is this MY workbook?) does not depend on it.
    """
    out: dict[str, str] = {}
    for key, other in tp.load_profiles().items():
        if key == profile.key:
            continue
        try:
            out[key] = configured_target(other)
        except (CrossTeamWriteError, ValueError, OSError):
            continue
    return out


def assert_target(book_or_id, profile: tp.TeamProfile) -> str:
    """Refuse unless this is `profile`'s own workbook. Returns the id."""
    target = book_id(book_or_id)
    mine = configured_target(profile)
    if target == mine:
        return target

    for key, sid in other_team_targets(profile).items():
        if sid == target:
            raise CrossTeamWriteError(
                f"refusing to write the {profile.display_name} report into "
                f"the workbook configured for team {key!r}. Workbook "
                f"{_short(target)} belongs to {key!r}; "
                f"{profile.key!r} writes only to {_short(mine)}.")

    raise CrossTeamWriteError(
        f"refusing to write: workbook {_short(target)} is not the one "
        f"team {profile.key!r} is configured for ({_short(mine)}). Check "
        f"'spreadsheet_id' in {profile.delivery_file.name}, the "
        f"{profile.delivery_env} environment variable, and any --sheet-id "
        f"passed on the command line.")


def assert_distinct_targets() -> dict[str, str]:
    """Every configured team writes somewhere different. Returns the map.

    Teams whose delivery file is not on this machine are absent from the
    result and are not an error: this check is about two teams pointed at
    one workbook, not about a machine that only runs one team.
    """
    targets: dict[str, str] = {}
    for key, profile in tp.load_profiles().items():
        try:
            targets[key] = configured_target(profile)
        except (CrossTeamWriteError, ValueError, OSError):
            continue
    seen: dict[str, str] = {}
    for key, sid in targets.items():
        if sid in seen:
            raise CrossTeamWriteError(
                f"teams {seen[sid]!r} and {key!r} are both configured to "
                f"write workbook {_short(sid)}. One team's report would "
                f"overwrite the other's.")
        seen[sid] = key
    return targets
