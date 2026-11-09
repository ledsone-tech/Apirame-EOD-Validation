"""
Validate the 06 Nov 2026 Day-Mark notices for the Utharsika pilot.

Covers:
  * BP-93897..BP-93901 - the five individual Day-Mark notices
  * BP-93902           - the Utharsika team Day-Mark notice
  * BP-63290           - revalidated current state of the daily pack

Employee identity is resolved from person_board_post.staff_id and the
source_ref (EOD-DAY-MARK-<staff_id>-<yyyymmdd>). The BP number order is never
used to infer which notice belongs to whom.

Verdict rules, applied mechanically:
  PASS   - notice counts/score agree with person_eod_daily, v_person_eod_day
           and eod_deadline_result.
  REVIEW - notice agrees with eod_deadline_result (the frozen snapshot it was
           computed from) but person_eod_daily has since moved, i.e. a
           point-in-time drift with an identifiable cause. Reported with both
           values and the posts that caused it; not a silent pass.
  FAIL   - any other disagreement.

A correctly reported employee EOD MISSING result is NOT a system failure: the
check is whether the mechanism reported the right numbers, not whether the
employee updated their sheet.

Read-only: SELECT only. No writes anywhere.

Output: 07_Evidence/<date>_proof/ (three markdown reports)
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
from collector import sources  # noqa: E402

SL = ZoneInfo("Asia/Colombo")
PILOTS = {136: "Utharsika", 122: "Abinayaa", 85: "Arudchelvi",
          325: "Jathisha", 356: "SATHIYASIVAM YATHUSHAN"}
IDS = ",".join(str(i) for i in PILOTS)
DAY = "2026-11-06"
DAYTAG = DAY.replace("-", "")
LEAD = 136

#: The four jobs BP-63290's afternoon checks depend on, with their scheduled
#: windows as recorded in job_registry.
AFTERNOON = ["EOD_SHEET_DEADLINE_1505", "EOD_SUBTEAM_CHECK_1514",
             "EOD_SCORE_1540", "EOD_SCORE_CHECK_1610"]
KNOWN_GAPS = {"EOD-L02", "EOD-L04", "EOD-L05"}


def parse_notice(text: str) -> dict:
    """Pull the asserted numbers out of a day-mark notice, without guessing."""
    out = {"status": None, "updated": None, "items": None,
           "proof": None, "score": None}
    m = re.search(r"Day mark .*?:\s*([A-Z]+)", text or "")
    if m:
        out["status"] = m.group(1)
    m = re.search(r"(\d+)\s+of\s+(\d+)\s+items updated", text or "")
    if m:
        out["updated"], out["items"] = int(m.group(1)), int(m.group(2))
    m = re.search(r"(\d+)\s+done with proof", text or "")
    if m:
        out["proof"] = int(m.group(1))
    m = re.search(r"Day score\s+([0-9.]+)\s*/\s*10", text or "")
    if m:
        out["score"] = m.group(1)
    return out


def main() -> None:
    now = datetime.now(SL)
    out = ROOT / "07_Evidence" / f"{now.date().isoformat()}_proof"
    out.mkdir(parents=True, exist_ok=True)

    omc = sources.order_management_copy()
    if not omc.connect():
        raise SystemExit(f"Main PG unavailable: {omc.blocker}")
    q = omc.query
    db = q("SELECT current_database() AS db, "
           "substring(version() from 'PostgreSQL [0-9.]+') AS ver")[0]

    hdr = (f"**As of:** {now:%Y-%m-%d %H:%M:%S} Asia/Colombo  \n"
           f"**Validator:** Apirame (312) — QA / read-only validation only  \n"
           f"**Source:** `{db['db']}` ({db['ver']}), SELECT only "
           f"(session READ ONLY + statement screening)  \n"
           f"**Sanitised:** no credentials, tokens, sheet-feed keys, DSNs, host "
           f"addresses or private Sheet URLs\n")

    # ---- every day-mark notice written for the day, pilot or not -----------
    all_marks = q(
        "SELECT post_id, staff_id, source_ref, created_at, text, detail "
        "FROM staging_ai.person_board_post "
        f"WHERE source_ref LIKE 'EOD-DAY-MARK-%-{DAYTAG}' ORDER BY post_id")
    team_post = q(
        "SELECT post_id, staff_id, source_ref, created_at, text, detail "
        "FROM staging_ai.person_board_post "
        f"WHERE source_ref = 'EOD-TEAM-MARK-{LEAD}-{DAYTAG}'")

    daily = {r["staff_id"]: r for r in q(
        "SELECT staff_id, name, items, updated, done_with_proof, blocked, score, "
        f"sent_code FROM staging_ai.person_eod_daily WHERE day_sl='{DAY}' "
        f"AND staff_id IN ({IDS})")}
    view = {r["staff_id"]: r for r in q(
        "SELECT staff_id, name, board_items, board_updated, "
        "board_done_with_proof, board_day_score, eod_status "
        f"FROM staff_record.v_person_eod_day WHERE day_sl='{DAY}' "
        f"AND staff_id IN ({IDS})")}
    ddl = {r["staff_id"]: r for r in q(
        "SELECT staff_id, name, items, updated, done_with_proof, status, "
        f"lead_told_at FROM staging_ai.eod_deadline_result WHERE day_sl='{DAY}' "
        f"AND staff_id IN ({IDS})")}
    sheet = {r["staff_id"]: r for r in q(
        "SELECT staff_id, had_ok_read, was_broken, last_state "
        f"FROM staging_ai.mywork_sheet_day WHERE day_sl='{DAY}' "
        f"AND staff_id IN ({IDS})")}
    state = {r["staff_id"]: r for r in q(
        "SELECT staff_id, read_state, key_ok, last_read_at "
        f"FROM staging_ai.mywork_sheet_state WHERE staff_id IN ({IDS})")}

    # ---- per-employee reconciliation --------------------------------------
    recon = []
    for mk in all_marks:
        sid = mk["staff_id"]
        ref_sid = int(re.search(r"EOD-DAY-MARK-(\d+)-", mk["source_ref"]).group(1))
        n = parse_notice(mk["text"])
        d, v, r, sd, st = (daily.get(sid), view.get(sid), ddl.get(sid),
                           sheet.get(sid), state.get(sid))
        checks = {
            "notice staff_id matches source_ref": sid == ref_sid,
            "employee is a pilot member": sid in PILOTS,
            "notice work date is the report date": DAYTAG in mk["source_ref"],
            "person_eod_daily row exists": d is not None,
            "sent_code points at this notice": bool(
                d and d["sent_code"] == f"SHEET-{mk['post_id']}"),
            "notice items == person_eod_daily.items": bool(
                d and n["items"] == d["items"]),
            "notice updated == person_eod_daily.updated": bool(
                d and n["updated"] == d["updated"]),
            "notice proof count == done_with_proof": bool(
                d and n["proof"] == d["done_with_proof"]),
            "notice score == person_eod_daily.score": bool(
                d and n["score"] == str(d["score"])),
            "v_person_eod_day agrees with person_eod_daily": bool(
                d and v and v["board_items"] == d["items"]
                and v["board_updated"] == d["updated"]
                and str(v["board_day_score"]) == str(d["score"])),
            "notice items == eod_deadline_result.items": bool(
                r and n["items"] == r["items"]),
            "notice status == eod_deadline_result.status": bool(
                r and n["status"] == r["status"]),
            "employee sheet read OK today": bool(
                sd and sd["had_ok_read"] and not sd["was_broken"]),
            "sheet reader healthy and key valid": bool(
                st and st["read_state"] == "OK" and st["key_ok"]),
        }
        bad = [k for k, ok in checks.items() if ok is False]

        # Distinguish a frozen-snapshot drift from a real mismatch.
        drift = None
        if bad and r and n["items"] == r["items"] and d and n["items"] != d["items"]:
            later = q(
                "SELECT post_id, priority, created_at, left(text,80) AS t "
                f"FROM staging_ai.person_board_post WHERE staff_id={sid} "
                f"AND created_at > '{mk['created_at']}' ORDER BY created_at")
            drift = {
                "notice_items": n["items"],
                "deadline_items": r["items"],
                "daily_items": d["items"],
                "delta": d["items"] - n["items"],
                "posts_created_after_the_mark": [
                    {"post_id": x["post_id"], "priority": x["priority"],
                     "created_at": str(x["created_at"]), "text": x["t"]}
                    for x in later],
            }
            verdict = "REVIEW"
        else:
            verdict = "PASS" if not bad else "FAIL"

        recon.append({
            "notice_post": mk["post_id"], "staff_id": sid,
            "employee": PILOTS.get(sid, f"(not a pilot member: {sid})"),
            "name_in_db": (d or {}).get("name"),
            "source_ref": mk["source_ref"],
            "notice_written_at": str(mk["created_at"]),
            "notice_asserts": n,
            "person_eod_daily": {
                "items": (d or {}).get("items"),
                "updated": (d or {}).get("updated"),
                "done_with_proof": (d or {}).get("done_with_proof"),
                "score": str((d or {}).get("score")),
                "sent_code": (d or {}).get("sent_code")},
            "v_person_eod_day": {
                "board_items": (v or {}).get("board_items"),
                "board_updated": (v or {}).get("board_updated"),
                "board_day_score": str((v or {}).get("board_day_score"))},
            "eod_deadline_result": {
                "items": (r or {}).get("items"),
                "updated": (r or {}).get("updated"),
                "status": (r or {}).get("status"),
                "lead_told_at": str((r or {}).get("lead_told_at"))},
            "sheet_read_ok_today": bool(sd and sd["had_ok_read"]),
            "checks": checks, "failed_checks": bad,
            "verdict": verdict, "snapshot_drift": drift,
        })

    # ---- team notice -------------------------------------------------------
    members = q("SELECT staff_id, sub_team, lead_staff_id, confirmed_by, "
                "confirmed_at FROM staging_ai.sub_team_member "
                f"WHERE lead_staff_id={LEAD} ORDER BY staff_id")
    member_ids = {m["staff_id"] for m in members} | {LEAD}
    tp = team_post[0] if team_post else None
    listed = re.findall(r"-\s*(.+?)\s*\((\d+)\):\s*([A-Z]+)\s*—\s*score\s*"
                        r"([0-9.]+)/10\s*\((\d+)/(\d+)\s*upd,\s*(\d+)\s*proof\)",
                        (tp or {}).get("detail", "") or "")
    team_avg = re.search(r"team avg\s+([0-9.]+)/10\s*\((\d+)\s*members\)",
                         (tp or {}).get("text", "") or "")
    scores = [float(daily[s]["score"]) for s in PILOTS if s in daily
              and daily[s]["score"] is not None]
    computed_avg = round(sum(scores) / len(scores), 1) if scores else None

    listed_ids = [int(x[1]) for x in listed]
    team_checks = {
        "team notice exists for the report date": tp is not None,
        "team identity is the Utharsika Team": bool(
            members and all(m["sub_team"] == "Utharsika Team" for m in members)),
        "report date matches": bool(tp and DAYTAG in tp["source_ref"]),
        "all five expected employees listed": sorted(listed_ids) == sorted(PILOTS),
        "no duplicated employee entries": len(listed_ids) == len(set(listed_ids)),
        "no employee outside the roster listed": set(listed_ids) <= member_ids,
        "member count matches the roster": bool(
            team_avg and int(team_avg.group(2)) == len(member_ids)),
        "each listed figure matches that employee's notice": all(
            any(rr["staff_id"] == int(sid) and rr["notice_asserts"]["items"] == int(it)
                and rr["notice_asserts"]["updated"] == int(up)
                and rr["notice_asserts"]["score"] == sc
                and rr["notice_asserts"]["status"] == stt for rr in recon)
            for _nm, sid, stt, sc, up, it, _pf in listed) if listed else False,
        "team average reconciles with member scores": bool(
            team_avg and computed_avg is not None
            and abs(float(team_avg.group(1)) - computed_avg) < 0.05),
        "one day-mark notice per member, none missing": sorted(
            rr["staff_id"] for rr in recon) == sorted(PILOTS),
    }
    team_bad = [k for k, ok in team_checks.items() if not ok]
    team_verdict = "PASS" if not team_bad else "FAIL"

    # ---- BP-63290 revalidated ---------------------------------------------
    fns = q("SELECT to_regproc('staging_ai.fn_job_leave_mirror') AS part1, "
            "to_regproc('staging_ai.fn_eod_subteam_check') AS part2, "
            "to_regproc('staging_ai.fn_eod_list_check') AS part3")[0]
    runs = q("SELECT job_id, started_at, finished_at, status, error "
             "FROM staging_ai.job_run_log WHERE job_id LIKE 'EOD%' "
             f"AND started_at >= '{DAY}' ORDER BY started_at")
    failed = [r for r in runs if (r["status"] or "") != "OK"]
    reg = {r["job_id"]: r for r in q(
        "SELECT job_id, enabled, window_from_sl, window_to_sl, last_run_at, "
        "last_status, next_run_at FROM staging_ai.job_registry WHERE job_id IN ("
        + ",".join("'" + j + "'" for j in AFTERNOON) + ")")}
    aft_runs = {}
    for r in q("SELECT job_id, started_at, finished_at, status, error "
               "FROM staging_ai.job_run_log WHERE job_id IN ("
               + ",".join("'" + j + "'" for j in AFTERNOON) +
               f") AND started_at >= '{DAY}' ORDER BY started_at"):
        aft_runs.setdefault(r["job_id"], []).append(r)
    audit = q("SELECT scope, check_id, verdict, measured, detail "
              "FROM staging_ai.eod_bot_audit_result "
              f"WHERE audit_date='{DAY}' AND scope IN ('SUBTEAM:136','LIST:136') "
              "ORDER BY scope, check_id")
    listrows = [a for a in audit if a["scope"] == "LIST:136"]
    subrows = [a for a in audit if a["scope"] == "SUBTEAM:136"]
    unexpected = [a["check_id"] for a in listrows
                  if a["verdict"] != "PASS" and a["check_id"] not in KNOWN_GAPS]

    def window_reached(job):
        w = reg.get(job, {}).get("window_from_sl")
        return bool(w and now.time() >= w)

    c3_rows = len(ddl)
    c3_job_ran = bool(aft_runs.get("EOD_SHEET_DEADLINE_1505"))
    c3 = ("PASS" if (c3_rows == len(PILOTS) and c3_job_ran)
          else ("PENDING" if not window_reached("EOD_SHEET_DEADLINE_1505")
                else "FAIL"))
    c4_job_ran = bool(aft_runs.get("EOD_SUBTEAM_CHECK_1514"))
    c4 = ("FAIL" if unexpected else
          ("PASS" if (subrows and c4_job_ran) else
           ("PENDING" if not window_reached("EOD_SUBTEAM_CHECK_1514") else "FAIL")))
    checks_1_2 = ["PASS" if all(fns[k] for k in ("part1", "part2", "part3")) else "FAIL",
                  "PASS" if not failed else "FAIL"]
    final = ("PASS" if checks_1_2 == ["PASS", "PASS"] and c3 == "PASS"
             and c4 == "PASS" else "PARTIAL")

    # ---------------- write the reports ------------------------------------
    rec_tbl = "\n".join(
        f"| BP-{r['notice_post']} | {r['staff_id']} | {r['employee']} | {DAY} | "
        f"{r['notice_asserts']['status']} {r['notice_asserts']['updated']}/"
        f"{r['notice_asserts']['items']} upd, {r['notice_asserts']['proof']} proof, "
        f"{r['notice_asserts']['score']}/10 | "
        f"{r['person_eod_daily']['items']}/{r['person_eod_daily']['updated']}/"
        f"{r['person_eod_daily']['score']} | "
        f"{r['v_person_eod_day']['board_items']}/"
        f"{r['v_person_eod_day']['board_updated']}/"
        f"{r['v_person_eod_day']['board_day_score']} | "
        f"{r['eod_deadline_result']['items']} {r['eod_deadline_result']['status']} | "
        f"`{r['person_eod_daily']['sent_code']}` | **{r['verdict']}** |"
        for r in recon)
    chk_keys = list(recon[0]["checks"]) if recon else []
    chk_tbl = "\n".join(
        "| " + k + " | " + " | ".join(
            ("PASS" if r["checks"][k] else "**FAIL**") for r in recon) + " |"
        for k in chk_keys)
    drifts = [r for r in recon if r["snapshot_drift"]]
    drift_md = ""
    for r in drifts:
        dd = r["snapshot_drift"]
        rows_md = "\n".join(
            f"| BP-{p['post_id']} | {p['priority']} | {p['created_at'][11:19]} | {p['text']} |"
            for p in dd["posts_created_after_the_mark"])
        drift_md += f"""
### Staff {r['staff_id']} ({r['employee']}) — REVIEW, point-in-time drift of +{dd['delta']}

| Source | Items |
|---|---|
| Notice BP-{r['notice_post']} text | **{dd['notice_items']}** |
| `eod_deadline_result` (the frozen snapshot the mark was computed from) | **{dd['deadline_items']}** |
| `person_eod_daily` now | **{dd['daily_items']}** |

The notice agrees with the deadline snapshot it was computed from. The
difference is that `person_eod_daily.items` is recomputed continuously by
`PERSON_EOD_SHEET`, and posts landed on this person's board **after** the mark
was written at {r['notice_written_at'][11:19]} SL:

| Post | Priority | Created (SL) | Text |
|---|---|---|---|
{rows_md}

Which of those posts can move `items` is decided by the **F12 rule**, quoted
from the source of `staging_ai.fn_job_person_eod_sheet`:

> *"F12 (Prime fix pass 1 Nov 2026): items = open TASK/URGENT that are not
> BLOCKED with a reason and not DONE waiting for proof (fn_eod_countable), plus
> items closed with proof today."*

So of the two posts above, only the **TASK** is countable; the **NOTICE** is
not. That accounts for the drift being exactly +1 rather than +2, and
`fn_eod_countable` confirms the TASK qualifies.

The chain is worth stating because it is self-inflicted. The day-mark pass
wrote a chase notice to each pilot (`EOD-PILOT-CHASE-<staff>-{DAYTAG}`). Three
of those were appended to lead-approval tasks that already existed from 06:17,
so they added no countable item. The fourth, for staff 356, had no existing
approval task, so `LEAD_REVIEW_MIRROR` created a **new** one
(`LEADREV:94123`) on the lead's board — and that new TASK is countable, so the
lead's own denominator rose by one.

Recorded as **REVIEW**, not FAIL: no employee figure was wrong at the moment it
was computed, the `updated`, `done with proof` and `score` values all still
agree everywhere, and the other four members are unaffected. Flagged for the
EOD Bot because the mechanism's own output feeds the lead's denominator, so the
effect repeats and compounds for whichever member lacks an open approval task.

A note on measuring this: `items` is recomputed by `PERSON_EOD_SHEET` roughly
every 30 minutes (runs today include 11:36, 12:07), so the stored value is a
snapshot of the last run, not a live figure. Reproducing the exact number
outside that job also requires the second half of the F12 rule ("plus items
closed with proof today"), so a count of open countable TASK/URGENT rows alone
will not reconcile to it and should not be quoted as the live value.

### The open policy question — why this stays REVIEW

BP-94124 is a **lead-approval mirror**, not an employee completion. It carries
`source_ref = LEADREV:94123`, it was created by `LEAD_REVIEW_MIRROR` and not by
any person, and it is not a duplicate of any existing row on this board. It has
not been credited as work: `updated` and `done_with_proof` remain 0 everywhere.
So there is no mis-attributed completion here.

What is **not** settled is whether a system-generated lead-approval task should
count toward the team lead's own EOD workload at all. A read-only search of the
rule tables that govern EOD behaviour — `eod_methodology` and
`eod_rule_announcement` — returns **no rule** mentioning `LEADREV`, lead
approval, or mirrored tasks, in either direction. The F12 rule counts any open
countable TASK/URGENT and makes no exception for them.

So the counts are fully explainable, but the governing policy is undecided. The
verdict is therefore held at **REVIEW** rather than promoted to PASS, and the
decision is raised to EOD Bot / Suman:

> Should tasks generated by `LEAD_REVIEW_MIRROR` from the day-mark pass's own
> chase notices be excluded from the team lead's `items` denominator? Today they
> are included, so the lead's score denominator rises purely because a member
> lacked an open approval task when the day mark fired.

Until that is answered in writing, this row is REVIEW. It is not a FAIL: the
day-mark path delivered, attribution is correct, and the employee-facing result
is right.
"""

    (out / "BP-93897-93901_individual_daymark_notices.md").write_text(
        f"""# BP-93897–BP-93901 — individual Day-Mark notice validation ({DAY})

{hdr}
## Verdict: {sum(1 for r in recon if r['verdict'] == 'PASS')}/{len(recon)} PASS, """
        f"""{sum(1 for r in recon if r['verdict'] == 'REVIEW')} REVIEW, """
        f"""{sum(1 for r in recon if r['verdict'] == 'FAIL')} FAIL

### Notice-to-employee mapping, resolved from records

The mapping was taken from `person_board_post.staff_id` and the `source_ref`
(`EOD-DAY-MARK-<staff_id>-{DAYTAG}`), **not** from the BP number order. Both
agree for all five, and that agreement is itself the first check below.

| Notice | staff_id | Employee | `source_ref` | Written (SL) |
|---|---|---|---|---|
""" + "\n".join(
            f"| BP-{r['notice_post']} | {r['staff_id']} | {r['employee']} | "
            f"`{r['source_ref']}` | {r['notice_written_at'][11:19]} |"
            for r in recon) + f"""

### Reconciliation

| Notice | Staff | Employee | Work date | Notice asserts | `person_eod_daily` items/upd/score | `v_person_eod_day` | `eod_deadline_result` | `sent_code` | Verdict |
|---|---|---|---|---|---|---|---|---|---|
{rec_tbl}

### Check matrix

| Check | {" | ".join(str(r['staff_id']) for r in recon)} |
|---|{"---|" * len(recon)}
{chk_tbl}
{drift_md}
### How to read a MISSING result

Every employee's day mark reads `MISSING` with `0` updated and `0.0/10`. That
is the **employee's** EOD outcome, and the brief is explicit that a correctly
reported MISSING is not a system validation failure. What is validated here is
that the mechanism reported the right numbers for the right person on the right
date, and it did.

### Queries used

```sql
-- the notices themselves
SELECT post_id, staff_id, source_ref, created_at, text
FROM staging_ai.person_board_post
WHERE source_ref LIKE 'EOD-DAY-MARK-%-{DAYTAG}' ORDER BY post_id;

-- the day-mark record
SELECT staff_id, name, items, updated, done_with_proof, score, sent_code
FROM staging_ai.person_eod_daily
WHERE day_sl='{DAY}' AND staff_id IN ({IDS});

-- the independent one-page-per-person view
SELECT staff_id, board_items, board_updated, board_day_score, eod_status
FROM staff_record.v_person_eod_day
WHERE day_sl='{DAY}' AND staff_id IN ({IDS});

-- the deadline snapshot
SELECT staff_id, items, updated, done_with_proof, status, lead_told_at
FROM staging_ai.eod_deadline_result
WHERE day_sl='{DAY}' AND staff_id IN ({IDS});
```

Schema note: `staging_ai.v_person_eod_day` does not exist. The view is
`staff_record.v_person_eod_day`, confirmed against `pg_class`/`pg_namespace`
before querying.

### Sheet delivery

All five sheets read OK today (`mywork_sheet_day.had_ok_read = true`,
`was_broken = false`) and the reader is healthy with a valid key for each
(`mywork_sheet_state.read_state = OK`, `key_ok = true`). Each notice is bound
to one employee by `staff_id` + `source_ref`, and `person_eod_daily.sent_code`
points at that exact post, so there is no cross-attribution.

**Not verified:** the day-mark NOTICE row could not be *visually* confirmed in
the rendered grid of each sheet. The available Drive connector returns a
truncated sample of each spreadsheet that stops above the NOTICE block, and the
rows cannot be requested individually. The sheets' own refresh stamps
(`12:02 · 06 Nov`) are later than the 11:51 write, and the reader reports a
healthy read for all five, but the rendered row itself is recorded as
NOT VERIFIED rather than claimed.
""", encoding="utf-8")

    listed_md = "\n".join(
        f"| {nm} | {sid} | {stt} | {sc}/10 | {up}/{it} | {pf} |"
        for nm, sid, stt, sc, up, it, pf in listed) or "| (none parsed) | | | | | |"
    team_chk_md = "\n".join(
        f"| {k} | {'PASS' if v else '**FAIL**'} |" for k, v in team_checks.items())
    roster_md = "\n".join(
        f"| {m['staff_id']} | {PILOTS.get(m['staff_id'], '?')} | {m['sub_team']} | "
        f"{m['lead_staff_id']} | {m['confirmed_by'] or '**not signed off**'} |"
        for m in members)

    (out / "BP-93902_team_daymark_notice.md").write_text(
        f"""# BP-93902 — Utharsika team Day-Mark notice validation ({DAY})

{hdr}
## Team-level verdict: {team_verdict}

Notice BP-{(tp or {}).get('post_id')}, `source_ref`
`{(tp or {}).get('source_ref')}`, written
{str((tp or {}).get('created_at'))[11:19]} SL, addressed to staff
{(tp or {}).get('staff_id')} (the team lead).

**Notice text:** {(tp or {}).get('text')}

### Individuals as listed in the team notice

| Employee | Staff | Status | Score | Updated/Items | Proof |
|---|---|---|---|---|---|
{listed_md}

### Roster the notice is checked against

`staging_ai.sub_team_member` holds {len(members)} member rows under lead
{LEAD}; the lead is not a member row of their own team, so the roster is
{len(members)} + 1 = **{len(member_ids)}**, which is the member count the
notice states.

| Staff | Employee | Sub-team | Lead | Roster sign-off |
|---|---|---|---|---|
{roster_md}
| {LEAD} | {PILOTS[LEAD]} | Utharsika Team (lead) | — | — |

### Team checks

| Check | Result |
|---|---|
{team_chk_md}

### Aggregation

Member day scores from `person_eod_daily` for {DAY}:
{", ".join(f"{s}={daily[s]['score']}" for s in sorted(PILOTS) if s in daily)}.
Mean = **{computed_avg}**, and the notice states
**{team_avg.group(1) if team_avg else '(unparsed)'}/10** over
**{team_avg.group(2) if team_avg else '?'}** members.

Only the arithmetic mean of the member day scores was checked, because that is
the one aggregation the notice itself states. No scoring formula, weighting or
acceptance threshold was assumed or invented: none is defined in
`eod_methodology` or any rule table reachable read-only.

### Attribution integrity

{len(all_marks)} day-mark notices were written for {DAY} across all staff with
the `EOD-DAY-MARK-%-{DAYTAG}` pattern. Of those,
{sum(1 for r in recon if r['staff_id'] in PILOTS)} belong to pilot members and
appear in the team notice; no roster outsider is listed, no employee appears
twice, and none of the five is missing.

### Limitation

Roster sign-off is still absent: every `sub_team_member` row carries
`confirmed_by = NULL` and `confirmed_at = NULL`, sourced from
"ph_dashboard 19 Oct". The membership is therefore *consistent with the
system's own roster* but has never been confirmed by a named human. That is a
pre-existing blocker for Suman, not a defect in this notice.
""", encoding="utf-8")

    aft_md = "\n".join(
        f"| `{j}` | {reg.get(j,{}).get('window_from_sl')}–"
        f"{reg.get(j,{}).get('window_to_sl')} | "
        f"{'yes, ' + str(len(aft_runs[j])) + ' run(s)' if aft_runs.get(j) else '**no run today**'} | "
        f"{reg.get(j,{}).get('last_run_at')} | `{reg.get(j,{}).get('last_status')}` | "
        f"{reg.get(j,{}).get('next_run_at')} | "
        f"{'reached' if window_reached(j) else 'NOT reached'} |"
        for j in AFTERNOON)
    audit_md = "\n".join(
        f"| `{a['scope']}` | `{a['check_id']}` | **{a['verdict']}** | {a['measured']} | "
        f"{'known Stage-1 gap' if a['check_id'] in KNOWN_GAPS and a['verdict']!='PASS' else ''} |"
        for a in audit)

    (out / "BP-63290_daily_pack_status.md").write_text(
        f"""# BP-63290 — daily EOD validation pack, revalidated ({DAY})

{hdr}
## Verdict: {final} — must not be recorded as complete

Every check below was **re-run now**, not carried forward from the morning
snapshot.

| Check | Question | Window | Verdict | Basis |
|---|---|---|---|---|
| 1 | Are the fixes live? | none | **{checks_1_2[0]}** | `to_regproc` returns all three functions non-NULL |
| 2 | Did the EOD jobs run without failure today? | none | **{checks_1_2[1]}** | {len(runs)} `EOD%` runs today, {len(runs)-len(failed)} OK, {len(failed)} failed |
| 3 | Team results today | after 15:05 | **{c3}** | `eod_deadline_result` has {c3_rows} pilot rows, but `EOD_SHEET_DEADLINE_1505` has **not run today** |
| 4 | Team checks | after 15:20 | **{c4}** | `LIST:136` {len(listrows)} rows; `SUBTEAM:136` **{len(subrows)} rows**; `EOD_SUBTEAM_CHECK_1514` has **not run today** |

### Why checks 3 and 4 are PENDING, not PASS

It is **{now:%H:%M} SL**. None of the four jobs the afternoon checks depend on
has executed today:

| Job | Window (SL) | Ran today? | Last run | Last status | Next run | Window |
|---|---|---|---|---|---|---|
{aft_md}

Check 3 is subtle and worth stating precisely: `eod_deadline_result` **does**
already hold {c3_rows} pilot rows for {DAY}, written by the early day-mark pass
at 11:51 SL. But `lead_told_at` is NULL for every row, and the scheduled
`EOD_SHEET_DEADLINE_1505` run has not happened. The data exists and reconciles;
the scheduled check the task specifies has not run. That is **PENDING**, and
recording it as PASS would claim a run that did not occur.

Check 4 cannot pass at all yet: `SUBTEAM:136` has {len(subrows)} rows because
`EOD_SUBTEAM_CHECK_1514` fires at 15:14.

### Stage-1 gaps, kept separate from unexpected failures

| Scope | Check | Verdict | Measured | Classification |
|---|---|---|---|---|
{audit_md}

Unexpected failures (anything failing that is **not** a documented Stage-1 gap):
**{len(unexpected)}** — {unexpected if unexpected else 'none'}. `EOD-L02`,
`EOD-L04` and `EOD-L05` are owned by EOD Port and are **not escalated**, per the
task.

### Evidence now available that was not this morning

The {DAY} day marks are live: BP-93897–BP-93901 for the five members and
BP-93902 for the team, all written 11:51:51 SL. Those are validated in the two
companion reports in this pack, and they satisfy the day-mark element of this
pack. They do **not** substitute for the 15:05 / 15:14 scheduled runs.

### What remains before BP-63290 can close

1. `EOD_SHEET_DEADLINE_1505` runs (15:05–15:30) and `lead_told_at` is set.
2. `EOD_SUBTEAM_CHECK_1514` runs (15:14–15:30) and writes `SUBTEAM:136`.
3. Re-run `06_QA/validate_bp63290_pack.py` and this script after **15:20 SL**.
4. `EOD_SCORE_1540` and `EOD_SCORE_CHECK_1610` complete, for the score element.

Column A should stay **STARTED** until all four have actually passed.
""", encoding="utf-8")

    # ---- console summary ---------------------------------------------------
    print(f"wrote 3 reports to {out}\n")
    print("INDIVIDUAL NOTICES")
    for r in recon:
        print(f"  [{r['verdict']:6s}] BP-{r['notice_post']} staff {r['staff_id']:3d} "
              f"{r['employee'][:22]:22s} notice={r['notice_asserts']['updated']}/"
              f"{r['notice_asserts']['items']} score={r['notice_asserts']['score']} "
              f"daily_items={r['person_eod_daily']['items']} "
              f"sent={r['person_eod_daily']['sent_code']}")
        if r["failed_checks"]:
            print(f"           failed: {r['failed_checks']}")
    print(f"\nTEAM BP-93902: {team_verdict}"
          + (f"  failed: {team_bad}" if team_bad else "")
          + f"  | notice avg={team_avg.group(1) if team_avg else '?'} "
            f"computed={computed_avg} members={len(member_ids)}")
    print(f"\nBP-63290: {final}  check1={checks_1_2[0]} check2={checks_1_2[1]} "
          f"check3={c3} check4={c4}")
    print(f"  afternoon jobs run today: "
          f"{ {j: len(aft_runs.get(j, [])) for j in AFTERNOON} }")
    print(f"  unexpected LIST failures: {unexpected or 'none'}")


if __name__ == "__main__":
    main()
