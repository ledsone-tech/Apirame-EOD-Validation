/**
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
 * THE TASK ID NAMESPACE. `TMP-EBAY-` is what
 * config/ebay_pilot.json declares, and its state there is APPROVED.
 * That state is carried into `taskIdApproved` below, and
 * EBAY_TASK_ID_PREFIX_() hands the prefix out only while it is true -
 * otherwise it throws and names which approval is missing, rather than
 * failing blankly. Nothing issues, validates against or publishes under
 * an unapproved Task ID namespace, so clearing approved_by or
 * approved_at in that file and regenerating withdraws the prefix from
 * this script too.
 */

/** The approved checkpoint settings. */
function EBAY_CHECKPOINT_CONFIG_() {
  return {
    // the eBay team is not a PH allocation team
    teamId: null,
    teamKey: "ebay",
    // DECLARED, not approved - see the header. Read it through
    // EBAY_TASK_ID_PREFIX_(), which refuses while this is false.
    taskIdPrefix: "TMP-EBAY-",
    taskIdApproved: true,
    taskIdState: "APPROVED",
    // MANUAL_ONLY: every eBay Task ID is typed by a human and no pass
    // writes one. The validator says so rather than promising that an id
    // will be issued later, which on this queue it never will be.
    taskIdIssuing: "MANUAL_ONLY",
    sourceRefPrefix: "EBAY-QUEUE-",
    ownerBot: "EBAY_QUEUE",
    // IANA zone
    tz: "Asia/Colombo",
    // the assignment baseline, 11:30. The immutable snapshot is frozen
    // ONCE at this time; an earlier freeze would relabel every task
    // assigned in between as a late addition (measured: 54 tasks at
    // 10:16 against 60 at 11:30).
    cutoffHour: 11,
    cutoffMin: 30,
    // the company EOD filing deadline, 15:00 (MD-064, company-wide).
    // NOT the eBay reporting cutoff, which is 17:55 and belongs to the
    // Python reporting run, not to this script.
    eodHour: 15,
    eodMin: 0,
    // how far back a task-history read reaches
    taskHistoryLookbackDays: 30
  };
}

/**
 * The Task ID prefix, or a refusal.
 *
 * Fail-closed on purpose, and the mirror of the Python property: a
 * prefix handed out while its namespace is PROPOSED is how an id gets
 * issued under a namespace nobody approved. There is no fallback,
 * because the only prefix available to fall back on is another team's.
 */
function EBAY_TASK_ID_PREFIX_() {
  var cfg = EBAY_CHECKPOINT_CONFIG_();
  if (!cfg.taskIdApproved) {
    throw new Error(
      'The eBay Task ID namespace ' + cfg.taskIdPrefix + ' is ' +
      cfg.taskIdState + ', not approved.\n\n' +
      'Nothing issues, validates against or publishes under an ' +
      'unapproved Task ID namespace.\n\n' +
      'Owed: written approval of the prefix and its issuing mode in ' +
      'config/ebay_pilot.json (approved_by / approved_at).');
  }
  return cfg.taskIdPrefix;
}
