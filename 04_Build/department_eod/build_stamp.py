"""What the running deployment was built from, or an honest absence.

A CLI deploy to Vercel uploads a directory and records no Git ref, so the
platform cannot answer "which commit is live". `automation/stamp_build.py`
writes the answer into the bundle at deploy time and this reads it back.

Three things it will not do:

* **Guess.** No stamp means `unknown`, never the checkout's current HEAD -
  that would report the commit of whoever is looking rather than the commit
  that was deployed, which is worse than saying nothing.
* **Hide a dirty build.** A deployment made from uncommitted edits cannot be
  reproduced from its commit, and the page says so.
* **Claim freshness.** The stamp is the moment of upload, not of this
  request.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

UNKNOWN = "UNKNOWN"
CLEAN = "CLEAN"
DIRTY = "DIRTY"


@dataclass(frozen=True)
class Stamp:
    state: str = UNKNOWN
    commit: str = ""
    short: str = ""
    branch: str = ""
    subject: str = ""
    stamped_at: str = ""
    uncommitted_files: int = 0
    note: str = ""

    @property
    def known(self) -> bool:
        return self.state != UNKNOWN

    @property
    def pill(self) -> str:
        return {CLEAN: "pill-ok", DIRTY: "pill-warn"}.get(self.state,
                                                          "pill-muted")


def stamp_path() -> Path:
    override = os.environ.get("DEPARTMENT_EOD_BUILD_STAMP")
    if override:
        return Path(override)
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "build_stamp.json"
        if candidate.is_file():
            return candidate
    return Path("build_stamp.json")


def load(path: Path | None = None) -> Stamp:
    path = path or stamp_path()
    try:
        if not path.is_file():
            return Stamp(note=(
                "This deployment carries no build stamp, so which commit is "
                "live cannot be established from inside it. A Vercel CLI "
                "deploy uploads a directory and records no Git reference; run "
                "automation/stamp_build.py before deploying to close that "
                "gap. The current checkout's HEAD is deliberately not shown "
                "here - that would report the commit of whoever is looking, "
                "not the one that was deployed."))
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:                           # noqa: BLE001
        return Stamp(note=f"build stamp unreadable: {type(exc).__name__}")

    if not isinstance(payload, dict) or not payload.get("commit"):
        return Stamp(note="build stamp carries no commit")

    clean = bool(payload.get("clean"))
    count = payload.get("uncommitted_files") or 0
    return Stamp(
        state=CLEAN if clean else DIRTY,
        commit=str(payload.get("commit") or ""),
        short=str(payload.get("short") or "")[:12],
        branch=str(payload.get("branch") or ""),
        subject=str(payload.get("subject") or ""),
        stamped_at=str(payload.get("stamped_at") or ""),
        uncommitted_files=int(count) if isinstance(count, int) else 0,
        note=("" if clean else
              f"Built with {count} uncommitted file(s) in the working tree, "
              f"so this deployment cannot be reproduced from its commit "
              f"alone. Rolling back to the commit will not give you exactly "
              f"what is running."))
