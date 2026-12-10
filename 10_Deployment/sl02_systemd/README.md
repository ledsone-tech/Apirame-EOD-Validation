# SL02 — systemd replacement for the 26 Windows scheduled jobs

No Vercel Pro. No paid cron service. These are plain systemd timers and
services on the existing Ubuntu server, running the **existing** Python
and PowerShell scripts unchanged.

Built 2026-12-10 from the machine-captured audit
`07_Evidence/2026-12-10_automation_audit/scheduler_audit_full.json`.
Checked by `06_QA/tests/test_sl02_units.py` (34 tests), which pins every
trigger time, day mask and Friday-only variant against that audit.

```
build_units.py      the table — the single source of truth. Edit this.
units/              38 generated files. NEVER hand-edit.
install.sh          idempotent installer. Enables ONLY the pilot.
eod.env.example     template for /etc/yarl-eod/eod.env. No secrets here.
```

---

## 1. SSH reachability — checked, and what is missing

I checked without asking for or exposing any credential.

| | Result |
|---|---|
| Tailscale | **not installed** on this PC — no binary, no `ProgramData\Tailscale` |
| SSH client | present (`/usr/bin/ssh`) |
| `~/.ssh` | **`known_hosts` only — no private key of any kind** |
| `~/.ssh/config` | does not exist |
| Hosts ever connected to | exactly one: **`149.28.134.54`** |

Probing that host (no authentication attempted):

```
$ ssh -o BatchMode=yes -o ConnectTimeout=10 root@149.28.134.54 true
root@149.28.134.54: Permission denied (publickey,password).

remote software version OpenSSH_9.6p1 Ubuntu-3ubuntu13.20
```

And the DM database host, for comparison:

```
158.220.99.127  →  OpenSSH_9.6p1 Ubuntu-3ubuntu13.20
```

**So: reachable, Ubuntu 24.04 LTS, SSH answering — and not
authenticable from here.** The host key for `149.28.134.54` is already
trusted in `known_hosts`, so this PC has connected to it before, but the
key it used is gone or was never in `~/.ssh`.

I also could not confirm **which** host is SL02. Neither this repo nor
`~/.eod_secrets` contains the string `SL02` anywhere, and no checkout
references either IP.

### Exact missing access requirements

1. **Confirm which host is SL02** — `149.28.134.54`, `158.220.99.127`,
   or a third one. A hostname is enough.
2. **An SSH private key for the deploy account**, placed at
   `~/.ssh/id_ed25519` (mode 0600) on this PC, *or* its public half
   added to `~yarl/.ssh/authorized_keys` on SL02 for a key generated
   here. Either direction works; the second never moves a private key.
3. **The login account and whether it has `sudo`.** `install.sh` needs
   root to create `/etc/systemd/system` units, the `yarl` user and
   `/etc/yarl-eod`.
4. **Whether `pwsh` may be installed** (`apt install -y powershell`).
   Without it the two eBay units cannot run — their wrapper is
   PowerShell, and I have deliberately not re-implemented it, because
   that wrapper holds the collect/publish ordering, the `-DryRun`
   switch and the `RC_*` exit-code mapping. Re-writing it in `sh` would
   create a second publisher, which is the thing the brief forbids.
5. **Permission to copy the Google OAuth token** from
   `~/.eod_secrets/gsheets_token.json` to SL02. Read §3 first: a second
   browser consent can invalidate the first and would stop the Windows
   jobs *before* cutover.

Until 1–3 exist I cannot run `install.sh`, cannot start the pilot, and
cannot show you a run on SL02. Everything else is done and committed.

---

## 2. What the units preserve, and the three decisions behind them

### Verified actual trigger times — including the traps

| Unit | Fires | Windows task | Trap |
|---|---|---|---|
| `yarl-ph-0900` | Mon–Fri 09:00 | `Team18_Daily_0900_Validation` | **two actions, two checkouts** |
| `yarl-ph-evening-1715` | Mon–Fri **17:15** | `Team18_All_Teams_EOD_1755` | named 1755, fires 17:15 |
| `yarl-queue-publisher-evening` | **Mon–Thu 17:45 + Fri 17:25** | `…Publisher_1745` | Friday-only second trigger |
| `yarl-queue-reconcile-0830` | Mon–Fri 08:30 | `…Publisher_0830` | exit 3 is success |
| `yarl-gate-recovery@team18` | Mon–Fri `*:00/15` | `…_team18` | no TZ offset on Windows |
| `yarl-gate-recovery@team19` | Mon–Fri `*:03/15` | `…_team19` | staggered :48 |
| `yarl-gate-recovery@team20` | Mon–Fri `*:06/15` | `…_team20` | staggered :51 |
| `yarl-gate-recovery@team22` | Mon–Fri `*:03/15` | `…_team22` | staggered :03 |
| `yarl-gate-recovery@team23` | Mon–Fri `*:00/15` | `…_team23` | staggered :00 |
| `yarl-gate-recovery@dm` | Mon–Fri `*:06/15` | `…_dm` | staggered :06 |
| `yarl-dm-qa-0600` | Mon–Fri 06:00 | `DM_Assignment_QA_0600` | passes `--checkpoint 0900` |
| `yarl-dm-dashboard-evening` | **Mon–Thu 17:55 + Fri 17:25** | `DM_Dashboard_EOD_1755` | Friday-only |
| `yarl-dm-eod-1500` | Mon–Fri 15:00 | `DM_EOD_Validation_1500` | — |
| `yarl-ebay-baseline-1130` | **daily** 11:30 | `eBay_EOD_Baseline_1130` | daily, not Mon–Fri |
| `yarl-ebay-evening-1755` | **daily 17:55** | `eBay_EOD_Validation_1745` | named 1745 |
| `yarl-ah-1750` | Mon–Fri 17:50 | `Amazon_AH_Daily_1750_Collection` | — |
| `yarl-kind-general-watch` | daily 06:00 | `KIND_GENERAL_Morning_Watch` | **THE PILOT** |
| `yarl-ph-publish-worker@…` | daemon, `--interval 20` | `Team*_Publish_Request_Worker` | not a timer |
| `yarl-dm-publish-worker` | daemon, `--interval 60` | `DM_Publish_Request_Worker` | not a timer |
| 3 parity units | — | the 3 Windows-**disabled** jobs | installed, not enabled |

### `Timezone=Asia/Colombo` on every timer

Eight audited Windows triggers carry **no timezone offset**: all six
gate-recovery jobs, `eBay_EOD_Validation_1745` and the KIND watch. On
this PC that means local time, which happens to be Asia/Colombo. On a
default Ubuntu image it would mean UTC, moving those jobs by **5h30m** —
a 17:45 publish firing at 23:15, a 06:00 watch at 11:30. The zone is
pinned per timer so the host's own setting cannot change when a cutoff
fires. `test_eight_windows_triggers_carry_no_timezone_offset` holds
that count.

### `Persistent=false` on every timer

Not a preference — a correctness requirement. A systemd timer with
`Persistent=true` runs a missed job at boot, and for this system that
is a corruption, not a recovery: `assignment_facts_live` counts the
whole work date while `snapshot_at` is the cutoff, so a 14:00 replay of
the 09:00 key pulls tasks created after 09:00 into the 09:00 snapshot.
That is how BP-314501 (09:11) would have entered the 09:00 reading. A
missed run is recovered deliberately, with `--recover-archive`.

### A per-job cutover guard

Every unit that writes carries

```
ConditionPathExists=/etc/yarl-eod/cutover/<unit>.approved
```

Until that file exists the unit starts, finds the condition unmet, and
exits 0 having done nothing. Template units are guarded **per
instance** (`yarl-gate-recovery-team23.approved`), so one team can be
armed without arming the other five.

This is the structural answer to "do not run the old Windows and new
publishers against the same queue". Enabling a unit by accident cannot
double-publish, because arming it is a separate, per-job, auditable
act. It also makes rollback one `rm`.

### Everything else kept as-is

- **Gates and business rules**: untouched. The units invoke the same
  scripts, so `source_gate`, `key_is_spent`, `archive_pending`,
  `queue_validation`, `queue_rules`, `queue_intake`, the MD-067/MD-094
  checks and each team's `publish_earliest` all behave exactly as they
  do on Windows.
- **Idempotency**: untouched. `source_ref = TEAM18-QUEUE-<TMP id>` is
  built and looked up by the same code.
- **Retry**: the Windows restart policy is carried across as
  `Restart=on-failure` + `RestartSec` + `StartLimitBurst`
  (in `[Unit]`, where systemd has wanted them since v229).
- **Execution limits**: `RuntimeMaxSec` from each
  `ExecutionTimeLimit`. `PT0S` on the pollers becomes `infinity`.
- **Single instance**: Windows `IgnoreNew` becomes systemd's own
  behaviour — a timer will not start a service that is still running.
- **Audit logs**: `StandardOutput=append:` and `StandardError=append:`
  to `/var/log/yarl-eod/`. Appended, never truncated, which is what the
  gate-recovery wrapper relies on: a failure nobody watched is still
  there tomorrow. journald keeps a second copy.
- **Dry-run stays dry-run**: neither queue-publisher unit carries
  `--live`, matching the registered Windows actions. Two tests hold
  this, one on the units and one on the audit.
- **Nothing runs as root.** A dedicated `yarl` system user with
  `nologin`.

---

## 3. Install

```bash
# on this PC
scp -r 10_Deployment/sl02_systemd yarl@SL02:/tmp/

# on SL02
cd /tmp/sl02_systemd
sudo ./install.sh --verify-only     # parse-check, changes nothing
sudo ./install.sh                   # install + enable the PILOT only
```

Before that, the checkouts and the virtualenv must exist:

```bash
sudo install -d -o yarl -g yarl /opt/yarl
sudo -u yarl git clone <repo> /opt/yarl/Peries-EOD-Validation-Team-Configurable
sudo -u yarl git clone <repo> /opt/yarl/dm-eod-d1
sudo -u yarl git clone <repo> /opt/yarl/ebay_eod_validation
sudo -u yarl git clone <repo> /opt/yarl/Amazon_Team_EOD_Validation
sudo -u yarl python3 -m venv /opt/yarl/venv
sudo -u yarl /opt/yarl/venv/bin/pip install -r <each requirements.txt>
```

Then the secrets, by hand, from `eod.env.example`:

```bash
sudo -e /etc/yarl-eod/eod.env                    # root:yarl 0640
sudo install -d -m 0700 -o yarl -g yarl /home/yarl/.eod_secrets
# copy the per-team delivery/publisher files and the Google token into it
sudo chmod 600 /home/yarl/.eod_secrets/*
```

### The Google token warning

The OAuth consent is already done on the Windows PC and the token lives
at `~/.eod_secrets/gsheets_token.json`. **Copy it; do not run a second
consent.** A second authorization can invalidate the first, which would
stop the Windows jobs before the replacement is proven — the exact
situation the staged cutover exists to avoid.

---

## 4. The pilot, and how to know it worked

`yarl-kind-general-watch` is the pilot because it **writes nothing**: it
reports whether KIND:GENERAL is open. It is also the only Windows job
with a latent bug — its action uses the relative path
`06_QA\check_kind_general.py`, so it depends on the working directory;
the unit sets `WorkingDirectory=` explicitly.

Its Windows last result is `0x1`, which is the scope being **CLOSED**,
not a crash, so the unit carries `SuccessExitStatus=0 1`.

```bash
# force one run now, without waiting for 06:00
sudo systemctl start yarl-kind-general-watch.service
systemctl status yarl-kind-general-watch.service
sudo tail -40 /var/log/yarl-eod/yarl-kind-general-watch.log

# confirm the schedule, in the right zone
systemctl list-timers yarl-kind-general-watch.timer --no-pager
```

### Proving it is PC-independent

This is the point of the exercise, so test it properly:

1. Confirm one successful run on SL02 with the PC **on**.
2. Note `NEXT` from `list-timers`.
3. **Shut the Windows PC down** — not sleep, and not just logout.
4. After the next 06:00, read
   `/var/log/yarl-eod/yarl-kind-general-watch.log` and check a new entry
   exists with a timestamp from while the PC was off.
5. `journalctl -u yarl-kind-general-watch.service --since yesterday`
   for a second, independent record.

Only step 4 proves it. A green `systemctl status` with the PC on proves
nothing about PC independence.

The Windows `KIND_GENERAL_Morning_Watch` is **left enabled** throughout.
Both will run; it writes nothing, so running twice is harmless — which
is precisely why it is the pilot.

---

## 5. Cutover, one job at a time

For each job, in this order, and never two at once:

```bash
# 1. arm just this one
sudo touch /etc/yarl-eod/cutover/<unit>.approved
sudo systemctl enable --now <unit>.timer

# 2. wait for a real scheduled run and verify it
sudo tail -60 /var/log/yarl-eod/<unit>.log
journalctl -u <unit>.service --since today

# 3. ONLY after a proven successful run on SL02, on the Windows PC:
Disable-ScheduledTask -TaskName '<WindowsTaskName>'

# 4. watch one more cycle with Windows disabled
```

Rollback, at any point:

```bash
sudo systemctl disable --now <unit>.timer
sudo rm -f /etc/yarl-eod/cutover/<unit>.approved
# then on Windows:  Enable-ScheduledTask -TaskName '<WindowsTaskName>'
```

### Suggested order — safest first

| # | Job(s) | Why here |
|---|---|---|
| 1 | `yarl-kind-general-watch` | writes nothing; the pilot |
| 2 | `yarl-queue-reconcile-0830` | dry-run, read-only |
| 3 | `yarl-ebay-baseline-1130` | daily, short, isolated project |
| 4 | `yarl-dm-eod-1500`, `yarl-dm-qa-0600`, `yarl-dm-dashboard-evening` | one department at a time |
| 5 | `yarl-ah-1750`, `yarl-ebay-evening-1755` | — |
| 6 | `yarl-gate-recovery@…` | six separate arms; watch `publish_earliest` hold |
| 7 | `yarl-ph-evening-1715`, then `yarl-ph-0900` | the big ones; `yarl-ph-0900` arms **two** guards |
| 8 | the six pollers | **last** — see below |

### The pollers need a lock first

Do not cut these over on the strength of the `ConditionPathExists`
guard alone. Their single-instance protection is **per Windows task**,
so a Linux worker polling the same queue cannot see that a Windows
worker is already in a pass. Two workers against one queue is exactly
the double-publish the brief forbids.

A shared lock needs a writable store, and this system has none: every
database is read-only by rule, and the dashboard's role (`apirame_ro`)
is READ ONLY at the server. Options, in order of preference:

1. a lease row in a small writable table, which needs a role with
   INSERT/UPDATE on it — a new, narrow grant, not a relaxation of the
   read-only rule elsewhere;
2. a lock cell in each team's own workbook, which costs quota and these
   workers are already hitting 429s;
3. simply never run both — disable the Windows worker in the same
   maintenance window as arming the Linux one, accepting a short gap.

Option 3 needs no new infrastructure and is the honest default. It is
the one I would take. Pick one before step 8.

### `yarl-ph-0900` is two guards, not one

```bash
sudo touch /etc/yarl-eod/cutover/yarl-ph-0900.approved
sudo touch /etc/yarl-eod/cutover/yarl-ah-sheetpg-0900.approved
```

The Windows job has two actions in two checkouts, PH first and AH last.
Arming only the first silently drops the Amazon AH pass. The ordering is
kept by `Wants=` on the PH unit and `After=` on the AH unit.

---

## 6. Known gaps

| Gap | Status |
|---|---|
| SSH key for SL02 | **blocking.** Nothing can be installed or run. |
| Which host is SL02 | **blocking.** Two Ubuntu 24.04 candidates. |
| `pwsh` for the two eBay units | needs a decision — install it, or accept those two stay on Windows |
| `yarl-team18-reconciliation-1755` | its action is a `.cmd` with no shell equivalent in the repo, so its `ExecStart` names a script that **does not exist**. It is also Windows-disabled and has **never run** (`0x41303`). Shipped so the gap is visible; cannot be enabled until someone ports the wrapper. |
| A cross-host lock for the pollers | not built; see above |
| Live task publishing | **not enabled, by design.** Both queue-publisher units are dry-run, matching Windows. |
