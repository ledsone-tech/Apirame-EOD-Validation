"""Verify ONE eBay task actually reached its employee. Read-only.

    python automation/verify_ebay_delivery.py --task-id TMP-EBAY-0001
    python automation/verify_ebay_delivery.py --source-ref TEAM18-QUEUE-TMP-18-0004
    python automation/verify_ebay_delivery.py --task-id TMP-EBAY-0001 --read-sheet

This is the verification half of the controlled single-task end-to-end
test. It PUBLISHES NOTHING. Every statement it runs is a SELECT, the
session is opened READ ONLY, and `collector.sources.assert_read_only`
refuses anything else.

VERIFY THE INSTRUMENT BEFORE THE THING
--------------------------------------
`--task-id` always means an eBay task. `--source-ref` takes a complete
reference from ANY registered team, so the three checks can be run
against a Team 18 or Team 22 delivery that is already known to have
worked. That is the right order: a verifier that has never returned PASS
is not evidence of anything, and the first eBay task is a poor place to
discover that the instrument was wrong.

The team is resolved FROM the reference's own prefix, and the database
credential is then read from THAT team's existing delivery config at
run time. Nothing is copied between teams and no DSN is ever printed:
checking a Team 18 reference reuses Team 18's already-authorised
read-only access, and eBay's own DSN stays null until it is approved.

WHY A SEPARATE SCRIPT
---------------------
"A BP reference exists" is not delivery, and neither is exit code zero.
The three facts worth having are independent, and a run that cannot
establish one must say NOT VERIFIED rather than infer it from another:

  1. POST       `person_board_post` holds EXACTLY ONE row for
                `source_ref = EBAY-QUEUE-<Task ID>`, it is not closed,
                and it belongs to the staff id the queue row named.
  2. SHEET      the employee's own My Work sheet shows that task. The
                database half is `person_sheet_position`; the sheet half
                needs `--read-sheet`, which opens a RESTRICTED employee
                spreadsheet and is therefore off by default.
  3. LEADREV    the supervisor's mirror exists:
                `source_ref = 'LEADREV:'||<post_id>` on the reviewer's
                board.

A task can pass 1 and fail 2: on 2026-11-23 three Team 18 tasks were
submitted 7, 23 and several minutes before they appeared on a sheet. So
SUBMITTED and DELIVERED are reported as different words, always.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import publish_profile as pp          # noqa: E402
from collector import sources                        # noqa: E402
from collector import team_profile as tp             # noqa: E402

TEAM = "ebay"
NOT_VERIFIED = "NOT VERIFIED"


# ---------------------------------------------------------------------------
# configuration, without ever printing a credential
# ---------------------------------------------------------------------------

def delivery_config(team_key: str) -> dict:
    path = tp.get_profile(team_key).delivery_file
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}


def dsn_of(cfg: dict) -> str | None:
    """The DSN, or None. Never returned to anything that prints."""
    return (cfg.get("dsn") or "").strip() or None


class RefError(ValueError):
    """A reference that belongs to no registered team."""


def resolve(task_id: str | None, source_ref: str | None):
    """`(team_key, source_ref, profile)` for whichever flag was given.

    A `--source-ref` is matched against every registered team's
    `queue_ref_prefix`, longest first: the prefixes are checked for being
    prefixes of one another elsewhere, but matching longest-first costs
    nothing and keeps this correct even if that ever changed.

    An unmatched reference RAISES. Falling back to eBay would read
    another team's reference with eBay's credential and eBay's roster,
    which is the cross-team confusion the profiles exist to prevent.
    """
    if task_id and source_ref:
        raise RefError("give --task-id or --source-ref, not both")
    if task_id:
        prof = pp.get_profile(TEAM)
        return TEAM, prof.queue_ref_prefix + task_id.strip(), prof
    if not source_ref:
        raise RefError("give --task-id or --source-ref")

    ref = source_ref.strip()
    profiles = sorted(pp.load_profiles().items(),
                      key=lambda kv: -len(kv[1].queue_ref_prefix))
    for key, prof in profiles:
        if ref.startswith(prof.queue_ref_prefix):
            return key, ref, prof
    known = ", ".join(sorted(p.queue_ref_prefix
                             for p in pp.load_profiles().values()))
    raise RefError(
        f"{ref!r} starts with none of the registered queue prefixes "
        f"({known}), so there is no team whose roster and credential it "
        f"should be read with. Refusing to guess.")


# ---------------------------------------------------------------------------
# the three checks
# ---------------------------------------------------------------------------

POST_SQL = """
SELECT post_id, staff_id, owner_bot, source_ref, due_on,
       created_at, closed_at, close_note, left(coalesce(text,''), 80) AS text
  FROM staging_ai.person_board_post
 WHERE source_ref = %s
 ORDER BY post_id
"""

#: `person_sheet_position.item_id` is TEXT and holds the BP REFERENCE,
#: `'BP-' || post_id` - not the post_id. Verified 2026-12-04: that join
#: matches 178 of 178 position rows for the eight eBay staff, and every
#: item_id there begins `BP-`. Comparing the bare post_id instead raises
#: `operator does not exist: text = integer`, and casting it to text
#: without the prefix silently matches nothing - which would report a
#: delivered task as missing. Hence the prefix is built in SQL and the
#: parameter stays an integer.
POSITION_SQL = """
SELECT staff_id, week_start, item_id, pos, first_shown_at
  FROM staging_ai.person_sheet_position
 WHERE staff_id = %s AND item_id = 'BP-' || %s::text
 ORDER BY week_start DESC
"""

LEADREV_SQL = """
SELECT post_id, staff_id, owner_bot, created_at, closed_at
  FROM staging_ai.person_board_post
 WHERE source_ref = %s
 ORDER BY post_id
"""

SHEET_STATE_SQL = """
SELECT staff_id, read_state, last_read_status, last_ok_at, down_since
  FROM staging_ai.mywork_sheet_state
 WHERE staff_id = %s
"""

#: Has this owner_bot's pipeline EVER produced a LEADREV mirror? It decides
#: whether an absent mirror is a defect or simply unjudgeable. Asking the
#: database beats hard-coding a team list: eBay has never produced one and
#: its reviewer is unsettled, while the PH queues have, so the same absence
#: means different things and must not be reported with the same word.
#: Both numbers, because one of them alone misleads. A single prior mirror
#: out of five posts does not mean every post owes one, so the verdict is
#: scaled to the proportion rather than to "has it ever happened".
LEADREV_PRECEDENT_SQL = """
SELECT count(*) AS posts,
       count(*) FILTER (
         WHERE EXISTS (SELECT 1 FROM staging_ai.person_board_post m
                        WHERE m.source_ref = 'LEADREV:' || p.post_id)
       ) AS mirrored
  FROM staging_ai.person_board_post p
 WHERE p.owner_bot = %s
   AND p.source_ref IS NOT NULL
   AND p.source_ref NOT LIKE 'LEADREV:%%'
"""

#: Below this share of a pipeline's posts carrying a mirror, an absent
#: mirror is not evidence of a defect - the pipeline plainly does not
#: mirror everything.
LEADREV_EXPECTED_SHARE = 0.5


def check_post(src, source_ref: str) -> tuple[str, str, dict | None]:
    rows = src.query(POST_SQL, (source_ref,))
    if not rows:
        return ("FAIL", f"no person_board_post row for {source_ref}. The "
                        f"task was not submitted, whatever the sheet says.",
                None)
    if len(rows) > 1:
        ids = ", ".join(str(r["post_id"]) for r in rows)
        return ("FAIL", f"{len(rows)} rows share {source_ref} (post_id "
                        f"{ids}). The idempotency key did not hold; this "
                        f"needs a human, not a retry.", None)
    row = rows[0]
    if row["closed_at"] is not None:
        return ("FAIL", f"post {row['post_id']} was created and CLOSED "
                        f"({row['close_note'] or 'no reason given'}). The "
                        f"employee never saw it - this is the BP-294275 "
                        f"shape.", row)
    return ("PASS", f"exactly one open post, BP-{row['post_id']} "
                    f"(post_id {row['post_id']}), staff {row['staff_id']}, "
                    f"owner_bot {row['owner_bot']}", row)


def check_sheet_position(src, post: dict) -> tuple[str, str]:
    rows = src.query(POSITION_SQL, (post["staff_id"], post["post_id"]))
    if not rows:
        state = src.query(SHEET_STATE_SQL, (post["staff_id"],))
        extra = ""
        if state:
            s = state[0]
            extra = (f" The sheet itself reads {s['read_state']} "
                     f"(last OK {s['last_ok_at']}), so the feed is alive "
                     f"and this task simply is not on it yet.")
            if s["down_since"]:
                extra = (f" The sheet has been DOWN since {s['down_since']}, "
                         f"which is a different failure and must be fixed "
                         f"before delivery can be judged.")
        return ("FAIL", "no person_sheet_position row places this post on "
                        "the employee's sheet." + extra)
    r = rows[0]
    return ("PASS", f"placed at position {r['pos']} for week "
                    f"{r['week_start']}, first shown {r['first_shown_at']}")


#: Why an absent eBay mirror cannot be called a defect. Appended only for
#: eBay: on another team's reference it would be noise that reads as if it
#: described that team.
EBAY_REVIEWER_UNSETTLED = (
    " For eBay the reviewer is also unsettled: staging_ai.team_lead names "
    "staff 152 for 'EBay' but is UNCONFIRMED (confirmed_by null, its own "
    "source says 'Mayurika to confirm') and 152 is in neither "
    "v_staff_directory nor registry.team_directory; the directory's "
    "reports_to for the nominated lead is staff 88, who has received 0 "
    "LEADREV ever. Decide the reviewer first.")


def check_leadrev(src, post: dict, team_key: str | None = None
                  ) -> tuple[str, str]:
    """PASS when the mirror exists. When it does not, the verdict depends
    on whether this pipeline has ever produced one."""
    ref = "LEADREV:%d" % int(post["post_id"])
    rows = src.query(LEADREV_SQL, (ref,))
    if rows:
        r = rows[0]
        return ("PASS", f"mirror post_id {r['post_id']} on staff "
                        f"{r['staff_id']}'s board, created {r['created_at']}")

    bot = post.get("owner_bot")
    row = (src.query(LEADREV_PRECEDENT_SQL, (bot,)) or [{}])[0]
    posts = int(row.get("posts") or 0)
    mirrored = int(row.get("mirrored") or 0)
    share = (mirrored / posts) if posts else 0.0

    if posts and share >= LEADREV_EXPECTED_SHARE:
        return ("FAIL",
                f"no {ref} mirror, and {mirrored} of {posts} {bot} posts "
                f"({share:.0%}) carry one - this pipeline mirrors as a rule, "
                f"so this task is missing its supervisor line.")
    if mirrored:
        return (NOT_VERIFIED,
                f"no {ref} mirror. Only {mirrored} of {posts} {bot} posts "
                f"({share:.0%}) carry one, which is too few to say every "
                f"post owes one - so absence here is not evidence of a "
                f"defect. Worth a look, not a verdict.")
    why = (f"no {ref} mirror, and none of {bot}'s {posts} posts has ever "
           f"carried one, so absence proves nothing about this task.")
    if team_key == TEAM or bot == pp.get_profile(TEAM).bot:
        why += EBAY_REVIEWER_UNSETTLED
    return (NOT_VERIFIED, why)


def read_employee_sheet(post: dict, cfg: dict) -> tuple[str, str]:
    """Open the employee's OWN spreadsheet and look for the BP reference.

    Off by default. These are restricted employee sheets and reading one
    needs authorisation; `_provenance` in
    config/ebay_mywork_sources.example.json records that no eBay
    employee's sheet has ever been opened by this project.
    """
    sources_file = tp.get_profile(TEAM).sources_file
    if not sources_file.is_file():
        return (NOT_VERIFIED,
                f"{sources_file.name} does not exist, so this script cannot "
                f"resolve staff {post['staff_id']} to a spreadsheet. Fill it "
                f"from the committed .example template first.")
    try:
        reg = json.loads(sources_file.read_text(encoding="utf-8"))
    except ValueError as exc:
        return (NOT_VERIFIED, f"{sources_file.name} is not valid JSON: {exc}")
    # `sources`, not `employees`: that is the key GoogleQueueReader._roster()
    # reads, and the key every other team's file actually uses. This read
    # `employees` until 2026-12-04 - matching a template that was itself
    # wrong - so it could never have found an entry even once a sheet_id
    # was filled in, and would have reported every delivered task as
    # having no sheet recorded.
    match = next((e for e in reg.get("sources", [])
                  if int(e.get("staff_id") or 0) == int(post["staff_id"])),
                 None)
    if not match or not match.get("sheet_id"):
        return (NOT_VERIFIED,
                f"no sheet_id recorded for staff {post['staff_id']}.")
    if not (reg.get("layout") or {}).get("header_row"):
        return (NOT_VERIFIED,
                "the layout block is unfilled. There are THREE My Work "
                "layouts in use; guessing which one this sheet uses would "
                "make a wrong read look like a missing task.")
    return (NOT_VERIFIED,
            "sheet reading is prepared but not implemented here on purpose: "
            "the layout has never been verified for an eBay employee, and a "
            "reader written against an unverified layout reports absence "
            "when it is really looking in the wrong column.")


# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    who = ap.add_mutually_exclusive_group(required=True)
    who.add_argument("--task-id",
                     help="an eBay Task ID from the Central Task Queue tab")
    who.add_argument("--source-ref",
                     help="a complete source_ref from any registered team, "
                          "e.g. TEAM18-QUEUE-TMP-18-0004. Use this to run "
                          "the checks against a delivery already known to "
                          "have worked.")
    ap.add_argument("--read-sheet", action="store_true",
                    help="also open the employee's own spreadsheet "
                         "(RESTRICTED - needs authorisation)")
    args = ap.parse_args(argv)

    try:
        team_key, source_ref, prof = resolve(args.task_id, args.source_ref)
    except RefError as exc:
        print("  %s" % exc)
        return 2

    print("single-task delivery verification - READ ONLY, NOTHING IS WRITTEN")
    print("  source_ref   %s" % source_ref)
    print("  team         %s%s" % (team_key,
          "" if team_key == TEAM else "   (not eBay: verifying the "
                                      "instrument against a known delivery)"))
    print("  owner_bot    %s" % prof.bot)
    print()

    cfg = delivery_config(team_key)
    dsn = dsn_of(cfg)
    if not dsn:
        print("  POST        %s" % NOT_VERIFIED)
        print("  SHEET(db)   %s" % NOT_VERIFIED)
        print("  SHEET(live) %s" % NOT_VERIFIED)
        print("  LEADREV     %s" % NOT_VERIFIED)
        print()
        print("  No database connection is configured: `dsn` is null in")
        print("  %s." % tp.get_profile(team_key).delivery_file.name)
        print("  Nothing is reported as passing or failing, because nothing")
        print("  was asked. A missing source is NOT VERIFIED, never zero.")
        return 3

    src = sources.Source("%s_delivery" % team_key,
                         "%s task database" % team_key,
                         lambda: {"dsn": dsn})
    if not src.connect():
        print("  POST        %s" % NOT_VERIFIED)
        print("  SHEET(db)   %s" % NOT_VERIFIED)
        print("  SHEET(live) %s" % NOT_VERIFIED)
        print("  LEADREV     %s" % NOT_VERIFIED)
        print()
        # src.blocker carries the exception message only, never the DSN.
        print("  database UNAVAILABLE: %s" % src.blocker)
        return 4

    worst = 0
    try:
        verdict, why, post = check_post(src, source_ref)
        print("  POST        %-12s %s" % (verdict, why))
        if verdict != "PASS":
            print("  SHEET(db)   %-12s not asked: there is no post to place"
                  % NOT_VERIFIED)
            print("  SHEET(live) %-12s not asked: there is no post to find"
                  % NOT_VERIFIED)
            print("  LEADREV     %-12s not asked: there is no post to mirror"
                  % NOT_VERIFIED)
            return 1

        sv, sw = check_sheet_position(src, post)
        print("  SHEET(db)   %-12s %s" % (sv, sw))
        worst = max(worst, 0 if sv == "PASS" else 1)

        if args.read_sheet:
            rv, rw = read_employee_sheet(post, cfg)
        else:
            rv, rw = (NOT_VERIFIED,
                      "not requested (--read-sheet). These are restricted "
                      "employee spreadsheets and opening one needs "
                      "authorisation.")
        print("  SHEET(live) %-12s %s" % (rv, rw))

        lv, lw = check_leadrev(src, post, team_key)
        print("  LEADREV     %-12s %s" % (lv, lw))
        if lv == "FAIL":
            worst = max(worst, 1)
    finally:
        src.close()

    print()
    print("  SHEET(db) is the ENGINE's record that it placed the task.")
    print("  SHEET(live) is the EMPLOYEE's spreadsheet actually containing")
    print("  it. They are different claims and a PASS on the first is not")
    print("  a PASS on the second: on 2026-11-23 three Team 18 tasks had")
    print("  the first 7, 23 and several minutes before the second.")
    print("  SUBMITTED and DELIVERED are never collapsed into one word.")
    return worst


if __name__ == "__main__":
    raise SystemExit(main())
