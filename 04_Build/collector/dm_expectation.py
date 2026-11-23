"""What was a Digital Marketing employee *expected* to have by 09:00?

This module exists to answer that question honestly, and the honest
answer today is **we do not know**.

The instruction it implements
-----------------------------
> Never mark a task missing merely because it did not exist at 09:00
> unless the source establishes that it was expected by that time. If the
> expected pre-09:00 task schedule cannot be established, report
> NOT_VERIFIABLE rather than inventing missing assignments.

The trap that makes this worth a module
---------------------------------------
A 09:00 checkpoint counts what is there. The step from "I counted three"
to "three is fewer than there should be" needs a second number, and that
second number does not exist anywhere in the sources. The tempting moves
are all wrong in the same direction:

* **Yesterday's count as today's expectation.** A quiet day then reads as
  a failure, and a busy Monday absolves a bad Tuesday.
* **The team average.** Half the team is below average every day by
  construction.
* **Zero expected, so nothing is ever missing.** Safe-looking, but it
  quietly turns the column into decoration and invites a reader to
  believe a check happened that did not.

All three invent the number. So this returns `NOT_VERIFIABLE` for
everybody until a real schedule is supplied, and the tabs print
`NOT_VERIFIABLE` in the `Expected By 09:00` and `Missing At 09:00`
columns rather than a figure.

A late task is not a failure
----------------------------
`classify_arrival` is the other half. A task created at 11:00 is `LATE`
against the morning snapshot and that is a statement about the CLOCK,
not about the employee - DM's own bots publish at 07:00, 11:00, 13:00,
15:00 and 19:00. `is_employee_concern` is False for every late arrival
unless an expectation source says that task was owed by the cutoff,
which, today, nothing does.

    python -m collector.dm_expectation --check
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path

from . import team_profile as tp

#: No schedule has been supplied, so nothing can be called missing.
NOT_VERIFIABLE = "NOT_VERIFIABLE"
#: A schedule was supplied and this person is in it.
VERIFIED = "VERIFIED"

#: Arrival classes, measured against the morning cutoff.
ON_TIME = "AT_OR_BEFORE_CUTOFF"
LATE = "LATE_ARRIVAL"
#: A post whose `created_at` could not be read. Never dated from the run
#: clock, and never called late - an unknown time is not a late time.
UNDATED = "NOT_VERIFIABLE_NO_CREATED_AT"


class DmExpectationError(ValueError):
    """The supplied schedule is malformed. Refused rather than guessed."""


@dataclass(frozen=True)
class Expectation:
    """What one employee was expected to have by the cutoff."""

    staff_id: int
    state: str
    #: None whenever `state` is NOT_VERIFIABLE. Never 0 as a stand-in.
    expected_before_cutoff: int | None = None
    basis: str = ""

    @property
    def is_verifiable(self) -> bool:
        return self.state == VERIFIED

    def missing(self, actual_before_cutoff: int) -> int | str:
        """How many were owed and absent - or NOT_VERIFIABLE.

        Returns the string, not a number, when there is no schedule. A
        caller that writes this straight into a cell therefore cannot
        accidentally print a zero that looks like a measurement.
        """
        if not self.is_verifiable or self.expected_before_cutoff is None:
            return NOT_VERIFIABLE
        return max(0, self.expected_before_cutoff - int(actual_before_cutoff))

    def as_cells(self, actual_before_cutoff: int) -> tuple[object, object]:
        """`(Expected By 09:00, Missing At 09:00)` for the QA tab."""
        expected = (self.expected_before_cutoff if self.is_verifiable
                    else NOT_VERIFIABLE)
        return expected, self.missing(actual_before_cutoff)


@dataclass(frozen=True)
class Schedule:
    """The expectation source, loaded once per run."""

    state: str
    by_staff: dict[int, Expectation]
    source: str
    detail: str

    def for_staff(self, staff_id: int) -> Expectation:
        """Never raises, never invents.

        A staff id absent from a schedule that otherwise exists is
        NOT_VERIFIABLE for that person alone - not zero. One person
        missing from the file is a gap in the file, and a gap is not an
        expectation of nothing.
        """
        found = self.by_staff.get(int(staff_id))
        if found is not None:
            return found
        return Expectation(staff_id=int(staff_id), state=NOT_VERIFIABLE,
                           basis=f"no entry for this staff id in "
                                 f"{self.source or 'any schedule'}")

    @property
    def is_verifiable(self) -> bool:
        return self.state == VERIFIED


def load(profile: tp.TeamProfile | None = None) -> Schedule:
    """Read `expected_assignment_schedule` from the team configuration."""
    profile = profile or tp.get_profile("dm")
    path = profile.config_file
    if not path.is_file():
        raise DmExpectationError(f"configuration not found: {path}")
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise DmExpectationError(f"unreadable {path}: {exc!r}") from exc

    block = cfg.get("expected_assignment_schedule")
    if not isinstance(block, dict):
        return Schedule(NOT_VERIFIABLE, {}, "",
                        "the configuration has no "
                        "`expected_assignment_schedule` block")

    declared = str(block.get("state") or NOT_VERIFIABLE).upper()
    members = block.get("members")

    if declared != VERIFIED or members is None:
        return Schedule(NOT_VERIFIABLE, {}, str(block.get("source") or ""),
                        str(block.get("effect")
                            or "no expectation source is configured"))

    if not isinstance(members, list) or not members:
        raise DmExpectationError(
            f"{path}: expected_assignment_schedule.state is VERIFIED but "
            f"`members` is not a non-empty list. A schedule that claims to "
            f"be verified and names nobody would make every employee's "
            f"expectation silently zero.")

    by_staff: dict[int, Expectation] = {}
    for entry in members:
        if not isinstance(entry, dict):
            raise DmExpectationError(
                f"{path}: schedule entry {entry!r} is not an object")
        try:
            sid = int(entry["staff_id"])
            count = entry["expected_before_cutoff"]
        except (KeyError, TypeError, ValueError) as exc:
            raise DmExpectationError(
                f"{path}: schedule entry {entry!r} needs staff_id and "
                f"expected_before_cutoff ({exc!r})") from exc
        # bool is an int in Python, and True tasks is not a count.
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise DmExpectationError(
                f"{path}: expected_before_cutoff for staff {sid} must be a "
                f"whole number of tasks, got {count!r}")
        basis = str(entry.get("basis") or "").strip()
        if not basis:
            raise DmExpectationError(
                f"{path}: staff {sid} has an expectation with no `basis`. "
                f"An expectation whose source is not written down is the "
                f"invented number this module exists to refuse.")
        if sid in by_staff:
            raise DmExpectationError(
                f"{path}: staff {sid} appears twice in the schedule")
        by_staff[sid] = Expectation(staff_id=sid, state=VERIFIED,
                                    expected_before_cutoff=count,
                                    basis=basis)

    return Schedule(VERIFIED, by_staff, str(block.get("source") or ""),
                    f"{len(by_staff)} employees have a verified expectation")


# ---------------------------------------------------------------------------
# Arrival classification
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Arrival:
    """When a task arrived, relative to the morning cutoff."""

    arrival_class: str
    minutes_after_cutoff: int | None
    #: True only when a VERIFIED expectation says this work was owed by
    #: the cutoff. Nothing sets it today, by design.
    is_employee_concern: bool = False
    reason: str = ""


def classify_arrival(created_at: datetime | None, cutoff_at: datetime,
                     *, expectation: Expectation | None = None) -> Arrival:
    """Where a task sits against the cutoff, and whether that is anyone's
    fault.

    `created_at` is the source's own timestamp. An absent or unreadable
    one gives `UNDATED`: a task with no readable creation time is never
    dated from the run clock and never called late, because an unknown
    time is not a late time.
    """
    if created_at is None:
        return Arrival(UNDATED, None, False,
                       "the source carries no readable creation time, so "
                       "this task is neither on time nor late")

    delta = (created_at - cutoff_at).total_seconds()
    if delta <= 0:
        return Arrival(ON_TIME, int(delta // 60), False,
                       "created at or before the cutoff")

    minutes = int(delta // 60)
    owed = bool(expectation and expectation.is_verifiable
                and (expectation.expected_before_cutoff or 0) > 0)
    if owed:
        return Arrival(
            LATE, minutes, True,
            f"created {minutes} minutes after the cutoff, and the "
            f"configured schedule says work was owed by then "
            f"({expectation.basis})")
    return Arrival(
        LATE, minutes, False,
        f"created {minutes} minutes after the cutoff. Digital Marketing "
        f"bots publish through the day, no schedule says this task was "
        f"owed by 09:00, and a late arrival is a statement about the "
        f"clock, not about the employee")


def cutoff_at(work_date, cutoff: time, tz) -> datetime:
    return datetime.combine(work_date, cutoff, tzinfo=tz)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true")
    ap.parse_args()
    schedule = load()
    print(f"state  : {schedule.state}")
    print(f"source : {schedule.source or '(none)'}")
    print(f"detail : {schedule.detail}")
    if schedule.is_verifiable:
        for sid, exp in sorted(schedule.by_staff.items()):
            print(f"  staff {sid:>4}  expects {exp.expected_before_cutoff} "
                  f"by the cutoff  ({exp.basis})")
    else:
        print("  every employee reports NOT_VERIFIABLE; no assignment can "
              "be called missing")


if __name__ == "__main__":
    main()
