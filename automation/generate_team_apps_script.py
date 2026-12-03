"""Derive a PH team's Apps Script from the Team 18 Apps Script.

    python automation/generate_team_apps_script.py                 # check all
    python automation/generate_team_apps_script.py --team team19    # check one
    python automation/generate_team_apps_script.py --write          # emit them

This is `generate_dm_apps_script.py` generalised to the PH allocation
teams that the 2026-11-30 expansion created workbooks for: 19, 22 and
23. Their leads and rosters are in `config/teams.json`; no staff name
appears in this file or in anything it writes, except the one the
substitution table exists to REMOVE.

Why DERIVE and not copy
-----------------------
The Team 18 queue validator is 45 KB of rules that
`06_QA/tests/test_queue_rules_gs_parity.py` already polices against
`collector.queue_rules`. A hand-written per-team copy would be a fourth
and fifth place for those rules to live, and the parity test would police
only one of them. So each team's files are GENERATED from the Team 18
files by a declared substitution table, and `--check` fails if what is
on disk is not what this script would produce. Editing a team `.gs` by
hand breaks the build instead of quietly giving one team different rules
from another.

Why this is a SEPARATE generator from the DM one
------------------------------------------------
`generate_dm_apps_script.py` carries a department-specific config header
("Digital Marketing has NO PH team id... `teamId` is null") and
department captions, both approved on 2026-11-23. The teams here DO have
a `ph_allocation_team.team_id`, so their config says `teamId: 19`, not
`null`. Folding both shapes into one renderer would mean a branch on
every field; keeping them apart leaves the approved DM output untouched
by anything done here. `test_team_apps_script.py` asserts the DM files
are not among this generator's outputs.

What is ported, and what is deliberately not
--------------------------------------------
Ported, because these are the LEAD'S USER INTERFACE, hold no credential,
and bind to whichever workbook they are installed in
(`SpreadsheetApp.getActive()`, never `openById`):

* `queue_validation`      - the `Task Queue` menu, row validation, the
  highlight/notes decoration. Writes cell backgrounds and notes, never a
  cell value, and only in the twelve mandatory columns.
* `queue_request`         - "Publish Selected Task" as a REQUEST. Appends
  one row to `Publish Requests`. A click is a request, not a publication.
* `queue_validation_menu` - `onOpen` / `onEdit`.
* `checkpoint_config`     - generated from this team's own
  `config/team<N>_pilot.json`, not substituted from Team 18's, because
  the VALUES differ.

**Not ported, with the evidence for each** - the same four as DM, for the
same reasons, which `NOT_PORTED` states in full.

NOTHING HERE DEPLOYS ANYTHING
-----------------------------
This script writes text into `09_Documentation/`. Pasting a file into a
workbook's bound Apps Script project is a human act, and installing a
trigger is a separate one. See
`09_Documentation/TEAM_APPS_SCRIPT_INSTALL.md`.

A standing caveat on the request path
-------------------------------------
`collector.publish_profile` has entries for `team18` and `dm` only;
`get_profile("team19")` RAISES `unknown team 'team19'`. That is
fail-closed and deliberate - there is no Team 18 fallback - but it means
a request row these scripts append cannot be processed by
`publish_request_worker.py` until a publish profile and an approved
publisher exist for the team. `config/team<N>_pilot.json` ->
`publishers.entries` is `[]` for all three. The file is generated now so
it can be reviewed; it is not a working publish path, and the generated
header says so.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "09_Documentation"
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import checkpoints                      # noqa: E402
from collector import task_id_namespace as tin         # noqa: E402

#: `team18_<stem>.gs` -> `team<N>_<stem>.gs`. Config is generated, not
#: derived, because its values come from the team's own pilot JSON.
PORTED = ("queue_validation", "queue_request", "queue_validation_menu")

#: Files deliberately left behind, and why. Printed by `--check` so the
#: decision is visible rather than implied by absence. These are the DM
#: reasons, which apply unchanged: nothing about them is Team-18- or
#: department-specific.
NOT_PORTED = {
    "queue_publish": "its own header says the HTTPS API it calls is not "
                     "deployed and should not be; the request/worker "
                     "split replaces it",
    "0900_checkpoint": "the live checkpoint is the Python engine; a "
                       "second scheduled run would double-spend the run "
                       "key. It is also the only ported-candidate file "
                       "containing SpreadsheetApp.openById, which is "
                       "how a script reaches ANOTHER workbook",
    "1500_eod": "the live checkpoint is the Python engine; a second "
                "scheduled run would double-spend the run key",
    "sheet_setup": "never run on the live Team 18 workbook (0 named "
                   "ranges, 0 protected ranges), so there is no "
                   "validated behaviour to port",
}


@dataclass(frozen=True)
class TeamSpec:
    """One team's identity in the generated Apps Script.

    `team_id` is the real `ph_dashboard.ph_allocation_team.team_id`, so
    unlike Digital Marketing these teams can state one.

    No staff name appears in any field. CLAUDE.md line 24 forbids
    committing staff names, and the team DISPLAY names in
    `config/teams.json` are built from the lead's name - so the captions
    here use the numeric form, "Team 19". This is also why
    `SUBSTITUTIONS` rewrites the one staff name that the Team 18 source
    leaks into its own header.
    """

    key: str                 #: `team19`; the key every collector module takes
    team_id: int             #: ph_allocation_team.team_id
    label: str               #: lead-facing caption, e.g. `Team 19`
    token: str               #: the team token in an identifier, e.g. `19`

    @property
    def config_fn(self) -> str:
        """`TEAM19_CHECKPOINT_CONFIG_`.

        Team-tokenised on purpose. Two files declaring
        `TEAM18_CHECKPOINT_CONFIG_` in one Apps Script project would make
        the second silently win, and Apps Script gives no warning: it
        hoists every function declaration in the project before it runs
        any file's top-level statement.
        """
        return f"TEAM{self.token}_CHECKPOINT_CONFIG_"

    @property
    def bot(self) -> str:
        """`TEAM19_QUEUE`; `person_board_post.owner_bot` would use it."""
        return f"TEAM{self.token}_QUEUE"

    @property
    def queue_ref_prefix(self) -> str:
        """`TEAM19-QUEUE-`; the `source_ref` idempotency key.

        NOT yet registered in `collector.publish_profile`, which is why
        the generated header carries the caveat. The value is spelled
        here so the team's documentation is self-consistent, and so that
        whoever registers the profile has one obvious string to match.
        """
        return f"TEAM{self.token}-QUEUE-"


#: The teams with their own workbook: 19, 22 and 23 from the 2026-11-30
#: expansion, and 20 from the 2026-12-02 Renuha integration.
#:
#: Team 20 was absent here while it had no pilot config and no workbook -
#: absent rather than half-supported. It has both since 2026-12-02, and
#: the gap had a cost: its `Publish Requests` tab was created by the
#: workbook build and has never held a single row, because nothing on
#: that workbook can append one. The worker polls it in LIVE mode with
#: no blockers and reads 0 every pass. These files are the lead's half of
#: that chain.
TEAMS: dict[str, TeamSpec] = {
    "team19": TeamSpec(key="team19", team_id=19, label="Team 19",
                       token="19"),
    "team20": TeamSpec(key="team20", team_id=20, label="Team 20",
                       token="20"),
    "team22": TeamSpec(key="team22", team_id=22, label="Team 22",
                       token="22"),
    "team23": TeamSpec(key="team23", team_id=23, label="Team 23",
                       token="23"),
}


def substitutions(spec: TeamSpec) -> tuple[tuple[str, str], ...]:
    """The mechanical substitutions, longest first.

    Longest-first is load-bearing, not tidiness:
    `team18_queue_validation` is a prefix of
    `team18_queue_validation_menu.gs`, so the bare form would eat the
    longer one and leave a file telling the lead to create a file that
    does not exist.
    """
    ns = tin.namespace(spec.key, reload=True)
    return (
        # The config accessor. Must precede any rule matching `TEAM18`.
        ("TEAM18_CHECKPOINT_CONFIG_", spec.config_fn),
        # The idempotency key. A team-19 file naming `TEAM18-QUEUE-`
        # would send a reader looking for the wrong `source_ref` in
        # person_board_post - and the prefixes existing separately is the
        # whole reason two teams' tasks cannot collide there.
        ("TEAM18-QUEUE-", spec.queue_ref_prefix),
        # The Task ID namespace, from this team's own pilot JSON. Only
        # the TEAM TOKEN differs, so `QV_RULES.taskIdPattern` - which
        # spells `TMP-` without a team and matches every team's - is
        # deliberately NOT substituted: one pattern, and a cross-team id
        # becomes a FOREIGN_TEAM_REF finding rather than an unreadable
        # cell.
        ("TMP-18-", ns.prefix),
        # Longest filename first; see the docstring.
        ("team18_queue_validation_menu.gs",
         f"{spec.key}_queue_validation_menu.gs"),
        ("team18_queue_validation.gs", f"{spec.key}_queue_validation.gs"),
        ("team18_queue_validation", f"{spec.key}_queue_validation"),
        ("team18_queue_request.gs", f"{spec.key}_queue_request.gs"),
        ("team18_checkpoint_config.gs", f"{spec.key}_checkpoint_config.gs"),
        ("team18_queue_publish.gs", f"{spec.key}_queue_publish.gs"),
        # A STAFF NAME that the Team 18 source leaks in its own header
        # ("<lead> types a task onto the Central Task Queue tab").
        # CLAUDE.md line 24 forbids committing staff names, and leaving
        # it would put Team 18's lead in another team's file - which is
        # exactly the defect `generate_dm_apps_script.py` still has,
        # because its table stops at `Team 18` and never reaches this.
        # The left side has to spell the name, because that is the
        # string being removed. The right side is a ROLE WORD and not
        # this team's lead's name, for the same CLAUDE.md reason.
        ("Utharsika", "The queue owner"),
        ("Team 18 members", f"{spec.label} members"),
        ("Team 18 —", f"{spec.label} —"),
        ("Team 18 -", f"{spec.label} -"),
        ("Team 18", spec.label),
        ("TEAM18_QUEUE", spec.bot),
    )


HEADER = """/**
 * GENERATED FILE - DO NOT EDIT.
 *
 * Derived from 09_Documentation/{source} by
 * automation/generate_team_apps_script.py --team {key}.
 *
 * The Team 18 file is the one place these rules live;
 * 06_QA/tests/test_queue_rules_gs_parity.py polices it against
 * collector.queue_rules. A hand-edit here would give {label}
 * different rules from Team 18 without anything failing, so
 * 06_QA/tests/test_team_apps_script.py regenerates this file and
 * compares.
 *
 * To change a rule: change it in Python first, then
 * 09_Documentation/{source}, then run this generator.
 *
 * NOT DEPLOYED. Pasting this into {label}'s workbook is a human act and
 * installing a trigger is a separate one.
 *
 * {request_path}
 */

"""

CONFIG_HEADER = '''/**
 * {label} checkpoint configuration - GENERATED FILE, DO NOT EDIT.
 *
 * Written by automation/generate_team_apps_script.py --team {key} from
 * config/{key}_pilot.json, which is the one place these values are
 * decided. 06_QA/tests/test_team_apps_script.py fails if this file and
 * that JSON disagree, so editing this by hand breaks the build instead
 * of quietly giving the spreadsheet a different {cutoff} from the one
 * Python uses.
 *
 * This is a FUNCTION and not a set of `var`s because Apps Script hoists
 * function declarations across every file in a project before it runs
 * any top-level statement, while the order the `var`s run in depends on
 * the file order in the editor.
 *
 * The accessor is named {fn} and not
 * TEAM18_CHECKPOINT_CONFIG_ so that a file pasted into the wrong
 * project fails loudly instead of resolving to another team's settings.
 *
 * `sourceRefPrefix` is ABSENT on purpose. Digital Marketing's config
 * carries one because DM-QUEUE- is registered in
 * collector.publish_profile; {queue_ref} is NOT, so stating it
 * as configuration would assert an approval that does not exist. No
 * .gs code reads the field - the ported files read taskIdPrefix and
 * taskIdIssuing and nothing else.
 */

/** The approved checkpoint settings. */
function {fn}() {{
  return {{
    // the PH allocation team this workbook belongs to
    teamId: {team_id},
    teamKey: "{key}",
    // the Task ID namespace, from config/{key}_pilot.json ->
    // task_id_prefix. TMP-18-nnnn is Team 18's; the two differ in the
    // team token, which is the one segment that identifies a queue.
    taskIdPrefix: "{task_prefix}",
    // {issuing_note}
    taskIdIssuing: "{task_issuing}",
    // IANA zone
    tz: "{tz}",
    // the assignment checkpoint, {cutoff}. INHERITED FROM TEAM 18 AND
    // NOT INDEPENDENTLY VERIFIED: no arrival-time study was done for
    // this team. See config/{key}_pilot.json -> _checkpoint_verification.
    cutoffHour: {cutoff_h},
    cutoffMin: {cutoff_m},
    // the EOD deadline, {eod} (MD-064, a company-wide rule, so it
    // transfers to this team on its own authority)
    eodHour: {eod_h},
    eodMin: {eod_m},
    // how far back a task-history read reaches
    taskHistoryLookbackDays: {lookback}
  }};
}}
'''

#: The project manifest, matching the LIVE Team 18 project's own, read
#: from it on 2026-11-30 (`appsscript.json`, 120 bytes).
#:
#: Why it is generated rather than left to Apps Script. A new project gets
#: its `timeZone` from the creating user's locale, and the Team 18
#: WORKBOOK was measured at `America/Los_Angeles` on 2026-11-16 - so the
#: default is known to be wrong here, and a wrong project zone makes a
#: trigger fire at the wrong hour and `new Date()` read a different day.
#: The queue files themselves pass an explicit zone to
#: `Utilities.formatDate` (`prqTz_`), so they are safe either way; this
#: closes the gap for everything that is not them.
#:
#: `oauthScopes` is deliberately ABSENT, exactly as in the live project.
#: Apps Script then infers the narrowest set from the code actually
#: present - Spreadsheet and Ui - and declaring a list by hand could only
#: widen it. Nothing ported here calls `UrlFetchApp`, so no
#: external_request scope arises; see NOT_PORTED.
MANIFEST = '''{{
  "timeZone": "{tz}",
  "dependencies": {{
  }},
  "exceptionLogging": "STACKDRIVER",
  "runtimeVersion": "V8"
}}
'''


def render_manifest(spec: TeamSpec) -> str:
    """The team's `appsscript.json`, with its own configured zone."""
    cfg = checkpoints.settings(team=spec.key, reload=True)
    return MANIFEST.format(tz=cfg.timezone_name)


#: Why the config spells out `taskIdIssuing`. MANUAL_ONLY must read as a
#: statement that no pass will ever fill the cell, not as a promise that
#: one will arrive later.
_ISSUING_NOTES = {
    "AUTOMATIC": "AUTOMATIC: issue_task_ids.py fills an empty Task ID cell",
    "MANUAL_ONLY": ("MANUAL_ONLY: every Task ID here is typed by a human "
                    "and no pass writes one"),
}


def render_config(spec: TeamSpec) -> str:
    """The team's `checkpoint_config.gs`, from its own pilot JSON."""
    cfg = checkpoints.settings(team=spec.key, reload=True)
    ns = tin.namespace(spec.key, reload=True)
    if ns.issuing not in _ISSUING_NOTES:
        raise ValueError(
            f"{spec.key}: unknown taskIdIssuing {ns.issuing!r}; add a "
            f"comment for it to _ISSUING_NOTES rather than emitting a "
            f"config field the lead cannot interpret")
    return CONFIG_HEADER.format(
        label=spec.label,
        key=spec.key,
        fn=spec.config_fn,
        team_id=spec.team_id,
        queue_ref=spec.queue_ref_prefix,
        task_prefix=ns.prefix,
        task_issuing=ns.issuing,
        issuing_note=_ISSUING_NOTES[ns.issuing],
        tz=cfg.timezone_name,
        cutoff=cfg.assignment_cutoff_hhmm,
        cutoff_h=cfg.assignment_cutoff.hour,
        cutoff_m=cfg.assignment_cutoff.minute,
        eod=cfg.eod_deadline_hhmm,
        eod_h=cfg.eod_deadline.hour,
        eod_m=cfg.eod_deadline.minute,
        lookback=cfg.task_history_lookback_days,
    )


def request_path_note(spec: TeamSpec) -> str:
    """What the request path can really do for this team, computed NOW.

    This paragraph used to be a frozen sentence asserting that
    `publish_profile` had no entry for the team and that
    `publishers.entries` was empty. Both stopped being true when teams
    19, 22 and 23 were given profiles and publishers, and nothing made
    the claim fail - a generated file went on telling its reader that
    publishing could not work for a team where it could. The same stale
    belief reached the live sheet as the Publisher dropdown's help text
    ("No human publisher is approved for this team"), which is why Team
    23's queue owner had no name to pick.

    So the sentence is derived from the configuration instead of
    describing it. It still never claims anybody is APPROVED: the
    committed file approves nobody, and only the overlay on the
    operator's own PC can change that.
    """
    import textwrap
    from collector import publish_profile as pp

    try:
        prof = pp.get_profile(spec.key)
    except Exception:                                   # unknown team
        prof = None
    try:
        entries = json.loads(
            (ROOT / "config" / f"{spec.key}_pilot.json")
            .read_text(encoding="utf-8"))["publishers"]["entries"]
    except (OSError, ValueError, KeyError):
        entries = []

    if prof is None:
        text = (f"The request path is NOT live: collector.publish_profile "
                f"has no entry for {spec.key}, so publish_request_worker.py "
                f"cannot process a row this appends.")
    elif not entries:
        text = (f"The request path is NOT live: config/{spec.key}_pilot.json "
                f"-> publishers.entries is empty, so no queue row can reach "
                f"the database.")
    else:
        #: A COUNT, never the labels: they are staff names, and CLAUDE.md
        #: forbids committing those. test_no_staff_name_survives_into_a_
        #: generated_file caught exactly that when this said who.
        n = len(entries)
        text = (f"collector.publish_profile has an entry for {spec.key}, and "
                f"config/{spec.key}_pilot.json carries {n} publisher "
                f"{'entry' if n == 1 else 'entries'}. The committed "
                f"file approves NOBODY; a standing approval lives only in "
                f"~/.eod_secrets/{prof.overlay_name} on the PC it was given "
                f"on, and publish_request_worker.py re-checks that same "
                f"approval before anything reaches the database.")
    return "\n * ".join(textwrap.wrap(text, 68))


def render_ported(spec: TeamSpec, stem: str) -> str:
    """One Team 18 file with this team's substitutions applied."""
    source = DOCS / f"team18_{stem}.gs"
    if not source.is_file():
        raise FileNotFoundError(f"source not found: {source}")
    body = source.read_text(encoding="utf-8")
    for old, new in substitutions(spec):
        body = body.replace(old, new)
    return HEADER.format(source=source.name, key=spec.key,
                         label=spec.label,
                         request_path=request_path_note(spec)) + body


def expected(keys: tuple[str, ...] | None = None) -> dict[Path, str]:
    """Every file this generator owns, for the named teams."""
    out: dict[Path, str] = {}
    for key in (keys or tuple(TEAMS)):
        spec = TEAMS[key]
        out[DOCS / f"{key}_appsscript.json"] = render_manifest(spec)
        out[DOCS / f"{key}_checkpoint_config.gs"] = render_config(spec)
        for stem in PORTED:
            out[DOCS / f"{key}_{stem}.gs"] = render_ported(spec, stem)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--team", action="append", choices=sorted(TEAMS),
                    help="limit to this team; repeatable (default: all)")
    ap.add_argument("--write", action="store_true",
                    help="write the files (otherwise check only)")
    args = ap.parse_args()

    keys = tuple(args.team) if args.team else tuple(TEAMS)
    want = expected(keys)

    stale = []
    for path, text in want.items():
        current = path.read_text(encoding="utf-8") if path.is_file() else None
        if current != text:
            stale.append(path)
        if args.write:
            path.write_text(text, encoding="utf-8")

    for path, text in want.items():
        funcs = len(re.findall(r"^function ", text, re.M))
        mark = "written" if args.write else (
            "STALE" if path in stale else "up to date")
        print(f"  {path.name:<38} {len(text):>6} bytes  "
              f"{funcs:>3} functions  {mark}")

    print("")
    print("not ported, deliberately:")
    for stem, why in NOT_PORTED.items():
        print(f"  team18_{stem}.gs")
        print(f"      {why}")

    if args.write:
        print("")
        print("Generated. NOTHING IS DEPLOYED: pasting these into a "
              "workbook's Apps Script project is a human act, and "
              "installing a trigger is a separate one. Each file's own "
              "header states what the request path can do for that team, "
              "derived from its profile and pilot JSON rather than "
              "asserted here, because that assertion went stale once "
              "these teams were given publishers.")
        return 0
    if stale:
        print("")
        print(f"OUT OF DATE: {len(stale)} file(s) do not match the "
              f"generator - run with --write")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
