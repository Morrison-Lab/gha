#!/usr/bin/env bash
# Start a self-hosted runner's ./run.sh unless a listener for that runner
# directory is already running, so one registration never gets two listeners
# (gha#1370). Two listeners loop on "A session for this runner already exists"
# and compete for jobs; on 2026-10-30 a second `nohup ./run.sh`, started 7 s
# after the first, did exactly that on private-cf463-01-3.
#
# Usage: RUNNER_DIR=<runner directory> [RUNNER_INSTANCE=<instance>] \
#          bash scripts/run-runner-exclusive.sh
#
# RUNNER_INSTANCE is set by the systemd unit (scripts/gha-runner@.service) to
# its instance name. When it is set, the script first refuses, with exit 78
# (EX_CONFIG), unless the instance has the host.conf drop-in with a
# ConditionHost= line that install-runner-systemd-unit.sh writes. cf463-01,
# cf463-02 and csci-lab-head share one home, so a unit enabled without that
# drop-in starts a listener on every host whose user manager runs (gha#2244).
# The unit lists 78 in RestartPreventExitStatus, so the refusal stays failed
# rather than restarting every 5 s.
#
# Two guards, because a check alone races and a lock alone misses a listener
# started without it:
#   1. A lock on <runner directory>/.listener.lock, held by this script for as
#      long as run.sh runs. A second start while it is held refuses at once.
#   2. A scan for a Runner.Listener already running from this directory on this
#      host, started some other way (a bare `nohup ./run.sh`). It names the PID.
# Either refusal exits 75 (EX_TEMPFAIL) and starts nothing.
#
# Before it starts the listener, it sets any job hook that the runner's .env lacks
# (scripts/install-runner-cleanup-hook.sh). Only register-self-hosted-runner.sh
# did so, so a runner set up without that script could have no hooks, and
# actions/setup-python failed on one such runner (gha#1205). A hook that .env sets
# already is kept, and a failure here warns and never stops the start.
# The job-started hook fails every job of a runner whose work folder is under the
# home directory (gha#2325), unless its .env sets RUNNER_ALLOW_HOME_WORK=1.
#
# GitHub deletes the registration of a runner that stays off for weeks. The
# listener then stops with an error, but run.sh exits 0 on it, so the unit
# restarted it 7 to 8 times a minute (gha#2774). After run.sh ends, this script
# looks for that error in the listener's own log of this run and exits 78, which
# the unit keeps failed. register-self-hosted-runner.sh says how to register the
# runner again.
#
# The script stays in the foreground as run.sh's parent and passes SIGTERM and
# SIGINT on to it, so systemd (scripts/gha-runner@.service) still stops the
# runner gracefully. run.sh gets the lock's descriptor closed, so a job's
# leftover background process cannot keep the lock after the runner stops.
set -euo pipefail

RUNNER_DIR="${RUNNER_DIR:?set RUNNER_DIR to the runner directory}"
# Absolute, because the script cd-s into the runner directory before it uses it.
SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
if [ -n "${RUNNER_INSTANCE:-}" ]; then
  host_conf="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/gha-runner@$RUNNER_INSTANCE.service.d/host.conf"
  if ! grep -qE '^ConditionHost=[^[:space:]]+' "$host_conf" 2> /dev/null; then
    echo "gha-runner@$RUNNER_INSTANCE has no ConditionHost= drop-in at $host_conf," \
      "so every host sharing this home would start it (gha#2244)." \
      "Install it with scripts/install-runner-systemd-unit.sh $RUNNER_INSTANCE on the host that should run it." >&2
    exit 78
  fi
fi
cd "$RUNNER_DIR"
if [ ! -x ./run.sh ]; then
  echo "No run.sh in $RUNNER_DIR." >&2
  exit 1
fi
# The listener's command line holds the physical path. Compare it as a string,
# since a directory name may hold characters a pgrep -f pattern would misread.
physical_dir=$(pwd -P)

exec 9> .listener.lock
if ! flock -n 9; then
  echo "Another start of $physical_dir holds .listener.lock; not starting a second listener." >&2
  exit 75
fi

# The logs of this run are the ones newer than this file.
touch .listener.lock

listeners=""
for pid in $(pgrep -x Runner.Listener || true); do
  if [ "$(tr '\0' '\n' < "/proc/$pid/cmdline" 2> /dev/null | head -n 1)" \
    = "$physical_dir/bin/Runner.Listener" ]; then
    listeners="$listeners $pid"
  fi
done
if [ -n "$listeners" ]; then
  echo "A listener for $physical_dir is already running (PID:$listeners);" \
    "not starting a second one. Stop it between jobs first." >&2
  exit 75
fi

# The listener reads .env only when it starts, so this comes first.
RUNNER_DIR="$physical_dir" bash "$SCRIPT_DIR/install-runner-cleanup-hook.sh" ||
  echo "warning: the job hooks were not set in $physical_dir/.env; jobs run without the disk check, the Python setup and the cleanup" >&2

./run.sh "$@" 9>&- &
child=$!
trap 'kill -TERM "$child" 2> /dev/null || true' TERM INT
# wait returns early when a trapped signal arrives, so wait until run.sh exits.
status=0
wait "$child" || status=$?
while kill -0 "$child" 2> /dev/null; do
  status=0
  wait "$child" || status=$?
done
gone="The runner registration has been deleted from the server"
logs=$(find _diag -maxdepth 1 -name 'Runner_*.log' -newer .listener.lock \
  -exec grep -lF "$gone" {} + 2> /dev/null || true)
if [ -n "$logs" ]; then
  echo "GitHub has deleted the registration of the runner in $physical_dir, so restarting it cannot help." \
    "Register it again; the header of scripts/register-self-hosted-runner.sh has the steps (gha#2774)." >&2
  exit 78
fi
exit "$status"
