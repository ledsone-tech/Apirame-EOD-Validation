"""One way to get an authorised Google client, for every caller here.

WHY THIS EXISTS

`automation/google_credentials.py` is not importable by name from this
package: `automation` is not a package and is not on `sys.path`. One
module solved that by walking up the tree to find the directory and
inserting it, and the others just wrote `import google_credentials` -
which works only if something else has already done the walk **in the
same process**.

On this host that difference is invisible until it is not. A serverless
instance that has already rendered a workspace page has the path
primed, so a write from that instance succeeds. An instance that is
cold, or that only ever handles the POST, has not, so the same write
fails with `ModuleNotFoundError: No module named 'google_credentials'` -
and the page reported a failed save for a task that was perfectly
valid. That is how it was found: a production Add Task, saved on one
instance and refused on another.

So the walk lives here, once, and every caller in this package uses it.
A second copy of it is how two call sites come to disagree again.

It holds no credential of its own. `google_credentials` decides which
one is configured and whether it is a service account or an OAuth
client; this only makes that module importable and passes the path
along.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

#: Where the helper lives, relative to some ancestor of this file.
HELPER_DIR = "automation"
HELPER_FILE = "google_credentials.py"


class NotAvailable(RuntimeError):
    """The credential helper could not be found or could not authorise."""


def helper_dir() -> Path | None:
    """The `automation` directory holding the credential helper, or None.

    Found by walking up from this file rather than by a path written
    down anywhere, because the repository is vendored into the host at a
    depth this package cannot know.
    """
    for parent in Path(__file__).resolve().parents:
        candidate = parent / HELPER_DIR
        if (candidate / HELPER_FILE).is_file():
            return candidate
    return None


def _import_helper():
    found = helper_dir()
    if found is None:
        raise NotAvailable(
            f"{HELPER_DIR}/{HELPER_FILE} is not in any parent of this "
            f"package, so no Google credential can be resolved. Nothing "
            f"was read or written.")
    if str(found) not in sys.path:
        sys.path.insert(0, str(found))
    try:
        import google_credentials as gcred       # noqa: PLC0415
    except Exception as exc:                     # noqa: BLE001
        raise NotAvailable(
            f"{HELPER_FILE} is present at {found} and would not import: "
            f"{type(exc).__name__}") from exc
    return gcred


def credential_path() -> str | None:
    """Whatever the helper considers the configured credential.

    Falls back to the environment variable the writer used to read
    directly, so behaviour does not change for a host that sets it.
    """
    try:
        gcred = _import_helper()
    except NotAvailable:
        return os.environ.get("EOD_GSHEETS_CRED_FILE") or None
    getter = getattr(gcred, "credential_path", None)
    if callable(getter):
        try:
            return getter()
        except Exception:                        # noqa: BLE001
            pass
    return os.environ.get("EOD_GSHEETS_CRED_FILE") or None


def authorize(client=None):
    """An authorised gspread client, or raise `NotAvailable`.

    `client` is passed straight back when given, so every caller can
    accept an injected client and the tests never reach Google.
    """
    if client is not None:
        return client
    gcred = _import_helper()
    try:
        return gcred.authorize(credential_path())
    except Exception as exc:                     # noqa: BLE001
        # The helper is written never to echo a secret, and nothing is
        # added here: the type is enough to tell a missing credential
        # from a rejected one.
        raise NotAvailable(
            f"could not authorise a Google client: "
            f"{type(exc).__name__}") from exc
