#!/usr/bin/env bash
# Check the self-hosted runners' systemd --user units for the two gaps that let
# a runner start on the wrong host (gha#2244):
#   1. an enabled gha-runner@<instance> with no host.conf drop-in holding a
#      ConditionHost= line. cf463-01, cf463-02 and csci-lab-head share one home,
#      so such a unit starts a listener on every host whose user manager runs;
#   2. an installed gha-runner@.service template that differs from this
#      checkout's, filled in the way install-runner-systemd-unit.sh fills it.
#      An old template starts ./run.sh directly, so it has neither the
#      one-listener guard (gha#1370) nor the drop-in guard in
#      run-runner-exclusive.sh.
#
# It also warns about a pin to a host it does not know, such as the typo
# cf463-2: that unit would start nowhere, with nothing else to say so (gha#2550).
#
# Usage: [RUNNER_HOSTS="<host> <host>"] bash scripts/check-runner-units.sh
#   RUNNER_HOSTS: the hosts runners are kept on, by short name. Add a new host
#   to the default list below. The host this runs on always counts as known.
# Exit 0 when every enabled instance is pinned and the template is current,
# 1 when any gap is found (each named on stderr), 2 when no instance is enabled,
# since a check over nothing should not read as a pass. An unknown host is only a
# warning, because the list can be behind a host that was just added.
#
# install-runner-systemd-unit.sh runs it after installing. Run it by hand after
# enabling a unit any other way. The fix for either gap is to rerun the
# installer for the instance on the host that should run it.
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
wants="$UNIT_DIR/default.target.wants"
runner_hosts="${RUNNER_HOSTS:-cf463-01 cf463-02 csci-lab-head}"

shopt -s nullglob
enabled=("$wants"/gha-runner@?*.service)
shopt -u nullglob
if [ "${#enabled[@]}" = 0 ]; then
  echo "No gha-runner@ instance is enabled in $wants." >&2
  exit 2
fi

problems=0
for link in "${enabled[@]}"; do
  unit=$(basename "$link")
  conf="$UNIT_DIR/$unit.d/host.conf"
  if host=$(grep -m 1 -E '^ConditionHost=[^[:space:]]+' "$conf" 2> /dev/null); then
    host="${host#ConditionHost=}"
    echo "$unit: pinned to $host."
    # The list holds short names, while a pin is whatever `uname -n` prints on
    # its host, which can carry the domain.
    if [ "$host" != "$(uname -n)" ] && [[ " $runner_hosts " != *" ${host%%.*} "* ]]; then
      echo "::warning::$unit is pinned to '$host', which is not a known runner host ($runner_hosts), so it may start nowhere. Fix ConditionHost= in $conf, or add the host to RUNNER_HOSTS in scripts/check-runner-units.sh." >&2
    fi
  else
    echo "::error::$unit is enabled with no ConditionHost= drop-in at $conf, so every host sharing this home starts it." >&2
    problems=$((problems + 1))
  fi
done

template="$UNIT_DIR/gha-runner@.service"
expected=$(sed "s#@GHA_SCRIPTS@#$SCRIPT_DIR#g" "$SCRIPT_DIR/gha-runner@.service")
if [ ! -f "$template" ]; then
  echo "::error::No installed template at $template." >&2
  problems=$((problems + 1))
elif [ "$(cat "$template")" != "$expected" ]; then
  echo "::error::The installed $template differs from this checkout's scripts/gha-runner@.service." >&2
  # diff exits 1 for a difference, which is expected here; 2 is a real error.
  diff <(printf '%s\n' "$expected") "$template" >&2 || [ "$?" = 1 ]
  problems=$((problems + 1))
else
  echo "gha-runner@.service matches this checkout."
fi

if [ "$problems" -gt 0 ]; then
  echo "Rerun scripts/install-runner-systemd-unit.sh <instance> on the host that should run each instance." >&2
  exit 1
fi
