#!/usr/bin/env bash
# Job-started step for a self-hosted runner: hold a new job at its start until
# the host has memory and CPU to spare, so a burst of simultaneous jobs queues
# on the host instead of pushing it into swap (gha#1509).
#
# scripts/check-runner-disk.sh calls this after its disk check passes.
# It waits until both hold:
#   - MemAvailable is at least WAIT_MIN_MEM_GB (default 3), and
#   - the 1-minute load average is under WAIT_MAX_LOAD_PER_CORE (default 1.25)
#     times the number of cores.
# A third limit is off by default: WAIT_MAX_BLOCKED, when above 0, also waits
# until fewer than that many processes are blocked on disk I/O (procs_blocked
# in /proc/stat). A host with a slow disk, such as a spinning drive under
# several Quarto renders, can show a low load average while jobs stall on
# writes, so load alone does not hold the next job back (gha#1527).
# A fourth limit is off by default: WAIT_MAX_WORKERS, when above 0, also waits
# until fewer than that many jobs are running on the host. Running jobs are the
# Runner.Worker processes minus the jobs held by this hook, and held jobs start
# oldest first (see the tickets below). A Quarto render takes minutes to grow to
# its full memory, so jobs that start close together all pass the memory check
# and the host runs out of memory later (gha#1546, gha#1549).
# A job whose step is waiting for the cluster is not counted either: its worker,
# shell and ssh sit idle, at about 60 MB together and no CPU (gha#1507).
# A fifth limit is off by default: WAIT_GB_PER_JOB, when above 0, caps the
# running jobs at the host's total memory divided by that many GB, rounded down
# and at least 1, so the job cap follows the host's memory instead of a number
# set by hand. When WAIT_MAX_WORKERS is also set, the lower of the two applies
# (gha#1509: cf463-02 has 15 GB, and five Quarto renders at about 3 GB each
# filled it and its swap).
# It polls every 15 seconds and stops waiting after WAIT_MAX_MINUTES (default
# 2), or at once when the runner sends a cancel signal, then lets the job run
# anyway: a host that stays busy slows jobs down but never fails them.
# The hold counts against the job's timeout-minutes, so the default leaves 3 of
# the 5 minutes of the shortest checks for checkout and work (gha#1582,
# gha#1718: a 4-minute hold left 45 seconds and the check was cancelled).
# WAIT_MAX_MINUTES=0 turns the wait off, and a job on a runner whose name
# matches WAIT_SKIP_RUNNER_NAMES (default private-gate-*) is never held.
#
# To set one of these limits on a runner that systemd supervises, give its unit
# a drop-in file (gha#2329). Leave the runner's .env file alone: it can hold
# tokens, so agents are blocked from reading or writing it. For the runner
# in ~/actions-runner-private-<suffix>, on its host:
#   1. Write ~/.config/systemd/user/gha-runner@<suffix>.service.d/wait-max-workers.conf:
#        [Service]
#        Environment=WAIT_MAX_WORKERS=8
#   2. Run: systemctl --user daemon-reload
#   3. Run: systemctl --user status --full gha-runner@<suffix>
#      If its process list shows Runner.Worker, a job is running, and a restart
#      would stop that job. Wait until it has been gone for 10 seconds.
#   4. Run: systemctl --user restart gha-runner@<suffix>
#      Not restart-runner-when-idle.sh, which starts a listener outside systemd.
#   5. Check that the new listener has the value, printing no other variable:
#        pid=$(pgrep -f 'actions-runner-private-<suffix>/bin/Runner[.]Listener')
#        grep -az '^WAIT_MAX_WORKERS=' "/proc/$pid/environ" | tr '\0' '\n'
# A WAIT_MAX_WORKERS line in the runner's .env file wins over the drop-in,
# and step 5 doesn't show it, because the listener reads .env after it starts.
# If the limit has no effect, or stays after the undo, ask the host's owner to
# look there.
# WAIT_MAX_WORKERS counts the jobs of the whole host, so give every runner on
# the host the same value. To undo it, delete the file and repeat steps 2 to 4.
set -uo pipefail

max_minutes="${WAIT_MAX_MINUTES:-2}"
min_mem_gb="${WAIT_MIN_MEM_GB:-3}"
max_load_per_core="${WAIT_MAX_LOAD_PER_CORE:-1.25}"
max_blocked="${WAIT_MAX_BLOCKED:-0}"
max_workers="${WAIT_MAX_WORKERS:-0}"
gb_per_job="${WAIT_GB_PER_JOB:-0}"
proc_stat="${PROC_STAT:-/proc/stat}"
meminfo="${MEMINFO:-/proc/meminfo}"

# A gate runner serves the near-instant gate jobs (require-review and the
# like), so holding them behind the builds on its host defeats its purpose
# (gha#1729). WAIT_SKIP_RUNNER_NAMES is a space-separated list of globs
# matched against RUNNER_NAME; the default skips the private-gate runners.
for pattern in ${WAIT_SKIP_RUNNER_NAMES-private-gate-*}; do
  # shellcheck disable=SC2254
  case "${RUNNER_NAME:-}" in
    $pattern) exit 0 ;;
  esac
done

case "$max_minutes$min_mem_gb$max_blocked$max_workers$gb_per_job" in
  '' | *[!0-9]*) echo "::warning::wait-runner-capacity: WAIT_MAX_MINUTES, WAIT_MIN_MEM_GB, WAIT_MAX_BLOCKED, WAIT_MAX_WORKERS and WAIT_GB_PER_JOB must be whole numbers; not waiting."; exit 0 ;;
esac
[ "$max_minutes" -gt 0 ] || exit 0

# Memory-based job cap: total GB divided by the GB one job may need.
if [ "$gb_per_job" -gt 0 ]; then
  mem_cap=$(awk -v g="$gb_per_job" '/^MemTotal:/ { n = int($2 / 1048576 / g); print (n < 1) ? 1 : n }' "$meminfo")
  if [ -n "$mem_cap" ] && { [ "$max_workers" -eq 0 ] || [ "$mem_cap" -lt "$max_workers" ]; }; then
    max_workers=$mem_cap
  fi
fi

cores=$(nproc)

# A job cancelled by its own timeout sends this hook a signal, and the runner
# then waits for the hook to exit. Stop holding at once so the cancel finishes
# (gha#1582).
trap 'exit 0' TERM INT HUP

# Held jobs are themselves Runner.Worker processes, so counting every worker
# would make a burst of held jobs keep each other held until the deadline
# (gha#1549). Each job under WAIT_MAX_WORKERS takes a ticket (a file named by
# arrival time and pid) and the count of running jobs excludes live tickets.
# A job may start when the running jobs plus the tickets ahead of it are fewer
# than the limit, so a burst drains oldest first.
hold_dir="${WAIT_HOLD_DIR:-${TMPDIR:-/tmp}/gha-wait-holders}"
ticket=""
if [ "$max_workers" -gt 0 ] && mkdir -p "$hold_dir"; then
  ticket="$hold_dir/$(date +%s%N)-$$"
  : > "$ticket"
  trap 'rm -f "$ticket"' EXIT
fi

# Prints the count of live tickets and this job's place among them (0 is
# first), pruning tickets whose process has gone.
ticket_state() {
  local f pid live=0 rank=0
  for f in "$hold_dir"/*; do
    [ -e "$f" ] || continue
    pid="${f##*-}"
    if kill -0 "$pid" 2> /dev/null; then
      [ "$f" = "$ticket" ] && rank=$live
      live=$((live + 1))
    else
      rm -f "$f"
    fi
  done
  echo "$live $rank"
}

deadline=$((SECONDS + max_minutes * 60))
waited=0
while :; do
  mem=$(awk '/^MemAvailable:/ { print int($2 / 1048576) }' /proc/meminfo)
  # ok is 1 when the load average is under the cap, otherwise 0.
  ok=$(awk -v cap="$max_load_per_core" -v cores="$cores" '{ print ($1 < cap * cores) ? 1 : 0 }' /proc/loadavg)
  blocked=$(awk '/^procs_blocked / { print $2 }' "$proc_stat" 2> /dev/null)
  if [ "$max_blocked" -gt 0 ] && [ "${blocked:-0}" -ge "$max_blocked" ]; then
    ok=0
  fi
  # WAIT_WORKER_COUNT lets the tests stand in for the live process count.
  # The pattern is the worker's executable (the first word of its command line),
  # so an editor or shell whose arguments name the file does not count (gha#1551).
  workers="${WAIT_WORKER_COUNT:-$(pgrep -fc '^[^ ]*Runner[.]Worker( |$)' 2> /dev/null)}"
  running="${workers:-0}"
  # condor-batch.sh keeps one ssh open while its job is queued or running on the
  # cluster, and only that ssh sets ServerAliveCountMax. WAIT_CLUSTER_COUNT stands
  # in for the count in the tests.
  on_cluster="${WAIT_CLUSTER_COUNT:-$(pgrep -fc '^ssh .*ServerAliveCountMax=.* bash -s -- ' 2> /dev/null)}"
  running=$((running > ${on_cluster:-0} ? running - ${on_cluster:-0} : 0))
  if [ -n "$ticket" ]; then
    read -r holders rank <<< "$(ticket_state)"
    # Held jobs, this one included, are workers that are not running anything.
    running=$((running > holders ? running - holders : 0))
    if [ $((running + rank)) -ge "$max_workers" ]; then
      ok=0
    fi
  fi
  if [ "${mem:-0}" -ge "$min_mem_gb" ] && [ "$ok" = 1 ]; then
    break
  fi
  if [ "$SECONDS" -ge "$deadline" ]; then
    echo "::notice::wait-runner-capacity: still short after $max_minutes minutes (${mem} GB available, load $(cut -d' ' -f1 /proc/loadavg) on $cores cores, ${blocked:-0} blocked on I/O, ${running} running jobs with limit ${max_workers}); running the job anyway."
    exit 0
  fi
  if [ "$waited" = 0 ]; then
    echo "wait-runner-capacity: holding the job until at least $min_mem_gb GB is available and load is under $max_load_per_core per core (now ${mem} GB, load $(cut -d' ' -f1 /proc/loadavg) on $cores cores, ${running} running jobs against a limit of ${max_workers}, where 0 means no limit)."
    waited=1
  fi
  # A foreground sleep would delay the signal trap until the sleep ended.
  sleep 15 &
  wait $!
done
exit 0
