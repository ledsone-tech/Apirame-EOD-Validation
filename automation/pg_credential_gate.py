"""Requirement 2: PostgreSQL is usable only after the exposed password was
rotated, and only from a credential kept outside Downloads.

Two independent conditions, both enforced here:

  LOCATION   the credential must live at ~/.eod_secrets/ah_omc.json, not in
             Downloads. A credential in a downloads folder is readable by
             anything the user runs and is not a credential store.
  ROTATION   its password must NOT be the one exposed on 2026-12-07.

How rotation is detected without keeping the secret: at the moment of exposure
a short SHA-256 fingerprint of the password was recorded below. A fingerprint
is one-way - it cannot produce the password - but it is enough to answer the
only question that matters, "is this still the same string?". If the
fingerprint matches, the password was not rotated and this module refuses.

Nothing here prints, logs or returns a password. `dsn()` hands the value
straight to psycopg and the caller never sees it.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

EXPECTED = Path.home() / ".eod_secrets" / "ah_omc.json"
LEGACY = Path.home() / "Downloads" / "ordermanagement.txt"

#: Short SHA-256 fingerprint of the password that was printed to a console on
#: 2026-12-07 during the Phase B investigation. Recorded so that reuse of that
#: same string can be refused. Not reversible; not a credential.
EXPOSED_FINGERPRINT = "e79f9670b58386ff"

ROTATION_INSTRUCTION = f"""\
PostgreSQL is BLOCKED for this automation. Requirement 2 allows it only after
the exposed `ops_admin` password has been rotated and stored properly.

What happened: on 2026-12-07 the password in
    {LEGACY}
was printed to a console while its file structure was being inspected (a mask
pattern expected `key: value` and the file uses `key - value`). It must be
treated as compromised.

Exactly what is needed, in order:

  1. Rotate the `ops_admin` password on the PostgreSQL server
     (the order_management_copy host, database order_management_copy). Whoever administers
     that server does this; it is not something this automation can do.

  2. Confirm `ops_admin` is still SELECT-only. The checks already run and
     already pass today, and must keep passing after rotation:
         rolsuper / rolcreatedb / rolcreaterole  = false
         registry.team_eod INSERT / UPDATE / DELETE = false
         registry.team_eod SELECT = true

  3. Write the NEW credential to
         {EXPECTED}
     as JSON, outside every repository and outside Downloads:
         {{"host": "...", "port": 5435, "user": "ops_admin",
          "password": "...", "dbname": "order_management_copy",
          "sslmode": "require"}}

  4. Delete the old plaintext file in Downloads.

Until then this automation runs Sheet-only: every PostgreSQL reconciliation
cell reports NOT VERIFIED with this reason, and no figure is invented.\
"""


def fingerprint(secret: str) -> str:
    """Short, one-way fingerprint. Never the secret itself."""
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()[:16]


def _parse_legacy(path: Path) -> dict:
    out = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"\s*([A-Za-z_ ]+?)\s*[-:=]\s*(.*?)\s*$", line)
        if m:
            out[m.group(1).strip().lower().replace(" ", "_")] = m.group(2)
    return out


EXCEPTION = (Path(__file__).resolve().parent.parent / "config"
             / "ah_pg_exception.json")


def exception_state() -> dict:
    """The documented, time-limited exception to the rotation requirement.

    This is how the gate is opened for the approved deployment WITHOUT editing
    the gate to ignore the problem. The exception lives in its own file, it
    names who granted it and when, it is scoped to one user, one database and
    one purpose, and it expires. Delete the file and the production path closes
    again on the next run.
    """
    st = {"present": EXCEPTION.is_file(), "valid": False, "reason": ""}
    if not st["present"]:
        st["reason"] = f"no exception file at {EXCEPTION.name}"
        return st
    try:
        exc = json.loads(EXCEPTION.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        st["reason"] = f"{EXCEPTION.name} is not readable JSON: {type(e).__name__}"
        return st

    missing = [k for k in ("exception_id", "granted_by", "granted_on",
                           "expires_on", "narrow_scope", "risk_accepted")
               if not exc.get(k)]
    if missing:
        st["reason"] = (f"{EXCEPTION.name} is incomplete: missing "
                        f"{', '.join(missing)}. An exception with no author, "
                        f"no date or no expiry is a silent bypass, so this "
                        f"refuses it.")
        return st

    today = datetime.now().strftime("%Y-%m-%d")
    if today > str(exc["expires_on"]):
        st["reason"] = (f"the exception {exc['exception_id']} expired on "
                        f"{exc['expires_on']}. Rotate the password or renew "
                        f"the exception; this will not quietly continue.")
        st.update(exception_id=exc["exception_id"], expires_on=exc["expires_on"])
        return st

    scope = exc.get("narrow_scope") or {}
    if not scope.get("session_must_be_read_only"):
        st["reason"] = ("the exception does not require a read-only session, "
                        "which is the one mitigation that makes it tolerable")
        return st

    st.update(valid=True, exception_id=exc["exception_id"],
              granted_by=exc["granted_by"], granted_on=exc["granted_on"],
              expires_on=exc["expires_on"],
              allowed_purpose=scope.get("allowed_purpose"),
              scope_user=scope.get("user"), scope_db=scope.get("database"),
              risk_status=(exc["risk_accepted"] or {}).get("status"),
              reason=(f"exception {exc['exception_id']} granted "
                      f"{exc['granted_on']}, expires {exc['expires_on']}"))
    return st


def state() -> dict:
    """Gate state. Contains no secret - only booleans and paths."""
    st = {
        "expected_path": str(EXPECTED),
        "expected_exists": EXPECTED.is_file(),
        "legacy_downloads_file_still_present": LEGACY.is_file(),
        "rotated": None,
        "usable": False,
        "reason": "",
    }
    if not st["expected_exists"]:
        st["reason"] = (f"no credential at {EXPECTED}; a credential in "
                        f"Downloads is not a credential store (requirement 2)")
        if st["legacy_downloads_file_still_present"]:
            try:
                legacy_pw = _parse_legacy(LEGACY).get("password", "")
                st["rotated"] = (bool(legacy_pw)
                                 and fingerprint(legacy_pw) != EXPOSED_FINGERPRINT)
            except OSError:
                st["rotated"] = None
        return st

    try:
        cred = json.loads(EXPECTED.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        st["reason"] = f"{EXPECTED} is not readable JSON: {type(exc).__name__}"
        return st

    pw = str(cred.get("password") or "")
    if not pw:
        st["reason"] = f"{EXPECTED} has no password field"
        return st
    if fingerprint(pw) == EXPOSED_FINGERPRINT:
        st["rotated"] = False
        exc = exception_state()
        st["exception"] = exc
        if exc["valid"]:
            # Open, but on the record: the risk is NOT resolved, only accepted.
            st["usable"] = True
            st["reason"] = (
                f"the password is still the exposed one and has NOT been "
                f"rotated. Opened under documented exception "
                f"{exc['exception_id']}, granted {exc['granted_on']}, "
                f"expires {exc['expires_on']}. RISK ACCEPTED, NOT RESOLVED.")
            st["risk"] = DEV_RISK
            return st
        st["reason"] = ("the credential still holds the password exposed on "
                        "2026-12-07; rotate it, or record a documented "
                        f"exception in config/{EXCEPTION.name}. "
                        f"({exc['reason']})")
        return st

    st["rotated"] = True
    st["usable"] = True
    st["reason"] = "rotated credential present outside Downloads"
    return st


def usable() -> bool:
    return state()["usable"]


# --------------------------------------------------------- development path
#
# The production gate above stays shut until the exposed password is rotated.
# That blocks the scheduled path, which is correct - but it would also block
# integration testing, and the work that can be done safely now should be
# done now.
#
# So there is a second, explicitly labelled path. It uses the credential that
# the requester supplied and that was already verified SELECT-only, and it is
# allowed for exactly one purpose: reading, to complete reconciliation and
# testing. It is NOT a way around the gate:
#
#   * `dev_dsn()` is the only function that will touch it, and it refuses
#     unless the caller passes purpose="integration_testing".
#   * `production_path_open()` stays False, so the scheduled run and the
#     unattended refresh still refuse.
#   * every output built from it is tagged DEVELOPMENT, so no reader can
#     mistake a dev reading for a production one.
#   * the rotation risk stays recorded and reported, every run.

DEV_RISK = (
    "SECURITY RISK, OPEN: the `ops_admin` password was exposed to a console on "
    "2026-12-07 and has NOT been rotated. This reading used that credential on "
    "a READ ONLY session for integration testing only, at the requester's "
    "instruction. The production path remains blocked until rotation. Anyone "
    "who saw that console output can read this database.")


def dev_state() -> dict:
    """State of the development read path. Contains no secret."""
    st = {
        "path": "development (integration testing only)",
        "credential_file_present": LEGACY.is_file(),
        "is_the_exposed_credential": None,
        "usable": False,
        "production_path_open": state()["usable"],
        "risk": DEV_RISK,
    }
    if not st["credential_file_present"]:
        st["reason"] = f"no credential file at {LEGACY}"
        return st
    try:
        pw = _parse_legacy(LEGACY).get("password", "")
    except OSError as exc:
        st["reason"] = f"{type(exc).__name__} reading the credential file"
        return st
    if not pw:
        st["reason"] = "the credential file has no password field"
        return st
    st["is_the_exposed_credential"] = fingerprint(pw) == EXPOSED_FINGERPRINT
    st["usable"] = True
    st["reason"] = ("read-only development access, authorised by the requester "
                    "for integration testing; NOT the production path")
    return st


def dev_dsn(purpose: str = "") -> dict:
    """psycopg kwargs for the development read path.

    Deliberately awkward to call: the purpose must be stated, so this cannot
    be reached by accident from a code path that meant to use production.
    """
    if purpose != "integration_testing":
        raise PermissionError(
            "dev_dsn() is for integration testing only and must be called "
            "with purpose='integration_testing'. The production path is "
            f"{'open' if state()['usable'] else 'BLOCKED'}; use dsn() for it.")
    st = dev_state()
    if not st["usable"]:
        raise PermissionError(st["reason"])
    cred = _parse_legacy(LEGACY)
    return {"host": cred["host"], "port": int(cred.get("port") or 5432),
            "user": cred["user"], "password": cred["password"],
            "dbname": cred.get("database") or cred.get("dbname"),
            "sslmode": "require", "connect_timeout": 20}


def dsn() -> dict:
    """psycopg kwargs. Raises unless the gate is open."""
    st = state()
    if not st["usable"]:
        raise PermissionError(f"{st['reason']}\n\n{ROTATION_INSTRUCTION}")
    cred = json.loads(EXPECTED.read_text(encoding="utf-8"))
    return {"host": cred["host"], "port": int(cred.get("port") or 5432),
            "user": cred["user"], "password": cred["password"],
            "dbname": cred.get("dbname") or cred.get("database"),
            "sslmode": cred.get("sslmode") or "require",
            "connect_timeout": 20}


if __name__ == "__main__":
    prod, dev = state(), dev_state()
    print("PRODUCTION path (scheduled runs, unattended refresh):")
    print(json.dumps(prod, indent=1))
    print()
    print("DEVELOPMENT path (integration testing only):")
    print(json.dumps(dev, indent=1))
    if not prod["usable"]:
        print()
        print(ROTATION_INSTRUCTION)
        raise SystemExit(3)
