/**
 * GENERATED FILE - DO NOT EDIT.
 *
 * Derived from 09_Documentation/team18_queue_validation_menu.gs by
 * automation/generate_team_apps_script.py --team team20.
 *
 * The Team 18 file is the one place these rules live;
 * 06_QA/tests/test_queue_rules_gs_parity.py polices it against
 * collector.queue_rules. A hand-edit here would give Team 20
 * different rules from Team 18 without anything failing, so
 * 06_QA/tests/test_team_apps_script.py regenerates this file and
 * compares.
 *
 * To change a rule: change it in Python first, then
 * 09_Documentation/team18_queue_validation_menu.gs, then run this generator.
 *
 * NOT DEPLOYED. Pasting this into Team 20's workbook is a human act and
 * installing a trigger is a separate one.
 *
 * collector.publish_profile has an entry for team20, and
 * config/team20_pilot.json carries 1 publisher entry. The committed
 * file approves NOBODY; a standing approval lives only in
 * ~/.eod_secrets/team20_publishers.json on the PC it was given on, and
 * publish_request_worker.py re-checks that same approval before
 * anything reaches the database.
 */

/**
 * Yarl PH - Team 20 Central Task Queue
 * The two simple triggers for `team20_queue_validation.gs`.
 *
 * WHY THIS IS A SEPARATE FILE
 * ---------------------------
 * Apps Script has one namespace per script project, however many files are
 * in it. Two functions with the same name do not conflict loudly: the last
 * one loaded silently replaces the first. So if the project's Code.gs
 * already has an `onOpen` or an `onEdit`, adding this file would either
 * break that one or be broken by it, and nothing would say so - the menu
 * would simply not appear, or the existing script would stop running.
 *
 * Keeping them here, apart from the validator itself, makes that a choice
 * somebody makes on purpose:
 *
 *   * The project has NO `onOpen` and NO `onEdit`
 *     -> add this file as it is. Both triggers are installed.
 *
 *   * The project ALREADY has `onOpen` and/or `onEdit`
 *     -> do NOT add this file. Instead add one line inside the existing
 *        function(s), which leaves everything they already do intact:
 *
 *          function onOpen() {
 *            ...whatever is already here...
 *            qvAddMenu(SpreadsheetApp.getUi());     // <- add this
 *          }
 *
 *          function onEdit(e) {
 *            ...whatever is already here...
 *            qvOnEdit(e);                            // <- add this
 *          }
 *
 * To find out which case you are in: Extensions -> Apps Script, then look
 * at every file in the left-hand list for the words `function onOpen` and
 * `function onEdit`. Checking takes a minute and is the whole safeguard.
 *
 * THE onEdit TRIGGER IS OPTIONAL
 * ------------------------------
 * The menu is the validation; `onEdit` only keeps the colours honest while
 * a lead types. If it is not wanted, delete the `onEdit` function below
 * and keep `onOpen`. Nothing else depends on it.
 */

/** Add the Task Queue menu when the spreadsheet is opened. */
function onOpen() {
  qvAddMenu(SpreadsheetApp.getUi());
}

/**
 * Re-mark a queue row as it is edited.
 *
 * A simple trigger, so it runs as the editing user with no authorisation
 * prompt, and it is deliberately quiet: it colours cells and writes notes
 * and shows nothing. `qvOnEdit` swallows its own errors, because a simple
 * trigger that throws puts a red bar in front of somebody who was only
 * typing.
 */
function onEdit(e) {
  qvOnEdit(e);
}
