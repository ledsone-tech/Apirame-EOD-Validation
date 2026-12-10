"""The PH Workspace: five teams, five workflow tabs, one write path.

Tabs are a URL, not a client-side toggle
----------------------------------------
`?tab=assignments` selects the panel and the server renders that one alone.
Each tab is therefore linkable, survives a refresh, works without
JavaScript, and cannot stack five sections vertically - which is what the
brief asked for and what a purely client-side tab strip gives up the moment
someone shares a link.

What each tab may honestly show
-------------------------------
Only Team 18 has a configured workbook. For the other four the tab strip,
roster and Add Task form are real, and every data pane says NOT CONFIGURED
rather than borrowing Team 18's figures.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import ph_teams

ASSIGNMENTS = "assignments"
TASKS = "tasks"
QA_0900 = "qa0900"
ESCALATIONS = "escalations"
EOD_SUMMARY = "summary"
EOD_1500 = "validation"

#: Which worksheet each data tab renders. One tab, one source, named
#: here so a panel cannot quietly read a different one - and so the
#: final report can say which worksheet every figure came from.
SOURCE_TAB = {
    ASSIGNMENTS: "Today's Assignments",
    TASKS: "Central Task Queue",
    QA_0900: "09-00 Assignment QA",
    ESCALATIONS: "Escalation History",
    EOD_SUMMARY: "EOD Summary",
    EOD_1500: "15-00 EOD Validation",
}


@dataclass(frozen=True)
class Tab:
    key: str
    label: str
    blurb: str


#: Exactly the six the instruction lists, in its order. `Today's Tasks`
#: was inserted second on 2026-12-10; the other five keep their order and
#: their keys, so every existing link still resolves to the same panel.
TABS = (
    Tab(ASSIGNMENTS, "Today's Assignments",
        "What is assigned today, and where a new task is created."),
    Tab(TASKS, "Today's Tasks",
        "The team's own Central Task Queue, whatever created the task."),
    Tab(QA_0900, "09:00 Assignment QA",
        "Whether everyone who should have work actually has it."),
    Tab(ESCALATIONS, "Escalation History",
        "Escalations already recorded. Read-only."),
    Tab(EOD_SUMMARY, "EOD Summary",
        "Employee-wise and team-wise totals, by source."),
    Tab(EOD_1500, "15:00 EOD Validation",
        "Submission against the approved deadline, on evidence."),
)

TAB_KEYS = tuple(t.key for t in TABS)


def tab_for(raw) -> Tab:
    """The requested tab, or the first. An unknown key is never fatal."""
    wanted = str(raw or "").strip().lower()
    for item in TABS:
        if item.key == wanted:
            return item
    return TABS[0]


def team_for(raw):
    """The requested team, or the one that can actually be opened."""
    if raw in (None, ""):
        return ph_teams.default_team(), ""
    found = ph_teams.by_slug(str(raw)) or ph_teams.team(raw)
    if found is None:
        fallback = ph_teams.default_team()
        return fallback, (
            f"'{raw}' is not a PH team, so {fallback.short_name} is shown "
            f"instead. The five are: "
            f"{', '.join(t.short_name for t in ph_teams.all_teams())}.")
    return found, ""


def notes_for(team, tab) -> list:
    """What a reader of THIS tab, for THIS team, must not be allowed to
    assume."""
    notes = []

    if not team.can_open:
        notes.append(
            f"{team.short_name} (team {team.team_id}) has no configured "
            f"workbook, so no figures are shown on any tab. The roster "
            f"below is real, from config/teams.json. {team.reason}")

    if tab.key == QA_0900:
        notes.append(
            "This tab is assignment quality, not escalation. The Phase 0 "
            "audit found no approved 09:00 escalation rule in "
            "engine_config, so nothing here escalates anything, and any "
            "schedule semantics beyond 'the job ran' read NOT VERIFIED.")
        notes.append(
            "The 09:00 job that produces this reading, "
            "Team18_Daily_0900_Validation, was killed at 09:00:30 on "
            "2026-12-09 by a console close (0xC000013A) - so today's "
            "reading may be missing. See the schedule monitor.")

    if tab.key == ESCALATIONS:
        notes.append(
            "Read-only. Escalations are not created or sent from here: no "
            "escalation write contract or business rule has been approved.")

    if tab.key == EOD_SUMMARY:
        notes.append(
            "Google Sheet counts and PostgreSQL counts are kept separate "
            "and labelled. They are different scopes and must not be added "
            "together or compared without saying which is which.")

    if tab.key == EOD_1500:
        notes.append(
            "Three different times are involved and they are not "
            "interchangeable: the approved 15:00 EOD deadline, the Sheet's "
            "own reconciliation cutoff, and the 15:10 board snapshot.")
        notes.append(
            "DONE is not VERIFIED, and closed_at is not employee "
            "completion. QUALITY_HOLD, superseded, withdrawn and other "
            "system closures are excluded from completions - on seven days "
            "of Team 18 data, 434 of 466 closures were system closures "
            "within 60 seconds of posting.")

    if tab.key == TASKS:
        notes.append(
            "Every row here comes from this team's own Central Task Queue "
            "worksheet. A task's origin is read from its Task Source cell, "
            "never guessed from its title: a blank cell reads UNKNOWN, "
            "because a Discord task and a lead's task can be worded the "
            "same way.")
        notes.append(
            "SAVED_TO_SHEET, PENDING_SYNC, PUBLISHED and FAILED are "
            "different states and are kept apart. A row with a Task ID and "
            "no BP Ref has been saved and not yet published. Cancelled and "
            "system-closed rows are shown and labelled, and are never "
            "counted as employee completions.")

    if tab.key == ASSIGNMENTS:
        notes.append(
            "Saving a task writes it to the team's Sheet queue only. It is "
            "published to the board by the existing 17:45 publisher, not "
            "from here, so SAVED TO SHEET and PUBLISHED are separate "
            "states and a task sits at PENDING_SYNC in between.")

    return notes
