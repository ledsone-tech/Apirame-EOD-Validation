#!/usr/bin/env bash
#
# Install the Yarl EOD systemd units on SL02 (Ubuntu 24.04).
#
# Idempotent: safe to re-run. It INSTALLS units and ENABLES only the
# read-only pilot. It enables nothing that writes, and it does not touch
# the Windows scheduler - that is a separate, approved cutover step.
#
#   sudo ./install.sh                 # install + enable the pilot only
#   sudo ./install.sh --verify-only   # parse-check the units, change nothing
#
set -euo pipefail

UNIT_DIR=/etc/systemd/system
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/units"
RUN_USER=yarl
LOGDIR=/var/log/yarl-eod
CONFDIR=/etc/yarl-eod
GUARDDIR="$CONFDIR/cutover"
PILOT=yarl-kind-general-watch

VERIFY_ONLY=0
[[ "${1:-}" == "--verify-only" ]] && VERIFY_ONLY=1

say() { printf '  %s\n' "$*"; }

# ---------------------------------------------------------------- 0. checks
echo "== preflight"
[[ $EUID -eq 0 ]] || { echo "run with sudo"; exit 1; }
[[ -d "$SRC" ]]  || { echo "no units/ beside this script: $SRC"; exit 1; }

command -v systemctl >/dev/null || { echo "no systemd here"; exit 1; }
say "systemd $(systemctl --version | head -1 | awk '{print $2}')"

# Timezone= in [Timer] needs systemd >= 251. Ubuntu 24.04 ships 255.
SDV=$(systemctl --version | head -1 | awk '{print $2}' | tr -cd '0-9')
if [[ "$SDV" -lt 251 ]]; then
  echo "FATAL: systemd $SDV is too old for Timezone= in [Timer]."
  echo "       Without it every timer would run in the host's zone and"
  echo "       the eight triggers that carry no offset would shift 5h30m."
  exit 1
fi
say "systemd $SDV supports Timezone= in [Timer]"

if ! command -v pwsh >/dev/null; then
  say "NOTE: pwsh is absent, so the two eBay units cannot run yet."
  say "      Install it, or port automation/run_checkpoint.ps1 to sh."
fi

# ------------------------------------------------------------ 1. parse check
echo "== verifying units parse"
fail=0
for f in "$SRC"/*; do
  if ! systemd-analyze verify "$f" 2>&1 | grep -q .; then
    say "OK   $(basename "$f")"
  else
    # verify prints nothing on success; anything printed is a complaint.
    out=$(systemd-analyze verify "$f" 2>&1 || true)
    # A missing ExecStart target is expected for the not-yet-ported
    # reconciliation unit and for units whose project is not deployed yet.
    if echo "$out" | grep -qiE "command.*not found|does not exist|Failed to"; then
      say "WARN $(basename "$f"): $(echo "$out" | head -1)"
    else
      say "FAIL $(basename "$f"): $(echo "$out" | head -1)"
      fail=1
    fi
  fi
done
[[ $fail -eq 0 ]] || { echo "unit verification failed"; exit 1; }

if [[ $VERIFY_ONLY -eq 1 ]]; then
  echo "== --verify-only: nothing installed"
  exit 0
fi

# ----------------------------------------------------------- 2. user + dirs
echo "== user, directories, permissions"
if ! id -u "$RUN_USER" >/dev/null 2>&1; then
  useradd --system --create-home --home-dir "/home/$RUN_USER" \
          --shell /usr/sbin/nologin "$RUN_USER"
  say "created system user $RUN_USER"
else
  say "user $RUN_USER exists"
fi

install -d -m 0755 -o "$RUN_USER" -g "$RUN_USER" "$LOGDIR"
install -d -m 0750 -o root -g "$RUN_USER" "$CONFDIR"
install -d -m 0750 -o root -g "$RUN_USER" "$GUARDDIR"
say "$LOGDIR, $CONFDIR, $GUARDDIR"

# The env file holds secrets, so root owns it and only the run user's
# group may read it. It is NEVER written by this script.
if [[ ! -f "$CONFDIR/eod.env" ]]; then
  install -m 0640 -o root -g "$RUN_USER" /dev/null "$CONFDIR/eod.env"
  say "created EMPTY $CONFDIR/eod.env - fill it from eod.env.example"
  say "  nothing will work until it is filled in"
else
  chmod 0640 "$CONFDIR/eod.env"
  chown root:"$RUN_USER" "$CONFDIR/eod.env"
  say "$CONFDIR/eod.env present, permissions enforced"
fi

# -------------------------------------------------------------- 3. install
echo "== installing units"
for f in "$SRC"/*; do
  install -m 0644 -o root -g root "$f" "$UNIT_DIR/$(basename "$f")"
done
say "$(ls -1 "$SRC" | wc -l) unit file(s) -> $UNIT_DIR"
systemctl daemon-reload
say "daemon-reload done"

# ---------------------------------------------------------- 4. enable pilot
echo "== enabling the read-only pilot ONLY"
systemctl enable --now "$PILOT.timer"
say "enabled $PILOT.timer"
say "it writes nothing: it reports whether KIND:GENERAL is open"

echo
echo "== what is armed"
systemctl list-timers --all 'yarl-*' --no-pager || true

cat <<'EOF'

== deliberately NOT done
  * No Windows scheduled task was changed, disabled or removed.
  * No unit that writes was enabled.
  * No cutover guard file was created, so even if a writing unit were
    enabled by hand it would skip with "Condition check resulted in ...
    being skipped" and change nothing.

== to arm ONE job, after its cutover is approved
  sudo touch /etc/yarl-eod/cutover/<unit>.approved
  sudo systemctl enable --now <unit>.timer
  # for a template instance, the guard is per instance, e.g.
  #   /etc/yarl-eod/cutover/yarl-gate-recovery-team23.approved
  #   sudo systemctl enable --now yarl-gate-recovery@team23.timer

  Then, and only after you have seen it succeed on SL02, disable the
  matching Windows task on the PC. Never both at once.

== to roll one back
  sudo systemctl disable --now <unit>.timer
  sudo rm -f /etc/yarl-eod/cutover/<unit>.approved
  # then re-enable the Windows task
EOF
