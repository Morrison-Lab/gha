#!/usr/bin/env bash
# Supervise self-hosted runners with systemd --user, so a runner that exits (or
# whose login session ends) comes back within seconds (gha#1411). No sudo.
#
# Usage: [RUNNER_HOST=<host>] bash scripts/install-runner-systemd-unit.sh <instance>...
#   instance: the runner directory's suffix, so gate-1 means
#   ~/actions-runner-private-gate-1.
#   RUNNER_HOST: the only host allowed to start these instances; defaults to
#   this host (uname -n).
#   RUNNER_TOTAL_MEMORY_MAX: optional, such as 4G. Caps the memory of all
#   runners on RUNNER_HOST together (MemoryMax on app-gha\x2drunner.slice),
#   through gha-runner-memory-cap-<host>.service. RUNNER_TOTAL_MEMORY_HIGH sets
#   the slice's soft limit and defaults to 7/8 of the max.
#
# Installs the template unit scripts/gha-runner@.service, pointed at this
# checkout's scripts/run-runner-exclusive.sh, turns on lingering so
# the units survive logout, and enables each instance. It does NOT stop a
# hand-launched listener: do that between jobs (SIGTERM, once the runner is
# idle), then `systemctl --user start gha-runner@<instance>`. Two listeners for
# one runner loop on "A session for this runner already exists".
#
# cf463-01 and cf463-02 share one home, so a unit enabled on one is enabled on
# both, and both hosts would start a listener for the same runner (gha#1543).
# Each instance therefore gets a drop-in with ConditionHost=RUNNER_HOST, so the
# other host's user manager skips it. Running this on the other host moves the
# instance there; stop it on the first host before starting it on the second.
# It ends by running check-runner-units.sh, which fails when any enabled
# instance, including one enabled by hand, lacks that drop-in (gha#2244).
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
RUNNER_HOST="${RUNNER_HOST:-$(uname -n)}"
if [ "$#" -lt 1 ]; then
  echo "Usage: $0 <instance>..." >&2
  exit 2
fi
case "$RUNNER_HOST" in
  "" | *[!A-Za-z0-9.-]*)
    echo "RUNNER_HOST must be a host name, got '$RUNNER_HOST'." >&2
    exit 2
    ;;
esac
# A size systemd accepts: digits with an optional K, M, G or T suffix.
to_mib() {
  local n="${1%[KMGTkmgt]}" unit="${1#"${1%[KMGTkmgt]}"}"
  case "$unit" in
    "") echo $((n / 1048576)) ;;
    [Kk]) echo $((n / 1024)) ;;
    [Mm]) echo "$n" ;;
    [Gg]) echo $((n * 1024)) ;;
    [Tt]) echo $((n * 1048576)) ;;
  esac
}
memory_max="${RUNNER_TOTAL_MEMORY_MAX:-}"
memory_high="${RUNNER_TOTAL_MEMORY_HIGH:-}"
# No leading zero, so shell arithmetic never reads a size as octal; and at least
# 64 MiB, so the default soft limit can never round down to 0M.
for size in "$memory_max" "$memory_high"; do
  if [ -n "$size" ] && { ! [[ "$size" =~ ^[1-9][0-9]*[KMGTkmgt]?$ ]] || [ "$(to_mib "$size")" -lt 64 ]; }; then
    echo "RUNNER_TOTAL_MEMORY_MAX and _HIGH must be sizes of at least 64M, such as 4G, got '$size'." >&2
    exit 2
  fi
done
if [ -n "$memory_high" ] && [ -z "$memory_max" ]; then
  echo "RUNNER_TOTAL_MEMORY_HIGH needs RUNNER_TOTAL_MEMORY_MAX." >&2
  exit 2
fi
if [ -n "$memory_max" ] && [ -z "$memory_high" ]; then
  memory_high="$(($(to_mib "$memory_max") * 7 / 8))M"
fi
for instance in "$@"; do
  if [ ! -x "$HOME/actions-runner-private-$instance/run.sh" ]; then
    echo "No runner at ~/actions-runner-private-$instance." >&2
    exit 1
  fi
done
mkdir -p "$UNIT_DIR"
# The unit starts the runner through this checkout's run-runner-exclusive.sh.
sed "s#@GHA_SCRIPTS@#$SCRIPT_DIR#g" "$SCRIPT_DIR/gha-runner@.service" \
  > "$UNIT_DIR/gha-runner@.service"
for instance in "$@"; do
  dropin="$UNIT_DIR/gha-runner@$instance.service.d"
  mkdir -p "$dropin"
  printf '%s\n' "# Written by install-runner-systemd-unit.sh (gha#1543)." \
    "[Unit]" "ConditionHost=$RUNNER_HOST" > "$dropin/host.conf"
done
cap_unit="gha-runner-memory-cap-$RUNNER_HOST.service"
if [ -n "$memory_max" ]; then
  sed -e "s#@RUNNER_HOST@#$RUNNER_HOST#g" -e "s#@MEMORY_HIGH@#$memory_high#g" \
    -e "s#@MEMORY_MAX@#$memory_max#g" "$SCRIPT_DIR/gha-runner-memory-cap.service" \
    > "$UNIT_DIR/$cap_unit"
fi
loginctl enable-linger "${USER:-$(id -un)}"
systemctl --user daemon-reload
for instance in "$@"; do
  systemctl --user enable "gha-runner@$instance"
done
if [ -n "$memory_max" ]; then
  # Restart applies a changed cap at once; set-property needs no runner restart.
  systemctl --user enable "$cap_unit"
  systemctl --user restart "$cap_unit"
  echo "Capped all runners on $RUNNER_HOST at $memory_max (soft limit $memory_high)."
fi
echo "Enabled on $RUNNER_HOST only: $*. Start each after its hand-launched listener has stopped."
echo "Checking every enabled runner unit; a failure below names another unit, not this install."
# Every enabled instance, not only these, must be pinned to a host, and the
# template just written must be the one in use (gha#2244).
bash "$SCRIPT_DIR/check-runner-units.sh"
