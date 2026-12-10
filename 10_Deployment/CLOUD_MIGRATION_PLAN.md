# Publishing while the PC is off — a no-cost migration plan

**Status: PLAN. Nothing here is deployed. PC-off publishing is NOT
supported today and must not be reported as supported.**

Written 2026-12-10, alongside the Windows pilot
(`automation/install_team18_autopublish_task.ps1`), which is explicitly
temporary.

---

## 1. What actually stops working when the PC is off

Six scheduled tasks, all `LogonType Interactive`, `RunLevel Limited` —
because S4U and Highest are not available on this machine. **Interactive
means they stop at logout, not only at shutdown.** A locked screen is
fine; a signed-out account is not.

| Job | Runs | Does |
|---|---|---|
| `Team18_Publish_Request_Worker` | 20s, `--live` | claims requests, calls `fn_task_submit`, writes BP refs |
| `Team19/20/22/23_Publish_Request_Worker` | 20s, `--live` | the same, per team |
| `DM_Publish_Request_Worker` | 20s, `--live` | the same, for Digital Marketing |
| `Team18_Autopublish` (pilot) | 10 min | issues Task IDs, creates requests |
| `Team18_Central_Queue_Publisher_1745/_0830` | daily | dry run; not live |
| `Team18_Assignment_QA_0900`, `_EOD_Validation_1500` | daily | the EOD checkpoints |

The hard part is not the schedule. It is that **the one database
credential these jobs hold is write-capable on every table, including
publisher authorisation**, which is precisely why it is not behind a
public URL today. Any cloud design has to answer "where does that
credential live, and who can make it act" before it answers "what fires
the timer".

---

## 2. Why the obvious options are rejected

**Vercel Cron.** The plan is Hobby: one cron a day, ±59 minutes, and
`maxDuration` 60s. A 20-second publishing loop is not expressible, and
the dashboard's own PostgreSQL session is opened `READ ONLY` at the
server on purpose. Upgrading is a paid scheduler, which was ruled out.

**Google Apps Script triggers.** Free, and already present in the
workbook — but Apps Script cannot reach PostgreSQL. It could create
requests; it cannot publish them. It also does not fire `onEdit` for API
writes, so it cannot react to the rows the dashboard and the bots
create, which are exactly the rows at issue.

**SL02 Ubuntu + systemd.** The right destination, and 38 unit files are
already prepared in `10_Deployment/sl02_systemd/`. Blocked on one thing
only: SL02 is reachable but **not authenticable** from here. No
credential, no key, no Tailscale membership. This is the cheapest path
to PC-off and the plan below treats it as Plan A.

---

## 3. Plan A — SL02 (preferred, no new cost)

Everything needed already exists. What is missing is access.

1. **Access**: an SSH key or Tailscale membership for SL02, and a
   decision on which account the units run as.
2. **Secrets**: the contents of `~/.eod_secrets` placed at
   `/etc/eod-secrets` with `0600`, owned by the service account. Nothing
   is committed; nothing is printed.
3. **Pilot one read-only job first** — `Team18_Assignment_QA_0900` —
   and leave the Windows copy registered but disabled, so a failure is a
   non-event.
4. **Prove it ran without the PC**: sign out of Windows entirely, and
   check SL02's journal and the workbook's `Daily Archive Index`.
5. **Then move the request workers**, one team at a time, Team 18 first.
6. **Duplicate execution is the risk that matters**, not downtime. Two
   workers on the same team would both claim `PUBLISH_REQUESTED` rows.
   Before enabling a team on SL02, its Windows task must be
   **Disabled**, verified `Disabled` by read-back, and the move
   confirmed by the heartbeat cell changing `run` id. Never both.
7. Keep `Team18_Autopublish` on Windows until its own verification has
   passed end to end, so only one unproven thing moves at a time.

**Rollback**: `systemctl disable --now` the unit, re-enable the Windows
task, confirm by heartbeat. The Windows jobs are not deleted at any
point in this plan.

---

## 4. Plan B — GitHub Actions (only if SL02 stays unreachable)

Free minutes on a private repository are finite but adequate for a
10-minute cadence; `schedule:` is also best-effort and skews under load,
which a 20-second worker cannot tolerate. So Plan B can host the
**autopublish** job and **not** the request worker:

* `.github/workflows/team18-autopublish.yml`, `schedule: "*/10 8-18 * * 1-5"`.
* Secrets as repository secrets: the Google credential JSON and the
  sheet id. **Not** the write-capable database DSN.
* It would issue Task IDs and create requests. Publication would still
  wait for a worker, so this is a partial move and must be described as
  one.

The honest consequence: Plan B alone does not give PC-off publishing. It
gives PC-off *enrolment*. Saying otherwise would be the exact claim this
document exists to prevent.

A hosted runner also means the Google credential leaves this machine.
That is a real decision for the account owner, not a detail.

---

## 5. What must be true before anyone reports PC-OFF support

Not one of these is true today.

- [ ] The relevant job runs on SL02 (or a hosted runner) on its schedule.
- [ ] It ran to completion with **Windows signed out**, not merely locked.
- [ ] Its evidence is visible in the place a human already checks — the
      workbook, not only a log on a server nobody opens.
- [ ] The Windows twin is `Disabled` and read back as `Disabled`, so the
      same team cannot be published twice.
- [ ] A rollback has been performed once, deliberately, and the heartbeat
      confirmed it moved back.
- [ ] For a publishing job: the database credential's new home is agreed,
      and the uniqueness migration
      (`05_Database/migrations/2026-12-10_queue_source_ref_unique.sql`)
      is applied — two machines able to publish is exactly the race the
      current single-writer lock relies on not existing.

That last point is the one that would be easiest to skip and most
expensive to get wrong. The serialization protecting publishing today is
"one machine, one lockfile". A second machine makes that false, and
there is no atomic guard underneath it yet.
