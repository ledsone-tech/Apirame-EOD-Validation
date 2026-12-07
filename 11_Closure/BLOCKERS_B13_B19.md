# Blockers B-13 … B-20 — raised 2026-12-07 (afternoon)

*(File name says B19; B-20 was added the same afternoon and is at the end.)*

Raised after the real source was identified: the Amazon Team EOD Review System
writes to **Firestore** (`<firestore-project, in the git-ignored config>`, collection `eod_tasks`), and the
Google Sheet is a filtered copy of it. Full evidence:
`02_Discovery/PHASE_A2_WEBSITE_FINDINGS.md`.
B-01 … B-12 remain in `BLOCKERS.md`; B-03 and B-05 carry dated updates there.

---

### B-13 · No service credential for Firestore — blocks every scheduled run
**Blocks:** Phase D, and any 09:00 integration.
**Evidence:** today's read was authenticated with a **person's email and
password**, supplied by the requester in the task brief. That is acceptable for
a one-off authorised investigation and unacceptable for a scheduled job: the
job would break the moment the password changes, and it would act with a named
employee's full `admin` rights over everybody's records.
**Also:** those credentials were pasted as plain text into a chat transcript.
**They should be rotated.** They were not written to any file in this project.
**Unblocked by:** a Firebase **service account** scoped read-only to
`eod_tasks`, issued by whoever owns project `<firestore-project, in the git-ignored config>`, delivered as a
file under `~/.eod_secrets/` (never in a repository, never in a chat message).
**Who:** the owner of the Firebase project.

**UPDATE 2026-12-07 (afternoon) - the code side is done; only the key is owed.**
`automation/firestore_reader.py` resolves a credential in the order
`$AH_FIRESTORE_CRED_FILE` -> `~/.eod_secrets/ah_firestore_reader.json` -> ADC,
and **has no email/password code path at all** (a test asserts that). Run it and
it prints the exact IAM action and exits 3. The precise ask for the Firebase
administrator:

```
gcloud iam service-accounts create ah-eod-reader --project <firestore-project, in the git-ignored config>
gcloud projects add-iam-policy-binding <firestore-project, in the git-ignored config> \
    --member serviceAccount:ah-eod-reader@<firestore-project, in the git-ignored config>.iam.gserviceaccount.com \
    --role roles/datastore.viewer
gcloud iam service-accounts keys create \
    "C:\Users\LED 222\.eod_secrets\ah_firestore_reader.json" \
    --iam-account ah-eod-reader@<firestore-project, in the git-ignored config>.iam.gserviceaccount.com
```

`roles/datastore.viewer` is the whole grant: Firestore read, no write, and no
reach into Drive, Sheets, Storage or Firebase Auth. **No Firestore security rule
needs to change** - a service account authenticates through IAM and bypasses
rules - so B-14 does not block this. Also verified: the supplied `firebase.txt`
is the **public web config**, not a credential, and the reader refuses it
explicitly with that wording.

---

### B-14 · Firestore security rules are unknown
**Blocks:** any statement about how safe a credential is, and B-18.
**Evidence:** rules are not readable through the data API, and this account has
no console access to the project. The client bundle also contains
`createUserWithEmailAndPassword`, so self-registration may be possible unless
the rules forbid it.
**Why it matters:** the whole authorisation model observed in the app
(`settings_access` → `role` → which teams you see) is **client-side**. If the
rules are permissive, any signed-in account can read or write any document in
`eod_tasks` regardless of what the UI shows it.
**Unblocked by:** somebody with project access exporting the rules for review.

---

### B-15 · Two task types are silently removed from every downstream system
**Blocks:** any claim that the Google Sheet, `registry.team_eod`, or the pilot's
TAB 01 is a complete record of AH work.
**Evidence:** `eod_tasks/settings_app.sheetSkipTypes = ["Note","Team Related
Tasks"]`, set 2026-12-05 by the super user. Demonstrated: 2026-12-03 staff 27
has **10** task rows in Firestore and **9** in the sheet — the missing row is
`TRT001`, type *Team Related Tasks*. Across all 292 sheet rows there is not one
row of either type.
**Unblocked by:** a business decision, one of —
(a) widen the export so nothing is dropped;
(b) read Firestore directly and treat the sheet as a convenience copy
    (this pilot's recommendation);
(c) accept the gap, in writing, and label every downstream report
    *"excludes Note and Team Related Tasks"*.
**Who:** AH Team Lead plus whoever owns the EOD reporting requirement.

---

### B-16 · The sheet export cannot detect its own failure
**Blocks:** trusting the sheet, or `registry.team_eod`, as a complete copy at
any moment.
**Evidence:** the website posts each save to the Apps Script web app with
`fetch(…, {mode:"no-cors"})`. The browser **cannot read the response** by
design, so an HTTP 500, a quota rejection, a revoked deployment or a wrong
shared key all look exactly like success. There is no retry, no queue and no
log at that hop.
**Consequence:** a row can exist in Firestore and never arrive in the sheet,
permanently, with nothing anywhere recording that it did not.
**Unblocked by:** either read Firestore directly (B-15 option b), or add a
verified delivery check at that hop. The first costs nothing and removes the
problem.

---

### B-17 · One roster member has no login
**Blocks:** holding that person responsible for her own EOD, and any
"who filed this" attribution.
**Evidence:** `settings_access` lists six active accounts; **staff 37 is not one
of them**, yet day documents exist in her name (e.g. `2026-12-07_staff 37`,
written 2026-11-23). Somebody else writes them.
**Unblocked by:** either issue her an account, or record formally who files on
her behalf and from when.

---

### B-18 · No least-privilege role is in use
**Blocks:** any attribution of a record to the person who did the work; and it
is the explanation for the attribution anomaly found in the morning pilot.
**Evidence:** of six active accounts, **five are `admin` and one is `super`**;
the app's own `user` role (restricted to ticked teams) is used by nobody. Every
admin can read and write every Amazon employee's EOD records. One person's rows
were in fact last saved by a different account.
**Unblocked by:** a role review by the AH Team Lead — members on `user`, leads
on `admin`. Note this is only enforceable once B-14 is answered.

---

### B-19 · Two other teams' EOD data reaches no PH system
**Blocks:** nothing in *this* pilot — recorded because somebody should own it.
**Evidence:** `eod_tasks/settings_teams` holds an **Inventory Team** (4 members)
and a **PPC Team** (4 members) using the same application, and
`sheetSkipTeams = ["ppcteam","inventory"]` means none of their EOD data is
exported anywhere. Eight people's daily records exist only inside Firestore.
**Unblocked by:** a decision on whether those teams are in scope for EOD
validation. **Out of scope for the Amazon pilot** — raised, not acted on.


---

### B-20 · A closed work date is MUTABLE, so "read yesterday at 09:00" is not safe on its own
**Blocks:** the 09:00 integration plan in `PHASE_A2_WEBSITE_FINDINGS.md` §7 as
written. It does **not** block it outright — it adds a required drift check.
**Evidence, observed live on 2026-12-07 between two reads 18 minutes apart:**
the day document for **2026-12-04** (created 2026-12-04 03:52Z) was last written
**2026-12-07 06:05Z — 11:35 Asia/Colombo, three days later.** Two task rows had
been added to that closed day:

| Task ID | Type | `at` recorded on the row | Status |
|---|---|---|---|
| `AH002` | Account Health Related | **11:31** | in progress |
| `LI001` | **Listing Issues** | **11:23** | in progress |

Both `at` values are **today's** clock sitting on a 2026-12-04 row. The task
type `LI - Listing Issues` did not exist at 11:00 — it was created in
`settings_task_types` at 05:53Z the same morning. A second person's 2026-12-04
document was also rewritten at 10:09 SL today.

**Three consequences:**
1. `at` is definitively **not** a filing time, on any row, of any age. It is
   whatever the clock said when somebody typed it. This closes out the last
   hope attached to B-05.
2. The counts disagree across layers *for a date everybody considers closed*:
   Firestore now holds **10** rows where the Google Sheet and
   `registry.team_eod_daily` both hold **8**. Neither downstream copy is wrong
   — they are simply older than the source.
3. A previous-day read taken at 09:00 can be invalidated later the same day, so
   a single read is not a reliable record of a closed day.

**Unblocked by:** either (a) a drift check — store the day document's server
`_updateTime` with each reading and re-read any date whose `_updateTime` has
moved, reporting the change rather than overwriting silently; or (b) a business
rule that freezes a work date after some cutoff, which the application has no
mechanism to enforce today. (a) is the pilot's recommendation and is cheap: the
builder already emits `(dx) Edited after the work date?` and the reconciliation
cell now names the edit when it explains a mismatch.
**Who:** (a) is implementation, no approval needed beyond B-13. (b) is a
business decision for the AH Team Lead.
