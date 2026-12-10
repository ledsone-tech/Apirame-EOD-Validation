#!/usr/bin/env python3
"""Generate the SL02 systemd units from one table.

Run from the repo root:

    python 10_Deployment/sl02_systemd/build_units.py

Everything under `units/` is generated. **Never hand-edit a unit** -
change `JOBS` below and regenerate, or the next run silently reverts it.
`06_QA/tests/test_sl02_units.py` checks this table against
`07_Evidence/2026-12-10_automation_audit/scheduler_audit_full.json`, so
a trigger that drifts from the audited Windows job fails the suite.

Three decisions are load-bearing and are not preferences:

**`Timezone=Asia/Colombo` on every timer.** Eight of the audited Windows
triggers carry **no timezone offset** (all six gate-recovery jobs, the
eBay evening job and the KIND watch). On this PC that means local time,
which happens to be Asia/Colombo. On a server it would mean the
server's zone - UTC on a default Ubuntu image - moving those jobs by
5h30m. The offset is pinned here so the host's own zone cannot change
when a cutoff fires.

**`Persistent=false` everywhere.** A systemd timer with
`Persistent=true` runs a missed job at boot. For this system that is
not a recovery, it is a corruption: the project's own rule is "never
complete a late checkpoint with a full re-run", because
`assignment_facts_live` counts the whole work date while `snapshot_at`
is the cutoff, so a 14:00 replay of the 09:00 key pulls tasks created
after 09:00 into the 09:00 snapshot. A missed run must be recovered
deliberately, by hand, with `--recover-archive`.

**A cutover guard on every unit that writes.** Each writing unit
carries `ConditionPathExists=` pointing at a per-unit approval file
under `/etc/yarl-eod/cutover/`. Until that file exists the unit starts,
finds the condition unmet, and exits 0 without running. This is the
structural answer to "do not run the old Windows and new publishers
against the same queue": enabling a unit by accident cannot double-
publish, because arming it is a separate, per-job, auditable act.
"""
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
UNITS = HERE / "units"

#: Where the four checkouts live on SL02. Paths, not names, because the
#: Windows jobs span four separate checkouts and one job spans two.
PROJECTS = {
    "ph": "/opt/yarl/Peries-EOD-Validation-Team-Configurable",
    "dm": "/opt/yarl/dm-eod-d1",
    "ebay": "/opt/yarl/ebay_eod_validation",
    "ah": "/opt/yarl/Amazon_Team_EOD_Validation",
}

PY = "/opt/yarl/venv/bin/python"
PWSH = "/usr/bin/pwsh"
RUN_USER = "yarl"
LOGDIR = "/var/log/yarl-eod"
GUARDDIR = "/etc/yarl-eod/cutover"

# --------------------------------------------------------------------------
# The table. One row per audited Windows job.
#
# windows      the Windows task this replaces, for traceability
# calendar     OnCalendar lines; several are additive, which is how the
#              Friday-only variants survive
# project      key into PROJECTS
# exec         ExecStart command lines, run from the project directory
# max          RuntimeMaxSec, from the Windows ExecutionTimeLimit
# restart      (burst, seconds) from the Windows restart policy, or None
# writes       True -> gets a cutover guard. False -> read-only.
# enable       ship enabled? Only the read-only pilot does.
# note         why anything here is not the obvious thing
# --------------------------------------------------------------------------
JOBS = [
    # ---------------------------------------------------- THE PILOT
    dict(name="yarl-kind-general-watch",
         windows="KIND_GENERAL_Morning_Watch",
         calendar=["*-*-* 06:00:00"], project="ph",
         exec=[f"{PY} 06_QA/check_kind_general.py --log"],
         max="10m", restart=(2, 300), writes=False, enable=True,
         note="THE PILOT. Read-only: it reports whether KIND:GENERAL is "
              "open and writes nothing anywhere. The Windows job passes a "
              "RELATIVE path (06_QA\\check_kind_general.py) and so depends "
              "on its working directory being right; WorkingDirectory= "
              "makes that explicit here. Its Windows last result is 0x1, "
              "which is the scope being CLOSED, not a crash - so a "
              "non-zero exit is expected and SuccessExitStatus allows it."),

    # ---------------------------------------------------- PH, strict time
    dict(name="yarl-ph-0900", windows="Team18_Daily_0900_Validation",
         calendar=["Mon..Fri 09:00:00"], project="ph",
         exec=[f"{PY} automation/run_all_teams_0900.py --live"],
         max="1h", restart=(2, 600), writes=True, enable=False,
         wants=["yarl-ah-sheetpg-0900.service"],
         note="The Windows job has TWO actions in two different "
              "checkouts: this one, then the Amazon AH sheet-to-Postgres "
              "pass. Order matters (PH first, AH last), so the AH action "
              "is its own unit, pulled in by Wants= and held behind "
              "After= rather than folded in here. Measured duration ~912 "
              "s, which is why this was never a Vercel candidate."),
    dict(name="yarl-ah-sheetpg-0900",
         windows="Team18_Daily_0900_Validation (action 2)",
         calendar=[], project="ah",
         exec=[f"{PY} automation/run_ah_sheetpg.py --refresh-now"],
         max="1h", restart=None, writes=True, enable=False,
         after=["yarl-ph-0900.service"],
         note="No timer of its own: it is action 2 of the 09:00 job and "
              "runs only after the PH pass has exited, exactly as the "
              "Windows job orders them."),
    dict(name="yarl-ph-evening-1715", windows="Team18_All_Teams_EOD_1755",
         calendar=["Mon..Fri 17:15:00"], project="ph",
         exec=[f"{PY} automation/run_all_teams_1755.py --live"],
         max="1h", restart=(2, 600), writes=True, enable=False,
         note="The Windows task is NAMED 1755 and its trigger fires at "
              "17:15. The trigger is the truth; the name is a label, the "
              "way 0900 and 1745 are labels in collector/checkpoints.py."),

    # ---------------------------------------------------- queue publisher
    dict(name="yarl-queue-publisher-evening",
         windows="Team18_Central_Queue_Publisher_1745",
         calendar=["Mon..Thu 17:45:00", "Fri 17:25:00"], project="ph",
         exec=[f"{PY} automation/run_queue_publisher.py --checkpoint 1745"],
         max="30m", restart=None, writes=False, enable=False,
         note="TWO calendar lines because the Windows task has TWO "
              "triggers: 17:45 Mon-Thu and 17:25 FRIDAY ONLY. A "
              "migration that copies one trigger loses Friday silently. "
              "**No --live**, matching the registered Windows action: "
              "this publisher is still dry-run and enabling it needs its "
              "own approval, which is not this work."),
    dict(name="yarl-queue-reconcile-0830",
         windows="Team18_Central_Queue_Publisher_0830",
         calendar=["Mon..Fri 08:30:00"], project="ph",
         exec=[f"{PY} automation/run_queue_publisher.py --checkpoint 0830"],
         max="30m", restart=None, writes=False, enable=False,
         note="No --live, as registered. Exit 3 means 'rows owed an "
              "action' and is documented and correct, so "
              "SuccessExitStatus includes it - otherwise systemd would "
              "report a healthy reconcile as failed."),

    # ---------------------------------------------------- gate recovery
    # Six instances of one template. The Windows jobs are staggered by
    # start minute and repeat every 15 minutes, so the stagger is carried
    # here as the minute offset in `*:MM/15`.
    dict(name="yarl-gate-recovery@team18",
         windows="PH_Auto_Publish_Gate_Recovery_team18",
         calendar=["Mon..Fri *:00/15"], template="yarl-gate-recovery@",
         project="ph", exec=[], max="72h", restart=None,
         writes=True, enable=False,
         note="Windows start 17:45 + PT15M -> minutes :45 :00 :15 :30."),
    dict(name="yarl-gate-recovery@team19",
         windows="PH_Auto_Publish_Gate_Recovery_team19",
         calendar=["Mon..Fri *:03/15"], template="yarl-gate-recovery@",
         project="ph", exec=[], max="72h", restart=None,
         writes=True, enable=False,
         note="Windows start 17:48 -> minutes :48 :03 :18 :33."),
    dict(name="yarl-gate-recovery@team20",
         windows="PH_Auto_Publish_Gate_Recovery_team20",
         calendar=["Mon..Fri *:06/15"], template="yarl-gate-recovery@",
         project="ph", exec=[], max="72h", restart=None,
         writes=True, enable=False,
         note="Windows start 17:51 -> minutes :51 :06 :21 :36."),
    dict(name="yarl-gate-recovery@team22",
         windows="PH_Auto_Publish_Gate_Recovery_team22",
         calendar=["Mon..Fri *:03/15"], template="yarl-gate-recovery@",
         project="ph", exec=[], max="72h", restart=None,
         writes=True, enable=False,
         note="Windows start 09:03 -> same minute offset as team19. Its "
              "Windows last result is 0xC000013A, a console kill, which "
              "is a class of failure systemd does not have."),
    dict(name="yarl-gate-recovery@team23",
         windows="PH_Auto_Publish_Gate_Recovery_team23",
         calendar=["Mon..Fri *:00/15"], template="yarl-gate-recovery@",
         project="ph", exec=[], max="72h", restart=None,
         writes=True, enable=False,
         note="Windows start 09:00 -> same minute offset as team18."),
    dict(name="yarl-gate-recovery@dm",
         windows="PH_Auto_Publish_Gate_Recovery_dm",
         calendar=["Mon..Fri *:06/15"], template="yarl-gate-recovery@",
         project="ph", exec=[], max="72h", restart=None,
         writes=True, enable=False,
         note="Windows start 06:06 -> same minute offset as team20."),

    # ---------------------------------------------------- Digital Marketing
    dict(name="yarl-dm-qa-0600", windows="DM_Assignment_QA_0600",
         calendar=["Mon..Fri 06:00:00"], project="dm",
         exec=[f"{PY} automation/run_dm_checkpoint.py "
               f"--checkpoint 0900 --live"],
         max="30m", restart=(2, 300), writes=True, enable=False,
         note="Runs at 06:00 and passes --checkpoint 0900. The "
              "checkpoint is a NAME, not a time. Both are preserved."),
    dict(name="yarl-dm-dashboard-evening", windows="DM_Dashboard_EOD_1755",
         calendar=["Mon..Thu 17:55:00", "Fri 17:25:00"], project="dm",
         exec=[f"{PY} automation/run_dm_checkpoint.py "
               f"--checkpoint 1755 --live"],
         max="30m", restart=(2, 300), writes=True, enable=False,
         note="Second Friday-only trigger at 17:25, as above."),
    dict(name="yarl-dm-eod-1500", windows="DM_EOD_Validation_1500",
         calendar=["Mon..Fri 15:00:00"], project="dm",
         exec=[f"{PY} automation/run_dm_checkpoint.py "
               f"--checkpoint 1500 --live"],
         max="30m", restart=(2, 300), writes=True, enable=False),

    # ---------------------------------------------------- eBay
    dict(name="yarl-ebay-baseline-1130", windows="eBay_EOD_Baseline_1130",
         calendar=["*-*-* 11:30:00"], project="ebay",
         exec=[f"{PWSH} -NoProfile -File "
               f"automation/run_checkpoint.ps1 -Checkpoint morning"],
         max="30m", restart=None, writes=True, enable=False,
         note="DAILY, not Mon-Fri. The wrapper is PowerShell, so this is "
              "the one job whose script is not runnable on a stock "
              "Ubuntu: it needs `pwsh` installed. Calling it verbatim is "
              "deliberate - the ps1 holds the collect/publish ordering, "
              "the -DryRun switch and the RC_* exit-code mapping, and "
              "re-implementing that in sh would be a second publisher."),
    dict(name="yarl-ebay-evening-1755", windows="eBay_EOD_Validation_1745",
         calendar=["*-*-* 17:55:00"], project="ebay",
         exec=[f"{PWSH} -NoProfile -File "
               f"automation/run_checkpoint.ps1 -Checkpoint evening"],
         max="30m", restart=None, writes=True, enable=False,
         note="Named 1745, fires at 17:55, and carries NO timezone "
              "offset on Windows - so this is one of the eight that "
              "would shift 5h30m on a UTC host without Timezone=."),

    # ---------------------------------------------------- Amazon AH
    dict(name="yarl-ah-1750", windows="Amazon_AH_Daily_1750_Collection",
         calendar=["Mon..Fri 17:50:00"], project="ah",
         exec=[f"{PY} automation/collect_ah_1750.py --refresh"],
         max="1h", restart=None, writes=True, enable=False),

    # ---------------------------------------------------- already disabled
    # Shipped for parity so the SL02 set is a complete mirror, and left
    # disabled because the Windows originals are disabled. Installing a
    # unit is not enabling it.
    dict(name="yarl-team18-qa-0900", windows="Team18_Assignment_QA_0900",
         calendar=["Mon..Fri 09:00:00"], project="ph",
         exec=[f"{PY} automation/run_live_checkpoint.py "
               f"--checkpoint 0900 --live"],
         max="30m", restart=None, writes=True, enable=False,
         disabled_upstream=True,
         note="DISABLED on Windows - superseded by the all-teams 09:00 "
              "run. Shipped for parity only."),
    dict(name="yarl-team18-eod-1500", windows="Team18_EOD_Validation_1500",
         calendar=["Mon..Fri 15:00:00"], project="ph",
         exec=[f"{PY} automation/run_live_checkpoint.py "
               f"--checkpoint 1500 --live"],
         max="30m", restart=None, writes=True, enable=False,
         disabled_upstream=True,
         note="DISABLED on Windows. Shipped for parity only."),
    dict(name="yarl-team18-reconciliation-1755",
         windows="Team18_EOD_Reconciliation",
         calendar=["Mon..Fri 17:55:00"], project="ph",
         exec=["/bin/sh automation/run_reconciliation_checkpoint.sh"],
         max="1h", restart=(2, 600), writes=True, enable=False,
         disabled_upstream=True, missing_script=True,
         note="DISABLED on Windows and its last result is 0x41303 - it "
              "has NEVER RUN. Its action is a .cmd with no shell "
              "equivalent in the repo, so the ExecStart above names a "
              "script that DOES NOT EXIST yet. Shipped so the gap is "
              "visible rather than forgotten; it cannot be enabled "
              "until someone ports the wrapper."),
]

#: The six always-on pollers. Not timers - daemons. Their cadence is
#: internal (`--interval`), they have no Windows execution time limit
#: (PT0S), and they are restarted rather than rescheduled.
WORKERS = [
    dict(name="yarl-ph-publish-worker@", instances=
         ["team18", "team19", "team20", "team22", "team23"],
         project="ph", interval=20,
         script="automation/publish_request_worker.py",
         windows="Team{N}_Publish_Request_Worker"),
    dict(name="yarl-dm-publish-worker", instances=[], project="dm",
         interval=60, script="automation/publish_request_worker.py",
         windows="DM_Publish_Request_Worker"),
]

HEADER = ("# GENERATED by 10_Deployment/sl02_systemd/build_units.py\n"
          "# Do NOT hand-edit: change JOBS in that file and regenerate.\n")


def _emit(path: pathlib.Path, text: str) -> None:
    """Write a unit with LF endings, whatever platform we are on.

    systemd rejects a directive with a trailing CR, and these files are
    generated on Windows. `write_text` would translate every \n to
    \r\n, so the newline is forced here rather than relying on git's
    checkout filter to undo it later.
    """
    path.write_text(text, encoding="utf-8", newline="\n")


def _common(job, project_dir):
    out = [f"User={RUN_USER}", f"Group={RUN_USER}",
           f"WorkingDirectory={project_dir}",
           "EnvironmentFile=/etc/yarl-eod/eod.env",
           "Environment=PYTHONIOENCODING=utf-8",
           "Environment=PYTHONUNBUFFERED=1"]
    return out


def service_text(job):
    project_dir = PROJECTS[job["project"]]
    name = job["name"]
    unit = job.get("template") or name
    lines = [HEADER, "[Unit]",
             f"Description=Yarl EOD - {name} "
             f"(replaces Windows task {job['windows']})"]
    if job.get("note"):
        for chunk in _wrap(job["note"]):
            lines.append(f"# {chunk}")
    for dep in job.get("after", ()):
        lines.append(f"After={dep}")
    for dep in job.get("wants", ()):
        lines.append(f"Wants={dep}")
    if job.get("restart"):
        # StartLimitBurst/IntervalSec belong to [Unit], not [Service]:
        # systemd moved them in v229 and silently ignores them there.
        burst, secs = job["restart"]
        lines += [f"StartLimitBurst={burst}",
                  f"StartLimitIntervalSec={secs * (burst + 1)}"]
    if job["writes"]:
        # Per INSTANCE for a template, so each team is armed separately
        # and "one approved job at a time" is enforceable.
        stem = unit.rstrip("@")
        guard = (f"{GUARDDIR}/{stem}-%i.approved" if job.get("template")
                 else f"{GUARDDIR}/{stem}.approved")
        lines += [
            "# Cutover guard. Until this file exists the unit exits 0",
            "# without running, so enabling it by accident cannot",
            "# double-publish alongside the Windows job.",
            f"ConditionPathExists={guard}"]
    lines += ["", "[Service]", "Type=oneshot"]
    lines += _common(job, project_dir)
    is_template = bool(job.get("template"))
    if is_template:
        lines.append(
            f"ExecStart={PY} automation/auto_publish_when_gate_shut.py "
            f"--team %i --live")
    else:
        for cmd in job["exec"]:
            lines.append(f"ExecStart={cmd}")
    lines.append(f"RuntimeMaxSec={job['max']}")
    # Exit codes that are documented outcomes, not failures.
    if name == "yarl-queue-reconcile-0830":
        lines.append("SuccessExitStatus=0 3")
    if name == "yarl-kind-general-watch":
        lines.append("SuccessExitStatus=0 1")
    if job.get("restart"):
        _, secs = job["restart"]
        lines += ["Restart=on-failure", f"RestartSec={secs}"]
    stem = unit.rstrip("@") + ("-%i" if is_template else "")
    lines += [f"StandardOutput=append:{LOGDIR}/{stem}.log",
              f"StandardError=append:{LOGDIR}/{stem}.log",
              "# Append, never truncate: a failure nobody watched is",
              "# still there tomorrow. The Windows wrappers rely on this.",
              "", "[Install]", "WantedBy=multi-user.target", ""]
    return "\n".join(lines)


def timer_text(job):
    name = job["name"]
    service = (job["template"] + name.split("@")[1] + ".service"
               if job.get("template") else name + ".service")
    lines = [HEADER, "[Unit]",
             f"Description=Timer for {name} "
             f"(Windows task {job['windows']})",
             "", "[Timer]", f"Unit={service}"]
    for cal in job["calendar"]:
        lines.append(f"OnCalendar={cal}")
    lines += [
        "# Pinned, not inherited. Eight of the audited Windows triggers",
        "# carry no timezone offset; on a UTC host they would move by",
        "# 5h30m and a cutoff would fire at the wrong time.",
        "Timezone=Asia/Colombo",
        "# A missed run must NOT be replayed automatically. Re-running",
        "# a checkpoint late pulls work created after its cutoff into",
        "# that cutoff's snapshot. Recover deliberately instead.",
        "Persistent=false",
        "AccuracySec=1s",
        "RandomizedDelaySec=0",
        "", "[Install]", "WantedBy=timers.target", ""]
    return "\n".join(lines)


def worker_text(spec):
    project_dir = PROJECTS[spec["project"]]
    tmpl = spec["name"].endswith("@")
    stem = spec["name"].rstrip("@")
    lines = [HEADER, "[Unit]",
             f"Description=Yarl EOD publish request worker "
             f"(replaces {spec['windows']})",
             "# A DAEMON, not a scheduled job. Its cadence is internal",
             "# (--interval) and the Windows task had NO execution time",
             "# limit (PT0S). systemd runs one instance at a time, which",
             "# is what IgnoreNew meant on Windows.",
             "#",
             "# These six are the LAST thing to cut over, and only behind",
             "# a lock both hosts honour: their Windows single-instance",
             "# guard is per Windows task, so a Linux worker polling the",
             "# same queue would not see it. They are also already losing",
             "# Google read quota to the 09:00 run - 429s at 09:04:32 and",
             "# 09:06:35 on 2026-12-10.",
             "After=network-online.target",
             "Wants=network-online.target",
             f"ConditionPathExists={GUARDDIR}/{stem}"
             f"{'-%i' if tmpl else ''}.approved",
             "StartLimitBurst=3",
             "StartLimitIntervalSec=1800",
             "", "[Service]", "Type=simple",
             f"User={RUN_USER}", f"Group={RUN_USER}",
             f"WorkingDirectory={project_dir}",
             "EnvironmentFile=/etc/yarl-eod/eod.env",
             "Environment=PYTHONIOENCODING=utf-8",
             "Environment=PYTHONUNBUFFERED=1",
             f"ExecStart={PY} {spec['script']} "
             f"--team {'%i' if tmpl else spec['project']} "
             f"--interval {spec['interval']} --live",
             "RuntimeMaxSec=infinity",
             "Restart=on-failure",
             "RestartSec=300"]
    suffix = "-%i" if tmpl else ""
    lines += [f"StandardOutput=append:{LOGDIR}/{stem}{suffix}.log",
              f"StandardError=append:{LOGDIR}/{stem}{suffix}.log",
              "", "[Install]", "WantedBy=multi-user.target", ""]
    return "\n".join(lines)


def _wrap(text, width=70):
    words, line, out = text.split(), "", []
    for word in words:
        if len(line) + len(word) + 1 > width:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        out.append(line)
    return out


def main():
    UNITS.mkdir(parents=True, exist_ok=True)
    for old in UNITS.glob("*"):
        old.unlink()

    written, templates = [], set()
    for job in JOBS:
        tmpl = job.get("template")
        if tmpl:
            if tmpl not in templates:
                _emit(UNITS / f"{tmpl}.service", service_text(job))
                written.append(f"{tmpl}.service")
                templates.add(tmpl)
            inst = job["name"].split("@")[1]
            _emit(UNITS / f"{tmpl}{inst}.timer", timer_text(job))
            written.append(f"{tmpl}{inst}.timer")
            continue
        _emit(UNITS / f"{job['name']}.service", service_text(job))
        written.append(f"{job['name']}.service")
        if job["calendar"]:
            _emit(UNITS / f"{job['name']}.timer", timer_text(job))
            written.append(f"{job['name']}.timer")

    for spec in WORKERS:
        fname = spec["name"].rstrip("@")
        suffix = "@" if spec["name"].endswith("@") else ""
        _emit(UNITS / f"{fname}{suffix}.service", worker_text(spec))
        written.append(f"{fname}{suffix}.service")

    print(f"wrote {len(written)} unit file(s) to {UNITS}")
    for name in sorted(written):
        print("   ", name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
