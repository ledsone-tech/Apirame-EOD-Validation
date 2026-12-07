"""Derive the eBay team's Apps Script from the Team 18 Apps Script.

    python automation/generate_ebay_apps_script.py            # check
    python automation/generate_ebay_apps_script.py --write    # emit them

WHY A THIRD GENERATOR
---------------------
`generate_team_apps_script.py` serves the PH allocation teams, whose
identity is a NUMBER: its `TeamSpec.team_id` is typed `int` and every
derived name is built from the token, giving `TEAM19_QUEUE` and
`TEAM19-QUEUE-`. eBay has no `ph_allocation_team` row at all - the same
shape as Digital Marketing - so the numeric generator would have to
branch on every field, and `TEAM{token}` would produce `TEAMEBAY_QUEUE`.
The repository already chose separate generators over that branch, and
`test_team_apps_script.py` asserts the DM files are not among the numeric
generator's outputs. This file keeps eBay out of both, so the approved DM
and PH-team outputs are untouched by anything done here.

WHY DERIVE AND NOT WRITE BY HAND
--------------------------------
The Team 18 validator is 48 KB of rules, and
`06_QA/tests/test_queue_rules_gs_parity.py` polices that ONE file against
`collector.queue_rules`, which imports its thresholds from
`collector.task_delivery` - the live engine config. A hand-written eBay
copy would be a fifth home for those rules and the parity test would
police none of it. `test_ebay_apps_script.py` regenerates these files and
compares, so a hand-edit breaks the build instead of quietly giving eBay
different rules from PH.

THE PRIORITY LADDER COMES ACROSS UNCHANGED, AND THAT IS THE POINT
-----------------------------------------------------------------
`QV_RULES.priorityValues` is the eight labels
`GoogleQueueReader.PRIORITY_MAP` can map - the four coloured bands and
`P0`-`P3`. The eBay WORKBOOK's `Priority` dropdown was copied from PH's
sheet, which offers `URGENT`, `TASK`, `NOTICE` and `INFO` instead of
`P0`-`P3`; `PRIORITY_MAP.get(label, "TASK")` cannot map any of those four,
so a task marked `URGENT` from that list publishes as an ordinary TASK.
The sheet is the side that is wrong, and this generator does not carry its
mistake: the validator it emits enforces the approved eight.

THE TASK ID NAMESPACE IS NOT APPROVED, AND THE CONFIG SAYS SO
-------------------------------------------------------------
`task_id_namespace.namespace("ebay")` refuses: *"task_id_prefix is
PROPOSED, not approved. Nothing issues, validates against or publishes
under an unapproved Task ID namespace."* So the generated config states
the declared prefix together with `taskIdApproved: false`, and the
accessor REFUSES to hand it out. Emitting the prefix as though it were
usable is exactly the drift `collector.task_id_namespace` was written to
stop; omitting it entirely would leave the lead's script unable to say
what is missing.

NOTHING HERE DEPLOYS ANYTHING
-----------------------------
This writes text into `09_Documentation/`. Pasting a file into a
workbook's bound Apps Script project is a human act, and installing a
trigger is a separate one.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "09_Documentation"
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import checkpoints                      # noqa: E402
from collector import publish_profile as pp            # noqa: E402
from collector import task_id_namespace as tin         # noqa: E402

TEAM_KEY = "ebay"

#: `team18_<stem>.gs` -> `ebay_<stem>.gs`. Config is generated, not derived,
#: because its values come from `config/ebay_pilot.json`.
PORTED = ("queue_validation", "queue_request", "queue_validation_menu")

#: Left behind, with the reason, printed by `--check` so the decision is
#: visible rather than implied by absence. The first three are the same
#: judgements DM and the PH teams made; the fourth is specific to eBay.
NOT_PORTED = {
    "queue_publish": "its own header says the HTTPS API it calls is not "
                     "deployed and should not be; the request/worker "
                     "split replaces it. It is also the only candidate "
                     "that reads a credential from Script Properties "
                     "(PH_PUBLISH_API_URL / PH_PUBLISH_API_TOKEN)",
    "0900_checkpoint": "the live checkpoint is the Python engine; a "
                       "second scheduled run would double-spend the run "
                       "key. It is also the only ported-candidate file "
                       "containing SpreadsheetApp.openById, which is how "
                       "a script reaches ANOTHER workbook",
    "1500_eod": "the live checkpoint is the Python engine; a second "
                "scheduled run would double-spend the run key. The eBay "
                "reporting cutoff is 17:55, not 15:00, so this file "
                "would also carry the wrong time",
    "sheet_setup": "the eBay workbook's ten tabs already exist and "
                   "carry an applied design; a setup script would be a "
                   "second opinion about their shape, and the one in the "
                   "eBay repo (automation/apply_queue_design.py) reads "
                   "the live PH properties instead of remembering them",
}

#: The mechanical substitutions, LONGEST FIRST so a shorter key cannot eat
#: a longer one's prefix. `team18_queue_validation` is a prefix of
#: `team18_queue_validation_menu`, so the bare form must come last.
SUBSTITUTIONS: tuple[tuple[str, str], ...] = (
    ("TEAM18_CHECKPOINT_CONFIG_", "EBAY_CHECKPOINT_CONFIG_"),
    # The idempotency key. A comment naming TEAM18-QUEUE- in the eBay file
    # would send a reader looking for the wrong `source_ref` in
    # person_board_post, and the prefixes existing separately is the whole
    # reason an eBay task and a PH task cannot collide there.
    ("TEAM18-QUEUE-", "EBAY-QUEUE-"),
    # The Task ID namespace. `QV_RULES.taskIdPattern` is deliberately NOT
    # substituted - it spells `TMP-(\d+)-` and is DEAD DATA in this file
    # (defined once, consumed nowhere; verified by grep across every .gs
    # on 2026-12-04), so eBay's word-shaped token cannot break a check
    # that does not run.
    ("TMP-18-", "TMP-EBAY-"),
    ("team18_queue_validation_menu.gs", "ebay_queue_validation_menu.gs"),
    ("team18_queue_validation.gs", "ebay_queue_validation.gs"),
    ("team18_queue_request.gs", "ebay_queue_request.gs"),
    ("team18_checkpoint_config.gs", "ebay_checkpoint_config.gs"),
    ("team18_queue_publish.gs", "ebay_queue_publish.gs"),
    ("team18_queue_validation", "ebay_queue_validation"),
    ("Team 18 members", "eBay Team members"),
    ("Team 18 —", "eBay Team —"),
    ("Team 18 -", "eBay Team -"),
    ("Team 18", "eBay Team"),
    ("TEAM18_QUEUE", "EBAY_QUEUE"),
    # The one staff name the Team 18 source leaks into its own header.
    # CLAUDE.md forbids committing staff names, and the eBay lead is a
    # different person: the caption becomes the ROLE.
    ("Utharsika", "the eBay team lead"),
)

HEADER = """/**
 * GENERATED FILE - DO NOT EDIT.
 *
 * Derived from 09_Documentation/{source} by
 * automation/generate_ebay_apps_script.py.
 *
 * The Team 18 file is the one place these rules live;
 * 06_QA/tests/test_queue_rules_gs_parity.py polices it against
 * collector.queue_rules, which imports its thresholds from
 * collector.task_delivery - the live engine config. A hand-edit here
 * would give the eBay team different rules from PH without anything
 * failing, so 06_QA/tests/test_ebay_apps_script.py regenerates this file
 * and compares.
 *
 * To change a rule: change it in Python first, then
 * 09_Documentation/{source}, then run this generator.
 */

"""

CONFIG_HEADER = '''/**
 * eBay team checkpoint configuration - GENERATED FILE, DO NOT EDIT.
 *
 * Written by automation/generate_ebay_apps_script.py from
 * config/ebay_pilot.json, which is the one place these values are
 * decided. Editing this by hand breaks the build instead of quietly
 * giving the spreadsheet a different cutoff from the one Python uses.
 *
 * This is a FUNCTION and not a set of `var`s because Apps Script hoists
 * function declarations across every file in a project before it runs any
 * top-level statement, while the order the `var`s run in depends on the
 * file order in the editor.
 *
 * The eBay team has NO PH team id: ph_dashboard.ph_allocation_team holds
 * no eBay row, so `teamId` is null rather than invented. `teamKey` is
 * what identifies the team here.
 *
 * THE TASK ID NAMESPACE. `{task_prefix}` is what
 * config/ebay_pilot.json declares, and its state there is {task_state}.
 * That state is carried into `taskIdApproved` below, and
 * EBAY_TASK_ID_PREFIX_() hands the prefix out only while it is true -
 * otherwise it throws and names which approval is missing, rather than
 * failing blankly. Nothing issues, validates against or publishes under
 * an unapproved Task ID namespace, so clearing approved_by or
 * approved_at in that file and regenerating withdraws the prefix from
 * this script too.
 */

/** The approved checkpoint settings. */
function EBAY_CHECKPOINT_CONFIG_() {{
  return {{
    // the eBay team is not a PH allocation team
    teamId: null,
    teamKey: "{team_key}",
    // DECLARED, not approved - see the header. Read it through
    // EBAY_TASK_ID_PREFIX_(), which refuses while this is false.
    taskIdPrefix: "{task_prefix}",
    taskIdApproved: {task_approved},
    taskIdState: "{task_state}",
    // MANUAL_ONLY: every eBay Task ID is typed by a human and no pass
    // writes one. The validator says so rather than promising that an id
    // will be issued later, which on this queue it never will be.
    taskIdIssuing: "{task_issuing}",
    sourceRefPrefix: "{ref_prefix}",
    ownerBot: "{bot}",
    // IANA zone
    tz: "{tz}",
    // the assignment baseline, {cutoff}. The immutable snapshot is frozen
    // ONCE at this time; an earlier freeze would relabel every task
    // assigned in between as a late addition (measured: 54 tasks at
    // 10:16 against 60 at 11:30).
    cutoffHour: {cutoff_h},
    cutoffMin: {cutoff_m},
    // the company EOD filing deadline, {eod} (MD-064, company-wide).
    // NOT the eBay reporting cutoff, which is 17:55 and belongs to the
    // Python reporting run, not to this script.
    eodHour: {eod_h},
    eodMin: {eod_m},
    // how far back a task-history read reaches
    taskHistoryLookbackDays: {lookback}
  }};
}}

/**
 * The Task ID prefix, or a refusal.
 *
 * Fail-closed on purpose, and the mirror of the Python property: a
 * prefix handed out while its namespace is PROPOSED is how an id gets
 * issued under a namespace nobody approved. There is no fallback,
 * because the only prefix available to fall back on is another team's.
 */
function EBAY_TASK_ID_PREFIX_() {{
  var cfg = EBAY_CHECKPOINT_CONFIG_();
  if (!cfg.taskIdApproved) {{
    throw new Error(
      'The eBay Task ID namespace ' + cfg.taskIdPrefix + ' is ' +
      cfg.taskIdState + ', not approved.\\n\\n' +
      'Nothing issues, validates against or publishes under an ' +
      'unapproved Task ID namespace.\\n\\n' +
      'Owed: written approval of the prefix and its issuing mode in ' +
      'config/ebay_pilot.json (approved_by / approved_at).');
  }}
  return cfg.taskIdPrefix;
}}
'''


def render_config() -> str:
    cfg = checkpoints.settings(team=TEAM_KEY, reload=True)
    ns = tin.declared_namespaces(reload=True)[TEAM_KEY]
    profile = pp.get_profile(TEAM_KEY)
    approved = ns.state == "APPROVED" or ns.state == "INHERITED"
    return CONFIG_HEADER.format(
        team_key=TEAM_KEY,
        task_prefix=ns.prefix,
        task_approved="true" if approved else "false",
        task_state=ns.state,
        task_issuing=ns.issuing,
        ref_prefix=profile.queue_ref_prefix,
        bot=profile.bot,
        tz=cfg.timezone_name,
        cutoff=cfg.assignment_cutoff_hhmm,
        cutoff_h=cfg.assignment_cutoff.hour,
        cutoff_m=cfg.assignment_cutoff.minute,
        eod=cfg.eod_deadline_hhmm,
        eod_h=cfg.eod_deadline.hour,
        eod_m=cfg.eod_deadline.minute,
        lookback=cfg.task_history_lookback_days,
    )


def render_ported(stem: str) -> str:
    source = DOCS / f"team18_{stem}.gs"
    if not source.is_file():
        raise FileNotFoundError(f"source not found: {source}")
    body = source.read_text(encoding="utf-8")
    for old, new in SUBSTITUTIONS:
        body = body.replace(old, new)
    return HEADER.format(source=source.name) + body


def render_manifest() -> str:
    """The bound project's `appsscript.json`.

    A bound Apps Script inherits the SPREADSHEET's timezone unless the
    manifest declares one, and the eBay workbook's own timezone is
    America/Los_Angeles while every approved cutoff is Asia/Colombo. The
    validator compares dates with a bare `new Date(y, m, d)`, so an
    undeclared timezone moves the comparison by half a day and a deadline
    judged late here reads on time there. Team 18's manifest declares
    `Asia/Colombo`; this one is generated from the same
    `checkpoints.settings().timezone_name` the config block uses, so the
    two can never disagree.

    `ebay_checkpoint_config.gs` setting `tz` is NOT a substitute: that
    value is read by the script's own helpers, not by the `Date`
    constructor the validator calls.
    """
    cfg = checkpoints.settings(team=TEAM_KEY, reload=True)
    return (
        "{\n"
        f'  "timeZone": "{cfg.timezone_name}",\n'
        '  "dependencies": {\n'
        '  },\n'
        '  "exceptionLogging": "STACKDRIVER",\n'
        '  "runtimeVersion": "V8"\n'
        "}\n"
    )


def expected() -> dict[Path, str]:
    out = {DOCS / "ebay_checkpoint_config.gs": render_config()}
    for stem in PORTED:
        out[DOCS / f"ebay_{stem}.gs"] = render_ported(stem)
    out[DOCS / "ebay_appsscript.json"] = render_manifest()
    return out


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write", action="store_true",
                    help="write the files (otherwise check only)")
    args = ap.parse_args()

    want = expected()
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
        print(f"  {path.name:<36} {len(text):>6} bytes  "
              f"{funcs:>3} functions  {mark}")

    print("")
    print("not ported, deliberately:")
    for stem, why in NOT_PORTED.items():
        print(f"  team18_{stem}.gs")
        print(f"      {why}")

    if args.write:
        print("")
        print("Generated. NOTHING IS DEPLOYED: pasting these into the eBay "
              "workbook's Apps Script project is a human act, and "
              "installing a trigger is a separate one.")
        return 0
    if stale:
        print("")
        print(f"OUT OF DATE: {len(stale)} file(s) do not match the "
              f"generator - run with --write")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
