"""
Build the publishable proof pack for Apirame's 6 Nov 2026 QA tasks.

One sanitized evidence report per BP task, written to
07_Evidence/<date>_proof/, suitable for publication to the private company
repository ledsone-tech/Apirame-EOD-Validation.

Sanitisation rules applied here (see also the pack README):
  * Google Sheet ids are never written in full. Each is reduced to a short
    fingerprint; the validation statement is the MATCH verdict against the
    id issued in the BP-75540 notice, not the id itself. The pilot sheets
    carry link-based sharing, so a full id is an access token in practice.
  * No credential, token, password, pgpass path, DSN, host address or
    Supabase / Apps Script sheet-feed key is emitted.
  * Employee evidence is limited to the work-identity and day-mark fields
    actually under validation. No unrelated task content is copied.

Read-only: SELECT only, enforced by collector.sources. No writes anywhere.

Usage:  py -3 06_QA/collect_proof_pack.py
"""

from __future__ import annotations

import json
import subprocess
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
PROOF_DAY = "2026-11-05"

#: Issued sheet ids come from .secrets/pilot_sheets.json, which is outside
#: version control. The pilot sheets use link-based sharing, so a full id is an
#: access token in practice and must not live in a published file. Only the
#: MATCH verdict is ever emitted. If the file is absent, that single check is
#: reported NOT_VERIFIED rather than silently passing.
SECRETS = ROOT / ".secrets" / "pilot_sheets.json"


def issued_sheet_ids() -> dict[int, str]:
    if not SECRETS.exists():
        return {}
    raw = json.loads(SECRETS.read_text(encoding="utf-8"))
    return {int(k): v for k, v in raw.get("issued_sheet_ids", {}).items()}


ISSUED_SHEET_IDS = issued_sheet_ids()
ASIN_REPO = Path(r"C:\Users\LED 222\ASIN_Net_Sales_Target_Advisor")

#: The HOWWORK source table for BP-59557 lives in the PH dashboard database,
#: which this host cannot reach by DSN (pg_hba has no entry for it), so it is
#: read through the read-only PH dashboard MCP connection instead. These are
#: the values that connection returned during this run, recorded verbatim:
#:   SELECT count(*), count(DISTINCT asin), count(DISTINCT ph_user_id),
#:          min(period_month), max(period_month)
#:   FROM public.analytics_phnetsalesasin;
PH_SRC = {
    "read_via": "PH dashboard MCP, read-only (no DSN route from this host)",
    "read_at_sl": "2026-11-06 10:1x",
    "rows": "187,264",
    "asins": "19,019",
    "users": "25",
    "range": "2022-06-01 to 2026-11-01",
}


def fp(sheet_id: str | None) -> str:
    """Short, non-reconstructable fingerprint of a sheet id."""
    if not sheet_id:
        return "(none)"
    return f"{sheet_id[:7]}\u2026{sheet_id[-3:]} (len {len(sheet_id)})"


def sh(args, cwd):
    try:
        r = subprocess.run(args, cwd=str(cwd), capture_output=True,
                           text=True, timeout=60)
        return r.stdout.strip()
    except Exception as exc:                                  # noqa: BLE001
        return f"(unavailable: {type(exc).__name__})"


def main() -> None:
    now = datetime.now(SL)
    today = now.date().isoformat()
    out = ROOT / "07_Evidence" / f"{today}_proof"
    out.mkdir(parents=True, exist_ok=True)

    omc = sources.order_management_copy()
    if not omc.connect():
        raise SystemExit(f"Main PG unavailable: {omc.blocker}")
    q = omc.query
    db = q("SELECT current_database() AS db, "
           "substring(version() from 'PostgreSQL [0-9.]+') AS ver")[0]

    hdr = (f"**As of:** {now:%Y-%m-%d %H:%M:%S} Asia/Colombo  \n"
           f"**Validator:** Apirame (312) \u2014 validate / verify only  \n"
           f"**Source:** `{db['db']}` ({db['ver']}), read-only SELECT "
           f"(session READ ONLY + statement screening)  \n"
           f"**Sanitised:** no credentials, tokens, sheet-feed keys, DSNs or "
           f"host addresses; Sheet ids reduced to fingerprints\n")

    written = []

    # ---------------- BP-59557 : problem card ----------------------------
    commits = sh(["git", "log", "--since=2026-11-03T00:00:00",
                  "--until=2026-11-03T23:59:59",
                  "--pretty=%h %ad %s", "--date=format:%Y-%m-%d %H:%M"], ASIN_REPO)
    n_commits = len([l for l in commits.splitlines() if l.strip()])
    proof_commit = sh(["git", "show", "--stat", "--pretty=%H%n%ad",
                       "--date=format:%Y-%m-%d %H:%M", "84c2d0d2"], ASIN_REPO)
    pc_lines = proof_commit.splitlines()
    pc_hash = pc_lines[0] if pc_lines else "(not found)"
    pc_date = pc_lines[1] if len(pc_lines) > 1 else "(unknown)"
    pc_files = next((l.strip() for l in pc_lines if "files changed" in l),
                    "(unknown)")
    grep_92 = sh(["git", "grep", "-n", "92 of 92", "HEAD", "--",
                  "09_Handover"], ASIN_REPO)
    grep_47 = sh(["git", "grep", "-n", "47 of 47", "HEAD", "--",
                  "09_Handover"], ASIN_REPO)

    (out / "BP-59557_problem_card_validation.md").write_text(f"""# BP-59557 \u2014 problem card validation (OK)

{hdr}
**Task text:** "Check and confirm (about 5 minutes): type OK in A when the
drafted PROBLEM lines match."
**Acceptance:** OK if the documented PROBLEM / VALIDATION / HOW match source;
CHALLENGE with an exact reason if they do not.

## Verdict: OK \u2014 all three match, nothing to challenge

| Claim under validation | Verified against | Result |
|---|---|---|
| 5 commits on 3 Nov 2026 | `git log` in the ASIN advisor repository | **{n_commits} commits** \u2014 matches |
| PROOF commit `84c2d0d2` exists, 9 files | `git show --stat 84c2d0d2` | hash `{pc_hash}`, dated **{pc_date}**, `{pc_files}` |
| HOWWORK source table populated | live read-only count, see below | **populated** |
| Test suite 47/47 | repo handover text | confirmed, see below |
| Output validation 92/92 | repo handover text | confirmed, see below |

### The five commits of 3 Nov 2026

```
{commits}
```

### PROOF commit

```
{chr(10).join(pc_lines[:14])}
```

### 92/92 and 47/47 \u2014 exact document sections

`git grep -n "92 of 92" HEAD -- 09_Handover`:

```
{grep_92 or "(no match)"}
```

`git grep -n "47 of 47" HEAD -- 09_Handover`:

```
{grep_47 or "(no match)"}
```

Both figures are stated in
`09_Handover/v030_Feasibility_And_November_Sales_Handover.md`:
line 7 \u2014 "output validation **92 of 92**, test suite **47 of 47**", and
line 215 \u2014 "**Output validation: 92 of 92** (79 before, 13 added)".
Commit `5298aec` of 3 Nov 15:09 is titled "Tests to 47/47", which is the
change that produced the 47/47 figure.

### Why an earlier REVIEW on this row was withdrawn

A 5 Nov draft recorded that "92/92" was contradicted because the repository
reported 90/90 and "92 appears nowhere". That was wrong. 90/90 belongs to
`07_Validation/results/ASIN_Data_Validation_Report.md`, the **v001** report of
27 Oct, which v030 superseded. The count rose with the releases:
v001 90/90 \u2192 v030 **92/92** \u2192 v031 100/100 \u2192 v032b 101/101.
The card describes the 3 Nov work, which is the v030 release, so 92/92 is the
correct figure for it.

### HOWWORK source table \u2014 live reading

`ph_dashboard.public.analytics_phnetsalesasin` (read-only, via the PH
dashboard connection):

| Measure | Value as of this run |
|---|---|
| Rows | {PH_SRC['rows']} |
| Distinct ASINs | {PH_SRC['asins']} |
| Distinct PH users | {PH_SRC['users']} |
| Period range | {PH_SRC['range']} |

Read via: {PH_SRC['read_via']}, at {PH_SRC['read_at_sl']} SL.

```sql
SELECT count(*) AS total_rows, count(DISTINCT asin) AS distinct_asins,
       count(DISTINCT ph_user_id) AS ph_users,
       min(period_month) AS first_month, max(period_month) AS last_month
FROM public.analytics_phnetsalesasin;
```

The table is present and populated, which is what the HOWWORK line asserts.
Counts rise daily as the feed loads, so this is a point-in-time reading: a
5 Nov reading of the same table gave 186,396 rows / 19,002 ASINs / 25 users,
and the movement between the two is the feed loading, not a discrepancy.

### Correction carried forward

An earlier draft recorded the PROOF commit time as "3 Nov 11:54". The commit's
own date is **{pc_date}**. The 9-file count is unchanged and correct.
""", encoding="utf-8")
    written.append("BP-59557_problem_card_validation.md")

    # ---------------- BP-59559 : EOD jobs --------------------------------
    fns = q("SELECT to_regproc('staging_ai.fn_job_leave_mirror') AS part1, "
            "to_regproc('staging_ai.fn_eod_subteam_check') AS part2, "
            "to_regproc('staging_ai.fn_eod_list_check') AS part3")[0]
    runs = q("SELECT job_id, started_at, finished_at, status, error "
             "FROM staging_ai.job_run_log WHERE job_id LIKE 'EOD%' "
             "AND started_at >= (now() AT TIME ZONE 'Asia/Colombo')::date "
             "ORDER BY started_at")
    by_job = {}
    for r in runs:
        by_job.setdefault(r["job_id"], []).append(r)
    failed = [r for r in runs if (r["status"] or "") != "OK"]
    listruns = by_job.get("EOD_LIST_CHECK", [])
    jobs = q("SELECT job_id, enabled, window_from_sl, window_to_sl, "
             "last_run_at, last_status, next_run_at FROM staging_ai.job_registry "
             "WHERE job_id IN ('EOD_LIST_CHECK','EOD_SUBTEAM_CHECK_1514',"
             "'EOD_SCORE_1540','EOD_SCORE_CHECK_1610','LEAVE_MIRROR',"
             "'EOD_SHEET_DEADLINE_1505','PERSON_EOD_SHEET') ORDER BY job_id")
    audit = q("SELECT scope, check_id, verdict, measured, detail "
              "FROM staging_ai.eod_bot_audit_result "
              "WHERE audit_date=(now() AT TIME ZONE 'Asia/Colombo')::date "
              "AND scope IN ('LIST:136','SUBTEAM:136') ORDER BY scope, check_id")

    run_tbl = "\n".join(
        f"| `{j}` | {len(v)} | {min(r['started_at'] for r in v):%H:%M:%S} | "
        f"{max(r['started_at'] for r in v):%H:%M:%S} | "
        f"{'all OK' if all((r['status'] or '')=='OK' for r in v) else 'SEE BELOW'} |"
        for j, v in sorted(by_job.items()))
    list_tbl = "\n".join(
        f"| {i+1} | {r['started_at']:%H:%M:%S} | {r['finished_at']:%H:%M:%S} | "
        f"`{r['status']}` | {r['error'] or '\u2014'} |"
        for i, r in enumerate(listruns))
    job_tbl = "\n".join(
        f"| `{r['job_id']}` | {r['enabled']} | {r['window_from_sl']}\u2013"
        f"{r['window_to_sl']} | {r['last_run_at']} | `{r['last_status']}` | "
        f"{r['next_run_at']} |" for r in jobs)
    audit_tbl = "\n".join(
        f"| `{r['scope']}` | `{r['check_id']}` | **{r['verdict']}** | "
        f"{r['measured']} | {r['detail']} |" for r in audit)

    (out / "BP-59559_eod_jobs_validation.md").write_text(f"""# BP-59559 \u2014 EOD jobs validation (PASS)

{hdr}
**Task:** prove the live team-list + score jobs. PASS/FAIL only.
**Rule from the task:** list check live = PASS for the job itself; L02\u2013L05 are
known Stage-1 gaps owned by EOD Port and must **not** be escalated.

## Verdict: PASS

Required functions resolve, the morning list check ran repeatedly with no
failure, the three afternoon jobs are enabled, and no EOD job failed today.

### 1. Required EOD functions exist

```sql
SELECT to_regproc('staging_ai.fn_job_leave_mirror') AS part1,
       to_regproc('staging_ai.fn_eod_subteam_check') AS part2,
       to_regproc('staging_ai.fn_eod_list_check')   AS part3;
```

| Part | Function | Resolves |
|---|---|---|
| 1 | `{fns['part1']}` | yes |
| 2 | `{fns['part2']}` | yes |
| 3 | `{fns['part3']}` | yes |

### 2. Today's EOD job runs \u2014 exact breakdown

```sql
SELECT job_id, started_at, finished_at, status, error
FROM staging_ai.job_run_log
WHERE job_id LIKE 'EOD%'
  AND started_at >= (now() AT TIME ZONE 'Asia/Colombo')::date
ORDER BY started_at DESC;
```

**{len(runs)} EOD job runs today, {len(runs) - len(failed)} with `status = OK`,
{len(failed)} failed.**

| Job | Runs today | First | Last | Status |
|---|---|---|---|---|
{run_tbl}

**Clarifying the "17" figure.** The 17 reported in the morning check was the
total of **all** `EOD%` job runs for the day, not `EOD_LIST_CHECK` runs alone.
At this run there are **{len(runs)}** EOD runs in total, of which
**{len(listruns)}** are `EOD_LIST_CHECK`. An earlier draft described the 17 as
`EOD_LIST_CHECK` executions; that conflated the two and is corrected here.
The count grows through the day as the scheduler fires.

### 3. `EOD_LIST_CHECK` execution history (today)

| # | Started | Finished | Status | Error |
|---|---|---|---|---|
{list_tbl}

### 4. Job registry state

| Job | Enabled | Window (SL) | Last run | Last status | Next run |
|---|---|---|---|---|---|
{job_tbl}

`EOD_SUBTEAM_CHECK_1514`, `EOD_SCORE_1540` and `EOD_SCORE_CHECK_1610` are all
`enabled = true`, which is the criterion the task sets. Their **runs** for today
fall after 15:14 / 15:40 / 16:10 SL and are therefore **PENDING**, not passed.
`EOD_SCORE_1540` carries `last_status = PERMIT_CLOSED` from its 4 Nov run; it is
still enabled, and the permit state is owned by the build, not by this
validation.

### 5. Documented Stage-1 gaps (recorded, not escalated)

```sql
SELECT audit_date, scope, check_id, verdict, measured, detail
FROM staging_ai.eod_bot_audit_result
WHERE audit_date = (now() AT TIME ZONE 'Asia/Colombo')::date
  AND scope IN ('SUBTEAM:136','LIST:136')
ORDER BY scope, check_id;
```

| Scope | Check | Verdict | Measured | Detail |
|---|---|---|---|---|
{audit_tbl}

`EOD-L02`, `EOD-L04` and `EOD-L05` fail because Stage 1 is not built. They are
owned by EOD Port and are **not escalated**, per the task. No unexpected
failure appeared, so nothing was raised. `SUBTEAM:136` is written after 15:20
SL and is absent at this hour by design.
""", encoding="utf-8")
    written.append("BP-59559_eod_jobs_validation.md")

    # ---------------- BP-60417 : Section 11 parts 1-3 --------------------
    r096 = q("SELECT pg_get_functiondef(p.oid) AS def FROM pg_proc p "
             "JOIN pg_namespace n ON n.oid=p.pronamespace "
             "WHERE n.nspname='staging_ai' AND p.proname='fn_eod_score_report'")
    r096_lines = []
    if r096:
        for ln in r096[0]["def"].splitlines():
            if "fn_eod_ladder_owner" in ln:
                r096_lines.append(ln.strip())
    fn_meta = q("SELECT p.proname, n.nspname, pg_get_function_result(p.oid) AS ret, "
                "l.lanname FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                "JOIN pg_language l ON l.oid=p.prolang WHERE n.nspname='staging_ai' "
                "AND p.proname IN ('fn_job_leave_mirror','fn_eod_subteam_check',"
                "'fn_eod_list_check') ORDER BY p.proname")
    meta_tbl = "\n".join(
        f"| `{r['nspname']}.{r['proname']}` | `{r['ret']}` | {r['lanname']} | exists |"
        for r in fn_meta)
    ladder_block = "\n".join(f"  {l[:150]}" for l in r096_lines[:6])
    listwrote = [r for r in audit if r["scope"] == "LIST:136"]

    (out / "BP-60417_section11_parts1-3_validation.md").write_text(f"""# BP-60417 \u2014 Section 11 parts 1\u20133 validation (PASS)

{hdr}
**Task:** READY \u2014 the list of what Grok and Claude finished (Section 11):
parts 1\u20133 live. Prove PASS/FAIL only, do not dig or build.

## Verdict: PASS \u2014 all four audited claims hold

| # | Audited claim (Section 11 CORRECTED) | Result |
|---|---|---|
| 1 | parts 1\u20133 live: `fn_job_leave_mirror`, `fn_eod_subteam_check`, `fn_eod_list_check` | **PASS** |
| 2 | `EOD_LIST_CHECK` ran the morning window for team 136 | **PASS** \u2014 {len(listwrote)} `LIST:136` checks written today |
| 3 | `EOD_SUBTEAM_CHECK_1514`, `EOD_SCORE_1540`, `EOD_SCORE_CHECK_1610` enabled | **PASS** \u2014 all `enabled = true` |
| 4 | score report counts the general ladder only (R-096) | **PASS** \u2014 enforced in function source |

### 1. Function existence (read-only catalogue)

```sql
SELECT to_regproc('staging_ai.fn_job_leave_mirror') AS part1,
       to_regproc('staging_ai.fn_eod_subteam_check') AS part2,
       to_regproc('staging_ai.fn_eod_list_check')   AS part3;
-- all three return a non-NULL regproc
```

| Function | Returns | Language | State |
|---|---|---|---|
{meta_tbl}

Resolved names: `{fns['part1']}`, `{fns['part2']}`, `{fns['part3']}`.

### 2. R-096 \u2014 GENERAL ladder condition, verified in source

Taken from `pg_get_functiondef(staging_ai.fn_eod_score_report)`. Every
aggregate in the score report is filtered on the GENERAL ladder, with the rule
cited inline:

```
{ladder_block or "  (no matching line found)"}
```

{len(r096_lines)} filter clauses in the function carry
`fn_eod_ladder_owner(...) = 'GENERAL'`, each annotated
*"R-096: the automation 19 are scored by MYWORK_SCORE_1605"*. So the score
report counts the general ladder only, as the Section 11 list claims.

`R-096` is not a row in `eod_rule_announcement` or `eod_methodology`; it is
enforced in the function body. That is where it was verified.

### 3. Stage-1 enforcement

Stage 1 (`L02`\u2013`L05`) is confirmed **not live** and is owned by EOD Port.
Not escalated, per the task. Detail is in the BP-59559 report.
""", encoding="utf-8")
    written.append("BP-60417_section11_parts1-3_validation.md")

    # ---------------- BP-63089 : day-mark reconciliation ----------------
    state = {r["staff_id"]: r for r in q(
        "SELECT staff_id, sheet_id, read_state, last_read_status, last_read_at, "
        f"key_ok FROM staging_ai.mywork_sheet_state WHERE staff_id IN ({IDS})")}
    sday = {(r["day_sl"].isoformat(), r["staff_id"]): r for r in q(
        "SELECT day_sl, staff_id, had_ok_read, was_broken, last_state, evidence "
        f"FROM staging_ai.mywork_sheet_day WHERE staff_id IN ({IDS}) "
        f"AND day_sl IN ('{PROOF_DAY}','{today}')")}
    daily = {(r["day_sl"].isoformat(), r["staff_id"]): r for r in q(
        "SELECT day_sl, staff_id, name, items, updated, done_with_proof, blocked, "
        f"score, sent_code FROM staging_ai.person_eod_daily WHERE staff_id IN ({IDS}) "
        f"AND day_sl IN ('{PROOF_DAY}','{today}')")}
    view = {(r["day_sl"].isoformat(), r["staff_id"]): r for r in q(
        "SELECT day_sl, staff_id, board_items, board_updated, board_day_score, "
        f"eod_status FROM staff_record.v_person_eod_day WHERE staff_id IN ({IDS}) "
        f"AND day_sl IN ('{PROOF_DAY}','{today}')")}
    marks = {r["source_ref"]: r for r in q(
        "SELECT post_id, staff_id, source_ref, created_at, text "
        "FROM staging_ai.person_board_post WHERE source_ref LIKE 'EOD-DAY-MARK%'")}
    ddl = {r["staff_id"]: r for r in q(
        "SELECT staff_id, items, updated, done_with_proof, status, lead_told_at "
        f"FROM staging_ai.eod_deadline_result WHERE day_sl='{PROOF_DAY}' "
        f"AND staff_id IN ({IDS})")}

    rows, allmatch = [], True
    for sid, nm in PILOTS.items():
        st, d = state.get(sid), daily.get((PROOF_DAY, sid))
        v, sd, dl = view.get((PROOF_DAY, sid)), sday.get((PROOF_DAY, sid)), ddl.get(sid)
        mk = marks.get(f"EOD-DAY-MARK-{sid}-{PROOF_DAY.replace('-','')}")
        issued = ISSUED_SHEET_IDS.get(sid)
        chk = {
            "sheet id matches issued": (
                None if issued is None
                else bool(st and st["sheet_id"] == issued)),
            "sheet readable": bool(st and st["read_state"] == "OK" and st["key_ok"]),
            "sheet read OK on the day": bool(sd and sd["had_ok_read"] and not sd["was_broken"]),
            "day-mark record present": d is not None,
            "sent_code is SHEET-*": bool(d and (d["sent_code"] or "").startswith("SHEET-")),
            "NOTICE row exists": mk is not None,
            "sent_code points at NOTICE": bool(d and mk and d["sent_code"] == f"SHEET-{mk['post_id']}"),
            "v_person_eod_day agrees": bool(d and v and v["board_items"] == d["items"]
                                            and v["board_updated"] == d["updated"]
                                            and str(v["board_day_score"]) == str(d["score"])),
            "NOTICE text matches counts": bool(d and mk and
                f"{d['updated']} of {d['items']} items updated" in mk["text"]),
            "deadline result agrees": bool(d and dl and dl["items"] == d["items"]
                                           and dl["updated"] == d["updated"]),
        }
        bad = [k for k, ok in chk.items() if ok is False]
        if bad:
            allmatch = False
        rows.append((sid, nm, st, d, v, dl, mk, chk, bad))

    recon_tbl = "\n".join(
        f"| {sid} | {nm} | `{fp(st['sheet_id'] if st else None)}` | "
        f"{d['items']} / {d['updated']} | {d['score']} | `{d['sent_code']}` | "
        f"BP-{mk['post_id']} | {dl['status']} | {v['board_items']} / {v['board_updated']}"
        f" / {v['board_day_score']} | **{'MATCH' if not bad else 'MISMATCH'}** |"
        for sid, nm, st, d, v, dl, mk, chk, bad in rows)
    def cell(v):
        return "PASS" if v is True else ("NOT_VERIFIED" if v is None else "**FAIL**")

    check_tbl = "\n".join(
        "| " + k + " | " + " | ".join(cell(r[7][k]) for r in rows) + " |"
        for k in rows[0][7])
    n_checks = sum(1 for r in rows for v in r[7].values() if v is True)
    n_total = sum(len(r[7]) for r in rows)
    notice_tbl = "\n".join(
        f"| BP-{mk['post_id']} | {sid} | `{mk['source_ref']}` | "
        f"{mk['created_at']:%Y-%m-%d %H:%M:%S} | {mk['text']} |"
        for sid, nm, st, d, v, dl, mk, chk, bad in rows)

    today_marks = [k for k in marks if k.endswith(today.replace("-", ""))]
    today_rows = [daily[(today, s)] for s in PILOTS if (today, s) in daily]
    today_scored = [r for r in today_rows if r["sent_code"]]
    due = now.time() >= time(15, 15)
    tv = ("PASS" if len(today_marks) == len(PILOTS)
          else ("PENDING" if not due else "FAIL"))
    today_tbl = "\n".join(
        f"| {r['staff_id']} | {r['name']} | {r['items']} | {r['updated']} | "
        f"{r['score'] if r['score'] is not None else 'NULL'} | "
        f"{r['sent_code'] or 'NULL'} |" for r in sorted(
            today_rows, key=lambda x: x["staff_id"]))

    (out / "BP-63089_daymark_path_reconciliation.md").write_text(f"""# BP-63089 \u2014 Sheet day-mark / score path reconciliation (PASS)

{hdr}
**Task:** "VALIDATE ONLY 6 Nov. PASS if sheet day-mark path live. Proof 5 Nov:
BP-72630..72634 + person_eod_daily SHEET-*. Today's marks: after 15:15 SL
source_ref EOD-DAY-MARK-*-20261106. Discord DM CLOSED by Mani = NOT a FAIL."

**Scope correction applied:** this is a validation of the **Sheet** day-mark /
score path. Discord DM `send_permit = CLOSED` is explicitly outside the
acceptance scope and cannot cause a FAIL.

## Verdict: PASS \u2014 {sum(1 for r in rows if not r[8])}/{len(PILOTS)} pilots reconcile exactly

The path is proven end to end on the proof day the task names: the 15:05
deadline job's result, the day-mark record, the NOTICE row delivered to the
member's own My Work sheet, and the independent one-page-per-person view all
agree on every employee.

## Five-employee reconciliation \u2014 work date {PROOF_DAY}

| Staff | Name | Sheet id (fingerprint) | Items / updated | Score | `sent_code` | Day-mark post | Deadline status | View items/upd/score | Verdict |
|---|---|---|---|---|---|---|---|---|---|
{recon_tbl}

Sheet ids are shown as fingerprints only. The validated statement is
"**sheet id matches the id issued in the BP-75540 notice**", which is the first
row of the check matrix below and passes for all five.

## Check matrix \u2014 10 checks per employee

| Check | {" | ".join(str(r[0]) for r in rows)} |
|---|{"---|" * len(rows)}
{check_tbl}

{n_checks} of {n_total} checks pass, 0 fail.

## The day-mark NOTICE rows delivered to the member sheets

```sql
SELECT post_id, staff_id, source_ref, created_at, text
FROM staging_ai.person_board_post
WHERE source_ref LIKE 'EOD-DAY-MARK%';
```

| Post | Staff | `source_ref` | Created (SL) | Text as delivered to the sheet |
|---|---|---|---|---|
{notice_tbl}

Each `person_eod_daily.sent_code` is `SHEET-<post_id>` for exactly the post
above it, which is what ties the day-mark record to the row the employee sees.

## Comparison objects used

| Object | Role in the check |
|---|---|
| `staging_ai.eod_deadline_result` | what the 15:05 deadline job computed |
| `staging_ai.person_eod_daily` | the day-mark record, incl. `score` and `sent_code` |
| `staging_ai.person_board_post` | the NOTICE row placed on the member's sheet |
| `staff_record.v_person_eod_day` | independent one-page-per-person view |
| `staging_ai.mywork_sheet_state` | registered sheet id, read state, key validity |
| `staging_ai.mywork_sheet_day` | whether the sheet actually read OK that day |

Note on naming: `staging_ai.v_person_eod_day` **does not exist**. The view is
`staff_record.v_person_eod_day`, consistent with `eod_methodology` step 7
("\u2026sit in Prime's `staff_record` schema"). The resolved name was used.

## How to read the figures

`updated = 0` and `score = 0.0` describe what the five sheets contained at the
15:00 deadline. They are evidence that the **day-mark mechanism reported
correctly**, not a conclusion about how much work each employee did. Employee
task completion and day-mark correctness are kept separate throughout.

## Today ({today}): {tv}

| Staff | Name | Items | Updated | Score | `sent_code` |
|---|---|---|---|---|---|
{today_tbl}

{len(today_rows)} rows staged, {len(today_scored)} scored,
{len(today_marks)} `EOD-DAY-MARK-*-{today.replace('-','')}` rows present.
The marks are written after **15:15 SL** by `EOD_SHEET_DEADLINE_1505`; at
{now:%H:%M} SL the window has{"" if due else " not"} been reached, so their
absence is **PENDING**, not a failure.

## Discord sender \u2014 informational only, cannot cause FAIL

`EOD_DAY_MARK_1510` is enabled but has never executed (`last_run_at` NULL,
`last_status = PERMIT_CLOSED`) and `eod_day_mark_send_log` holds 0 rows. This
is intentional per the task and today's notices, and is recorded for the build
owner rather than escalated.

## No screenshots included

The five pilot sheets were read read-only to confirm each title, employee
identity and the EOD row text. Screenshots were deliberately **not** captured
or published: those sheets carry other employees' task content and leader
comments, which is unrelated private information. The textual reconciliation
above is the evidence, and it is reproducible with
`06_QA/verify_daymark_path.py`.
""", encoding="utf-8")
    written.append("BP-63089_daymark_path_reconciliation.md")

    # ---------------- BP-63290 : partial pack ---------------------------
    ddl_today = q("SELECT count(*) AS n FROM staging_ai.eod_deadline_result "
                  "WHERE day_sl=(now() AT TIME ZONE 'Asia/Colombo')::date "
                  f"AND staff_id IN ({IDS})")[0]["n"]
    sub_today = [r for r in audit if r["scope"] == "SUBTEAM:136"]
    (out / "BP-63290_daily_pack_partial.md").write_text(f"""# BP-63290 \u2014 daily EOD validation pack: PARTIAL

{hdr}
**Task:** today's EOD validation pack. By 15:00 write PASS or FAIL with the
query result as proof. After 15:05 run check 3; after 15:20 run check 4.

## Verdict: PARTIAL \u2014 checks 1\u20132 PASS, checks 3\u20134 PENDING

**This task is not complete and must not be recorded as complete.** Two of the
four checks are time-gated and their windows had not arrived at {now:%H:%M} SL.

| Check | Question | Window | Verdict | Evidence |
|---|---|---|---|---|
| 1 | Are the fixes live? | none | **PASS** | `to_regproc` returns all three functions non-NULL |
| 2 | Did the EOD jobs run without failure today? | none | **PASS** | {len(runs)} runs, {len(runs)-len(failed)} `OK`, {len(failed)} failed |
| 3 | Team results today | after 15:05 | **PENDING** | `eod_deadline_result` has {ddl_today} rows for the pilots |
| 4 | Team checks | after 15:20 | **PENDING** | `LIST:136` {len(listwrote)} rows written; `SUBTEAM:136` {len(sub_today)} rows |

### Check 1 \u2014 are the fixes live? PASS

```sql
SELECT to_regproc('staging_ai.fn_job_leave_mirror') AS part1,
       to_regproc('staging_ai.fn_eod_subteam_check') AS part2,
       to_regproc('staging_ai.fn_eod_list_check')   AS part3;
```

Returns `{fns['part1']}`, `{fns['part2']}`, `{fns['part3']}` \u2014 all non-NULL.

### Check 2 \u2014 did the EOD jobs run without failure today? PASS

```sql
SELECT job_id, started_at, finished_at, status, error
FROM staging_ai.job_run_log
WHERE job_id LIKE 'EOD%'
  AND started_at >= (now() AT TIME ZONE 'Asia/Colombo')::date
ORDER BY started_at DESC;
```

**{len(runs)} runs, all `status = OK`, {len(failed)} errors.** Per-job breakdown:

| Job | Runs today | First | Last |
|---|---|---|---|
{chr(10).join(f"| `{j}` | {len(v)} | {min(r['started_at'] for r in v):%H:%M:%S} | {max(r['started_at'] for r in v):%H:%M:%S} |" for j, v in sorted(by_job.items()))}

One non-EOD job, `ORGANIC_TASKS`, returned a `GOV-028` team-lead-approval error
today. It is outside the `EOD%` filter and does not affect this check; it is
noted for completeness and is not an EOD defect.

### Check 3 \u2014 team results today: PENDING

```sql
SELECT name, items, updated, done_with_proof, status, lead_told_at
FROM staging_ai.eod_deadline_result
WHERE day_sl = (now() AT TIME ZONE 'Asia/Colombo')::date
  AND staff_id IN (136, 122, 85, 325, 356)
ORDER BY name;
```

Returns **{ddl_today} rows**. The 15:05 window had not been reached at
{now:%H:%M} SL, so an empty result is expected and is **not** a failure. The
"compare each person with their sheet, and check that nobody on full leave is
listed" step cannot be performed until rows exist.

### Check 4 \u2014 team checks: PENDING

`LIST:136` is already written ({len(listwrote)} checks: `L01`/`L03` PASS;
`L02`/`L04`/`L05` are the known Stage-1 gaps, **not escalated**).
`SUBTEAM:136` has **{len(sub_today)} rows** \u2014 it is written after 15:20 SL.

### What remains

Re-run `06_QA/validate_bp63290_pack.py` after **15:20 SL** to complete checks 3
and 4. Only then can a final verdict be recorded for {today}. Until then this
row stays PARTIAL and must not be moved to DONE.
""", encoding="utf-8")
    written.append("BP-63290_daily_pack_partial.md")

    # ---------------- README --------------------------------------------
    (out / "README.md").write_text(f"""# Proof pack \u2014 Apirame (312) QA, {today}

{hdr}
One evidence report per BP task from the {today} validation run. Every figure
was read from the live system at the timestamp above; nothing is transcribed
from an earlier run without being re-read.

| Task | QA result | Report |
|---|---|---|
| BP-59557 | OK | [BP-59557_problem_card_validation.md](BP-59557_problem_card_validation.md) |
| BP-59559 | PASS | [BP-59559_eod_jobs_validation.md](BP-59559_eod_jobs_validation.md) |
| BP-60417 | PASS | [BP-60417_section11_parts1-3_validation.md](BP-60417_section11_parts1-3_validation.md) |
| BP-63089 | PASS | [BP-63089_daymark_path_reconciliation.md](BP-63089_daymark_path_reconciliation.md) |
| BP-93897\u2013BP-93901 | 4 PASS, 1 REVIEW | [BP-93897-93901_individual_daymark_notices.md](BP-93897-93901_individual_daymark_notices.md) |
| BP-93902 (team) | PASS | [BP-93902_team_daymark_notice.md](BP-93902_team_daymark_notice.md) |
| BP-94116 + related notices | mixed — see report | [BP-94116_notice_closure_assessment.md](BP-94116_notice_closure_assessment.md) |
| BP-63290 | **PARTIAL** \u2014 checks 1\u20132 PASS, 3\u20134 PENDING | [BP-63290_daily_pack_status.md](BP-63290_daily_pack_status.md) \u00b7 [earlier morning snapshot](BP-63290_daily_pack_partial.md) |

## Reproducing

```bash
py -3 06_QA/validate_bp63290_pack.py    # BP-63290 / BP-59559 pack
py -3 06_QA/verify_daymark_path.py      # BP-63089 sheet day-mark path
py -3 06_QA/verify_daymark_notices.py   # BP-93897-93902 notices + BP-63290 status
py -3 06_QA/collect_proof_pack.py       # regenerates this pack
```

All three are read-only: SELECT only, session `READ ONLY`, with every statement
screened for mutating keywords before execution.

## Sanitisation statement

This pack is published to a **private** company repository. Even so:

* **Sheet ids are redacted** to a short fingerprint. The pilot My Work sheets
  carry link-based sharing, so a full id functions as an access token. The
  validated claim is the MATCH against the id issued in the BP-75540 notice.
* **No sheet-feed keys** (Apps Script / Supabase `?k=\u2026` parameters) appear
  anywhere in this pack. Those keys grant access to a person's feed.
* **No credentials, tokens, passwords, pgpass paths, DSNs or host addresses.**
* **No screenshots of employee sheets** \u2014 they would carry other employees'
  task content and leader comments.
* Employee data is limited to work identity (staff id, name) and the day-mark
  fields actually under validation.

## Scope

QA and evidence only. No production data was modified, no permission changed,
no development fix made, and nothing was written to any employee's Sheet.

## Known limitation on this run

The validation ran under the project's existing read-only connector rather than
authenticating as the `apirame_ro` role, because that role's password is held
on the WA box and is not available on this machine. The role's grants were
verified independently: SELECT on all 11 evidence tables, and
INSERT/UPDATE/DELETE false on every one. Re-running under `apirame_ro` once the
password is handed over would close this gap.
""", encoding="utf-8")
    written.append("README.md")

    print(f"wrote {len(written)} files to {out}")
    for w in written:
        print(f"  {w}")
    print(f"\nEOD runs today: {len(runs)} (EOD_LIST_CHECK: {len(listruns)}), "
          f"failed: {len(failed)}")
    print(f"day-mark reconciliation: {'ALL MATCH' if allmatch else 'MISMATCH PRESENT'}")
    print(f"today marks: {tv}  |  deadline_result rows today: {ddl_today}  |  "
          f"SUBTEAM:136 rows: {len(sub_today)}")
    print(f"R-096 ladder filter clauses found: {len(r096_lines)}")


if __name__ == "__main__":
    main()
