"""Put back, on every cold start, what an ephemeral filesystem loses.

Render Free gives no persistent disk. The instance is rebuilt from the image
whenever it sleeps, is redeployed, or is moved, and everything written at
runtime goes with it. Three things this host needs are therefore restored
from the environment each time the process starts, not once at build time:

1. **The sign-in accounts.** On SQLite the user table is on that same disk.
   Without this, a restart leaves a site nobody can sign in to - and the
   natural fix under pressure is to open it up, which is the worst outcome
   for a page showing people's EOD records.
2. **The Google credential and token**, when the host is reading the real
   Sheet. The Google libraries want a path, so inline JSON is written to a
   file under the system temp directory - ephemeral, which is right for a
   credential.
3. **Nothing else.** The Sheet cache is deliberately *not* restored: it is a
   cache, `ph_sheet.cached` rehydrates it from the source when cold, and a
   cache that outlived its instance would be serving a reading nobody can
   date.

Every step is idempotent and no step raises. A bootstrap that crashes takes
the whole site down, and a site that is down teaches nobody anything; a
bootstrap that logs "I could not do this" leaves a page that says what is
wrong.

Nothing here logs a secret. Credentials are reported as present or absent,
by length, never by value.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path

log = logging.getLogger("ph_host.bootstrap")

_done = False


def _secret_dir() -> Path:
    """Where credential files go. Ephemeral, and that is intended."""
    override = os.environ.get("EOD_SECRET_DIR")
    base = Path(override) if override else Path(tempfile.gettempdir())
    path = base / "eod_secrets"
    path.mkdir(parents=True, exist_ok=True)
    return path


def restore_accounts() -> list:
    """Recreate the sign-in accounts named in the environment.

    `PH_USERS` is a JSON object of ``{"username": {"password": "...",
    "superuser": false}}``. The password is reset on every boot so the
    environment stays the single source of truth: rotating a password is an
    environment change and a restart, with no console session on a host that
    may not have one.
    """
    raw = os.environ.get("PH_USERS")
    if not raw:
        log.warning("PH_USERS is not set: no account will exist after a "
                    "restart, and nobody will be able to sign in.")
        return []

    try:
        wanted = json.loads(raw)
        if not isinstance(wanted, dict):
            raise ValueError("PH_USERS is not a JSON object")
    except Exception as exc:                       # noqa: BLE001
        log.error("PH_USERS could not be read (%s): no account restored.",
                  type(exc).__name__)
        return []

    from django.contrib.auth import get_user_model

    model = get_user_model()
    made = []
    for username, spec in wanted.items():
        if not isinstance(spec, dict):
            log.error("PH_USERS entry for %r is malformed; skipped.", username)
            continue
        password = spec.get("password")
        if not password:
            log.error("PH_USERS entry for %r has no password; skipped. An "
                      "account with no password is an unusable account, not "
                      "an open one.", username)
            continue
        try:
            user, created = model.objects.get_or_create(username=username)
            user.is_superuser = bool(spec.get("superuser"))
            user.is_staff = bool(spec.get("superuser") or spec.get("staff"))
            user.is_active = True
            user.set_password(password)
            user.save()
            made.append(username)
            log.info("account %r %s (superuser=%s)", username,
                     "created" if created else "refreshed", user.is_superuser)
        except Exception as exc:                   # noqa: BLE001
            log.error("account %r could not be restored: %s", username,
                      type(exc).__name__)
    return made


def restore_google_credentials() -> dict:
    """Write the Google credential and token out of the environment.

    Only needed when the host reads the real Sheet. In synthetic mode there
    is nothing to authorise and nothing is written.
    """
    from department_eod import ph_sheet

    if ph_sheet.source_mode() != ph_sheet.LIVE:
        log.info("source mode is %s: no Google credential needed.",
                 ph_sheet.source_mode())
        return {}

    written = {}
    pairs = (
        ("EOD_GSHEETS_CRED_JSON", "google_credential.json",
         "EOD_GSHEETS_CRED_FILE"),
        ("EOD_GSHEETS_TOKEN_JSON", "gsheets_token.json", None),
    )
    for env_name, filename, points_at in pairs:
        raw = os.environ.get(env_name)
        if not raw:
            log.warning("%s is not set.", env_name)
            continue
        try:
            json.loads(raw)                        # shape check, not a log
        except Exception:                          # noqa: BLE001
            log.error("%s is not valid JSON; not written.", env_name)
            continue
        target = _secret_dir() / filename
        try:
            target.write_text(raw, encoding="utf-8")
            try:
                os.chmod(target, 0o600)
            except OSError:
                pass                               # not every platform
            written[env_name] = str(target)
            log.info("%s written to %s (%d bytes)", env_name, target, len(raw))
            if points_at:
                os.environ[points_at] = str(target)
        except Exception as exc:                   # noqa: BLE001
            log.error("%s could not be written: %s", env_name,
                      type(exc).__name__)

    # google_credentials.py looks for the token beside the user's home by
    # default; point HOME at the ephemeral secret directory's parent so the
    # token it finds is the one just written.
    if "EOD_GSHEETS_TOKEN_JSON" in written:
        os.environ.setdefault("EOD_GSHEETS_TOKEN_FILE",
                              written["EOD_GSHEETS_TOKEN_JSON"])
    return written


def check_access_rules() -> bool:
    """Say plainly whether anyone can see anything."""
    from department_eod import access

    config = access.load_config()
    users = (config or {}).get("users") or {}
    if not users:
        log.warning(
            "No access rules are configured (DEPARTMENT_EOD_ACCESS_JSON). "
            "Default is deny, so every signed-in non-superuser will get a "
            "404 on every tab. That is the safe failure, not a broken one.")
        return False
    log.info("access rules loaded for %d user(s).", len(users))
    return True


def run(*, force: bool = False) -> dict:
    """Do all of it, once per process. Never raises."""
    global _done
    if _done and not force:
        return {}
    _done = True

    summary = {}
    try:
        summary["accounts"] = restore_accounts()
    except Exception as exc:                       # noqa: BLE001
        log.error("account restore failed: %s", type(exc).__name__)
        summary["accounts"] = []
    try:
        summary["credentials"] = sorted(restore_google_credentials())
    except Exception as exc:                       # noqa: BLE001
        log.error("credential restore failed: %s", type(exc).__name__)
        summary["credentials"] = []
    try:
        summary["access_rules"] = check_access_rules()
    except Exception as exc:                       # noqa: BLE001
        log.error("access check failed: %s", type(exc).__name__)
        summary["access_rules"] = False

    try:
        from department_eod import ph_sheet
        summary["source_mode"] = ph_sheet.source_mode()
        log.info("PH dashboard source mode: %s", summary["source_mode"])
    except Exception:                              # noqa: BLE001
        summary["source_mode"] = "unknown"
    return summary
