#!/usr/bin/env bash
# check-one-function-per-file: allow-multiple
# Run a file of CI steps as ONE HTCondor job on a WWU CS cluster head.
#
# Usage: condor-batch.sh <checkout-dir> <steps-file>
#        condor-batch.sh --cancel <state-dir>
#
# The --cancel form removes the cluster job and run directory of every run
# recorded in <state-dir> (CONDOR_STATE_DIR, below) and exits 0. The action
# runs it in an always() step, because a cancelled workflow run can kill this
# script before its own signal trap reaches the head, and the job then runs on
# (lds run 46187524096 left cluster job 28183 running and restarting for two
# days). The --cancel form, the trap, and the cleanup after a dropped ssh
# connection each print what the job was doing before they delete its run
# directory (gha#2487).
#
# <steps-file> holds one shell command per line. All of them run, in order,
# in one slot: one queue entry however many steps there are. A file with fewer
# than MIN_STEPS (default 2) commands is refused, because a single tiny job
# should run on the runner, not in the cluster queue.
#
# WWU CS IT asks that jobs avoid heavy home-directory I/O and use HTCondor file
# transfer. So the checkout is packed into ONE tarball on the runner, copied to
# $CLUSTER_CI_ROOT/<run>/ in the research directory (the cf463 home is not
# visible to the execute nodes, and the cluster home has a 5 GB quota meant for
# config files), and HTCondor transfers it, with the steps file, into the
# execute node's scratch directory. The job unpacks it there and runs every
# step there, with TMPDIR, the uv caches and the contained home all in scratch.
# Nothing the steps write goes to the cluster home, and nothing is transferred
# back except the log. The log streams back when the job ends; the exit code is
# the last failing step's, or 0.
#
# Exit 70 means the cluster could not run the job normally (ssh failed, or the
# job was held or aborted) and 71 means too few steps; the caller may rerun the
# steps on the runner for those two only. A step's own exit 70, 71, 73, 74, 75 or 255 is
# reported as 1, so no step failure can look like an infrastructure failure.
#
# Environment: CONDOR_HEAD (default cse-head.cluster.cs.wwu.edu; a space- or
# comma-separated list of host or host:port entries spreads runs over the heads
# and falls back to the next one when a head does not answer ssh),
# CONDOR_FALLBACK_HEAD (heads tried only after every CONDOR_HEAD head, never
# chosen by the spreading; default none), CONDOR_PROBE_SECONDS (default 60:
# how long each head may take to report its idle jobs and the unclaimed slots
# that fit the request, when there is more than one head to choose from),
# CONDOR_SSH_KEY (default ~/.ssh/id_ed25519_condor), CLUSTER_CI_ROOT
# (default /cluster/research-groups/morrison/lds-ci), RUN_ID (default GITHUB_RUN_ID, attempt and job, or the
# time), MIN_STEPS, REQUEST_CPUS (default 4), REQUEST_MEMORY (default 8GB),
# REQUEST_DISK (default 20GB: the smallest scratch request. The request is
# raised to the tarball, the unpacked checkout and any transferred image, plus
# CONDOR_DISK_HEADROOM (default 10GB) for the uv caches and render outputs,
# when that is larger; a job that outgrew a fixed 20GB was held with "Job has
# exceeded allocated disk". The job deletes the tarball once it is unpacked.),
# RSYNC_EXCLUDE (default none: space-separated tar exclude patterns, such as
# .git, for paths the job does not need; the name is kept from when the copy
# was an rsync; the action's `exclude` input sets it),
# CONDOR_EXCLUDE_NODES (default none: a list of execute nodes, separated by
# spaces, commas or line breaks, that the job must not run on, for a node where
# jobs start and then hang (gha#2312). Each is a full machine name, such as
# c-0-0.cluster.cs.wwu.edu, and the list applies on every head),
# CONDOR_GITHUB_TOKEN (default none: a GitHub token that the steps get as
# GITHUB_PAT, for a step that calls the GitHub API, such as an R package install.
# The nodes share one public address, so without a token they share GitHub's limit
# of 60 anonymous requests an hour (gha#2306). It travels on ssh's stdin, never
# on a command line, which other users of the machine could read),
# CONDOR_STATE_DIR (default none: a directory on the runner where the run's
# head and run directory are recorded while its job may be on the cluster, for
# the --cancel form),
# STALE_MINUTES (default 60, at least 15) and CONDOR_ORPHAN_HOURS (default 24,
# 0 for never): before each job is submitted, the head's own other run
# directories older than STALE_MINUTES are removed unless their job is still
# queued (see sweep_runs below), and a job still
# queued from a run directory older than CONDOR_ORPHAN_HOURS is removed with
# condor_rm first. A GitHub job stops after 6 hours unless it sets a longer
# timeout-minutes, so such a job has lost its workflow run.
# CONDOR_IMAGE (default none: a path to an Apptainer image on the cluster home,
# read in place; when set, every step runs inside it with the unpacked checkout
# bound at /work, and the home, TMPDIR and uv caches under /work because the
# contained /tmp and home are small tmpfs; TEXMFVAR and TEXMFCACHE are the bound /tmp
# itself, an existing directory (luaotfload did not accept a missing subdirectory
# there), because the image's TeX tree is read-only and LuaLaTeX stops with
# "no writeable cache path" otherwise, gha#2012),
# CONDOR_DESKTOP_HEADS (default csci-lab-head*: space-separated patterns for
# heads of the CSCI desktop pool, such as csci-lab-head.cs.wwu.edu:922. Such a head
# has no /cluster, so the run directory is CONDOR_DESKTOP_ROOT (default
# /academic/dem-courses/lds-ci, which every csci-lab machine mounts; a relative
# path is under the login home; the head's account must own it), the job asks for +CSCI_GrpDesktop, and the image is the
# file CONDOR_IMAGE_FILE on the runner, copied to the run directory and
# transferred with the job into the scratch directory, never read from the
# desktop head's home: CONDOR_IMAGE does not apply there).
# The run directory (tarball, steps file and log) is deleted after a normal job
# end (any step exit code), to keep the research directory inside its quota; it is
# kept when the job did not end normally, so condor.log stays readable, until a
# later job's sweep (STALE_MINUTES) removes it. A job that is held is removed by
# its own periodic_remove, so a hold (such as exceeding its disk request) ends
# the run with exit 70 and the tail of condor.log instead of waiting forever.
#
# CONDOR_OUTPUT (default none: a path inside the checkout, such as _site) names
# one directory or file the job returns, or several separated by commas (such as
# _site,_freeze; no spaces in a path). The job packs those that exist into one
# output.tar.gz in scratch and lists that one file in transfer_output_files, so
# HTCondor returns it to the run directory; the runner then copies it back with
# rsync, unpacks it at the same paths in the checkout, and only then deletes the
# run directory. A step that fails still returns whatever exists at the paths.
#
# CONDOR_WAIT_MINUTES (default none: wait as long as the job takes) limits the
# wait for the job to end. When the job has not ended by then, it is removed
# with condor_rm and the script exits 70, so the caller reruns the steps on the
# runner; set it below the caller's timeout-minutes, or the job timeout cancels
# the step before the fallback can run (gha#2037). Before it removes the job it
# prints condor_q -better-analyze for the cluster, condor_status -total and the
# tail of condor.log, so the job log says why the job did not start (gha#2041).
#
# CONDOR_IDLE_MINUTES (default none: no limit) limits how long the job may sit
# idle in the queue. When it has not started by then, the same diagnostics are
# printed, the job and its run directory are removed, and the job is submitted
# to the next head of CONDOR_HEAD that answers ssh, with the same limit; when
# no head starts it, the script exits 70, so the runner runs the steps instead
# (gha#2087). Every run logs the head and how long the job sat in the queue.
# A job that has started is left alone, even one evicted back to the queue
# (its condor.log holds an execute event, gha#2488), under
# CONDOR_WAIT_MINUTES, which still counts from submission. Unlike a total wait
# limit, this never cuts off a long job that is running (gha#2085).
#
# CONDOR_STALL_SECONDS (default 300) ends a copy to the head that has moved no
# data for that long, and a sweep after a failed copy that takes longer. A head
# can answer ssh while its shared disk hangs; without a limit the copy then
# waits until the caller's job timeout, which cancels the step before the
# script can exit 70 (gha#2592). A slow copy that still moves data is never cut
# off. Past the limit the script exits 70 at once, with no second copy.
#
# CONDOR_RESUBMITS (default 2, 0 for never) limits how many times a job is
# submitted again on the same head after someone else, such as a cluster
# administrator, put it on hold with condor_hold and periodic_remove then
# removed it (gha#2300). Each time the script first waits
# CONDOR_RESUBMIT_SECONDS (default 60, at most 600). A hold for the job's own fault, such as
# exceeding its disk request, is never retried, and neither is one when
# CONDOR_WAIT_MINUTES, which counts from the first submission, leaves less than
# CONDOR_IDLE_MINUTES. A resubmitted job that never starts ends the run with
# exit 70; it does not move to the next head.
#
# CONDOR_RECONNECT_MINUTES (default 15, 0 for never, at most 120) limits how long
# the script tries to reach the head again after the connection drops while it
# waits for the job, as when the head reboots (gha#2301). The job stays in the
# head's queue through a reboot, so the script goes on waiting for that same job
# and never submits a second one. Each drop gets this limit anew, at most 5
# times, and none lasts past CONDOR_WAIT_MINUTES. When the head does not come
# back in time, the script exits 70.
#
# Exit codes: the last failing step's code, or 0; 71 = refused (too few steps);
# 70 = the cluster could not run the job normally (copy or ssh failed, the
# job was held, removed or aborted, condor_wait failed, or the job did not end
# within CONDOR_WAIT_MINUTES, or the job could not extract the checkout);
# 75 = the checkout is a git work tree missing tracked files, so neither the
# job nor a rerun on the runner would see the whole tree (lds#3285);
# 64 = CONDOR_SSH_KEY contains whitespace, or another setting is malformed.
set -euo pipefail

key="${CONDOR_SSH_KEY:-$HOME/.ssh/id_ed25519_condor}"
case "$key" in
  *[[:space:]]*) echo "CONDOR_SSH_KEY must not contain whitespace: $key" >&2; exit 64 ;;
esac
# accept-new records a head's key the first time it is seen and still refuses a
# head whose recorded key changed, so a head missing from known_hosts is usable
# (gha#1634) without weakening the check on the heads already recorded.
ssh_opts=(-o BatchMode=yes -o StrictHostKeyChecking=accept-new -o IdentitiesOnly=yes -i "$key")
# Removes a run's cluster job and run directory on the head, given the run
# directory ($1), absolute or relative to the login home. The directory is
# resolved before `cd /`: a desktop head's run directory may be home-relative (a
# relative CONDOR_DESKTOP_ROOT), and removing one after `cd /` removed nothing,
# which is how ~/lds-ci grew to 3.6 TB.
# It runs on the head, so its quotes and expansions are meant literally here.
# shellcheck disable=SC2016,SC2089
# The job is removed only when this schedd has its cluster id with this
# directory's log, since a head name that reaches another schedd could find an
# unrelated job with the same id.
# With "report" as $2 it also prints, to stderr, what the job was doing: its
# queue entry, its condor.log events, and the end of its output. A cancelled or
# timed-out run otherwise says nothing about whether its job sat in the queue
# or ran slowly, since the run directory is deleted here (gha#2487). The files
# are read after condor_rm, so a slow read cannot keep the job in the queue;
# each read is bounded in time and size. Image-size events (006) are left out,
# since a long job logs many of them; a hold (012) gives its reason on the next
# line.
clean_script='cd "$1" 2>/dev/null || exit 0
# Nobody waits for this job now, and the directory may be kept below.
rm -f .github-token
dir=$(pwd -P)
id=$(head -n 1 .cluster-id 2>/dev/null) || id=
report=${2:-}
# A caller killed while the report prints must not end the removal with SIGPIPE.
[ "$report" != report ] || trap "" PIPE
report_files() {
  [ "$report" = report ] || return 0
  echo "--- events in condor.log (cluster ${id:-not submitted})"
  timeout -k 5 20 sed -n -e "/^006 (/b" -e "/^[0-9][0-9][0-9] (/p" -e "/^012 (/{n;p}" -e "/^[[:space:]]*Reason: /p" condor.log | tail -c 8000
  for f in out.log err.log; do
    echo "--- last 50 lines of $f"
    timeout -k 5 20 tail -n 50 "$f" | tail -c 8000
    echo
  done
}
if [ -n "$id" ]; then
  # When the queue cannot be read, keep the directory and fail, so the caller
  # keeps its record and a later cancel or cleanup can remove the job.
  # One query answers both whose job it is and what it was doing, so the
  # report does not delay condor_rm. UserLog comes last: a path may hold spaces.
  if ! entry=$(timeout 60 condor_q "$id" -af JobStatus EnteredCurrentStatus RemoteHost UserLog 2>/dev/null); then
    echo "condor-batch: could not read the queue for cluster $id; keeping $dir" >&2
    report_files >&2
    exit 1
  fi
  log=${entry#* * * }
  if [ -n "$log" ] && { [ "$log" = "$PWD/condor.log" ] || [ "$(cd "${log%/*}" 2>/dev/null && pwd -P)" = "$dir" ]; }; then
    if [ "$report" = report ]; then
      echo "--- condor_q $id: JobStatus (1 idle, 2 running, 5 held), EnteredCurrentStatus, RemoteHost" >&2
      echo "${entry%" $log"}" >&2
    fi
    condor_rm "$id" || true
    sleep 3
  fi
fi
report_files >&2
cd / && rm -rf "$dir"'

if [ "${1:-}" = --cancel ]; then
  state_dir="${2:?usage: condor-batch.sh --cancel <state-dir>}"
  for state in "$state_dir"/*.state; do
    [ -f "$state" ] || continue
    s_host='' s_port='' s_dir=''
    { read -r s_host; read -r s_port; read -r s_dir; } < "$state" || true
    if [ -z "$s_host" ] || [ -z "$s_dir" ]; then rm -f "$state"; continue; fi
    s_opts=("${ssh_opts[@]}")
    [ -z "$s_port" ] || s_opts+=(-p "$s_port")
    echo "removing the cluster job and run directory $s_dir on $s_host" >&2
    if printf '%s\n' "$clean_script" | ssh "${s_opts[@]}" -o ConnectTimeout=15 "$s_host" bash -s -- "$s_dir" report; then
      rm -f "$state"
    else
      echo "::warning::could not reach $s_host, or read its queue, to remove $s_dir; a later job's sweep removes it" >&2
    fi
  done
  exit 0
fi

checkout="${1:?usage: condor-batch.sh <checkout-dir> <steps-file>}"
steps="${2:?usage: condor-batch.sh <checkout-dir> <steps-file>}"
heads_in="${CONDOR_HEAD:-cse-head.cluster.cs.wwu.edu}"
root="${CLUSTER_CI_ROOT:-/cluster/research-groups/morrison/lds-ci}"
# Two jobs of one workflow run must not share a run directory, so the default
# names the job and the attempt as well as the run (gha#1680).
if [ -n "${GITHUB_RUN_ID:-}" ]; then
  default_run="${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT:-1}-${GITHUB_JOB:-job}"
  default_run="${default_run//[^A-Za-z0-9_-]/_}"
else
  default_run=$(date +%Y%m%d-%H%M%S)
fi
run="${RUN_ID:-$default_run}"
min_steps="${MIN_STEPS:-2}"

n=$(grep -c -E '[^[:space:]]' "$steps" || true)
if [ "$n" -lt "$min_steps" ]; then
  echo "refusing to submit $n step(s): need at least $min_steps; run it on the runner" >&2
  exit 71
fi

# CONDOR_OUTPUT goes into HTCondor's environment attribute, whose syntax is
# whitespace-delimited and quote-sensitive, and names paths inside the checkout
# (gha#1601). Refuse what would break the submit file or leave the checkout.
if [ -n "${CONDOR_OUTPUT:-}" ]; then
  IFS=, read -ra out_paths <<< "$CONDOR_OUTPUT"
  for p in "${out_paths[@]}"; do
    case "$p" in
      *[[:space:]\"\'\\]*)
        echo "CONDOR_OUTPUT must not contain whitespace, quotes or backslashes: $p" >&2; exit 64 ;;
      /* | .. | ../* | */.. | */../*)
        echo "CONDOR_OUTPUT paths must stay inside the checkout: $p" >&2; exit 64 ;;
    esac
  done
fi
stale_min="${STALE_MINUTES:-60}"
# A floor of 15 minutes: a run directory without .cluster-id may be another
# job's copy still in progress.
if [[ ! "$stale_min" =~ ^[0-9]+$ ]] || [ "$((10#$stale_min))" -lt 15 ]; then
  echo "STALE_MINUTES must be a whole number of minutes, at least 15: $stale_min" >&2; exit 64
fi
orphan_hours="${CONDOR_ORPHAN_HOURS:-24}"
[[ "$orphan_hours" =~ ^[0-9]+$ ]] || { echo "CONDOR_ORPHAN_HOURS must be a whole number of hours: $orphan_hours" >&2; exit 64; }
# avoid is the condition on the execute node that CONDOR_EXCLUDE_NODES asks for.
# A name without a dot is refused: HTCondor's Machine attribute holds the full
# name, so a short one would match no node and exclude nothing without a word.
avoid=True
read -ra node_list <<< "$(printf '%s' "${CONDOR_EXCLUDE_NODES:-}" | tr ',\r\n' '   ')"
for node in ${node_list[@]+"${node_list[@]}"}; do
  [[ "$node" =~ ^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)+$ ]] || { echo "CONDOR_EXCLUDE_NODES takes full machine names, such as c-0-0.cluster.cs.wwu.edu: $node" >&2; exit 64; }
  if [ "$avoid" = True ]; then avoid=; else avoid+=' && '; fi
  avoid+="Machine != \"$node\""
done
[ "$avoid" = True ] || echo "condor-batch: the job will not run on ${node_list[*]}" >&2
# ssh joins its arguments into one line that the head's shell splits again.
avoid_arg=$(printf '%q' "$avoid")
# CONDOR_HEAD may list several heads, separated by spaces or commas, each as
# host or host:port. Each run starts at head (run number mod count), spreading
# runs over the heads; that order is then refined by each head's queue (below),
# and a head that does not answer ssh is skipped; none answering is exit 70.
# One head is used as given, with no extra ssh call.
# CONDOR_FALLBACK_HEAD lists heads tried only after every CONDOR_HEAD head,
# never chosen by the spreading: a head whose queue is often long stays usable
# without costing every run that starts there an idle limit (gha#2091).
read -ra head_list <<< "${heads_in//,/ }"
[ "${#head_list[@]}" -gt 0 ] || { echo "CONDOR_HEAD names no head" >&2; exit 64; }
fallback_in="${CONDOR_FALLBACK_HEAD:-}"
read -ra fallback_list <<< "${fallback_in//,/ }"
wait_min="${CONDOR_WAIT_MINUTES:-}"
case "$wait_min" in
  '') wait_min=. ;;
  *[!0-9]*) echo "CONDOR_WAIT_MINUTES must be a positive whole number of minutes: $wait_min" >&2; exit 64 ;;
  *) [ "$((10#$wait_min))" -gt 0 ] || { echo "CONDOR_WAIT_MINUTES must be a positive whole number of minutes: $wait_min" >&2; exit 64; } ;;
esac
idle_min="${CONDOR_IDLE_MINUTES:-}"
case "$idle_min" in
  '') idle_min=. ;;
  *[!0-9]*) echo "CONDOR_IDLE_MINUTES must be a positive whole number of minutes: $idle_min" >&2; exit 64 ;;
  *) [ "$((10#$idle_min))" -gt 0 ] || { echo "CONDOR_IDLE_MINUTES must be a positive whole number of minutes: $idle_min" >&2; exit 64; } ;;
esac
resubmits="${CONDOR_RESUBMITS:-2}"
[[ "$resubmits" =~ ^[0-9]{1,2}$ ]] || { echo "CONDOR_RESUBMITS must be a whole number from 0 to 99: $resubmits" >&2; exit 64; }
resubmit_secs="${CONDOR_RESUBMIT_SECONDS:-60}"
# At most 600: past STALE_MINUTES (at least 15), another job's sweep could take
# the run directory, whose job is not queued during this wait.
{ [[ "$resubmit_secs" =~ ^[0-9]{1,5}$ ]] && [ "$((10#$resubmit_secs))" -le 600 ]; } || { echo "CONDOR_RESUBMIT_SECONDS must be a whole number from 0 to 600: $resubmit_secs" >&2; exit 64; }
reconnect_min="${CONDOR_RECONNECT_MINUTES:-15}"
{ [[ "$reconnect_min" =~ ^[0-9]{1,3}$ ]] && [ "$((10#$reconnect_min))" -le 120 ]; } || { echo "CONDOR_RECONNECT_MINUTES must be a whole number from 0 to 120: $reconnect_min" >&2; exit 64; }
# A job that does not start within CONDOR_IDLE_MINUTES on one head is moved to
# the next head in this order (gha#2087): the script runs itself again with the
# untried heads, in order (CONDOR_HEAD_TRY > 1), and a run directory of its own.
base_run="$run" try="${CONDOR_HEAD_TRY:-1}"
case "$try" in ''|*[!0-9]*) try=1 ;; esac
[ "$try" -le 1 ] || run="$run-h$try"
start=0
if [ "$try" -le 1 ]; then
  run_num="${run//[^0-9]/}"
  start=$(( 10#${run_num:-0} % ${#head_list[@]} ))
fi
order=()
for offset in $(seq 0 $(( ${#head_list[@]} - 1 ))); do
  order+=("${head_list[$(( (start + offset) % ${#head_list[@]} ))]}")
done
# A fallback head already in CONDOR_HEAD is not tried twice.
for candidate in ${fallback_list[@]+"${fallback_list[@]}"}; do
  case " ${order[*]} " in *" $candidate "*) ;; *) order+=("$candidate") ;; esac
done
# request_size (sourced): a request size such as 8GB in KiB or MiB.
# shellcheck source=condor-batch/request-size.sh
source "$(dirname "${BASH_SOURCE[0]}")/request-size.sh"
# With more than one head, each is asked, in parallel and within
# CONDOR_PROBE_SECONDS (default 60), how many jobs sit idle in its queue and how
# many copies of this job fit in its unclaimed slots (gha#2093). Free slots
# alone mislead: cse-head had 28 of 108 unclaimed on 2026-11-17 and still held
# jobs for hours, because they did not fit the request. Heads where more copies
# fit than jobs wait go first, by that margin; the rest keep the order above.
# A head whose queue cannot be read, or that does not report in time, keeps
# its place, and one that does not answer ssh is dropped.
head_entry="${order[0]}" rest=()
if [ "${#order[@]}" -gt 1 ]; then
  probe_cpus="${REQUEST_CPUS:-4}"; [[ "$probe_cpus" =~ ^[0-9]+$ ]] || probe_cpus=0
  probe_mem=$(request_size "${REQUEST_MEMORY:-8GB}" 1024 1024)
  # The floor, not the request sized to the checkout below: the probe runs
  # before the checkout is packed, so it may rank a head where the job fits
  # only the floor; the idle limit then moves the job on.
  probe_disk=$(request_size "${REQUEST_DISK:-20GB}" 1 1)
  probe_secs="${CONDOR_PROBE_SECONDS:-60}"; [[ "$probe_secs" =~ ^[0-9]+$ ]] || probe_secs=60
  probe_dir=$(mktemp -d)
  limit=(); command -v timeout >/dev/null && limit=(timeout "$probe_secs")
  for i in "${!order[@]}"; do
    candidate="${order[$i]}"
    cport=(); [[ "$candidate" != *:* ]] || cport=(-p "${candidate##*:}")
    ${limit[@]+"${limit[@]}"} ssh "${ssh_opts[@]}" ${cport[@]+"${cport[@]}"} -o ConnectTimeout=15 "${candidate%%:*}" \
      bash -s -- "$probe_cpus" "$probe_mem" "$probe_disk" "$avoid_arg" > "$probe_dir/$i" 2>/dev/null <<'PROBE' &
set -o pipefail
idle=$(condor_q -allusers -constraint 'JobStatus == 1' -af ClusterId | wc -l) || exit 0
fit=$(condor_status -constraint "State == \"Unclaimed\" && ($4)" -af Cpus Memory Disk |
  awk -v c="$1" -v m="$2" -v d="$3" '
    { n = -1
      if (c > 0) { k = int($1 / c); n = k }
      if (m > 0) { k = int($2 / m); if (n < 0 || k < n) n = k }
      if (d > 0) { k = int($3 / d); if (n < 0 || k < n) n = k }
      if (n > 0) total += n }
    END { print total + 0 }') || exit 0
echo "condor-queue $idle $fit"
PROBE
    echo $! > "$probe_dir/$i.pid"
  done
  ranked=() unranked=()
  for i in "${!order[@]}"; do
    candidate="${order[$i]}"
    status=0; wait "$(cat "$probe_dir/$i.pid")" || status=$?
    if [ "$status" -eq 124 ]; then
      # timeout killed a probe that may only be slow: keep the head's place.
      echo "head $candidate did not report within ${probe_secs}s; keeping its place in the order" >&2
      unranked+=("$candidate")
      continue
    elif [ "$status" -ne 0 ]; then
      echo "head $candidate did not answer ssh; skipping it" >&2
      continue
    fi
    read -r tag idle fit _ < "$probe_dir/$i" || tag=
    if [ "$tag" != condor-queue ] || [[ ! "$idle$fit" =~ ^[0-9]+$ ]]; then
      echo "head $candidate: queue could not be read; keeping its place in the order" >&2
      unranked+=("$candidate")
      continue
    fi
    echo "head $candidate: $idle idle job(s) in the queue; $fit copies of this job fit in unclaimed slots" >&2
    if [ "$fit" -gt "$idle" ]; then
      ranked+=("$(( fit - idle )) $i $candidate")
    else
      unranked+=("$candidate")
    fi
  done
  rm -rf "$probe_dir"
  chosen=()
  if [ "${#ranked[@]}" -gt 0 ]; then
    while read -r _ _ candidate; do chosen+=("$candidate"); done < <(printf '%s\n' "${ranked[@]}" | sort -k1,1nr -k2,2n)
  fi
  chosen+=(${unranked[@]+"${unranked[@]}"})
  [ "${#chosen[@]}" -gt 0 ] || { echo "no cluster head answered ssh" >&2; exit 70; }
  head_entry="${chosen[0]}" rest=("${chosen[@]:1}")
  echo "chose head $head_entry (order: ${chosen[*]})" >&2
fi
head_host="${head_entry%%:*}" head_port=
[[ "$head_entry" != *:* ]] || head_port="${head_entry##*:}"
[ -z "$head_port" ] || ssh_opts+=(-p "$head_port")
# A head in the CSCI desktop pool (CONDOR_DESKTOP_HEADS, default csci-lab-head*)
# has no /cluster, so the run directory lives under CONDOR_DESKTOP_ROOT (default
# /academic/dem-courses/lds-ci), its job needs +CSCI_GrpDesktop, and the
# Apptainer image is transferred with the job from CONDOR_IMAGE_FILE instead of
# read in place. Runs were staged under the NFS login home until Ezra moved them
# to /academic/dem-courses on 2026-11-30 (gha#2247): the checkout is packed on
# the runner's local disk, and only the tarball crosses to the shared directory.
desktop=0
read -ra pools <<< "${CONDOR_DESKTOP_HEADS:-csci-lab-head*}"
for pool in "${pools[@]}"; do
  # shellcheck disable=SC2254
  case "$head_host" in $pool) desktop=1 ;; esac
done
image_file=''
old_root=.
if [ "$desktop" = 1 ]; then
  root="${CONDOR_DESKTOP_ROOT:-/academic/dem-courses/lds-ci}"
  # Each job also sweeps the old root in the login home (CONDOR_DESKTOP_OLD_ROOT,
  # default lds-ci, relative to the home), so the runs left there before the move
  # are removed, with condor_rm for any job still queued past CONDOR_ORPHAN_HOURS.
  old_root="${CONDOR_DESKTOP_OLD_ROOT:-lds-ci}"
  image_file="${CONDOR_IMAGE_FILE:-}"
  [ -z "$image_file" ] || [ -r "$image_file" ] || { echo "CONDOR_IMAGE_FILE is not readable: $image_file" >&2; exit 70; }
fi
transfer_failed() { echo "${1:-copying to the cluster head failed}" >&2; exit 70; }
# sweep_runs (defined on the head): a job that did not end normally keeps its
# run directory, and a cancelled run can leave its job queued. Enough of either
# fill the head's disk or quota, after which every copy fails ("Disk quota
# exceeded"). So every job, before it is submitted, removes the other run
# directories older than STALE_MINUTES (default 60) whose job is no longer
# queued, and first removes with condor_rm a job still queued from a directory
# older than CONDOR_ORPHAN_HOURS (default 24; 0 never removes a queued job).
# When the first copy fails, the same sweep runs and the copy is tried once more.
# Several heads share one run root (cse-head and csci-head both use
# /cluster/research-groups), and a schedd knows only its own queue, so:
# - each run records its head in .head, and a head checks the queue only for
#   its own runs; another head's run is removed, without condor_rm, when it
#   never submitted a job, or once it is older than twice CONDOR_ORPHAN_HOURS
#   (with 0, never). The owning head removes its job at CONDOR_ORPHAN_HOURS
#   only if it runs a sweep, which it does when it gets a job; a head that gets
#   none for that long leaves its job queued with no directory, and the job is
#   held for its missing input and removed by periodic_remove when it starts;
# - a job counts as queued only when this schedd has it with this directory's
#   log (one condor_q -af ClusterId UserLog listing per sweep), so a cluster id
#   another head reused is not mistaken for it;
# - a submitted run from before .head existed is left until CONDOR_ORPHAN_HOURS
#   (so with 0, such runs are never removed);
# - when the queue listing cannot be read, no submitted directory is removed.
# A directory is renamed out of the way at once and deleted in a detached
# background process, so a large backlog (3.6 TB on csci-lab-head) does not
# delay the job. Only digit-led names are swept, so an image directory beside
# them is never touched.
# shellcheck disable=SC2016
sweep_fn='sweep_runs() {
  local root d id q owner me old older trash listing= listed=
  root=$(cd "$1" 2>/dev/null && pwd) || return 0
  me=$(hostname)
  for d in "$root"/[0-9]*; do
    [ -d "$d" ] && [ "${d##*/}" != "$4" ] || continue
    [ -n "$(find "$d" -maxdepth 0 -mmin +"$2" 2>/dev/null)" ] || continue
    old= older=
    if [ "$3" -gt 0 ] && [ -n "$(find "$d" -maxdepth 0 -mmin +"$(($3 * 60))" 2>/dev/null)" ]; then old=1; fi
    if [ -n "$old" ] && [ -n "$(find "$d" -maxdepth 0 -mmin +"$(($3 * 120))" 2>/dev/null)" ]; then older=1; fi
    # A concurrent job may remove $d between the tests and the reads.
    owner=
    if [ -s "$d/.head" ]; then owner=$(head -n 1 "$d/.head" 2>/dev/null) || continue; fi
    id=
    if [ -s "$d/.cluster-id" ]; then id=$(head -n 1 "$d/.cluster-id" 2>/dev/null) || continue; fi
    if [ -n "$owner" ] && [ "$owner" != "$me" ]; then
      # Another head owns it, and this schedd cannot see its queue. Remove it
      # only when it never submitted a job, or once it is past twice the orphan
      # limit, so the owning head has had its turn to condor_rm the job first.
      [ -z "$id" ] || [ -n "$older" ] || continue
    elif [ -n "$id" ]; then
      [ -n "$owner" ] || [ -n "$old" ] || continue
      # One queue listing per sweep, read only when needed. When it cannot be
      # read, no submitted directory is removed.
      if [ -z "$listed" ]; then
        listed=bad
        if listing=$(timeout 60 condor_q -af ClusterId UserLog 2>/dev/null); then listed=ok; fi
      fi
      [ "$listed" = ok ] || continue
      # No early exit in awk: on a long listing, printf would then die of
      # SIGPIPE, and pipefail with set -e would end the whole script.
      q=$(printf "%s\n" "$listing" | awk -v id="$id" "!found && \$1 == id { sub(/^[^ ]+ /, \"\"); print; found = 1 }")
      # Compare physical paths, so a symlinked root spelled two ways still matches.
      [ -z "$q" ] || [ "$q" = "$d/condor.log" ] ||
        q="$(cd "${q%/*}" 2>/dev/null && pwd -P)/condor.log" || q=
      if [ "$q" = "$d/condor.log" ] || [ "$q" = "$(cd "$d" && pwd -P)/condor.log" ]; then
        [ -n "$old" ] || continue
        echo "condor-batch: cluster $id has been queued from $d for over $3 hours; removing it" >&2
        condor_rm "$id" >&2 || continue
      fi
    fi
    trash="$root/.condor-trash-${d##*/}-$$"
    mv "$d" "$trash" 2>/dev/null || continue
    echo "condor-batch: removing stale run directory $d" >&2
  done
  # One deleter at a time: a deleter that finds the lock held (flock exit 75)
  # leaves the trash to the running one, and trash renamed after that one
  # started waits for the next sweep. Any other flock failure (no locking on
  # the NFS root, say) deletes without the lock, so trash never piles up.
  for trash in "$root"/.condor-trash-*; do
    [ -e "$trash" ] || continue
    if command -v flock > /dev/null 2>&1; then
      setsid nohup sh -c "flock -n -E 75 \"\$1/.condor-trash.lock\" rm -rf \"\$1\"/.condor-trash-*; rc=\$?; [ \"\$rc\" -eq 0 ] || [ \"\$rc\" -eq 75 ] || rm -rf \"\$1\"/.condor-trash-*" sh "$root" > /dev/null 2>&1 < /dev/null &
    else
      setsid nohup rm -rf "$root"/.condor-trash-* > /dev/null 2>&1 < /dev/null &
    fi
    break
  done
}'
# RSYNC_EXCLUDE (space-separated patterns) keeps paths such as .git, whose pack
# files are the largest part of a checkout, out of the tarball.
excludes=()
read -ra patterns <<< "${RSYNC_EXCLUDE:-}"
for pattern in ${patterns[@]+"${patterns[@]}"}; do excludes+=("--exclude=$pattern"); done
# A checkout missing tracked files would run every step against a partial tree
# and fail far from the cause (lds#3285: the job's tree had no tools/). Stop
# here instead, naming the files, with a code the action does not rerun
# locally, since the runner's own tree is the one that is incomplete.
if top=$(git -C "$checkout" rev-parse --show-toplevel 2>/dev/null) &&
  [ "$(cd "$top" && pwd -P)" = "$(cd "$checkout" && pwd -P)" ]; then
  missing=$(git -C "$checkout" ls-files --deleted 2>/dev/null) || missing=
  if [ -n "$missing" ]; then
    count=$(printf '%s\n' "$missing" | wc -l | tr -d ' ')
    echo "::error::the checkout in $checkout is missing $count tracked file(s), so the job would run on a partial tree; first ones: $(printf '%s\n' "$missing" | head -n 5 | paste -sd ' ' -)" >&2
    exit 75
  fi
fi
pack_dir=$(mktemp -d)
trap 'rm -rf "$pack_dir"' EXIT
# --totals (GNU tar) reports the unpacked size, which the disk request has to
# cover; a tar without it gets the estimate below.
totals=()
tar --totals -cf /dev/null -T /dev/null 2>/dev/null && totals=(--totals)
if ! tar ${totals[@]+"${totals[@]}"} -czf "$pack_dir/checkout.tar.gz" ${excludes[@]+"${excludes[@]}"} -C "$checkout" . 2> "$pack_dir/tar.err"; then
  cat "$pack_dir/tar.err" >&2
  echo "packing the checkout failed" >&2; exit 70
fi
grep -v '^Total bytes written' "$pack_dir/tar.err" >&2 || true
tar_kib=$(du -k "$pack_dir/checkout.tar.gz" | cut -f1)
raw_bytes=$(sed -n 's/^Total bytes written: \([0-9][0-9]*\).*/\1/p' "$pack_dir/tar.err" | head -n 1)
# A tar without --totals output: assume the checkout unpacks to three times
# its tarball.
raw_kib=$(( ${raw_bytes:-0} / 1024 )); [ "$raw_kib" -gt 0 ] || raw_kib=$(( tar_kib * 3 ))
image_kib=0; [ -z "$image_file" ] || image_kib=$(du -kL "$image_file" | cut -f1)
git_note=
if [ -d "$checkout/.git" ]; then
  case " ${RSYNC_EXCLUDE:-} " in
    *" .git "*) ;;
    *)
      git_kib=$(du -sk "$checkout/.git" 2>/dev/null | cut -f1) || git_kib=
      [ -z "$git_kib" ] || git_note=", of which .git is $(( git_kib / 1024 )) MiB" ;;
  esac
fi
# The request covers the tarball and the unpacked checkout (both exist while
# the job unpacks), the image, and CONDOR_DISK_HEADROOM for what the steps
# write; REQUEST_DISK is the floor. An unreadable REQUEST_DISK is passed as given.
disk_req="${REQUEST_DISK:-20GB}"
floor_kib=$(request_size "$disk_req" 1 1)
headroom_kib=$(request_size "${CONDOR_DISK_HEADROOM:-10GB}" 1 1)
if [ "$floor_kib" -gt 0 ]; then
  need_kib=$(( tar_kib + raw_kib + image_kib + headroom_kib ))
  disk_req=$(( need_kib > floor_kib ? need_kib : floor_kib ))
  disk_note="$(( (disk_req + 1048575) / 1048576 )) GiB"
else
  disk_note="$disk_req"
fi
echo "condor-batch: checkout tarball $(( tar_kib / 1024 )) MiB, $(( raw_kib / 1024 )) MiB unpacked${git_note}; requesting $disk_note of scratch disk" >&2
# The run directory holds a private repository's checkout, and the desktop root
# is a shared course directory, so on every head the remote rsync runs under
# umask 077 (the directories --mkpath creates are owner-only) and the files are
# sent owner-only. The remote script then sets the run directory's mode outright,
# since a default ACL on the root would override the umask.
private=('--rsync-path=umask 077 && rsync' '--chmod=D700,F600')
stall_secs="${CONDOR_STALL_SECONDS:-300}"
[[ "$stall_secs" =~ ^[1-9][0-9]{0,5}$ ]] || stall_secs=300
send=(rsync -a "--timeout=$stall_secs" "${private[@]}" -e "ssh ${ssh_opts[*]}")
hung="stalled for ${stall_secs}s; the head's disk may be hung"
copied=0
for attempt in 1 2; do
  copy_rc=0
  "${send[@]}" --mkpath "$pack_dir/checkout.tar.gz" "$head_host:$root/$run/checkout.tar.gz" &&
    "${send[@]}" --mkpath "$steps" "$head_host:$root/$run/.condor-steps" &&
    { [ -z "$image_file" ] || "${send[@]}" "$image_file" "$head_host:$root/$run/$(basename "$image_file")"; } || copy_rc=$?
  if [ "$copy_rc" = 0 ]; then
    copied=1
    break
  fi
  # rsync exits 30 when its --timeout runs out.
  [ "$copy_rc" -ne 30 ] || transfer_failed "copying to $head_host $hung"
  [ "$attempt" = 1 ] || break
  echo "copy failed; removing run directories older than $stale_min minutes from $root" >&2
  sweep_rc=0 limit=()
  command -v timeout >/dev/null && limit=(timeout -k 10 "$stall_secs")
  # shellcheck disable=SC2016
  printf '%s\nsweep_runs "$@"\n' "$sweep_fn" |
    ${limit[@]+"${limit[@]}"} ssh "${ssh_opts[@]}" "$head_host" bash -s -- "$root" "$stale_min" "$orphan_hours" "$run" || sweep_rc=$?
  # timeout exits 124, or 137 when it had to send SIGKILL.
  case "$sweep_rc" in 124|137) transfer_failed "removing old run directories on $head_host $hung" ;; esac
done
[ "$copied" = 1 ] || transfer_failed

# Record the run until its job is known to be gone, so the action's always()
# step can remove the job if this script is killed (see --cancel).
state_file=
if [ -n "${CONDOR_STATE_DIR:-}" ]; then
  mkdir -p "$CONDOR_STATE_DIR"
  state_file="$CONDOR_STATE_DIR/$run.state"
  printf '%s\n%s\n%s\n' "$head_host" "$head_port" "$root/$run" > "$state_file"
fi
# A cancelled workflow run kills this script, not the cluster job, which keeps
# running and keeps its run directory (the quota filled this way on
# 2026-11-03). On SIGTERM, SIGINT or SIGHUP, remove the job and the directory.
# shellcheck disable=SC2090
trap 'printf "%s\n" "$clean_script" | ssh "${ssh_opts[@]}" "$head_host" bash -s -- "$root/$run" report || true; rm -rf "$pack_dir"; exit 143' TERM INT HUP

# The remote script runs on the head, in three parts: remote_start, then
# remote_submit (which writes the job) or, after a dropped connection,
# remote_resume, and then remote_wait, which submits a new job and waits for it.
# read ends at the end of the text, so it always returns 1.
# A desktop head has no cluster home, so a cluster-home image path never applies.
# Clear a copy, not CONDOR_IMAGE itself: that is exported, and a retry on the
# next head (the exec below) inherited the empty value, so a cluster head ran
# the steps on its host R with no image (gha#2488).
cluster_image="${CONDOR_IMAGE:-}"
[ "$desktop" != 1 ] || cluster_image=
IFS= read -r -d '' remote_start <<'REMOTE' || true
set -euo pipefail
# The job script, submit file and logs stay owner-only, like the tarball.
umask 077
# ssh drops an empty argument, so the optional image comes last and a bare dot
# stands for "no transferred image".
dir=$1 cpus=$2 mem=$3 disk=$4 desktop=$5 sent_image=$6 image=${7:-.} out=${8:-.} wait_min=${9:-.} idle_min=${10:-.}
stale_min=${11:-60} orphan_hours=${12:-24} old_root=${13:-.} resubmits=${14:-0} resubmit_secs=${15:-60}
# elapsed is a dot for a new job, and otherwise the seconds since it was started.
elapsed=${16:-.}
avoid=${17:-True}
[ "$image" != . ] || image=
# A relative old root is under the login home, where the shell starts.
[ "$old_root" = . ] || old_root=$(cd "$old_root" 2>/dev/null && pwd -P) || old_root=.
cd "$dir"
dir=$PWD
REMOTE
IFS= read -r -d '' remote_submit <<'REMOTE' || true
# A default ACL on the root overrides the umask, so set the mode outright: no
# one else can then reach the logs, which hold the steps' output.
chmod 700 .
if [ "$desktop" = 1 ]; then
  # The desktop root is a shared course directory. Stage there only when this
  # account owns it, and keep it closed, so no one else can swap a run in.
  if [ ! -O .. ]; then
    echo "condor-batch: ${dir%/*} is not owned by $(id -un), so the run is not staged there" >&2
    cd / && rm -rf "$dir"
    exit 70
  fi
  chmod 700 ..
fi
hostname > .head
sweep_runs "${dir%/*}" "$stale_min" "$orphan_hours" "${dir##*/}"
# Desktop runs were staged in the login home until 2026-11-30 (gha#2247).
if [ "$old_root" != . ] && [ "$old_root" != "$(cd .. && pwd -P)" ]; then
  sweep_runs "$old_root" "$stale_min" "$orphan_hours" ""
fi
extra_input= extra_attr=
if [ "$desktop" = 1 ]; then extra_attr='+CSCI_GrpDesktop = True'; fi
req_attr=
if [ "$avoid" != True ]; then req_attr="requirements = $avoid"; fi
if [ "$sent_image" != . ]; then image=$sent_image; extra_input=", $dir/$sent_image"; fi
if [ -n "$github_token" ]; then extra_input+=", $dir/.github-token"; fi
out_attr='transfer_output_files = ""' env_attr=
if [ "$out" != . ]; then
  out_attr='transfer_output_files = output.tar.gz'
  env_attr="environment = \"CONDOR_OUTPUT=$out\""
fi
cat > .condor-run.sh <<'RUN'
#!/usr/bin/env bash
# Runs in the execute node's scratch directory (HTCondor's working directory):
# the tarball and the steps file were transferred here, and everything the
# steps write stays here until HTCondor deletes it when the job ends.
# Steps are read on fd 3 and each step gets /dev/null as stdin, so no step can
# eat the steps file (which dropped the first step's output).
img=${1:-}; scratch=$PWD
# A transferred image arrives as a bare file name in the scratch directory.
[ -z "$img" ] || [[ "$img" == /* ]] || img="$scratch/$img"
mkdir -p "$scratch/work/.home" "$scratch/.tmp"
# Name the machine, its processor and its load, so that slow machines can be
# told apart in the log (gha#3263). HTCondor writes the machine's attributes to
# the file $_CONDOR_MACHINE_AD; its name there is what exclude-nodes takes.
machine=$(sed -n 's/^Machine = "\(.*\)"$/\1/p' "${_CONDOR_MACHINE_AD:-/dev/null}" 2>/dev/null)
cpu=$(sed -n 's/^model name[[:space:]]*: //p' /proc/cpuinfo 2>/dev/null | head -n 1)
load=$(cut -d ' ' -f 1 /proc/loadavg 2>/dev/null)
echo "condor-batch: the job runs on ${machine:-$(hostname)} (${cpu:-unknown processor}, load ${load:-unknown} on $(nproc --all) CPUs)" >&2
# A failed extraction (a full scratch disk, a truncated transfer) leaves a
# partial tree; exit 74 so the runner reruns the steps itself (lds#3285).
# A returned path still needs output.tar.gz, or the transfer holds the job
# instead of letting it end with 74.
if ! tar -xzf checkout.tar.gz -C "$scratch/work"; then
  echo "::error::could not extract the checkout: tar failed (is the scratch disk full?)"
  [ -z "${CONDOR_OUTPUT:-}" ] || tar -czf "$scratch/output.tar.gz" -T /dev/null
  exit 74
fi
# The tarball counts against the disk request, and the steps never read it.
rm -f checkout.tar.gz
# Give the steps the caller's GitHub token. Apptainer passes an APPTAINERENV_
# variable into the container even under --containall, and, unlike --env, that
# keeps the token out of the process list.
if [ -s .github-token ]; then
  GITHUB_PAT=$(cat .github-token)
  export GITHUB_PAT APPTAINERENV_GITHUB_PAT="$GITHUB_PAT"
  rm -f .github-token
fi
export TMPDIR="$scratch/.tmp"; cd "$scratch/work"; rc=0; i=0
# uv's Python directory must have /uv/python/ in its path: that is how reticulate
# knows a downloaded Python. Elsewhere it downloads the next older Python for
# each page, until one lacks a shared library and the render fails.
wrap=()
[ -z "$img" ] || wrap=(apptainer exec --containall --bind "$scratch/work:/work" --bind "$TMPDIR:/tmp" --pwd /work --home /work/.home --env LANG=C.UTF-8 --env TMPDIR=/tmp --env UV_CACHE_DIR=/work/.uvcache --env UV_PYTHON_INSTALL_DIR=/work/.home/.local/share/uv/python --env TEXMFVAR=/tmp --env TEXMFCACHE=/tmp "$img")
while IFS= read -r cmd <&3; do
  [ -n "${cmd//[[:space:]]/}" ] || continue
  i=$((i+1)); echo "::step $i: $cmd"
  "${wrap[@]}" bash -c "$cmd" < /dev/null || { rc=$?; echo "::step $i failed rc=$rc"; }
done 3< "$scratch/.condor-steps"
# Pack the returned path; an empty tarball when the path was never made, so
# the transfer never holds the job.
if [ -n "${CONDOR_OUTPUT:-}" ]; then
  IFS=, read -ra outs <<< "$CONDOR_OUTPUT"; keep=()
  for p in "${outs[@]}"; do [ ! -e "$scratch/work/$p" ] || keep+=("$p"); done
  if [ "${#keep[@]}" -gt 0 ]; then
    tar -czf "$scratch/output.tar.gz" -C "$scratch/work" "${keep[@]}" \
      || echo "::could not pack the output: tar failed (is the scratch disk full?)"
  else
    tar -czf "$scratch/output.tar.gz" -T /dev/null
  fi
fi
# 74 means "the checkout did not arrive", so a step's own 74 is reported as 1.
[ "$rc" != 74 ] || rc=1
exit $rc
RUN
chmod +x .condor-run.sh
cat > .condor.sub <<SUB
universe = vanilla
executable = $dir/.condor-run.sh
arguments = $image
getenv = False
request_cpus = $cpus
request_memory = $mem
request_disk = $disk
# A held job (one over its disk request, say) never resumes on its own, and
# condor_wait would wait for it forever: remove it, so the run ends with exit 70.
periodic_remove = JobStatus == 5
output = $dir/out.log
error = $dir/err.log
# Stream the job's stdout and stderr to the head while it runs. Without this
# they arrive only when the job exits, so a job removed at the wait limit
# leaves no output at all and nobody can see which step stalled (mlg#488).
stream_output = True
stream_error = True
log = $dir/condor.log
should_transfer_files = YES
when_to_transfer_output = ON_EXIT
transfer_input_files = $dir/checkout.tar.gz, $dir/.condor-steps$extra_input
$extra_attr
$req_attr
$out_attr
$env_attr
queue 1
SUB
attempt=1 submitted=
REMOTE
IFS= read -r -d '' remote_resume <<'REMOTE' || true
# The shell that waited before the connection dropped may still run, since a
# lost network does not end it. Stop it, so that only one shell reads, resubmits
# or removes this job. Without -ww, ps cuts the command line at the terminal's
# width, or at $COLUMNS, and the folder name at its end is lost.
old=$(cat .waiter 2>/dev/null) || old=
case "$old" in
  ''|*[!0-9]*) ;;
  *) case "$(ps -ww -o args= -p "$old" 2>/dev/null)" in *"${dir##*/}"*) kill "$old" 2>/dev/null || true ;; esac ;;
esac
# Claim the job now, so a connection made after another drop stops this shell.
echo "$$" > .waiter
# A condor_submit that was running when the connection dropped may still finish,
# so give its job log 30 s to appear before calling the queue empty.
for _ in 1 2 3 4 5 6; do [ ! -s condor.log ] || break; sleep 5; done
# The job's own log says which job this is: .cluster-id may be missing, or name
# the job before a resubmission.
[ ! -s condor.log ] || sed -n 's/^000 (0*\([0-9][0-9]*\)\..*/\1/p' condor.log | tail -n 1 > .cluster-id
if [ ! -s .cluster-id ] || [ ! -s condor.log ]; then
  echo "condor-batch: no job was in the queue when the connection dropped" >&2
  cd / && rm -rf "$dir"
  exit 70
fi
echo "condor-batch: connected to $(hostname) again; still waiting for cluster $(cat .cluster-id)" >&2
# Each held attempt left its log as condor.log.<attempt>.
attempt=1 submitted=1
while [ -e "condor.log.$attempt" ]; do attempt=$((attempt + 1)); done
REMOTE
IFS= read -r -d '' remote_wait <<'REMOTE' || true
echo "$$" > .waiter
# spent is how long the earlier submissions took, or the wait before the
# connection dropped, so CONDOR_WAIT_MINUTES counts from the first submission.
[ "$elapsed" != . ] || elapsed=0
spent=$elapsed waiting_since=$SECONDS
while :; do
  # The first submission fails with condor_submit's own code, as it always has.
  # A resubmission that fails is the cluster's trouble, not a step's.
  # After a dropped connection the job is already in the queue.
  if [ -z "$submitted" ]; then
    # HTCondor sends the token to the job as a file, owner-only by the umask.
    # The output of condor_submit goes to a file, not through tee: when the
    # connection drops here, tee fails, and an accepted job would lose its token
    # as if it were refused.
    { [ -z "${github_token:-}" ] || printf '%s\n' "$github_token" > .github-token; } &&
      condor_submit .condor.sub > .submit.out || {
      submit_rc=$?
      rm -f .github-token
      cat .submit.out || true
      [ "$attempt" = 1 ] || { echo "condor-batch: resubmitting the job failed" >&2; exit 70; }
      exit "$submit_rc"
    }
    sed -n 's/.*submitted to cluster \([0-9][0-9]*\)\..*/\1/p' .submit.out > .cluster-id || { rm -f .github-token; exit 1; }
    cat .submit.out
  fi
  submitted=
  wait_rc=0 wait_args=() waited=0 late=
  if [ "$idle_min" != . ] && [ -s .cluster-id ]; then
    # A job still idle (JobStatus 1) after the idle limit is removed below, so
    # the runner takes over; one that started is waited for as usual (gha#2085).
    waited=$((10#$idle_min * 60))
    if [ "$wait_min" != . ]; then
      # After a dropped connection less than the idle limit may be left.
      left=$((10#$wait_min * 60 - spent))
      [ "$left" -gt 0 ] || left=1
      [ "$waited" -le "$left" ] || waited=$left
    fi
    idle_rc=0
    condor_wait -wait "$waited" condor.log || idle_rc=$?
    if [ "$idle_rc" -ne 0 ]; then
      status=$(timeout 60 condor_q "$(cat .cluster-id)" -af JobStatus 2>/dev/null | head -n 1) || true
      # An evicted job is idle again (JobStatus 1) and waits to be matched anew,
      # but it did start: its execute event (001) is in condor.log. Such a job is
      # left to the wait limit like any started job, since a desktop pool's
      # PREEMPT policy evicts running jobs, and reading one as never started
      # removed a render 20 minutes in (gha#2488).
      started=0
      [ ! -f condor.log ] || ! grep -q '^001 (' condor.log || started=1
      # A window cut short by the wait limit says nothing about the idle limit.
      if [ "$status" = 1 ] && [ "$started" = 0 ] && [ "$waited" -eq "$((10#$idle_min * 60))" ]; then
        late="did not start within $idle_min minutes" wait_rc=$idle_rc waited=-1
      fi
    else
      # The job ended inside the idle window: skip the second wait.
      waited=-1
    fi
  fi
  if [ "$waited" -ge 0 ]; then
    if [ "$wait_min" != . ]; then
      left=$((10#$wait_min * 60 - spent - waited))
      [ "$left" -gt 0 ] || left=1
      wait_args=(-wait "$left")
    fi
    condor_wait ${wait_args[@]+"${wait_args[@]}"} condor.log || wait_rc=$?
    [ "$wait_min" = . ] || [ "$wait_rc" -eq 0 ] || late="did not end within $wait_min minutes"
  fi
  # Resubmit a job the cluster's side held and periodic_remove then removed
  # (gha#2300: "NFS changes (by user condor)" turned a required check red).
  # The reason is the hold's when the job's last events are a hold (012) with
  # code 1, which condor_hold sets, by a user other than this account, and then
  # the removal (009) by periodic_remove. Every other hold code (the disk
  # request, a failed transfer) is the job's own and would come back.
  reason=
  if [ -z "$late" ] && [ "$attempt" -le "$((10#$resubmits))" ] && [ -f condor.log ]; then
    reason=$(awk -v me="$(id -un)" '
      /^[0-9][0-9][0-9] \(/ { ev = $1; gone = 0; if (ev != "009") { reason = ""; code = "" } }
      ev == "009" && /PeriodicRemove/ { gone = 1 }
      ev == "012" && /\(by user [^)]*\)[[:space:]]*$/ {
        reason = $0; sub(/^[[:space:]]+/, "", reason)
        who = $0; sub(/.*\(by user /, "", who); sub(/[@)].*/, "", who) }
      ev == "012" && $1 == "Code" { code = $2 }
      END { if (gone && reason != "" && code == "1" && who != me) print reason }' condor.log)
  fi
  [ -n "$reason" ] || break
  spent=$((elapsed + SECONDS - waiting_since + 10#$resubmit_secs))
  if [ "$wait_min" != . ]; then
    need=0; [ "$idle_min" = . ] || need=$((10#$idle_min * 60))
    if [ $((10#$wait_min * 60 - spent)) -le "$need" ]; then
      echo "condor-batch: not resubmitting the held job: too little of its $wait_min minutes is left" >&2
      break
    fi
  fi
  # Keep what the held attempt printed, then start the next one on clean logs.
  [ ! -f out.log ] || cat out.log
  [ ! -f err.log ] || cat err.log >&2
  echo "condor-batch: the cluster held and removed the job: $reason; resubmitting it in $((10#$resubmit_secs)) s ($attempt of at most $((10#$resubmits)))" >&2
  rm -f out.log err.log output.tar.gz
  sleep "$((10#$resubmit_secs))"
  # A newer connection may have taken the job over during the sleep.
  [ "$(cat .waiter)" = "$$" ] || { echo "condor-batch: another connection waits for this job now" >&2; exit 70; }
  # Move the log only now: a connection dropped during the sleep finds the held
  # job in condor.log when it is made again, and resubmits it.
  mv condor.log "condor.log.$attempt"
  attempt=$((attempt + 1))
done
# No later submission needs the token, and some exits below keep the directory.
rm -f .github-token
[ ! -f out.log ] || cat out.log
[ ! -f err.log ] || cat err.log >&2
# Record how long the job sat in the queue, from the submit (000) and first
# execute (001) events of condor.log, so the heads can be ranked by how soon
# they start a job (gha#2087). A log in another date format is skipped.
if [ -f condor.log ]; then
  t0=$(sed -n 's/^000 ([^)]*) \([0-9-]* [0-9:]*\) .*/\1/p' condor.log | head -n 1)
  t1=$(sed -n 's/^001 ([^)]*) \([0-9-]* [0-9:]*\) .*/\1/p' condor.log | head -n 1)
  s0=$(date -d "$t0" +%s 2>/dev/null) || s0=
  s1=$(date -d "$t1" +%s 2>/dev/null) || s1=
  if [ -n "$t0" ] && [ -n "$s0" ] && [ -n "$t1" ] && [ -n "$s1" ]; then
    echo "condor-batch: head $(hostname) started the job after $((s1 - s0)) s in the queue" >&2
  elif [ -n "$t0" ]; then
    echo "condor-batch: head $(hostname) did not start the job" >&2
  fi
  # An eviction (004) sends the job back to the queue, to start over from the
  # beginning on another slot, so say how often that happened and why.
  evictions=$(grep -c '^004 (' condor.log) || true
  if [ "${evictions:-0}" -gt 0 ]; then
    # Only an eviction's own Reason line: a hold or abort event carries one too.
    reasons=$(awk '/^[0-9][0-9][0-9] \(/ { ev = $1 } ev == "004" && sub(/^[[:space:]]*Reason: /, "") { print }' condor.log | sort | uniq -c | sed 's/^ *//' | paste -sd ';' -) || true
    echo "condor-batch: the job was evicted $evictions time(s) and restarted from the beginning${reasons:+ ($reasons)}" >&2
  fi
  # Print the job's resource use against its request, from the
  # "Partitionable Resources" table of the last job-terminated (005) event in
  # condor.log, so a job using more CPUs, memory or disk than it asked for
  # shows in the log. An eviction (004) carries such a table too, for one
  # earlier run of the job, so tables in other events are skipped.
  # The Cpus usage is the job's CPU time divided by its wall time.
  awk '/^[0-9][0-9][0-9] \(/ { ev = $1; keep = 0 } ev == "005" && /Partitionable Resources/ { n = 0; keep = 1 } keep && /^[[:space:]]*\.\.\.[[:space:]]*$/ { keep = 0 } keep { block[++n] = $0 } END { if (n) { print "condor-batch: resources used by the job (usage, request, allocated):"; for (i = 1; i <= n; i++) print block[i] } }' condor.log >&2 || true
fi
rv=
[ ! -f condor.log ] || rv=$(sed -n 's/.*return value \([0-9]*\)).*/\1/p' condor.log | tail -1)
if [ -n "$rv" ]; then
  # A returned path is fetched by the runner, which then removes the directory.
  [ "$out" != . ] || { cd / && rm -rf "$dir" || echo "could not remove $dir" >&2; }
  case "$rv" in
    74) echo "the job's work directory did not receive the whole checkout" >&2; exit 70 ;;
    70|71|73|75|255) exit 1 ;;
  esac
  exit "$rv"
fi
if [ -n "$late" ] && [ -s .cluster-id ]; then
  # A job still idle or running after a limit would hold the slot and the
  # run directory; remove it, and the runner reruns the steps.
  cluster_id=$(cat .cluster-id)
  echo "job $late; removing cluster $cluster_id" >&2
  # Say why the job is still queued or running before it is removed: the queue
  # entry and the run directory are gone by the time anyone looks (gha#2041).
  # Each command is bounded and may fail without stopping the others.
  {
    echo "--- condor_q -better-analyze $cluster_id"
    timeout 60 condor_q -better-analyze "$cluster_id" || true
    echo "--- condor_status -total"
    timeout 30 condor_status -total || true
    echo "--- tail of condor.log"
    tail -n 25 condor.log || true
  } 2>&1 | head -n 150 >&2 || true
  condor_rm "$cluster_id" || true
  # A job that never started left nothing worth reading here, and the runner
  # may now try the next head (exit 73, internal to this script, gha#2087).
  case "$late" in
    # A resubmitted job stays on this head: the next one would count the wait
    # limit and the resubmissions from zero (gha#2300).
    "did not start"*) [ "$attempt" -gt 1 ] || { cd / && rm -rf "$dir"; exit 73; } ;;
  esac
fi
echo "job did not end normally (condor_wait status $wait_rc): see $dir/condor.log" >&2
if [ -z "$late" ]; then
  # A hold reason, such as exceeding the disk request, is in the log's last events.
  [ ! -f condor.log ] || { echo "--- tail of condor.log"; tail -n 25 condor.log; } >&2 || true
  # When condor_wait itself failed, the job may still be queued, and the run
  # ends here with nobody waiting for it.
  [ "$wait_rc" -eq 0 ] || [ ! -s .cluster-id ] || condor_rm "$(cat .cluster-id)" > /dev/null 2>&1 || true
fi
exit 70
REMOTE
# The first pass submits the job and waits for it. After a dropped connection the
# next one only waits for it again, given the seconds since it was submitted
# (gha#2301). A head that goes down without closing the connection is noticed
# after 5 minutes without an answer.
reconnect_secs="${CONDOR_RECONNECT_SECONDS:-20}"
[[ "$reconnect_secs" =~ ^[0-9]{1,3}$ ]] || reconnect_secs=20
limit=(); command -v timeout >/dev/null && limit=(timeout -k 10 60)
job_since=$SECONDS elapsed=. drops=0
# The token goes to the head inside the script on stdin, so it is on no command
# line, and the head writes it to a file only when it is ready to submit.
part="github_token=$(printf %q "${CONDOR_GITHUB_TOKEN:-}")"$'\n'"$remote_submit"
while :; do
  rc=0
  # The head runs sweep_runs's definition, then the parts.
  # scripts/wait-runner-capacity.sh finds the jobs waiting on the cluster by this
  # ssh's ServerAliveCountMax, so change its pattern with this line, and set that
  # option on no other ssh here (gha#1507).
  ssh "${ssh_opts[@]}" -o ServerAliveInterval=30 -o ServerAliveCountMax=10 "$head_host" bash -s -- "$root/$run" "${REQUEST_CPUS:-4}" "${REQUEST_MEMORY:-8GB}" "$disk_req" "$desktop" "$(basename "${image_file:-.}")" "${cluster_image:-.}" "${CONDOR_OUTPUT:-.}" "$wait_min" "$idle_min" "$stale_min" "$orphan_hours" "$old_root" "$resubmits" "$resubmit_secs" "$elapsed" "$avoid_arg" \
    < <(printf '%s\n' "$sweep_fn" "$remote_start" "$part" "$remote_wait") || rc=$?
  [ "$rc" -eq 255 ] && [ "$drops" -lt 5 ] && [ "$((10#$reconnect_min))" -gt 0 ] || break
  drops=$((drops + 1))
  echo "the connection to $head_host dropped; trying to reach it again for up to $((10#$reconnect_min)) min" >&2
  until=$((SECONDS + 10#$reconnect_min * 60))
  if [ "$wait_min" != . ] && [ "$until" -gt "$((job_since + 10#$wait_min * 60))" ]; then
    until=$((job_since + 10#$wait_min * 60))
  fi
  # Try the head until the run directory is there again. Stop when the time is
  # up, or when the directory is gone from a root that is there; a root that is
  # missing may not be mounted yet.
  probe_rc=255
  while [ "$SECONDS" -lt "$until" ]; do
    probe_rc=0
    # shellcheck disable=SC2016
    printf '%s\n' '[ ! -d "$1" ] || exit 0; [ ! -d "${1%/*}" ] || exit 3; exit 4' |
      ${limit[@]+"${limit[@]}"} ssh "${ssh_opts[@]}" -o ConnectTimeout=15 "$head_host" bash -s -- "$root/$run" 2>/dev/null || probe_rc=$?
    case "$probe_rc" in 0|3) break ;; esac
    # In the background, so a signal to this script is handled at once.
    sleep "$reconnect_secs" & wait "$!" || true
  done
  [ "$probe_rc" -ne 3 ] || echo "the run directory is gone from $head_host" >&2
  [ "$probe_rc" -eq 0 ] || break
  part=$remote_resume elapsed=$((SECONDS - job_since))
done
if [ "$rc" -eq 255 ]; then
  # The connection dropped, so the job may still be queued with nobody waiting
  # for it: remove it now if the head answers, and otherwise leave the state
  # file for the --cancel step or a later sweep.
  if printf '%s\n' "$clean_script" | ssh "${ssh_opts[@]}" -o ConnectTimeout=15 "$head_host" bash -s -- "$root/$run" report; then
    [ -z "$state_file" ] || rm -f "$state_file"
  fi
fi
if [ -n "${CONDOR_OUTPUT:-}" ] && [ "$rc" -ne 70 ] && [ "$rc" -ne 73 ] && [ "$rc" -ne 255 ]; then
  fetch_rc=0
  rsync -a -e "ssh ${ssh_opts[*]}" "$head_host:$root/$run/output.tar.gz" "$pack_dir/output.tar.gz" || fetch_rc=$?
  if [ "$fetch_rc" = 0 ]; then
    tar -xzf "$pack_dir/output.tar.gz" -C "$checkout" || fetch_rc=$?
  fi
  printf '%s\n' "$clean_script" | ssh "${ssh_opts[@]}" "$head_host" bash -s -- "$root/$run" || true
  if [ "$fetch_rc" != 0 ]; then
    echo "could not bring $CONDOR_OUTPUT back from the cluster head" >&2
    exit 70
  fi
fi
trap - TERM INT HUP
# The job has ended or been removed, and its directory removed or kept on
# purpose for the sweep; only a dropped connection keeps the record.
[ "$rc" -eq 255 ] || [ -z "$state_file" ] || rm -f "$state_file"
[ "$rc" -ne 255 ] || { echo "ssh to the cluster head failed" >&2; exit 70; }
if [ "$rc" -eq 73 ]; then
  # The job did not start on this head: try the untried heads in order, each
  # with the same idle limit, before the runner takes over (gha#2087).
  if [ "${#rest[@]}" -gt 0 ]; then
    rm -rf "$pack_dir"
    echo "head $head_entry did not start the job; trying ${rest[*]}" >&2
    exec env CONDOR_HEAD="${rest[*]}" CONDOR_FALLBACK_HEAD= CONDOR_HEAD_TRY=$((try + 1)) RUN_ID="$base_run" \
      bash "$0" "$checkout" "$steps"
  fi
  echo "no cluster head started the job within $idle_min minutes" >&2
  exit 70
fi
exit "$rc"
