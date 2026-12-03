/**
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
function DM_CHECKPOINT_CONFIG_() {
  return {
    // Digital Marketing is a DEPARTMENT, not a PH allocation team
    teamId: null,
    teamKey: "dm",
    // the Task ID namespace, from config/dm_pilot.json ->
    // task_id_prefix, approved and recorded in CONTRACT.md 1.7.
    // TMP-18-nnnn is Team 18's; the two differ in the team token, which
    // is the one segment that identifies a queue, and `source_ref`
    // carries the DM-QUEUE- prefix so they can never collide in
    // person_board_post.
    taskIdPrefix: "TMP-DM-",
    // MANUAL_ONLY: every DM Task ID is typed by a human and no pass
    // writes one. The validator says so rather than promising that an
    // id will be issued later, which on this queue it never will be.
    taskIdIssuing: "MANUAL_ONLY",
    sourceRefPrefix: "DM-QUEUE-",
    // IANA zone
    tz: "Asia/Colombo",
    // the assignment checkpoint, 06:00 (APPROVED by the project owner
    // 2026-11-23; see config/dm_pilot.json)
    cutoffHour: 6,
    cutoffMin: 0,
    // the EOD deadline, 15:00 (MD-064, a company-wide rule)
    eodHour: 15,
    eodMin: 0,
    // how far back a task-history read reaches
    taskHistoryLookbackDays: 30
  };
}
