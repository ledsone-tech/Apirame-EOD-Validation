"""The verified API-response -> workbook field mapping.

Every entry names a field that `LodTaskSerializer` or `update_reporting.attempt_row`
actually returns (commit 5297d380). Nothing here is derived from a field that does
not exist, and nothing is invented to fill a column.

A value of NO_SOURCE means the workbook column has no field behind it anywhere in
the dashboard. Those columns are left empty on purpose. The EOD columns are the
whole of that set: the dashboard records no end-of-day submission.
"""
from __future__ import annotations

NO_SOURCE = None

#: Workbook tab -> ordered list of (column header, api field or NO_SOURCE, note)
ASSIGNED_TASKS = [
    ("Work Date",            "workday",                  "moves on carry-over"),
    ("Task ID",              "id",                       ""),
    ("Listing ID / SKU",     "@listing_or_sku",          "source_item_id, else published_listing_id, else source_sku"),
    ("Task Type",            "task_type",                "OPTIMIZATION | NEW_LISTING | MANUAL"),
    ("Assigned Employee",    "assignee_name",            "display only"),
    ("Employee Key (Verified)", "assignee_id",           "the canonical join key"),
    ("Account",              "@account_marketplace",     "seller_account + marketplace"),
    ("Assignment Created At", NO_SOURCE,                 "lod_task.created_at exists but is NOT serialized"),
    ("Assigned Deadline",    "due_at",                   "frozen at creation"),
    ("Instruction / Checklist", "instruction",           "checklist is on the detail serializer only"),
    ("Task State at 09:00",  "state",                    "must be captured AT 09:00"),
    ("09:00 Snapshot At",    "@snapshot_at",             "the collector's own run time"),
    ("Assignment Source",    "assignment_source_label",  "self-selected vs admin-assigned"),
    ("Task Detail URL",      "@task_url",                "derived from task id"),
    ("Assignment Check",     NO_SOURCE,                  "needs an approved expected-task rule"),
    ("Notes",                NO_SOURCE,                  "reviewer input"),
]

ACTIVITY_AND_EOD = [
    ("Work Date",            "workday",                  ""),
    ("Task ID",              "id",                       ""),
    ("Employee",             "assignee_name",            ""),
    ("Task Type",            "task_type",                ""),
    ("Activity / EOD Source", "@source_kind",            "ALL_TASKS or AILA_UPDATE_LOG"),
    ("Activity ID / Event ID", "@activity_id",           "attempt id where the row is an update log"),
    ("Employee Action / Claim", "@action",               "update-log status, else task state"),
    ("Field Changed",        "field",                    "update logs only: title | description"),
    ("Before / After Evidence", "@fingerprints",         "from_fingerprint -> content_fingerprint (SHA-256)"),
    ("Action At",            "requested_at",             "update logs"),
    ("Work Submitted At",    "work_submitted_at",        ""),
    ("Verification Outcome", "verification_outcome",     "the existing verdict; never recomputed"),
    ("Verified At",          "verified_at",              ""),
    ("EOD Submitted At",     NO_SOURCE,                  "NO EOD RECORD EXISTS - leave empty"),
    ("Proof URL",            "listing_url",              ""),
    ("Proof Checked?",       NO_SOURCE,                  "reviewer input"),
    ("Record Source Status", "@source_status",           "DATA_UNAVAILABLE / error_category"),
    ("Notes",                NO_SOURCE,                  ""),
]

TASK_RECONCILIATION = [
    ("Work Date",            "workday",                  ""),
    ("Task ID",              "id",                       ""),
    ("Employee",             "assignee_name",            ""),
    ("Task Type",            "task_type",                ""),
    ("Assigned At",          NO_SOURCE,                  "created_at not serialized"),
    ("Deadline",             "due_at",                   ""),
    ("09:00 Assigned?",      "@in_0900_snapshot",        "from the morning snapshot file"),
    ("EOD Recorded?",        NO_SOURCE,                  "no EOD record exists"),
    ("EOD Submitted At",     NO_SOURCE,                  "no EOD record exists"),
    ("Submitted by 17:45?",  NO_SOURCE,                  "no EOD record exists"),
    ("Recorded Activity?",   "@has_activity",            "state moved, or an update-log row exists"),
    ("Change Verified?",     "verification_outcome",     ""),
    ("Assignment vs Activity", "@coverage",              "fields moved != instruction satisfied"),
    ("Evidence Review",      "@evidence",                "per task type - see B3 of the report"),
    ("Final QA Decision",    NO_SOURCE,                  "needs approved rules"),
    ("Reason / Error",       "deadline_outcome",         "plus lod_task_exception, not in this API"),
    ("Source Record / URL",  "@task_url",                ""),
]

DAILY_OVERVIEW = [
    ("Work Date",            "@workday",                 ""),
    ("Employee",             "@assignee_name",           ""),
    ("Account / Scope",      "@accounts",                "distinct account/marketplace pairs"),
    ("09:00 Assignment Check", "@assignment_check",      "needs an approved expected-task rule"),
    ("Assigned Tasks",       "@count_total",             ""),
    ("Optimization",         "@count_optimization",      ""),
    ("New Listing",          "@count_new_listing",       ""),
    ("Manual / Other",       "@count_manual",            ""),
    ("EOD Due",              NO_SOURCE,                  "policy undecided: 17:00 exists, 17:45 proposed"),
    ("EOD Submitted At",     NO_SOURCE,                  "no EOD record exists"),
    ("EOD Status",           NO_SOURCE,                  "no EOD record exists"),
    ("Tasks Claimed Done",   "@count_claimed_done",      "WORK_SUBMITTED | COMPLETED | LISTED"),
    ("Evidence Verified",    "@count_verified",          "verification_outcome = CHANGE_DETECTED"),
    ("Pending Review",       "@count_pending_review",    "NO_CHANGE_REVIEW_REQUIRED or PENDING"),
    ("Overall QA",           NO_SOURCE,                  "needs approved rules"),
    ("Reviewer Notes",       NO_SOURCE,                  ""),
]

TABS = {
    "Daily Overview": DAILY_OVERVIEW,
    "Assigned Tasks": ASSIGNED_TASKS,
    "Activity & EOD": ACTIVITY_AND_EOD,
    "Task Reconciliation": TASK_RECONCILIATION,
}

CLAIMED_DONE_STATES = ("WORK_SUBMITTED", "COMPLETED", "LISTED")
VERIFIED_OUTCOMES = ("CHANGE_DETECTED",)
PENDING_REVIEW = ("PENDING",)


def no_source_columns() -> list[tuple[str, str, str]]:
    """Every workbook column with nothing behind it, and why."""
    out = []
    for tab, cols in TABS.items():
        for header, field, note in cols:
            if field is NO_SOURCE:
                out.append((tab, header, note))
    return out
