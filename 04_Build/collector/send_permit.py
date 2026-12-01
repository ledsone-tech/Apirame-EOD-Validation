r"""The third task gate, read before submitting instead of discovered after.

What this is for
----------------
`task_delivery.preflight` mirrors the two triggers everyone knows about -
`fn_board_post_two_objectives` (MD-094) and `fn_person_board_content_gate`
(MD-067) - and its docstring says why: "it stops a task being submitted
that would be silently held, which is the failure mode that matters".

It missed the hold that actually bites. Inside the content gate there is a
**third** check (R-087, MD 1 Nov 2026): `staging_ai.send_permit`. It is
time-dependent. `TASK_DOOR_SELFTEST` runs about every fifteen minutes, and
`FailureCatch` CLOSES the scope of any named test that fails, the moment it
fails. A task submitted into a closed scope is accepted, given a real
`post_id`, and closed in the same instant with `closed_at = created_at` -
never routed to anyone.

That cost us a Task ID in production. On 2026-12-01 the Team 22 worker
submitted TMP-22-0001 at 14:44; `KIND:GENERAL` had been closed at 14:40
after a 14:38 self-test failure. The post, BP-690381, exists and will
never reach Ilakkiya, and **a held post spends its `source_ref`
permanently** - TMP-22-0001 can never be published again under that
reference. Reading the permit first turns an unrecoverable loss into a
wait.

What it does NOT do
-------------------
It does not open anything, and it cannot be used to route around a closed
door. It only answers "would this be held?" before we spend the id. The
database still has the last word; this just stops us knocking on a door we
have already been told is shut.

Why the regex is matched in SQL
-------------------------------
`task_kind_rule.text_regex` is written in POSIX syntax with `\m` and `\M`
word boundaries, which Python's `re` does not implement - `re.search` on
`\m(ppc|campaigns?...)` raises `bad escape \m`. Re-implementing the
dialect would be inventing a second opinion about which scope a task falls
in, and the one that matters is the database's. So the match runs in
Postgres, with the text bound as a parameter, and this module only decides
what to do with the answer.
"""

from __future__ import annotations

#: No `task_kind_rule` match means GENERAL. The task kind comes from the
#: post's `text` alone - never `detail` - so a title carrying no keyword
#: lands here whatever the body says.
DEFAULT_KIND = "KIND:GENERAL"

OPEN = "OPEN"
CLOSED = "CLOSED"


#: Which `KIND:` scopes this text falls in. Bind %(text)s. Returns zero
#: rows for a text no enabled rule matches, which means DEFAULT_KIND.
KIND_SQL = """
SELECT k.kind
  FROM staging_ai.task_kind_rule k
 WHERE k.enabled
   AND %(text)s ~* k.text_regex
 ORDER BY k.kind
"""

#: The permit rows for the scopes we care about. Bind %(scopes)s.
PERMIT_SQL = """
SELECT p.scope, p.state, p.reason, p.changed_by, p.changed_at
  FROM staging_ai.send_permit p
 WHERE p.scope = ANY(%(scopes)s)
"""


def scopes_for(kinds, owner_bot: str | None = None) -> list[str]:
    """Every scope the gate will check for this task.

    `kinds` are bare kind names from `KIND_SQL` (`GENERAL`, `PPC`, ...).
    An empty list means the text matched no rule, which is `KIND:GENERAL`.
    """
    names = [str(k).strip() for k in (kinds or []) if str(k or "").strip()]
    out = [f"KIND:{n}" for n in names] or [DEFAULT_KIND]
    if owner_bot and str(owner_bot).strip():
        out.append(f"BOT:{str(owner_bot).strip()}")
    return out


def verdict(permit_rows, scopes) -> tuple[bool, str]:
    """`(may_submit, why_not)` for the scopes this task falls in.

    Two asymmetries, both taken from the gate's own body rather than
    assumed:

    * A **missing** permit row is fail-closed for a `KIND:` scope. The
      gate treats an unknown kind-door as shut, so we must too - being
      cheerful here would put us straight back to spending ids on posts
      that are held on arrival.
    * A missing `BOT:` row is harmless. The gate checks a `BOT:` scope
      only when a CLOSED row exists for it, which is why the absent
      `BOT:TEAM22_QUEUE` row never held anything.
    """
    by_scope = {}
    for row in permit_rows or []:
        scope = str(row.get("scope") or "").strip()
        if scope:
            by_scope[scope] = row

    for scope in scopes:
        row = by_scope.get(scope)
        if row is None:
            if scope.startswith("BOT:"):
                continue
            return False, (
                f"{scope} has no row in staging_ai.send_permit, and the "
                f"gate treats an unknown task-kind door as shut")
        state = str(row.get("state") or "").strip().upper()
        if state != OPEN:
            reason = str(row.get("reason") or "").strip()
            who = str(row.get("changed_by") or "?").strip()
            when = row.get("changed_at")
            return False, (
                f"{scope} is {state or 'not OPEN'} (closed by {who}"
                + (f" at {when}" if when else "")
                + ")" + (f": {reason[:160]}" if reason else ""))
    return True, ""


def check(board, *, text: str, owner_bot: str | None = None
          ) -> tuple[bool, str]:
    """Ask the database, through a board that can read it.

    `board` supplies `task_kinds_for(text)` and `send_permits(scopes)`.
    A board that cannot answer - a fixture, or a dry run with no
    connection - returns `(True, "")`, because this check exists to
    PREVENT a submission and must never become the thing that blocks a
    run it cannot speak about. The real submission path always has a
    connection; `preflight` already reports its own unknowns separately.
    """
    kinds_fn = getattr(board, "task_kinds_for", None)
    permits_fn = getattr(board, "send_permits", None)
    if kinds_fn is None or permits_fn is None:
        return True, ""
    kinds = kinds_fn(text)
    scopes = scopes_for(kinds, owner_bot)
    return verdict(permits_fn(scopes), scopes)
