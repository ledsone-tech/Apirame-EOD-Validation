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

    def is_readable(self) -> bool:
        """True when there is a source department to query at all."""
        return self.source_department is not None


#: The five tabs, in display order. Edit this, not a view.
DEPARTMENTS: tuple[Department, ...] = (
    Department(
        slug="ph-utharsika",
        label="PH / Utharsika",
        source_department=None,
        mapping_status=UNMAPPED,
        mapping_note=(
            "The alignment source groups people by department, and 'PH' and "
            "'Utharsika' are neither. Utharsika leads PH Dashboard Team 18, "
            "which is a team: its members sit under several of the source's "
            "departments, so no single department value selects them. The "
            "three PH people recorded in the EOD database's own roster "
            "(Utharsika's Team in ph_master) are a different list again."),
        mapping_owed=(
            "the staff_id list for Utharsika's team, confirmed by the lead, "
            "so the tab can select by roster instead of by department"),
    ),
    Department(
        slug="amazon-ah",
        label="Amazon AH",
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
    ),
)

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
