#!/usr/bin/env bash
# check-one-function-per-file: allow-multiple
# Job-completed hook for a self-hosted runner: delete repository checkouts in
# the runner's work folder that no job has used for a while, and more of them
# when the disk is short (gha#1352).
#
# The runner keeps every repository it has ever checked out under
# <work folder>/<repo>/, and never removes one. On cf463-01 three runners
# filled a 28 GB /var in six days (2026-10-23 to 10-29), and jobs then failed
# with "No space left on device" (Morrison-Lab/mcsg#54).
#
# scripts/install-runner-cleanup-hook.sh points ACTIONS_RUNNER_HOOK_JOB_COMPLETED
# at this script, so the runner runs it after every job, with GITHUB_WORKSPACE
# set to that job's checkout (<work folder>/<repo>/<repo>).
#
# Two passes over the checkouts other than the current job's, oldest first:
#   1. delete any not used for PRUNE_MAX_AGE_DAYS (default 7, at least 1);
#   2. while the work folder's filesystem has less than PRUNE_MIN_FREE_GB
#      (default 10) free, delete the oldest remaining one.
# Only a checkout is touched: a directory <repo> holding <repo>/<repo>, the
# layout the runner creates. The runner's own `_*` directories (_tool,
# _actions, _temp, ...) and anything else a job keeps in the work folder, such
# as the R library r-lib/setup-r installs under R/, are never touched.
#
# A failure here warns and exits 0 rather than failing: the job has already
# finished, and a red job over housekeeping would hide whether the job itself
# passed. The runner runs a .sh hook as `bash -e -o pipefail`, so errexit is
# turned off explicitly and every command's failure is handled where it runs.
set +e
set -uo pipefail

# Run from a private copy (gha#1589). The runner executes this hook from the
# shared checkout, which sits on NFS and is fast-forwarded while jobs run; bash
# reads a script as it runs, so a replaced file fails mid-read with "Stale file
# handle". Copy this script and the ones it calls to a temp folder and run the
# copy. The if block is one compound command, so bash reads all of it before
# the exec; if copying fails, the hook runs in place as before.
if [ -z "${GHA_HOOK_STAGED:-}" ]; then
  src=$(dirname "${BASH_SOURCE[0]}")
  stage=$(mktemp -d) && cp "$src"/{check-runner-disk,prune-runner-workdir,sweep-runner-tmp,sweep-runner-git-locks,seed-runner-python-toolcache,wait-runner-capacity}.sh "$stage" &&
    GHA_HOOK_STAGED=$stage exec bash "$stage/$(basename "${BASH_SOURCE[0]}")" "$@"
  echo "::warning::$(basename "${BASH_SOURCE[0]}"): could not stage a private copy; running in place."
else
  trap 'rm -rf "$GHA_HOOK_STAGED"' EXIT
fi

warn() { echo "::warning::prune-runner-workdir: $*"; }

max_age_days="${PRUNE_MAX_AGE_DAYS:-7}"
min_free_gb="${PRUNE_MIN_FREE_GB:-10}"
case "$max_age_days$min_free_gb" in
  *[!0-9]*) warn "PRUNE_MAX_AGE_DAYS and PRUNE_MIN_FREE_GB must be whole numbers; nothing pruned."; exit 0 ;;
esac
if [ -z "$max_age_days" ] || [ -z "$min_free_gb" ] || [ "$max_age_days" -lt 1 ]; then
  warn "PRUNE_MAX_AGE_DAYS must be at least 1 and PRUNE_MIN_FREE_GB set; nothing pruned."
  exit 0
fi

workspace="${GITHUB_WORKSPACE:-}"
case "$workspace" in
  /*/*/*) ;;
  *) warn "GITHUB_WORKSPACE is not an absolute <work>/<repo>/<repo> path ('$workspace'); nothing pruned."; exit 0 ;;
esac
current=$(dirname "$workspace")
work=$(dirname "$current")
if [ ! -d "$work" ] || [ "$work" = / ]; then
  warn "work folder '$work' is not a directory; nothing pruned."
  exit 0
fi

# A checkout's own mtime does not change when a later job reuses it, so the
# hook marks the one this job used; age then means time since the last job.
if ! touch "$current"; then
  warn "could not mark $current as used; nothing pruned."
  exit 0
fi

# Stale temp folders (Rtmp*, quarto-session*) that killed jobs left behind (gha#1495).
bash "$(dirname "${BASH_SOURCE[0]}")/sweep-runner-tmp.sh"

# Stale index.lock files that killed jobs left in a checkout or its submodules (gha#1661).
bash "$(dirname "${BASH_SOURCE[0]}")/sweep-runner-git-locks.sh" "$work"

# Clear the Python toolcache when the work folder has moved (gha#1569). The
# scripts in <work>/_tool/Python (pip, for one) carry absolute shebangs, so a
# toolcache copied from the old folder fails with "required file not found"
# while setup-python reuses it without reinstalling. Other cached tools hold no
# such scripts and are kept. The folder's path is recorded in a marker; a
# marker naming another path means the cache was built elsewhere. With no
# marker the hook only records the path, so it never deletes a cache it cannot
# date. The marker is updated only after the clearing succeeds, so a failed
# removal is retried by the next job.
marker="$work/_tool/.work-folder"
if [ -d "$work/_tool" ]; then
  recorded=$(cat "$marker" 2> /dev/null)
  record=1
  if [ -n "$recorded" ] && [ "$recorded" != "$work" ]; then
    # The hook runs after the job, and a runner runs one job at a time.
    if rm -rf -- "$work/_tool/Python" "$work/_tool/PyPy"; then
      echo "prune-runner-workdir: removed the Python toolcache in $work/_tool (built for $recorded)"
    else
      warn "could not remove the Python toolcache in $work/_tool"
      record=0
    fi
  fi
  if [ "$record" = 1 ]; then
    echo "$work" > "$marker" 2> /dev/null || warn "could not record the work folder in $marker"
  fi
fi

# Prints the free kilobytes on the work folder's filesystem, or nothing.
free_kb() {
  local kb
  kb=$(df -Pk "$work" 2> /dev/null | awk 'NR == 2 { print $4 }') || kb=''
  case "$kb" in '' | *[!0-9]*) kb='' ;; esac
  printf '%s' "$kb"
}

remove() {
  if rm -rf -- "$1"; then
    echo "prune-runner-workdir: removed $1 ($2)"
  else
    warn "could not remove $1"
  fi
}

# True when $1 is a checkout other than the current job's.
is_other_checkout() {
  [ "$1" != "$current" ] && [ -d "$1/${1##*/}" ]
}

# The checkouts other than the current job's, oldest use first, NUL-separated.
candidates() {
  find "$work" -mindepth 1 -maxdepth 1 -type d ! -name '_*' -printf '%T@ %p\0' |
    LC_ALL=C sort -z -n | while LC_ALL=C IFS= read -r -d '' line; do
      d="${line#* }"
      if is_other_checkout "$d"; then printf '%s\0' "$d"; fi
    done
}

# Pass 1: -mtime +N matches at least N + 1 whole days, so N = days - 1.
while LC_ALL=C IFS= read -r -d '' d; do
  is_other_checkout "$d" || continue
  remove "$d" "unused for over $max_age_days days"
done < <(find "$work" -mindepth 1 -maxdepth 1 -type d ! -name '_*' \
  -mtime "+$((max_age_days - 1))" -print0)

# Pass 2.
min_free_kb=$((min_free_gb * 1024 * 1024))
pruned_all=1
while LC_ALL=C IFS= read -r -d '' d; do
  free=$(free_kb)
  if [ -z "$free" ]; then
    warn "could not read free space for $work; stopped pruning."
    exit 0
  fi
  if [ "$free" -ge "$min_free_kb" ]; then
    pruned_all=0
    break
  fi
  remove "$d" "under ${min_free_gb} GB free"
done < <(candidates)

free=$(free_kb)
if [ -n "$free" ] && [ "$free" -lt "$min_free_kb" ] && [ "$pruned_all" = 1 ]; then
  # Say what was measured, so a reader can tell a full disk from a wrong mount:
  # the folder df was asked about, the filesystem and mount point it answered
  # for, and the sizes of the work folder and the current job's checkout, which
  # is still on disk because this hook runs before the runner cleans up.
  mount=$(df -Pk "$work" 2> /dev/null | awk 'NR == 2 { print $1 " mounted on " $6 }')
  work_kb=$(du -skx "$work" 2> /dev/null | awk '{ print $1 }')
  cur_kb=$(du -skx "$current" 2> /dev/null | awk '{ print $1 }')
  # df follows a symlinked work folder, so name where the link points (gha#1585).
  real=$(realpath "$work" 2> /dev/null)
  shown="$work"
  if [ -n "$real" ] && [ "$real" != "$work" ]; then shown="$work (a link to $real)"; fi
  echo "::notice::prune-runner-workdir: measured $shown on ${mount:-an unknown mount}: $((free / 1048576)) GB free, under ${min_free_gb} GB, after removing every other checkout; the next jobs will re-clone them. Work folder: $((${work_kb:-0} / 1048576)) GB; this job's checkout: $((${cur_kb:-0} / 1048576)) GB."
fi
exit 0
