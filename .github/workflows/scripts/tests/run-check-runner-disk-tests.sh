#!/usr/bin/env bash
# Offline tests for scripts/check-runner-disk.sh (gha#1495): passes with enough
# free space, fails with a message naming the folder when short, and sweeps
# stale temp folders before deciding.
#
# Usage: bash .github/workflows/scripts/tests/run-check-runner-disk-tests.sh
set -uo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "$script_dir/../../../.." && pwd)"
script="$repo_root/scripts/check-runner-disk.sh"
# The hook empties GITHUB_WORKSPACE, and in CI that is this repository's own
# checkout, so no case may inherit it.
unset GITHUB_WORKSPACE
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
failures=0
fail() { echo "::error::$1"; failures=$((failures + 1)); }

CHECK_DISK_DIRS="$work" CHECK_DISK_MIN_FREE_GB=0 bash "$script" > /dev/null || fail "enough space should pass"

out=$(CHECK_DISK_DIRS="$work" CHECK_DISK_MIN_FREE_GB=999999999 SWEEP_TMP_DIRS="$work" bash "$script")
status=$?
[ "$status" = 1 ] || fail "short disk should exit 1, got $status"
case "$out" in *"$work has"*"GB free"*) ;; *) fail "message should name the folder: $out" ;; esac

mkdir "$work/Rtmp_old"; echo x > "$work/Rtmp_old/f"; touch -d '3 hours ago' "$work/Rtmp_old/f" "$work/Rtmp_old"
CHECK_DISK_DIRS="$work" CHECK_DISK_MIN_FREE_GB=999999999 SWEEP_TMP_DIRS="$work" bash "$script" > /dev/null
[ -e "$work/Rtmp_old" ] && fail "a short disk should sweep stale temp folders first"

# The hook seeds the tool cache next to the checkout's work folder (gha#1205).
version=$(python3 -c 'import platform; print(platform.python_version())')
case "$(uname -m)" in aarch64 | arm64) arch=arm64 ;; *) arch=x64 ;; esac
mkdir -p "$work/w/repo/repo"
(unset RUNNER_TOOL_CACHE; GITHUB_WORKSPACE="$work/w/repo/repo" CHECK_DISK_DIRS="$work" CHECK_DISK_MIN_FREE_GB=0 bash "$script" > /dev/null)
[ -f "$work/w/_tool/Python/$version/$arch.complete" ] || fail "the hook should seed Python into the work folder's _tool"

# A symlinked folder is reported with the path it points to (gha#1585).
mkdir -p "$work/real-target"
ln -s "$work/real-target" "$work/link"
out=$(CHECK_DISK_DIRS="$work/link" CHECK_DISK_MIN_FREE_GB=999999999 SWEEP_TMP_DIRS="$work" bash "$script")
real=$(realpath "$work/real-target")
case "$out" in *"$work/link (a link to $real) has"*) ;; *) fail "a symlinked folder should name its target: $out" ;; esac

# The prune hook's low-disk warning names the target of a symlinked work folder.
prune="$repo_root/scripts/prune-runner-workdir.sh"
mkdir -p "$work/real-work/repo/repo"
ln -s "$work/real-work" "$work/linked-work"
out=$(GITHUB_WORKSPACE="$work/linked-work/repo/repo" PRUNE_MIN_FREE_GB=999999999 SWEEP_TMP_DIRS="$work" bash "$prune")
case "$out" in *"measured $work/linked-work (a link to $(realpath "$work/real-work")) on"*) ;; *) fail "prune warning should name the link target: $out" ;; esac

# Both of the prune hook's passes reach every checkout whose name ends in part of
# a UTF-8 character (gha#2928). In a UTF-8 locale, a plain `read -d ''` loses the
# name after each one, so two show the fault in any order.
mkdir -p "$work/prune-work/repo/repo"
prune_partial_names() { # <age of the checkouts> <PRUNE_MIN_FREE_GB>
  local name
  for name in $'y\xe9' $'z\xe9'; do
    mkdir -p "$work/prune-work/$name/$name"
    touch -d "$1" "$work/prune-work/$name"
  done
  GITHUB_WORKSPACE="$work/prune-work/repo/repo" PRUNE_MIN_FREE_GB="$2" SWEEP_TMP_DIRS="$work" LC_ALL=C.UTF-8 bash "$prune" > /dev/null
  [ "$(ls "$work/prune-work")" = repo ]
}
prune_partial_names '30 days ago' 0 || fail "the age pass should remove both old checkouts"
prune_partial_names '1 hour ago' 999999999 || fail "the low-disk pass should remove both checkouts"

CHECK_DISK_MIN_FREE_GB=abc bash "$script" | grep -q '::warning::' || fail "bad threshold should warn"

# The hook runs from a private copy, so deleting the checkout's file mid-run
# cannot reach it (gha#1589), and it removes its copy when done.
copy=$(mktemp -d)
cp "$repo_root"/scripts/*.sh "$copy"
printf '%s\n' '#!/usr/bin/env bash' 'sleep 2' > "$copy/wait-runner-capacity.sh"
tmp_before=$(find "${TMPDIR:-/tmp}" -maxdepth 1 -name 'tmp.*' | wc -l)
(CHECK_DISK_DIRS="$work" CHECK_DISK_MIN_FREE_GB=0 bash "$copy/check-runner-disk.sh" > /dev/null) &
hook_pid=$!
sleep 1
rm "$copy/check-runner-disk.sh" "$copy/wait-runner-capacity.sh"
wait "$hook_pid" || fail "deleting the hook's file mid-run should not fail it"
tmp_after=$(find "${TMPDIR:-/tmp}" -maxdepth 1 -name 'tmp.*' | wc -l)
[ "$tmp_after" -le "$tmp_before" ] || fail "the private copy should be removed when the hook ends"
rm -rf "$copy"

# A .git that is not a valid repository is removed from the workspace, and a
# valid one is kept (gha#1720).
# These cases keep the tree (CHECK_DISK_KEEP_WORKSPACE=1), which the default empties.
ws="$work/gitws/repo/repo"
mkdir -p "$ws/.git"
echo x > "$ws/keep.txt"
out=$(CHECK_DISK_KEEP_WORKSPACE=1 GITHUB_WORKSPACE="$ws" CHECK_DISK_DIRS="$work" CHECK_DISK_MIN_FREE_GB=0 RUNNER_TOOL_CACHE="$work/tc" bash "$script") || fail "a broken .git should not fail the hook"
[ -e "$ws/.git" ] && fail "a .git that is not a repository should be removed"
[ -e "$ws/keep.txt" ] || fail "only the .git folder should be removed"
case "$out" in *"removed $ws/.git"*) ;; *) fail "removal should be reported: $out" ;; esac

git init -q "$ws"
CHECK_DISK_KEEP_WORKSPACE=1 GITHUB_WORKSPACE="$ws" CHECK_DISK_DIRS="$work" CHECK_DISK_MIN_FREE_GB=0 RUNNER_TOOL_CACHE="$work/tc" bash "$script" > /dev/null || fail "a valid repository should pass"
[ -d "$ws/.git" ] || fail "a valid repository's .git should be kept"

# By default the hook empties a <work>/<repo>/<repo> workspace, dotfiles and
# a valid .git included, and keeps the folder itself (Morrison-Lab/lds#3292).
echo x > "$ws/.gitmodules"
echo x > "$ws/tracked.txt"
out=$(GITHUB_WORKSPACE="$ws" CHECK_DISK_DIRS="$work" CHECK_DISK_MIN_FREE_GB=0 RUNNER_TOOL_CACHE="$work/tc" bash "$script") || fail "emptying the workspace should not fail the hook"
[ -d "$ws" ] || fail "the workspace folder itself should be kept"
[ -z "$(find "$ws" -mindepth 1 -print -quit)" ] || fail "the workspace should be empty: $(ls -A "$ws")"
case "$out" in *"emptied $ws"*) ;; *) fail "emptying should be reported: $out" ;; esac

# A folder outside the runner layout is never emptied.
odd="$work/odd/repo/other"
mkdir -p "$odd"
echo x > "$odd/keep.txt"
GITHUB_WORKSPACE="$odd" CHECK_DISK_DIRS="$work" CHECK_DISK_MIN_FREE_GB=0 RUNNER_TOOL_CACHE="$work/tc" bash "$script" > /dev/null || fail "an odd workspace should not fail the hook"
[ -e "$odd/keep.txt" ] || fail "a folder outside the <work>/<repo>/<repo> layout should be kept"

# A work folder under the home directory stops the job before anything is
# touched (gha#2325).
home_ws="$work/home/runner/_work/repo/repo"
mkdir -p "$home_ws"
echo x > "$home_ws/keep.txt"
hook_from_home() {
  env HOME="$work/home" GITHUB_WORKSPACE="$home_ws" CHECK_DISK_DIRS="$work" CHECK_DISK_MIN_FREE_GB=0 \
    RUNNER_TOOL_CACHE="$work/tc" "$@" bash "$script"
}
out=$(hook_from_home)
status=$?
[ "$status" = 1 ] || fail "a work folder under the home should exit 1, got $status"
case "$out" in *"::error::"*"$work/home/runner/_work, is under the home directory"*) ;; *) fail "the message should name the folder: $out" ;; esac
[ -e "$home_ws/keep.txt" ] || fail "the refused job's workspace should not be touched"
hook_from_home RUNNER_ALLOW_HOME_WORK=1 > /dev/null || fail "RUNNER_ALLOW_HOME_WORK=1 should allow a work folder under the home"
# Without the new script, as in a half-updated checkout, the hook still runs.
partial=$(mktemp -d)
cp "$repo_root"/scripts/*.sh "$partial"
rm "$partial/check-runner-work-folder.sh"
HOME="$work/home" GITHUB_WORKSPACE="$home_ws" CHECK_DISK_DIRS="$work" CHECK_DISK_MIN_FREE_GB=0 RUNNER_TOOL_CACHE="$work/tc" \
  bash "$partial/check-runner-disk.sh" > /dev/null 2>&1 || fail "a missing work folder check should not stop a job"
rm -rf "$partial"

[ "$failures" = 0 ] && echo "all check-runner-disk tests passed"
exit "$failures"
