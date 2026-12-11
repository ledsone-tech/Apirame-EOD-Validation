"""The department registry and the SQL. Configuration, not literals in a view.

Why a registry at all: the five tabs the requester asked for are named in
business language ("PH / Utharsika", "Graphic Designing"), and the source
column `staging_ai.eod_task_alignment_daily.department` is named in a
different vocabulary ("Design team", "EBay"). Guessing the join is the kind
of mistake that produces a confident, wrong dashboard, so every mapping here
carries its own evidence and its own approval state, and an unconfirmed
mapping is not silently treated as fact.

Mapping states
--------------
``CONFIRMED``    a named person has confirmed this mapping. Nothing is
                 CONFIRMED yet - that is an approval, not an engineering act.
``PROVISIONAL``  the source department exists and its name plainly
                 corresponds, but no one has signed it off. The tab renders,
                 and every page says the mapping is provisional.
``UNMAPPED``     no source department corresponds. The tab renders the reason
                 and no numbers at all. It never renders zeros.

The department names on the right-hand side were read from the live source
on 2026-12-08: Workflow Automation Team, Amazon, Centralized PPC, Out Of
Department, Portfolio Holders, Postage, Wayfair, Design team, Development
Team, Digital Marketing, EBay, Inventory, Management, Merchandising, CST,
Accounts, Technical Team.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

CONFIRMED = "CONFIRMED"
PROVISIONAL = "PROVISIONAL"
UNMAPPED = "UNMAPPED"

#: The one source this module reads. Named here so a page can show its
#: provenance without a view inventing the string.
SOURCE_NAME = "order_management_copy / staging_ai.eod_task_alignment_daily"

#: The view behind that table, for anyone checking what a column means.
SOURCE_VIEW = "staging_ai.v_eod_task_alignment"


@dataclass(frozen=True)
class Department:
    """One tab."""

    slug: str
    #: What the tab is called in the navigation and headings.
    label: str
    #: The value of `eod_task_alignment_daily.department`, or None.
    source_department: str | None
    mapping_status: str
    #: Why the mapping is in that state. Shown on the page when it is not
    #: CONFIRMED, so a reader is never left to assume.
    mapping_note: str
    #: What has to happen for this to become CONFIRMED. Empty once it is.
    mapping_owed: str = ""
    #: A roster, for a tab that is a TEAM rather than a department. When set,
    #: the department value alone does not select the tab's people and the
    #: query is narrowed to these staff_ids as well. None means the whole
    #: department is the tab.
    source_staff_ids: tuple[int, ...] | None = None
    #: Where the roster came from, and when. Shown on the page, because a
    #: roster captured months ago is a different claim from a live one.
    roster_provenance: str = ""
    #: Which `sheet_registry` group holds this department's workbook, if
    #: any. The department tabs were built on the Postgres source; a
    #: department whose team keeps its EOD in a Google Sheet can name that
    #: workbook here and have it read as well. Empty means no workbook,
    #: which is not an error - most departments have only the database.
    sheet_group: str = ""
    #: False hides the tab from navigation without deleting what is known
    #: about it. A department that has not started yet is not a department
    #: that does not exist: the mapping notes below are research that would
    #: otherwise have to be done again when it does start. Hidden is also
    #: honest in a way that an empty tab is not - a tab showing nothing
    #: invites the reading that the team did nothing.
    visible: bool = True

    def is_readable(self) -> bool:
        """True when there is a source department to query at all."""
        return self.source_department is not None

    def is_roster_based(self) -> bool:
        """True when this tab is a team inside a department, not a department."""
        return bool(self.source_staff_ids)


#: The department tabs, in display order. Edit this, not a view.
DEPARTMENTS: tuple[Department, ...] = (
    Department(
        slug="ph-utharsika",
        label="PH",
        source_department="Portfolio Holders",
        source_staff_ids=(85, 122, 136, 325, 356),
        mapping_status=PROVISIONAL,
        roster_provenance=(
            "config/teams.json team 18 'Utharsika Team' expected_staff_ids, "
            "captured 2026-11-09 from ph_dashboard.ph_allocation_team joined "
            "to ph_allocation_employee"),
        mapping_note=(
            "This tab is a TEAM, not a department: the source groups people "
            "by department and 'PH' is not one. All five of Utharsika's team "
            "sit under department 'Portfolio Holders' alongside 19 others, so "
            "the tab is narrowed by roster as well. All five staff_ids were "
            "resolved against the source on 2026-12-08 and each carries 22-25 "
            "days of rows. Note the roster is a 2026-11-09 capture taken from "
            "the original pilot code, not a live read, and teams.json's own "
            "note warns that staff_id is normally resolved at run time "
            "through the staffUserId bridge rather than stored."),
        mapping_owed=(
            "the lead's confirmation that these five are still the team, and "
            "a decision on whether the roster should be read live from "
            "ph_dashboard instead of from the 2026-11-09 capture"),
    ),
    Department(
        slug="amazon-ah",
        label="Amazon AH",
        # Workbook supplied and readable, but its worksheets are named
        # '01 DAILY TASK DETAILS', '02 CENTRAL TASK QUEUE', '03 EOD
        # VALIDATION', '04 ASSIGNMENT MIRROR' - none of which is a tab this
        # application has a schema for. Reading it with the PH allow-list
        # returns one row. Naming the group here would claim a layout that
        # has not been defined, so it stays empty until one is.
        sheet_group="",
        source_department="Amazon",
        mapping_status=PROVISIONAL,
        mapping_note=(
            "The source has a department literally named 'Amazon' carrying 5 "
            "staff, current to 2026-12-07. Whether 'Amazon' there is the same "
            "population as the Amazon AH roster has not been confirmed by "
            "anyone."),
        mapping_owed="the AH lead's confirmation of the 5 staff_ids",
    ),
    Department(
        slug="ebay",
        label="eBay",
        # Same position as Amazon: the workbook is readable, but its work
        # lives in 'Daily Overview', 'Assigned Tasks' and 'Activity & EOD'.
        # The four tabs whose names this application does know hold 4, 1
        # and 4 rows - headers, not a team's day.
        sheet_group="",
        source_department="EBay",
        mapping_status=PROVISIONAL,
        mapping_note=(
            "The source has a department named 'EBay' carrying 9 staff, "
            "current to 2026-12-07. Note its own EOD data is produced by a "
            "separate system (the eBay Analytics Dashboard LOD API); this tab "
            "shows the task-board alignment only, not that system's view."),
        mapping_owed="the eBay lead's confirmation of the 9 staff_ids",
    ),
    Department(
        slug="digital-marketing",
        label="Digital Marketing",
        # Its workbook carries the same worksheet layout as the PH teams:
        # '15-00 EOD Validation' matched the 23-column schema exactly,
        # with nothing missing and nothing unexpected, when it was read on
        # 2026-12-11. That is why this one renders and the other two do not.
        sheet_group="dm",
        source_department="Digital Marketing",
        mapping_status=PROVISIONAL,
        mapping_note=(
            "Added 2026-12-10 so that Digital Marketing is a department "
            "access can be ASSIGNED to - the requester named it as one of "
            "the supported departments and it was the only one of the four "
            "with no entry here, which meant no DEPARTMENT_HEAD could be "
            "given it. The source department name is taken from the live "
            "read of 2026-12-08 recorded in this module's own docstring, "
            "which lists 'Digital Marketing' among the source's "
            "departments. That read was a list of NAMES: unlike the other "
            "four entries, no one has since counted this department's "
            "staff or its rows against the source, because the alignment "
            "DSN is not present on the machine this was added from. Treat "
            "the tab's figures as unverified until someone has opened it "
            "against the live source."),
        mapping_owed=(
            "a read of this department against the live source to confirm "
            "it carries the staff and the rows expected, and then the DM "
            "lead's confirmation of the staff_ids - the same confirmation "
            "owed by the other four"),
    ),
    Department(
        slug="graphic-designing",
        label="Graphic Designing",
        source_department="Design team",
        mapping_status=PROVISIONAL,
        mapping_note=(
            "The source has a department named 'Design team' carrying 5 "
            "staff, current to 2026-12-07. The name corresponds but has not "
            "been confirmed, and this department records no proof events at "
            "all in the period read - see the tab's own warning."),
        mapping_owed="the Design lead's confirmation of the 5 staff_ids",
        visible=False,   # not started yet; see CONTRACT note
    ),
)


#: The store for "which departments are hidden", which D7 calls a switch
#: and therefore refuses to have written into code. Named as it would be
#: carried by a BLOS API; the env var is the store until one exists, the
#: same arrangement CONTRACT.md 1.5 records for every other key.
HIDDEN_ENV = "DEPARTMENT_EOD_HIDDEN_DEPARTMENTS"
HIDDEN_BLOS_KEY = "department_eod.hidden_departments"


def hidden_departments() -> frozenset:
    """The slugs to keep out of the navigation.

    Unset means the `visible` flags above apply. They are the documented
    DEFAULT for this value, not the value itself: an operator can hide a
    department, or reveal one whose team has started, without a deploy.

    A slug the registry does not know raises rather than being skipped.
    Skipping it would mean a typo in the name of a department someone
    meant to hide leaves that department on display - the unsafe
    direction - and it would do so silently.
    """
    raw = os.environ.get(HIDDEN_ENV)
    if raw is None:
        return frozenset(d.slug for d in DEPARTMENTS if not d.visible)
    named = tuple(s.strip() for s in raw.split(",") if s.strip())
    known = {d.slug for d in DEPARTMENTS}
    unknown = sorted(s for s in named if s not in known)
    if unknown:
        raise ValueError(
            f"{HIDDEN_ENV} names department slug(s) this registry does "
            f"not hold: {', '.join(unknown)}. Known slugs: "
            f"{', '.join(sorted(known))}.")
    return frozenset(named)

DEPARTMENTS_BY_SLUG = {d.slug: d for d in DEPARTMENTS}


def department(slug: str) -> Department | None:
    """Return the department for `slug`, or None. Never raises on a bad slug."""
    return DEPARTMENTS_BY_SLUG.get(slug)


# --- SQL -------------------------------------------------------------------
#
# Both statements begin with SELECT and contain no mutating keyword, so they
# pass `readonly.assert_read_only`. Parameters are always bound, never
# interpolated: the department name arrives from the registry above, but the
# day can arrive from a URL.

#: One department, one day.
ALIGNMENT_FOR_DAY = """
SELECT day_sl,
       staff_id,
       name,
       department,
       tasks_allocated,
       completed_with_proof,
       done_no_proof,
       progressed,
       blocked,
       not_updated,
       due_today_not_updated,
       snapshot_at
FROM staging_ai.eod_task_alignment_daily
WHERE department = %(department)s
  AND day_sl = %(day)s
ORDER BY name
"""

#: One tab that is a TEAM inside a department, one day. The department is
#: still matched, so a person moved out of it stops appearing rather than
#: silently carrying their old tab's figures with them.
ALIGNMENT_FOR_DAY_ROSTER = """
SELECT day_sl,
       staff_id,
       name,
       department,
       tasks_allocated,
       completed_with_proof,
       done_no_proof,
       progressed,
       blocked,
       not_updated,
       due_today_not_updated,
       snapshot_at
FROM staging_ai.eod_task_alignment_daily
WHERE department = %(department)s
  AND staff_id = ANY(%(staff_ids)s)
  AND day_sl = %(day)s
ORDER BY name
"""

#: The newest day the source holds for a department, for the freshness line.
LATEST_DAY = """
SELECT max(day_sl) AS max_day, max(snapshot_at) AS max_snapshot
FROM staging_ai.eod_task_alignment_daily
WHERE department = %(department)s
"""

#: Every department the source knows, so the Overview can report a tab whose
#: mapping points at a department that has since disappeared.
KNOWN_DEPARTMENTS = """
SELECT department, max(day_sl) AS max_day
FROM staging_ai.eod_task_alignment_daily
GROUP BY department
ORDER BY department
"""

#: The newest day the source holds for a roster-based tab.
LATEST_DAY_ROSTER = """
SELECT max(day_sl) AS max_day, max(snapshot_at) AS max_snapshot
FROM staging_ai.eod_task_alignment_daily
WHERE department = %(department)s
  AND staff_id = ANY(%(staff_ids)s)
"""

#: Who the source holds for a roster tab at all, against who the roster
#: expects. A roster id with no row anywhere is a broken roster, not a quiet
#: employee, and the two must not be reported the same way.
ROSTER_COVERAGE = """
SELECT staff_id, max(day_sl) AS last_day, count(*) AS days_held
FROM staging_ai.eod_task_alignment_daily
WHERE department = %(department)s
  AND staff_id = ANY(%(staff_ids)s)
GROUP BY staff_id
"""
