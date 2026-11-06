# BP-93902 — Utharsika team Day-Mark notice validation (2026-11-06)

**As of:** 2026-11-06 12:22:33 Asia/Colombo  
**Validator:** Apirame (312) — QA / read-only validation only  
**Source:** `order_management_copy` (PostgreSQL 18.6), SELECT only (session READ ONLY + statement screening)  
**Sanitised:** no credentials, tokens, sheet-feed keys, DSNs, host addresses or private Sheet URLs

## Team-level verdict: PASS

Notice BP-93902, `source_ref`
`EOD-TEAM-MARK-136-20261106`, written
11:51:51 SL, addressed to staff
136 (the team lead).

**Notice text:** Utharsika team EOD 6 Nov 2026 — team avg 0.0/10 (5 members). Sheet-only.

### Individuals as listed in the team notice

| Employee | Staff | Status | Score | Updated/Items | Proof |
|---|---|---|---|---|---|
| Utharsika | 136 | MISSING | 0.0/10 | 0/41 | 0 |
| Abinayaa | 122 | MISSING | 0.0/10 | 0/21 | 0 |
| Arudchelvi | 85 | MISSING | 0.0/10 | 0/26 | 0 |
| Jathisha | 325 | MISSING | 0.0/10 | 0/6 | 0 |
| SATHIYASIVAM YATHUSHAN | 356 | MISSING | 0.0/10 | 0/16 | 0 |

### Roster the notice is checked against

`staging_ai.sub_team_member` holds 4 member rows under lead
136; the lead is not a member row of their own team, so the roster is
4 + 1 = **5**, which is the member count the
notice states.

| Staff | Employee | Sub-team | Lead | Roster sign-off |
|---|---|---|---|---|
| 85 | Arudchelvi | Utharsika Team | 136 | **not signed off** |
| 122 | Abinayaa | Utharsika Team | 136 | **not signed off** |
| 325 | Jathisha | Utharsika Team | 136 | **not signed off** |
| 356 | SATHIYASIVAM YATHUSHAN | Utharsika Team | 136 | **not signed off** |
| 136 | Utharsika | Utharsika Team (lead) | — | — |

### Team checks

| Check | Result |
|---|---|
| team notice exists for the report date | PASS |
| team identity is the Utharsika Team | PASS |
| report date matches | PASS |
| all five expected employees listed | PASS |
| no duplicated employee entries | PASS |
| no employee outside the roster listed | PASS |
| member count matches the roster | PASS |
| each listed figure matches that employee's notice | PASS |
| team average reconciles with member scores | PASS |
| one day-mark notice per member, none missing | PASS |

### Aggregation

Member day scores from `person_eod_daily` for 2026-11-06:
85=0.0, 122=0.0, 136=0.0, 325=0.0, 356=0.0.
Mean = **0.0**, and the notice states
**0.0/10** over
**5** members.

Only the arithmetic mean of the member day scores was checked, because that is
the one aggregation the notice itself states. No scoring formula, weighting or
acceptance threshold was assumed or invented: none is defined in
`eod_methodology` or any rule table reachable read-only.

### Attribution integrity

5 day-mark notices were written for 2026-11-06 across all staff with
the `EOD-DAY-MARK-%-20261106` pattern. Of those,
5 belong to pilot members and
appear in the team notice; no roster outsider is listed, no employee appears
twice, and none of the five is missing.

### Limitation

Roster sign-off is still absent: every `sub_team_member` row carries
`confirmed_by = NULL` and `confirmed_at = NULL`, sourced from
"ph_dashboard 19 Oct". The membership is therefore *consistent with the
system's own roster* but has never been confirmed by a named human. That is a
pre-existing blocker for Suman, not a defect in this notice.
