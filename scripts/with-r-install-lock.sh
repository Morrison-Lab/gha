#!/usr/bin/env bash
# check-one-function-per-file: allow-multiple
# Run a command (an R package install) while holding a per-user lock, after
# deleting stale R install locks (gha#1311, gha#1409) and moving away the
# remains of packages that were replaced while in use (gha#2807).
#
# Self-hosted runners of one user share one R library. Two jobs that install
# there at once collide on <lib>/00LOCK-<pkg> ("failed to lock directory") and
# can leave a corrupt lazy-load database. A killed install leaves its 00LOCK-*
# behind, and on a shared home it never clears itself.
#
# Usage: scripts/with-r-install-lock.sh COMMAND [ARGS...]
#
# While the lock is held no other wrapped install runs, so a 00LOCK* older than
# R_INSTALL_STALE_MINUTES (default 10) in a library is stale and is deleted. An
# install outside this script can still be running, and a long compile does not
# touch its 00LOCK*, so nothing is deleted while this user has an R CMD INSTALL
# running on this host (gha#1424). One on another host that shares the library
# cannot be seen, so run every install into a shared library through this script.
#
# A library inside RUNNER_TEMP, where r-lib/actions/setup-r puts it, belongs to
# this job alone, so the command then runs at once, without the lock.
#
# On a network drive (NFS), deleting a package that some R process still has
# loaded leaves a hidden .nfs* file in its folder until that process ends. pak
# deletes the old package and then renames the new one into its place, so the
# leftover folder makes the rename fail, and the library is left without the
# package. That is the likely cause of the "Unable to move package from ... to
# ..." failures of gha#2807; after a failed command, the files in each folder
# that has no DESCRIPTION are printed, so the next log shows it. A folder that
# holds nothing but .nfs* files is moved to <lib>/_gha-removed before the
# command runs. If the command itself fails and leaves one, that one is moved
# too and the command runs once more, unless it reads its script from standard
# input (an argument `-`), which the first run has used up.
# Environment:
#   R_INSTALL_LOCK_FILE     lock file (default ${XDG_CACHE_HOME:-$HOME/.cache}/gha-r-install.lock)
#   R_INSTALL_LOCK_TIMEOUT  seconds to wait for the lock (default 1800)
#   R_INSTALL_STALE_MINUTES age after which a 00LOCK* is stale (default 10)
#   R_INSTALL_LIB_DIRS      colon-separated libraries to sweep
#                           (default: .libPaths() of Rscript, plus R_LIBS_USER)
set -euo pipefail

if [ "$#" -eq 0 ]; then
  echo "usage: $0 COMMAND [ARGS...]" >&2
  exit 2
fi

# R skips an R_LIBS_USER that does not exist, and puts R_LIBS before it. Windows
# separates the folders with a backslash.
if [ -z "${R_LIBS:-}" ] && [ -n "${RUNNER_TEMP:-}" ] && [ -d "${R_LIBS_USER:-}" ] \
  && [[ "$R_LIBS_USER" == "${RUNNER_TEMP%/}"[/\\]* ]]; then
  exec "$@"
fi

lock_file="${R_INSTALL_LOCK_FILE:-${XDG_CACHE_HOME:-$HOME/.cache}/gha-r-install.lock}"
timeout_s="${R_INSTALL_LOCK_TIMEOUT:-1800}"
stale_min="${R_INSTALL_STALE_MINUTES:-10}"
mkdir -p "$(dirname "$lock_file")"

if ! command -v flock >/dev/null 2>&1; then
  echo "::warning::flock not found; running without the R install lock"
  exec "$@"
fi

exec 9>"$lock_file"
if ! flock -w "$timeout_s" 9; then
  echo "::error::waited ${timeout_s}s for the R install lock $lock_file"
  exit 1
fi

lib_dirs="${R_INSTALL_LIB_DIRS:-}"
if [ -z "$lib_dirs" ]; then
  lib_dirs="${R_LIBS_USER:-}"
  if command -v Rscript >/dev/null 2>&1; then
    paths="$(Rscript -e 'cat(.libPaths(), sep = ":")' 2>/dev/null || true)"
    lib_dirs="${lib_dirs:+$lib_dirs:}$paths"
  fi
fi

# R CMD INSTALL starts R with "nextArg" before each of its own arguments. Other
# R CMD commands do too, and counting one as an install only keeps a stale
# 00LOCK* until the next run. Without pgrep, no install is found.
install_running() {
  pgrep -u "$(id -u)" -f '/exec/R .*--args nextArg' >/dev/null
}

IFS=':' read -r -a libs <<<"$lib_dirs"
for lib in "${libs[@]}"; do
  [ -d "$lib" ] || continue
  while IFS= read -r stale; do
    [ -n "$stale" ] || continue
    if install_running; then
      echo "Keeping $stale, because an R install outside the lock is running"
      continue
    fi
    echo "Removing stale R install lock $stale"
    rm -rf -- "$stale"
  done < <(find "$lib" -maxdepth 1 -name '00LOCK*' -type d -mmin "+$stale_min" 2>/dev/null)
done

# Moves each package folder that holds only .nfs* files out of the way.
# Succeeds if it moved at least one.
move_remains() {
  local lib folder target moved=1
  for lib in "${libs[@]}"; do
    [ -d "$lib" ] || continue
    for folder in "$lib"/[A-Za-z]*/; do
      folder="${folder%/}"
      [ -d "$folder" ] && [ ! -L "$folder" ] && [ -w "$folder" ] || continue
      # An installed package always has a DESCRIPTION, so skip the search.
      [ ! -e "$folder/DESCRIPTION" ] || continue
      [ -n "$(find "$folder" -name '.nfs*' -print -quit)" ] || continue
      [ -z "$(find "$folder" ! -type d ! -name '.nfs*' -print -quit)" ] || continue
      if ! { mkdir -p "$lib/_gha-removed" \
        && target="$(mktemp -d "$lib/_gha-removed/${folder##*/}-XXXXXX")" \
        && mv -T -- "$folder" "$target"; }; then
        echo "::warning::could not move $folder, which holds only files still in use"
        continue
      fi
      echo "Moved the remains of ${folder##*/}, replaced while in use, to $target"
      moved=0
    done
  done
  return "$moved"
}

# Prints the first files of each package folder that has no DESCRIPTION.
show_broken_packages() {
  local lib folder
  for lib in "${libs[@]}"; do
    [ -d "$lib" ] || continue
    for folder in "$lib"/[A-Za-z]*/; do
      [ -d "$folder" ] && [ ! -e "$folder/DESCRIPTION" ] || continue
      echo "No DESCRIPTION in $folder, which holds:"
      find "$folder" -mindepth 1 -printf '  %P\n' | awk 'NR <= 10'
    done
  done
}

# NFS deletes a .nfs* file when the process that holds it ends, so only the
# empty folders are left to clear.
for lib in "${libs[@]}"; do
  [ -d "$lib/_gha-removed" ] || continue
  find "$lib/_gha-removed" -mindepth 1 -type d -empty -delete \
    || echo "::warning::could not clear every empty folder in $lib/_gha-removed"
done
move_remains || true

# The lock stays held while the command runs: fd 9 is inherited, not closed.
status=0
"$@" || status=$?
if [ "$status" -ne 0 ]; then show_broken_packages || true; fi
if [ "$status" -ne 0 ] && move_remains; then
  for arg in "$@"; do
    [ "$arg" != "-" ] || exit "$status"
  done
  echo "Running the install once more."
  status=0
  "$@" || status=$?
fi
exit "$status"
