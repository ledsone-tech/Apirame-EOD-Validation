/**
 * Team 19 checkpoint configuration - GENERATED FILE, DO NOT EDIT.
 *
 * Written by automation/generate_team_apps_script.py --team team19 from
 * config/team19_pilot.json, which is the one place these values are
 * decided. 06_QA/tests/test_team_apps_script.py fails if this file and
 * that JSON disagree, so editing this by hand breaks the build instead
 * of quietly giving the spreadsheet a different 09:00 from the one
 * Python uses.
 *
 * This is a FUNCTION and not a set of `var`s because Apps Script hoists
 * function declarations across every file in a project before it runs
 * any top-level statement, while the order the `var`s run in depends on
 * the file order in the editor.
 *
 * The accessor is named TEAM19_CHECKPOINT_CONFIG_ and not
 * TEAM18_CHECKPOINT_CONFIG_ so that a file pasted into the wrong
 * project fails loudly instead of resolving to another team's settings.
 *
 * `sourceRefPrefix` is ABSENT on purpose. Digital Marketing's config
 * carries one because DM-QUEUE- is registered in
 * collector.publish_profile; TEAM19-QUEUE- is NOT, so stating it
 * as configuration would assert an approval that does not exist. No
 * .gs code reads the field - the ported files read taskIdPrefix and
 * taskIdIssuing and nothing else.
 */

/** The approved checkpoint settings. */
function TEAM19_CHECKPOINT_CONFIG_() {
  return {
    // the PH allocation team this workbook belongs to
    teamId: 19,
    teamKey: "team19",
    // the Task ID namespace, from config/team19_pilot.json ->
    // task_id_prefix. TMP-18-nnnn is Team 18's; the two differ in the
    // team token, which is the one segment that identifies a queue.
    taskIdPrefix: "TMP-19-",
    // MANUAL_ONLY: every Task ID here is typed by a human and no pass writes one
    taskIdIssuing: "MANUAL_ONLY",
    // IANA zone
    tz: "Asia/Colombo",
    // the assignment checkpoint, 09:00. INHERITED FROM TEAM 18 AND
    // NOT INDEPENDENTLY VERIFIED: no arrival-time study was done for
    // this team. See config/team19_pilot.json -> _checkpoint_verification.
    cutoffHour: 9,
    cutoffMin: 0,
    // the EOD deadline, 15:00 (MD-064, a company-wide rule, so it
    // transfers to this team on its own authority)
    eodHour: 15,
    eodMin: 0,
    // how far back a task-history read reaches
    taskHistoryLookbackDays: 30
  };
}
