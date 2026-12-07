"""Which team a checkpoint run is for, and every path that follows from it.

Why this module exists
----------------------
The checkpoint engine was written for one team and said so in literals. The
team's identity was spread across eight places that each had to agree:

    collector/checkpoints.py      CONFIG_PATH = config/team18_pilot.json
    collector/live_team18.py      EOD_TEAM18_DSN_FILE / team18_delivery.json
    automation/run_live_checkpoint.py
                                  SOURCES  = config/team18_mywork_sources.json
                                  LEDGER   = 03_Data/team18_live_runs.json
                                  DELIVERY = ~/.eod_secrets/team18_delivery.json
    automation/install_live_checkpoint_tasks.ps1
                                  Team18_Assignment_QA_0900 / ..._EOD_1500
                                  %LOCALAPPDATA%\\team18_live_checkpoint.log

A second team cannot be added by editing those literals, because the first
team still needs them. So they move here, once, as a profile, and the engine
asks the profile instead of knowing the answer.

What a profile is NOT
---------------------
A profile is **plumbing**: where this team's configuration, roster, ledger,
credential and log live, and what its scheduled jobs are called. It holds no
business rule. The checkpoint times, the roster and the window settings stay
in the team's own JSON file, read by `collector.checkpoints`, because those
are the values a human approves and a profile is not an approval.

Cross-team isolation is enforced here
-------------------------------------
`load_profiles()` refuses to return a registry in which two teams share a
ledger file, a run-key prefix, a sources file or an operational workbook
pointer. Two teams writing one ledger would let one team's run key mark the
other's checkpoint as taken; two teams sharing a sources file would read one
team's employees under the other's name. Neither failure announces itself,
so the check runs at load time rather than at the first collision.

The Team 18 profile reproduces today's literals EXACTLY. Nothing about the
live Utharsika checkpoints changes by adding this file: the values below were
copied from the modules named above, and
`06_QA/tests/test_team_profile.py::test_team18_profile_matches_the_shipped_literals`
fails if they ever drift.

    python -m collector.team_profile --list
"""

from __future__ import annotations

import argparse
import os
from dataclasses import dataclass
from pathlib import Path

#: collector/ lives at <project>/04_Build/collector, so the project root is
#: two levels up. Same convention as `team_config.py` and `checkpoints.py`.
ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "03_Data"

#: Credentials and operational pointers live outside the repository. One
#: folder, so a reviewer can see what a machine has to hold.
SECRETS_DIR = Path.home() / ".eod_secrets"


class TeamProfileError(ValueError):
    """An unknown team, or a registry two teams would corrupt."""


@dataclass(frozen=True)
class TeamProfile:
    """Everything a run needs to know about which team it is running for."""

    #: The key used on the command line: `--team team18`, `--team dm`.
    key: str
    #: What a human calls this team, for banners and log lines.
    display_name: str
    #: The department or PH team this roster is drawn from, as the SOURCE
    #: system spells it. For DM this is `v_staff_directory.department`; for
    #: Team 18 it is the PH Dashboard allocation team.
    source_scope: str

    # -- configuration, tracked in git -----------------------------------
    #: The team's checkpoint times, windows and roster. Read by
    #: `collector.checkpoints.load`.
    config_file: Path
    #: The employees' My Work sheet registry. GIT-IGNORED: it holds
    #: spreadsheet ids. The committed template is `<stem>.example.json`.
    sources_file: Path

    # -- run state, not tracked ------------------------------------------
    #: One run key per checkpoint per work date, so a retry cannot
    #: double-report. Two teams MUST NOT share this file.
    ledger_file: Path
    #: Prefixed onto every run key and archive id so a row can never be
    #: read as the other team's.
    run_key_prefix: str

    # -- credentials, outside the repo -----------------------------------
    #: Holds the task-database DSN and the operational workbook id.
    delivery_file: Path
    #: Environment variable that overrides `delivery_file`.
    delivery_env: str
    #: Where the unattended runner appends its execution evidence.
    log_name: str

    # -- Windows Task Scheduler ------------------------------------------
    assignment_task_name: str
    eod_task_name: str

    @property
    def sources_template(self) -> Path:
        """The committed template beside the git-ignored real file."""
        return self.sources_file.with_suffix(".example.json")

    @property
    def log_path(self) -> Path:
        base = os.environ.get("LOCALAPPDATA")
        return (Path(base) if base else Path.home()) / self.log_name

    def run_key(self, checkpoint_label: str, work_date: str) -> str:
        """`DM:ASSIGNMENT_0900:2026-11-23` - unique across teams.

        The checkpoint label is NOT derived from the configured time:
        `ASSIGNMENT_0900` keeps naming the morning checkpoint after its
        cutoff moves, exactly as it does for Team 18, because the label is
        in every `Daily Archive Index` row already published.
        """
        return f"{self.run_key_prefix}:{checkpoint_label}:{work_date}"


#: Team 18, the Utharsika Team. EVERY VALUE HERE IS THE VALUE THE LIVE
#: CHECKPOINTS ALREADY USE. Changing one changes production.
TEAM18 = TeamProfile(
    key="team18",
    display_name="Utharsika Team (PH team 18)",
    source_scope="ph_dashboard.ph_allocation_team id 18",
    config_file=CONFIG_DIR / "team18_pilot.json",
    sources_file=CONFIG_DIR / "team18_mywork_sources.json",
    ledger_file=DATA_DIR / "team18_live_runs.json",
    run_key_prefix="TEAM18",
    delivery_file=SECRETS_DIR / "team18_delivery.json",
    delivery_env="EOD_TEAM18_DSN_FILE",
    log_name="team18_live_checkpoint.log",
    assignment_task_name="Team18_Assignment_QA_0900",
    eod_task_name="Team18_EOD_Validation_1500",
)

#: Digital Marketing. The roster is the 16 people
#: `staging_ai.v_staff_directory` puts in the `Digital Marketing`
#: department; see `09_Documentation/DM_SOURCE_INVESTIGATION.md`.
#:
#: The scheduled-job names are declared so the installer and the health
#: check can name them. DECLARING A JOB IS NOT INSTALLING ONE: no DM task
#: is registered with Windows Task Scheduler by this file, and the brief
#: forbids installing one before the timings are approved.
DM = TeamProfile(
    key="dm",
    display_name="Digital Marketing",
    source_scope="staging_ai.v_staff_directory department 'Digital Marketing'",
    config_file=CONFIG_DIR / "dm_pilot.json",
    sources_file=CONFIG_DIR / "dm_mywork_sources.json",
    ledger_file=DATA_DIR / "dm_live_runs.json",
    run_key_prefix="DM",
    delivery_file=SECRETS_DIR / "dm_delivery.json",
    delivery_env="EOD_DM_DSN_FILE",
    log_name="dm_live_checkpoint.log",
    assignment_task_name="DM_Assignment_QA_0900",
    eod_task_name="DM_EOD_Validation_1500",
)

def _ph_team(tid: int, display: str) -> TeamProfile:
    """A PH allocation team that reuses the Team 18 engine unchanged.

    Added 2026-11-30 for teams 19, 22 and 23. Every path is derived from
    the team id, so the isolation checks in `load_profiles()` cannot be
    satisfied by accident: two teams would have to be given the same id to
    collide, and the registry refuses that.

    The scheduled-job names are DECLARED so an installer and a health
    check can name them. **Declaring a job is not installing one** - no
    Windows task exists for any of these teams, and `three_source_enabled`
    is false in each team's credential file, so every run is a dry run.
    """
    return TeamProfile(
        key="team%d" % tid,
        display_name="%s (PH team %d)" % (display, tid),
        source_scope="ph_dashboard.ph_allocation_team id %d" % tid,
        config_file=CONFIG_DIR / ("team%d_pilot.json" % tid),
        sources_file=CONFIG_DIR / ("team%d_mywork_sources.json" % tid),
        ledger_file=DATA_DIR / ("team%d_live_runs.json" % tid),
        run_key_prefix="TEAM%d" % tid,
        delivery_file=SECRETS_DIR / ("team%d_delivery.json" % tid),
        delivery_env="EOD_TEAM%d_DSN_FILE" % tid,
        log_name="team%d_live_checkpoint.log" % tid,
        assignment_task_name="Team%d_Assignment_QA_0900" % tid,
        eod_task_name="Team%d_EOD_Validation_1500" % tid,
    )


#: Thuwaraga, Jubista and Jasmini, added 2026-11-30; Renuha added
#: 2026-12-02 when the requester asked for the full integration, reversing
#: the 2026-11-30 narrowing that had left team 20 out on purpose.
#:
#: `_ph_team` is the whole of what a PH team is here: give it the number
#: and the name the SOURCE system uses and every path, run-key prefix and
#: task name follows from it, already checked for collision by
#: `load_profiles`. Nothing about team 20 needed inventing.
#:
#: Its name is `ph_allocation_team.name` for id 20, read 2026-12-02, not a
#: label chosen here.
TEAM19 = _ph_team(19, "Thuwaraga Team")
TEAM20 = _ph_team(20, "Renuha Team")
TEAM22 = _ph_team(22, "Jubista Team")
TEAM23 = _ph_team(23, "Jasmini Team")

#: The eBay Team, added 2026-12-04. Like Digital Marketing and unlike
#: teams 18-23, this is a DEPARTMENT in `staging_ai.v_staff_directory`
#: and not a `ph_allocation_team` row, so `_ph_team` cannot build it:
#: there is no team number to derive the paths from. Every value below is
#: therefore spelled out, exactly as DM's is.
#:
#: TWO DIFFERENCES FROM EVERY OTHER TEAM HERE, both deliberate:
#:
#: * the checkpoint names say **1130** and **1755**, not 0900/1500,
#:   because the eBay system's approved morning baseline is 11:30 and its
#:   approved EOD reporting cutoff is 17:55 (written approval
#:   2026-12-04). Naming them 0900/1500 would state times that do not
#:   govern this team.
#: * eBay work originates in the eBay Dashboard, which has its own
#:   database and its own local assignee ids. `ph_holder_staff_map` has
#:   no row for any eBay staff id, so the `staffUserId` bridge
#:   `identity_bridge` uses does not reach this team at all.
#:
#: DECLARING A JOB IS NOT INSTALLING ONE: no eBay task is registered with
#: Windows Task Scheduler by this file. This team is also deliberately
#: absent from `config/ph_morning_run.json`, which is what the all-teams
#: 09:00 and 17:55 runners read, so adding this profile changes no
#: scheduled run. Nothing here authorises a publish either - see
#: `config/ebay_pilot.json`, whose `task_id_prefix.state` is `PROPOSED`
#: and whose `publishers.entries` is empty.
EBAY = TeamProfile(
    key="ebay",
    display_name="eBay Team",
    source_scope="staging_ai.v_staff_directory department 'EBay'",
    config_file=CONFIG_DIR / "ebay_pilot.json",
    sources_file=CONFIG_DIR / "ebay_mywork_sources.json",
    ledger_file=DATA_DIR / "ebay_live_runs.json",
    run_key_prefix="EBAY",
    delivery_file=SECRETS_DIR / "ebay_delivery.json",
    delivery_env="EOD_EBAY_DSN_FILE",
    log_name="ebay_queue_live_checkpoint.log",
    # `Queue` is in both names on purpose. The eBay EOD REPORTING project
    # already has two Windows tasks registered on this PC,
    # `eBay_EOD_Baseline_1130` and `eBay_EOD_Validation_1745` (which fires
    # at 17:55 - its name is stale). `EBay_EOD_Validation_1755` would sit
    # one character from that one, in a different system, and Windows task
    # names are matched case-insensitively. Anyone disabling "the eBay
    # 1755 job" must not have to guess which system they are stopping.
    assignment_task_name="EBay_Queue_Assignment_QA_1130",
    eod_task_name="EBay_Queue_EOD_Validation_1755",
)

#: The team a run uses when `--team` is not given. Team 18, so every
#: existing command line keeps meaning exactly what it meant before.
DEFAULT_TEAM_KEY = "team18"

_PROFILES: tuple[TeamProfile, ...] = (TEAM18, DM, TEAM19, TEAM20, TEAM22,
                                      TEAM23, EBAY)


def load_profiles() -> dict[str, TeamProfile]:
    """Every profile, keyed by `key`, after the isolation checks.

    Raises `TeamProfileError` rather than returning a registry in which one
    team can overwrite another's run state.
    """
    out: dict[str, TeamProfile] = {}
    for p in _PROFILES:
        if p.key in out:
            raise TeamProfileError(f"duplicate team key {p.key!r}")
        out[p.key] = p

    # Anything two teams must not share. The message names both teams and
    # the field, because the person reading it is adding a third team.
    for field in ("config_file", "sources_file", "ledger_file",
                  "run_key_prefix", "delivery_file", "delivery_env",
                  "log_name", "assignment_task_name", "eod_task_name"):
        seen: dict[object, str] = {}
        for p in out.values():
            value = getattr(p, field)
            if value in seen:
                raise TeamProfileError(
                    f"teams {seen[value]!r} and {p.key!r} share "
                    f"{field}={value!r}; run state would collide")
            seen[value] = p.key

    if DEFAULT_TEAM_KEY not in out:
        raise TeamProfileError(
            f"DEFAULT_TEAM_KEY {DEFAULT_TEAM_KEY!r} is not a profile")
    return out


def get_profile(key: str | None = None) -> TeamProfile:
    """The profile for `key`, or the default team when `key` is None."""
    profiles = load_profiles()
    chosen = (key or DEFAULT_TEAM_KEY).strip().lower()
    if chosen not in profiles:
        raise TeamProfileError(
            f"unknown team {chosen!r}; configured: {sorted(profiles)}")
    return profiles[chosen]


def key_for_config(path: str | Path | None) -> str:
    """Which team a pilot-config path belongs to. ONE resolver, and it raises.

    Three places were each answering this question with their own loop over
    `load_profiles()` - `run_queue_publisher.team_key_for`,
    `delivery_worker.WorkerConfig.mywork_sources_file` and
    `sync_queue_to_board.GoogleQueueReader._roster` - and all three ended
    the same way: an unrecognised path fell back to the default team, which
    is Team 18. That is the fallback that published a Digital Marketing
    task as `TEAM18-QUEUE-TMP-DM-0001` (BP-589157, 2026-11-27).

    `None` IS Team 18, explicitly: `cfg.pilot_path` is None on every Team
    18 call site because `team18_pilot.json` is the default file, so this
    keeps those byte-identical. A path that names no configured team is a
    different thing entirely - nobody can say whose namespace a submission
    built from it belongs in - so it raises rather than guessing the team
    whose namespace is already in production.
    """
    if path is None:
        return DEFAULT_TEAM_KEY
    wanted = Path(path)
    for prof in load_profiles().values():
        if prof.config_file == wanted:
            return prof.key
    raise TeamProfileError(
        f"{wanted} is not any configured team's pilot config "
        f"({', '.join(p.config_file.name for p in load_profiles().values())}); "
        f"refusing to guess which team a run against it publishes for, "
        f"because the only guess available is {DEFAULT_TEAM_KEY!r} and its "
        f"namespace is live")


def add_team_argument(parser: argparse.ArgumentParser) -> None:
    """Give a runner the same `--team` flag, spelled the same way."""
    parser.add_argument(
        "--team", default=DEFAULT_TEAM_KEY,
        choices=sorted(load_profiles()),
        help=f"which team to run for (default {DEFAULT_TEAM_KEY})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--list", action="store_true")
    ap.parse_args()
    for p in load_profiles().values():
        print(f"{p.key:<8} {p.display_name}")
        print(f"         scope    {p.source_scope}")
        print(f"         config   {p.config_file.name} "
              f"(exists: {p.config_file.is_file()})")
        print(f"         sources  {p.sources_file.name} "
              f"(exists: {p.sources_file.is_file()})")
        print(f"         ledger   {p.ledger_file.name}")
        print(f"         run keys {p.run_key_prefix}:<checkpoint>:<date>")
        print(f"         jobs     {p.assignment_task_name}, "
              f"{p.eod_task_name}")


if __name__ == "__main__":
    main()
