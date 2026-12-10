# 2026-12-10 (second session) — the daily PH source health cron, on Vercel Hobby

A separate session file on purpose: `memory/sessions/2026-12-10.md` was
already written by other work the same day, and another session was
committing to this branch while this ran.

Branch `feature/all-department-eod-dashboard`. My commits: **`50a9253`**
(the implementation), **`64ff43b`** (two measured corrections), **`1e5d2ac`**
(the production finding below). Pushed. Production live on `50a9253 +
1e5d2ac`, deployment `yarl-eod-validation-preview-ibxabo928` then remade —
see the final deployment id in the report.

Contract: `CONTRACT.md` §1.36. Operating notes:
`09_Documentation/PH_SOURCE_HEALTH_CRON.md`.

## What was built

`GET /api/cron/ph-source-health/`, `"schedule": "30 0 * * *"` (00:30 UTC =
06:00 Asia/Colombo). Read-only. One line per PH team: is the approved
workbook configured, reachable, and carrying EOD rows for the last working
day. `FRESH` / `STALE` / `UNAVAILABLE` / `NOT_CONFIGURED`, plus §5.1 exit
codes. No score, no PASS, no statement about any person.

- `04_Build/department_eod/source_health.py` — the decisions, plain Python,
  vendorable.
- `vercel_app/cron.py` — transport and `CRON_SECRET` authorisation only.
- 99 new tests in `06_QA/tests/test_source_health.py` (now 50) and
  `test_cron_ph_source_health.py` (53).

Suite on the deployed commit: **4648 passed, 2 failed, 42 skipped** — the
two failures are the documented pre-existing pair, confirmed by running the
whole suite on a clean worktree at `0548791` (**4549 passed, the same 2**).

## Three things this session learned the hard way

1. **A rate-limited read was reported as a deleted worksheet.** Minutes
   after the first deploy, teams 22 and 23 came back `UNAVAILABLE` with
   *"none of the requested tabs exists: EOD Summary"*; the next call read
   all five `FRESH`. `read_live` catches a failed per-tab fetch and appends
   the tab to `missing`, so **a blip and an absent worksheet produce the
   identical sentence** — survivable with five tabs, misleading with one.
   Now `TAB_UNREADABLE`, which says the two cannot be told apart here and
   which is likelier. `1e5d2ac`.
2. **The first smoke test leaked the secret it was proving could not be
   used.** The "a token in a query string is refused" probe sent the real
   `CRON_SECRET` in the URL; Vercel's request log and Django's access log
   both recorded it verbatim. The refusal worked; the probe did not. Secret
   rotated, deployment remade (the value is captured at **build time**),
   probe now sends a decoy. **Never demonstrate a refusal with the live
   credential.**
3. **`ph_teams.all_teams` is `lru_cache(maxsize=1)` and a test that calls
   it poisons the session.** Two new test files made four of
   `test_ph_workspace_render.py`'s tests fail, with nothing in the failure
   naming the cache. Any test resolving the real roster must
   `cache_clear()` both ways.

Also: Django's CSRF middleware answers **403** to every unsafe method
before the view's 405 is reached — measured, and both documents corrected
to say which layer refuses.

## Still owed

- **D1 is not satisfied for this work**, and none was drafted: §7 DM-7
  records D1 itself as `AWAITING REQUESTER CONFIRMATION`, and no
  requester-authored binary rule with a number and a date exists for a
  source health check. **D2 must be written by the developer with no LLM.**
  The S-series results are the developer's to file.
- **No durable run record, and none claimed.** No writable store exists
  (`apirame_ro`, §3.1, ephemeral filesystem). Evidence is Vercel's
  execution logs — bounded, operational, **not an audit store**.
- **The scheduled 00:30 UTC invocation has not happened yet.** Everything
  verified so far is a manual authenticated call. PC-independent scheduling
  is not proven until Vercel fires it itself, and Hobby precision is
  per-hour (±59 min), so it may land anywhere up to 01:29 UTC.
- A second session was committing to this branch throughout
  (`63a65e2`, `d30ad2b`, `8ae8812`: a six-worksheet reader, `ph_tabs.py`,
  a Today's Tasks tab). **Those are not deployed** — production was built
  from a clean worktree at `50a9253 + 1e5d2ac` on the owner's instruction,
  so that work is still waiting for whoever owns it to ship it.
