# BP-59557 — problem card validation (OK)

**As of:** 2026-11-06 10:19:44 Asia/Colombo  
**Validator:** Apirame (312) — validate / verify only  
**Source:** `order_management_copy` (PostgreSQL 18.6), read-only SELECT (session READ ONLY + statement screening)  
**Sanitised:** no credentials, tokens, sheet-feed keys, DSNs or host addresses; Sheet ids reduced to fingerprints

**Task text:** "Check and confirm (about 5 minutes): type OK in A when the
drafted PROBLEM lines match."
**Acceptance:** OK if the documented PROBLEM / VALIDATION / HOW match source;
CHALLENGE with an exact reason if they do not.

## Verdict: OK — all three match, nothing to challenge

| Claim under validation | Verified against | Result |
|---|---|---|
| 5 commits on 3 Nov 2026 | `git log` in the ASIN advisor repository | **5 commits** — matches |
| PROOF commit `84c2d0d2` exists, 9 files | `git show --stat 84c2d0d2` | hash `84c2d0d2be90d6fa77456462d7ac46c4d4f13039`, dated **2026-11-03 17:24**, `9 files changed, 667 insertions(+), 212 deletions(-)` |
| HOWWORK source table populated | live read-only count, see below | **populated** |
| Test suite 47/47 | repo handover text | confirmed, see below |
| Output validation 92/92 | repo handover text | confirmed, see below |

### The five commits of 3 Nov 2026

```
84c2d0d 2026-11-03 17:24 Simplify the interface: a five-section ASIN sheet and an eight-card overview
f4c8dfc 2026-11-03 17:01 Compact the Executive Overview and collapse the explanatory prose
8023068 2026-11-03 16:51 Executive Overview: 43 cards to 14, driven by the specification
5298aec 2026-11-03 15:09 Tests to 47/47: de-pin the restated anchor, cover feasibility and November MTD
8cfe0cd 2026-11-03 14:56 Single-source PH Net Sales, target feasibility, and November sales visibility
```

### PROOF commit

```
84c2d0d2be90d6fa77456462d7ac46c4d4f13039
2026-11-03 17:24

 07_Validation/scripts/diffsnap.py                  |  86 +++-
 09_Handover/v032b_Simplified_Interface_Handover.md | 160 +++++++
 automation/generate_dashboard.py                   | 508 +++++++++++++++------
 automation/js_harness.js                           |   1 +
 automation/process_data.py                         |   7 +-
 automation/recommendations.py                      |  50 +-
 automation/run.py                                  |  14 +-
 automation/tests.py                                |  18 +-
 automation/validate_dashboard.py                   |  35 +-
 9 files changed, 667 insertions(+), 212 deletions(-)
```

### 92/92 and 47/47 — exact document sections

`git grep -n "92 of 92" HEAD -- 09_Handover`:

```
HEAD:09_Handover/v030_Feasibility_And_November_Sales_Handover.md:7:validation **92 of 92**, test suite **47 of 47**.
HEAD:09_Handover/v030_Feasibility_And_November_Sales_Handover.md:215:* **Output validation: 92 of 92** (79 before, 13 added):
```

`git grep -n "47 of 47" HEAD -- 09_Handover`:

```
HEAD:09_Handover/v030_Feasibility_And_November_Sales_Handover.md:7:validation **92 of 92**, test suite **47 of 47**.
HEAD:09_Handover/v031_Executive_Overview_Cleanup_Handover.md:5:validation **100 of 100**, test suite **47 of 47**.
HEAD:09_Handover/v032_Compact_Overview_Handover.md:4:(5,543,249 bytes). Output validation **100 of 100**, tests **47 of 47**.
HEAD:09_Handover/v032b_Simplified_Interface_Handover.md:9:Output validation **101 of 101** Â· tests **47 of 47** Â· 218/218 rows and images Â·
```

Both figures are stated in
`09_Handover/v030_Feasibility_And_November_Sales_Handover.md`:
line 7 — "output validation **92 of 92**, test suite **47 of 47**", and
line 215 — "**Output validation: 92 of 92** (79 before, 13 added)".
Commit `5298aec` of 3 Nov 15:09 is titled "Tests to 47/47", which is the
change that produced the 47/47 figure.

### Why an earlier REVIEW on this row was withdrawn

A 5 Nov draft recorded that "92/92" was contradicted because the repository
reported 90/90 and "92 appears nowhere". That was wrong. 90/90 belongs to
`07_Validation/results/ASIN_Data_Validation_Report.md`, the **v001** report of
27 Oct, which v030 superseded. The count rose with the releases:
v001 90/90 → v030 **92/92** → v031 100/100 → v032b 101/101.
The card describes the 3 Nov work, which is the v030 release, so 92/92 is the
correct figure for it.

### HOWWORK source table — live reading

`ph_dashboard.public.analytics_phnetsalesasin` (read-only, via the PH
dashboard connection):

| Measure | Value as of this run |
|---|---|
| Rows | 187,264 |
| Distinct ASINs | 19,019 |
| Distinct PH users | 25 |
| Period range | 2022-06-01 to 2026-11-01 |

Read via: PH dashboard MCP, read-only (no DSN route from this host), at 2026-11-06 10:1x SL.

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
own date is **2026-11-03 17:24**. The 9-file count is unchanged and correct.
