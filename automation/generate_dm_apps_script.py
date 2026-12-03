"""Derive the Digital Marketing Apps Script from the Team 18 Apps Script.

    python automation/generate_dm_apps_script.py            # check only
    python automation/generate_dm_apps_script.py --write     # emit the files

Why DERIVE and not copy
-----------------------
The Team 18 queue validator is 45 KB of rules that
`06_QA/tests/test_queue_rules_gs_parity.py` already polices against
`collector.queue_rules`. A hand-written DM copy would be a second place
for those rules to live, and the parity test would police only one of
them. So the DM files are GENERATED from the Team 18 files by a declared
substitution table, and `--check` fails if what is on disk is not what
this script would produce. Editing a DM `.gs` by hand breaks the build
instead of quietly giving the two teams different rules.

What is ported, and what is deliberately not
--------------------------------------------
Ported, because these are the LEAD'S USER INTERFACE and hold no
credential:

* `queue_validation`  - the `Task Queue` menu, row validation, the
  highlight/notes decoration. Writes cell backgrounds and notes, never a
  cell value, and only in the twelve mandatory columns.
* `queue_request`     - "Publish Selected Task" as a REQUEST. Appends one
  row to `Publish Requests`. A click is a request, not a publication.
* `queue_validation_menu` - `onOpen` / `onEdit`.
* `checkpoint_config` - generated separately from `config/dm_pilot.json`,
  not substituted from Team 18's, because the VALUES differ.

**Not ported, with the evidence for each:**

* `team18_queue_publish.gs` - its own header says the HTTPS API it calls
  "is not deployed and should not be": the only database credential
  available is write-capable on every table, including the one storing
  publisher authorisation, so putting it behind a public URL would let
  anyone with the token approve themselves. The request/worker split
  above exists precisely to replace it.
* `team18_0900_checkpoint.gs` and `team18_1500_eod.gs` - an Apps Script
  implementation of the two checkpoints. The LIVE Team 18 path is the
  Python engine on Windows Task Scheduler, and porting these to DM would
  create a second scheduled run of the same checkpoint against the same
  run key. Phase 7 forbids exactly that.
* `team18_sheet_setup.gs` - creates named ranges and protected ranges.
  The live Team 18 workbook has **0 named ranges, 0 protected ranges and
  0 developer metadata**, so this has never been run there; and
  `automation/sync_dm_workbook.py` already does the equivalent for DM
  from Python, where it is testable.

The substitutions are mechanical and few
----------------------------------------
The Team 18 queue files are almost team-agnostic already: they use
`SpreadsheetApp.getActive()`, so they bind to whichever workbook they are
installed in, and hold no spreadsheet id. Only the config accessor's
name, the task-id namespace and a handful of captions differ.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "09_Documentation"
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import checkpoints                      # noqa: E402
from collector import dm_queue as dq                   # noqa: E402
from collector import task_id_namespace as tin         # noqa: E402
from collector import team_profile as tp               # noqa: E402

#: `team18_<stem>.gs` -> `dm_<stem>.gs`. Config is generated, not derived.
PORTED = ("queue_validation", "queue_validation_menu")

#: DM-ORIGINAL, not ported: there is no `team18_queue_request.gs` and
#: there never has been. Team 18 publishes from Python; the DM lead asked
#: to request a publish from the sheet, so `dm_queue_request.gs` was
#: written for DM alone. Naming it in `PORTED` made the generator raise
#: FileNotFoundError on every run from commit 7535f17 onward, which is
#: how `dm_queue_validation.gs` drifted unnoticed for as long as it did.
#:
#: It is still policed - `test_the_unported_files_are_named_with_a_reason`
#: and the brace/function checks run against it - just not regenerated.
DM_ORIGINAL = ("queue_request",)

#: Files deliberately left behind, and why. Printed by `--check` so the
#: decision is visible rather than implied by absence.
NOT_PORTED = {
    "queue_publish": "its own header says the HTTPS API it calls is not "
                     "deployed and should not be; the request/worker "
                     "split replaces it",
    "0900_checkpoint": "the live checkpoint is the Python engine; a "
                       "second scheduled run would double-spend the run "
                       "key",
    "1500_eod": "the live checkpoint is the Python engine; a second "
                "scheduled run would double-spend the run key",
    "sheet_setup": "never run on the live Team 18 workbook (0 named "
                   "ranges, 0 protected ranges); sync_dm_workbook.py "
                   "does the equivalent from Python",
}

#: The mechanical substitutions, longest first so a shorter key cannot
#: eat a longer one's prefix.
SUBSTITUTIONS: tuple[tuple[str, str], ...] = (
    ("TEAM18_CHECKPOINT_CONFIG_", "DM_CHECKPOINT_CONFIG_"),
    # The idempotency key. A comment naming TEAM18-QUEUE- in the DM file
    # would send a reader looking for the wrong `source_ref` in
    # person_board_post - and the two prefixes existing separately is the
    # whole reason a DM task and a Team 18 task cannot collide there.
    ("TEAM18-QUEUE-", "DM-QUEUE-"),
    # The Task ID namespace. Only the TEAM TOKEN differs, so
    # `QV_RULES.taskIdPattern` - which spells `TMP-` without a team and
    # matches both - is deliberately NOT substituted: one pattern, and a
    # mismatch becomes a FOREIGN_TEAM_REF finding rather than an
    # unreadable cell. The pair below must stay equal to the two approved
    # namespaces; `test_task_id_namespace.py` fails if it drifts.
    ("TMP-18-", "TMP-DM-"),
    # Longest filename first: `..._validation_menu.gs` would otherwise
    # never match, because `..._validation` is a prefix of it and the
    # bare form below would eat it.
    ("team18_queue_validation_menu.gs", "dm_queue_validation_menu.gs"),
    ("team18_queue_validation.gs", "dm_queue_validation.gs"),
    ("team18_queue_validation", "dm_queue_validation"),
    ("team18_queue_request.gs", "dm_queue_request.gs"),
    ("team18_checkpoint_config.gs", "dm_checkpoint_config.gs"),
    ("team18_queue_publish.gs", "dm_queue_publish.gs"),
    ("Team 18 members", "Digital Marketing members"),
    ("Team 18 —", "Digital Marketing —"),
    ("Team 18 -", "Digital Marketing -"),
    ("Team 18", "Digital Marketing"),
    ("TEAM18_QUEUE", "DM_QUEUE"),
)

HEADER = """/**
 * GENERATED FILE - DO NOT EDIT.
 *
 * Derived from 09_Documentation/{source} by
 * automation/generate_dm_apps_script.py.
 *
 * The Team 18 file is the one place these rules live;
 * 06_QA/tests/test_queue_rules_gs_parity.py polices it against
 * collector.queue_rules. A hand-edit here would give Digital Marketing
 * different rules from Utharsika without anything failing, so
 * 06_QA/tests/test_dm_apps_script.py regenerates this file and compares.
 *
 * To change a rule: change it in Python first, then
 * 09_Documentation/{source}, then run this generator.
 */

"""

CONFIG_HEADER = '''/**
 * Digital Marketing checkpoint configuration - GENERATED FILE, DO NOT EDIT.
 *
 * Written by automation/generate_dm_apps_script.py from
 * config/dm_pilot.json, which is the one place these values are decided.
 * Editing this by hand breaks the build instead of quietly giving the
 * spreadsheet a different 09:00 from the one Python uses.
 *
 * This is a FUNCTION and not a set of `var`s because Apps Script hoists
 * function declarations across every file in a project before it runs
 * any top-level statement, while the order the `var`s run in depends on
 * the file order in the editor.
 *
 * Digital Marketing has NO PH team id: ph_dashboard.ph_allocation_team
 * holds five teams and none of them is this department, so `teamId` is
 * null rather than invented. `teamKey` is what identifies the team here.
 */

/** The approved checkpoint settings. */
function DM_CHECKPOINT_CONFIG_() {{
  return {{
    // Digital Marketing is a DEPARTMENT, not a PH allocation team
    teamId: null,
    teamKey: "dm",
    // the Task ID namespace, from config/dm_pilot.json ->
    // task_id_prefix, approved and recorded in CONTRACT.md 1.7.
    // TMP-18-nnnn is Team 18's; the two differ in the team token, which
    // is the one segment that identifies a queue, and `source_ref`
    // carries the DM-QUEUE- prefix so they can never collide in
    // person_board_post.
    taskIdPrefix: "{task_prefix}",
    // MANUAL_ONLY: every DM Task ID is typed by a human and no pass
    // writes one. The validator says so rather than promising that an
    // id will be issued later, which on this queue it never will be.
    taskIdIssuing: "{task_issuing}",
    sourceRefPrefix: "{ref_prefix}",
    // IANA zone
    tz: "{tz}",
    // the assignment checkpoint, {cutoff} (APPROVED by the project owner
    // 2026-11-23; see config/dm_pilot.json)
    cutoffHour: {cutoff_h},
    cutoffMin: {cutoff_m},
    // the EOD deadline, {eod} (MD-064, a company-wide rule)
    eodHour: {eod_h},
    eodMin: {eod_m},
    // how far back a task-history read reaches
    taskHistoryLookbackDays: {lookback}
  }};
}}
'''


def render_config() -> str:
    profile = tp.get_profile("dm")
    cfg = checkpoints.settings(team="dm", reload=True)
    ns = tin.namespace("dm", reload=True)
    return CONFIG_HEADER.format(
        task_prefix=ns.prefix,
        task_issuing=ns.issuing,
        ref_prefix=dq.QUEUE_REF_PREFIX,
        tz=cfg.timezone_name,
        cutoff=cfg.assignment_cutoff_hhmm,
        cutoff_h=cfg.assignment_cutoff.hour,
        cutoff_m=cfg.assignment_cutoff.minute,
        eod=cfg.eod_deadline_hhmm,
        eod_h=cfg.eod_deadline.hour,
        eod_m=cfg.eod_deadline.minute,
        lookback=cfg.task_history_lookback_days,
    )


#: What DM adds to a ported file, as an explicit appendix.
#:
#: A substitution table can only REPLACE text; it cannot add a menu item
#: or a function. These were therefore hand-written into the generated
#: file, which the header forbids and which no check could catch while
#: the generator was crashing. Declaring them here means a regeneration
#: reproduces them and the REST of the file is policed against Team 18
#: again - the whole point of deriving rather than copying.
#:
#: Each entry is (anchor, addition). The addition is inserted directly
#: after the anchor, and a missing anchor is an error rather than a
#: silent skip.
#: The DM menu, verbatim. It adds the three publish-request items only
#: when `qvPublishClientPresent_()` reports that `dm_queue_request.gs` is
#: in the project, so a half-installed script shows no menu item that
#: would call a function it does not have.
DM_MENU = "function qvAddMenu(ui) {\n  var target = ui || SpreadsheetApp.getUi();\n  var menu = target.createMenu('Task Queue')\n    .addItem('Validate Selected Task', 'qvValidateSelected')\n    .addItem('Validate All Pending Tasks', 'qvValidateAllPending');\n\n  // The publishing client is a separate file. Add its three items only when\n  // that file is actually in the project - see qvPublishClientPresent_.\n  if (qvPublishClientPresent_()) {\n    menu.addSeparator()\n      .addItem('Test API Connection', 'prqWorkerCheck')\n      .addItem('Check Selected Task (no publish)', 'prqCheckSelected')\n      .addSeparator()\n      .addItem('Publish Selected Task', 'prqRequestSelected');\n  }\n\n  menu.addSeparator()\n    .addItem('Clear Validation Highlights', 'qvClearHighlights')\n    .addSeparator()\n    .addItem('About this validation', 'qvAbout')\n    .addToUi();\n}\n"

#: The two functions that menu needs. `qvPublishClientPresent_` asks
#: whether the request path is loaded; `qvCheckMenuWiring` probes every
#: menu target by a DIRECT `typeof`, because under V8 a top-level
#: function is not necessarily a property of the global object and a
#: dynamic lookup can report a healthy function as missing.
DM_PUBLISH_HELPERS = '\n/**\n * Is dm_queue_publish.gs in this script project?\n *\n * WHY THIS GUARD EXISTS\n * An `addItem` target is only a STRING. Apps Script does not resolve it when\n * the menu is built, so a name that matches nothing looks perfectly healthy\n * until somebody clicks it and gets "Script function ... could not be found".\n *\n * That is not hypothetical: the menu this replaces offered\n * `Publish Selected Task` wired to `publishSelectedTask`, a function that is\n * defined in no file of this project. Every click of it failed.\n *\n * So the three publishing items are offered only when the functions behind\n * them exist. With the publish file absent the menu quietly falls back to the\n * four validation items, which all work, instead of showing three that cannot.\n *\n * `typeof` on an undeclared identifier is the one reference that does not\n * throw in JavaScript, which is what makes the check itself safe. Apps Script\n * shares one global scope across every file in a project, so a function\n * declared in dm_queue_publish.gs is visible here.\n */\nfunction qvPublishClientPresent_() {\n  return typeof prqWorkerCheck === \'function\' &&\n         typeof prqCheckSelected === \'function\' &&\n         typeof prqRequestSelected === \'function\';\n}\n\n/**\n * Wiring self-check. Run from the Apps Script editor; publishes NOTHING.\n *\n * Confirms that every menu target resolves to a real function, so the\n * dangling-reference failure above cannot return unnoticed. It calls none of\n * them - it only asks whether they exist.\n *\n * Deliberately NOT a menu item: the queue menu is specified as seven entries\n * and this is a developer tool, not an operator one.\n */\nfunction qvCheckMenuWiring() {\n  // Each target is probed by a DIRECT `typeof`, not by a dynamic lookup such as\n  // this[name] or globalThis[name]. Under the V8 runtime a top-level function\n  // declaration is not necessarily a property of the global object, so a dynamic\n  // lookup can report a perfectly healthy function as missing - a self-check that\n  // lies is worse than none.\n  var expected = [\n    [\'Validate Selected Task\', \'qvValidateSelected\', typeof qvValidateSelected],\n    [\'Validate All Pending Tasks\', \'qvValidateAllPending\', typeof qvValidateAllPending],\n    [\'Test API Connection\', \'prqWorkerCheck\', typeof prqWorkerCheck],\n    [\'Check Selected Task (no publish)\', \'prqCheckSelected\', typeof prqCheckSelected],\n    [\'Publish Selected Task\', \'prqRequestSelected\', typeof prqRequestSelected],\n    [\'Clear Validation Highlights\', \'qvClearHighlights\', typeof qvClearHighlights],\n    [\'About this validation\', \'qvAbout\', typeof qvAbout]\n  ];\n\n  var lines = [];\n  var missing = 0;\n  for (var i = 0; i < expected.length; i++) {\n    var present = (expected[i][2] === \'function\');\n    if (!present) { missing++; }\n    lines.push((present ? \'OK      \' : \'MISSING \') +\n               expected[i][0] + \'  ->  \' + expected[i][1] + \'()\');\n  }\n\n  var header = missing === 0\n    ? \'All 7 menu targets resolve.\'\n    : missing + \' of 7 menu targets do NOT exist. Those items would fail on click.\';\n\n  var detail =\n    header + \'\\n\\n\' + lines.join(\'\\n\') +\n    \'\\n\\npublishing client present : \' + qvPublishClientPresent_() +\n    \'\\n\\nIf the three prq* entries are MISSING, dm_queue_request.gs has \' +\n    \'not been added to this project. The menu hides those items until it is.\' +\n    \'\\n\\nThis check published nothing and called no menu action.\';\n\n  Logger.log(detail);\n  try {\n    SpreadsheetApp.getUi().alert(detail);\n  } catch (e) {\n    // No UI when run straight from the editor with no sheet bound; the log is\n    // the result in that case.\n  }\n  return detail;\n}\n'

#: What DM adds to a ported file, as explicit (find, replace) pairs.
#:
#: A substitution table can only replace text it already knows; it
#: cannot add a menu item or a function. These were therefore hand-
#: written into the generated file, which its own header forbids and
#: which no check could catch while the generator was crashing on a
#: source that does not exist. Declaring them here means a regeneration
#: REPRODUCES them, and the rest of the file is policed against Team 18
#: again - which is the whole point of deriving rather than copying.
#:
#: A `find` that is no longer present is an error, never a silent skip:
#: if Team 18's menu changes shape, this must be looked at.
DM_ADDITIONS: dict[str, tuple[tuple[str, str], ...]] = {
    "queue_validation": (
        # The menu addition that lived here is gone: Team 18's own
        # queue_validation now builds the publish-client menu itself,
        # so DM_MENU is already present verbatim in the ported body and
        # re-applying it would fail on an anchor that no longer exists.
        ("    .addToUi();\n}\n", "    .addToUi();\n}\n" + DM_PUBLISH_HELPERS),
    ),
}


def render_additions(stem: str, body: str) -> str:
    """Apply this stem's declared DM additions to a ported body."""
    for find, replace in DM_ADDITIONS.get(stem, ()):
        if find not in body:
            raise AssertionError(
                "%s: a DM addition no longer matches the Team 18 source. "
                "Look at what changed rather than deleting this: %r"
                % (stem, find[:70]))
        body = body.replace(find, replace, 1)
    return body


def render_ported(stem: str) -> str:
    source = DOCS / f"team18_{stem}.gs"
    if not source.is_file():
        raise FileNotFoundError(f"source not found: {source}")
    body = source.read_text(encoding="utf-8")
    for old, new in SUBSTITUTIONS:
        body = body.replace(old, new)
    body = render_additions(stem, body)
    return HEADER.format(source=source.name) + body


def expected() -> dict[Path, str]:
    out = {DOCS / "dm_checkpoint_config.gs": render_config()}
    for stem in PORTED:
        out[DOCS / f"dm_{stem}.gs"] = render_ported(stem)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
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
        print(f"  {path.name:<34} {len(text):>6} bytes  "
              f"{funcs:>3} functions  {mark}")

    print("")
    print("not ported, deliberately:")
    for stem, why in NOT_PORTED.items():
        print(f"  team18_{stem}.gs")
        print(f"      {why}")

    if args.write:
        print("")
        print("Generated. NOTHING IS DEPLOYED: pasting these into the "
              "DM workbook's Apps Script project is a human act, and "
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
