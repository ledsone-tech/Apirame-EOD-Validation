/**
 * Team 18 checkpoint configuration - GENERATED FILE, DO NOT EDIT.
 *
 * Written by automation/generate_gs_checkpoint_config.py from
 * config/team18_pilot.json, which is the one place these values are
 * decided. 06_QA/tests/test_gs_checkpoint_config.py fails if this file and
 * that JSON disagree, so editing this by hand breaks the build instead of
 * quietly giving the spreadsheet a different 09:00 from the one Python
 * uses.
 *
 * To change a checkpoint time, a zone or the history window:
 *   1. edit config/team18_pilot.json
 *   2. python automation/generate_gs_checkpoint_config.py --write
 *   3. python -m pytest 06_QA/tests -q
 *   4. paste this file into the Apps Script project (one human act, see
 *      09_Documentation/TEAM18_CHECKPOINT_CONFIG.md)
 *
 * This is a FUNCTION and not a set of `var`s because Apps Script hoists
 * function declarations across every file in a project before it runs any
 * top-level statement, while the order the `var`s run in depends on the
 * file order in the editor. `var TZ = TEAM18_CHECKPOINT_CONFIG_().tz` is
 * therefore safe; `var TZ = CFG_TZ` would not be.
 */

/** The approved checkpoint settings. */
function TEAM18_CHECKPOINT_CONFIG_() {
  return {
    // PH team this workbook belongs to
    teamId: 18,
    // the Task ID namespace; CONTRACT.md 1.7
    taskIdPrefix: "TMP-18-",
    // AUTOMATIC: issue_task_ids.py fills an empty Task ID cell
    taskIdIssuing: "AUTOMATIC",
    // IANA zone; team18_sheet_setup.gs sets the spreadsheet to it
    tz: "Asia/Colombo",
    // the assignment checkpoint, 09:00
    cutoffHour: 9,
    cutoffMin: 0,
    // the EOD deadline, 15:00
    eodHour: 15,
    eodMin: 0,
    // how far back a task-history read reaches
    taskHistoryLookbackDays: 30
  };
}
