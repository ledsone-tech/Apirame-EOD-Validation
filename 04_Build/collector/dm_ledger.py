"""One run key per checkpoint per work date, for Digital Marketing.

A separate file from Team 18's, named by the team profile, because a
shared ledger is how one team's run marks the other team's checkpoint as
already taken.

What a run key is for
---------------------
`DM:ASSIGNMENT_0900:2026-11-23` is spent when, and only when, a run
SUCCEEDS. That is the rule the Team 18 incidents arrived at the hard way
and it is reproduced here rather than reinvented:

* A run that **failed on a source** (`DB_UNAVAILABLE`,
  `COLLECTION_FAILED`) does **not** spend its key, so the checkpoint can
  be taken properly once the source is back, with no `--force`.
* A run that **published and then failed to record itself**
  (`PARTIAL_WRITE`) **does** spend its key. Its report is on the tabs;
  re-reading the sources would restamp them with a later reading and
  quietly move the snapshot. The owed archive row is replayed instead.
* A **successful** run spends its key, so a retry cannot double-report.

The archive row is written BEFORE the append
--------------------------------------------
On 2026-11-19 a Team 18 run wrote and read back all four tabs, then died
on a Sheets 429 inside the archive append - and because the ledger was
saved afterwards, the run left no record anywhere. Four tabs held a
complete reading that nothing claimed. So `mark_pending` is called first
and `mark_done` second, and a failure between them is recoverable rather
than invisible.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import team_profile as tp

OK = "OK"
FAILED = "FAILED"
DB_UNAVAILABLE = "DB_UNAVAILABLE"
COLLECTION_FAILED = "COLLECTION_FAILED"
PARTIAL_WRITE = "PARTIAL_WRITE"
SKIPPED_NOT_WORKDAY = "SKIPPED_NOT_WORKDAY"
ARCHIVE_PENDING = "ARCHIVE_PENDING"

#: Statuses that mean "this checkpoint was taken; do not re-read the
#: sources". A source failure is deliberately NOT among them.
SPENT = frozenset({OK, PARTIAL_WRITE, ARCHIVE_PENDING})


@dataclass
class Ledger:
    path: Path
    runs: dict = field(default_factory=dict)

    @classmethod
    def load(cls, profile: tp.TeamProfile | None = None) -> "Ledger":
        profile = profile or tp.get_profile("dm")
        path = profile.ledger_file
        if not path.exists():
            return cls(path=path, runs={})
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            # A corrupt ledger must not read as "nothing has ever run".
            # It reads as "unknown", and an unknown key is not spent, so
            # the worst case is a refused run rather than a double report.
            return cls(path=path, runs={"_unreadable": True})
        return cls(path=path, runs=data.get("runs", {}))

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps({"runs": self.runs}, indent=2, default=str),
            encoding="utf-8")

    # -- queries ---------------------------------------------------------

    def is_spent(self, run_key: str) -> bool:
        entry = self.runs.get(run_key)
        if not isinstance(entry, dict):
            return False
        return entry.get("status") in SPENT

    def status_of(self, run_key: str) -> str | None:
        entry = self.runs.get(run_key)
        return entry.get("status") if isinstance(entry, dict) else None

    def owes_archive_row(self, run_key: str) -> bool:
        """True when the report landed but its index row did not."""
        entry = self.runs.get(run_key)
        if not isinstance(entry, dict):
            return False
        return (entry.get("status") in (ARCHIVE_PENDING, PARTIAL_WRITE)
                and not entry.get("archive_appended"))

    # -- transitions -----------------------------------------------------

    def mark_pending(self, run_key: str, *, work_date: str,
                     checkpoint: str, generated_at: str, row: list) -> None:
        """Record the owed archive row BEFORE trying to append it."""
        self.runs[run_key] = {
            "status": ARCHIVE_PENDING,
            "work_date": work_date,
            "checkpoint": checkpoint,
            "generated_at": generated_at,
            "archive_row": list(row),
            "archive_appended": False,
            "recorded_at": datetime.now().isoformat(timespec="seconds"),
        }
        self.save()

    def mark_done(self, run_key: str, *, status: str = OK,
                  notes: str = "") -> None:
        entry = self.runs.setdefault(run_key, {})
        entry["status"] = status
        entry["archive_appended"] = True
        entry["notes"] = notes
        entry["finished_at"] = datetime.now().isoformat(timespec="seconds")
        self.save()

    def mark_failed(self, run_key: str, *, status: str,
                    blocker: str = "") -> None:
        """A source failure. The key is NOT spent, by construction."""
        if status in SPENT:
            raise ValueError(
                f"{status} is a spent status; mark_failed is for a run "
                f"that must be allowed to happen again")
        self.runs[run_key] = {
            "status": status,
            "blocker": blocker,
            "archive_appended": False,
            "recorded_at": datetime.now().isoformat(timespec="seconds"),
        }
        self.save()
