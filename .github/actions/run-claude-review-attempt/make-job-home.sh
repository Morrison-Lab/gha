#!/usr/bin/env bash
# Give the review session a home directory of its own (gha#2824).
#
# claude-code-action snapshots the git config files that later steps trust
# (~/.gitconfig, git/config under XDG_CONFIG_HOME or ~/.config, and every file
# `git config --list --includes --show-origin` names) before the session, and
# after it restores any that changed, with a warning: "The session changed
# files that later steps trust, so they were restored". On the private
# runners every job shares one NFS home, so a git config write by any other
# job during the review (checkout-submodules' safe.directory, a test's
# url.insteadOf, another repository's workflow) looks like the session's
# change. The warning then fails the caller's annotation gate on a clean
# review, and the restore throws away the other job's write.
#
# This builds a home in RUNNER_TEMP that links to every entry of the real
# home, then replaces the links to those git config files, and to any file
# they include from the real home, with copies. Tools, caches, R and Python
# libraries and ~/.claude resolve to the same places as before, and only this
# job can change the copies. The runner empties RUNNER_TEMP when the job ends.
# The path goes to GITHUB_OUTPUT as `path`, and the action step sets HOME to
# it for that step only.
#
# It does this only on a self-hosted runner where the action found its pinned
# Claude Code binary (CLAUDE_BIN_PATH). Anywhere else, or if building or
# copying fails, it prints the real home unchanged, so the step behaves as
# before. When a git config file it cannot move with HOME stays shared
# (GIT_CONFIG_GLOBAL, XDG_CONFIG_HOME, an absolute include path into the real
# home, an include path with a .., or every include when git cannot list
# them), it says so in a plain
# log line and goes on; a ::notice:: would fail
# the callers' annotation gate, which is what this script exists to avoid.
set -uo pipefail

real_home=${HOME:-}

emit() {
  if [ -n "${GITHUB_OUTPUT:-}" ]; then
    printf 'path=%s\n' "$1" >> "$GITHUB_OUTPUT"
  fi
  printf '%s\n' "$1"
}

log_shared() {
  echo "make-job-home: $1 (gha#2824)." >&2
}

fall_back() {
  log_shared "Using the shared home for the review session: $1"
  emit "$real_home"
  exit 0
}

# Link each entry of directory $1 into directory $2.
link_entries() {
  local from=$1 to=$2 entry
  shopt -s dotglob nullglob
  for entry in "$from"/*; do
    if ! ln -s -- "$entry" "$to/${entry##*/}"; then
      shopt -u dotglob nullglob
      return 1
    fi
  done
  shopt -u dotglob nullglob
}

# Make $job_home/$1 this job's own copy: each directory on the way that is a
# link becomes a directory of links, and the entry itself, if a link, becomes
# a copy of what it leads to. A path that does not exist is left alone.
own_path() {
  local rel=$1 cur=$job_home part target
  local -a parts
  IFS=/ read -r -a parts <<< "$rel"
  local last=$((${#parts[@]} - 1)) i
  for ((i = 0; i < last; i++)); do
    part=${parts[i]}
    [ -n "$part" ] || continue
    cur="$cur/$part"
    if [ -L "$cur" ] && [ -d "$cur" ]; then
      target=$(readlink -- "$cur") || return 1
      rm -- "$cur" && mkdir -- "$cur" && link_entries "$target" "$cur" || return 1
    elif [ ! -e "$cur" ]; then
      return 0
    fi
  done
  cur="$cur/${parts[last]}"
  if [ -L "$cur" ]; then
    [ -e "$cur" ] || return 0
    target=$(readlink -f -- "$cur") || return 1
    rm -- "$cur" && cp -RL -- "$target" "$cur" || return 1
  fi
}

if [ "${RUNNER_ENVIRONMENT:-}" != "self-hosted" ]; then
  emit "$real_home"
  exit 0
fi
# Without a pinned Claude Code binary the action installs one under HOME and
# links ~/.local/bin/claude to it. ~/.local is a link to the shared home, so
# that launcher would point into this job's home once the job ends.
[ -n "${CLAUDE_BIN_PATH:-}" ] || fall_back "no pinned Claude Code binary, so the action would install one under HOME"
[ -n "$real_home" ] && [ -d "$real_home" ] || fall_back "HOME is not a directory"
[ -n "${RUNNER_TEMP:-}" ] && [ -d "$RUNNER_TEMP" ] || fall_back "RUNNER_TEMP is not a directory"
real_home=$(cd -- "$real_home" && pwd -P) || fall_back "could not resolve HOME"

job_home=$(mktemp -d "$RUNNER_TEMP/review-home.XXXXXX") || fall_back "could not create a directory in RUNNER_TEMP"
link_entries "$real_home" "$job_home" || fall_back "could not link the home's entries"
own_path .gitconfig || fall_back "could not copy ~/.gitconfig"

# git reads git/config from XDG_CONFIG_HOME when it is set, and from
# ~/.config otherwise. Only the second moves with HOME.
if [ -n "${XDG_CONFIG_HOME:-}" ]; then
  log_shared "XDG_CONFIG_HOME is set, so the review shares \$XDG_CONFIG_HOME/git/config with other jobs"
else
  own_path .config/git || fall_back "could not copy ~/.config/git"
fi
if [ -n "${GIT_CONFIG_GLOBAL:-}" ]; then
  log_shared "GIT_CONFIG_GLOBAL is set, so the review shares that file with other jobs"
fi

# Files the copies include from the real home: a relative or ~/ include now
# names a path under the job's home, which still links to the shared file.
# git prints one origin per key, so sort -u lists each file once. A relative
# origin (file:.git/config) is the checkout's own config, not the home's.
if ! origins=$(HOME="$job_home" git config --list --includes --show-origin --name-only -z 2> /dev/null | tr '\0' '\n' | sed -n 's/^file://p' | sort -u); then
  log_shared "could not list the files ~/.gitconfig includes, so any it includes from the home stay shared"
  origins=""
fi
while IFS= read -r origin; do
  [ -n "$origin" ] || continue
  case "$origin" in
    */../*)
      log_shared "The git config file $origin has a .. in its path, so the review leaves it as it is and may share it with other jobs"
      ;;
    "$job_home"/*)
      own_path "${origin#"$job_home"/}" || fall_back "could not copy the included file $origin"
      ;;
    /*)
      resolved=$(readlink -f -- "$origin" 2> /dev/null) || continue
      case "$resolved" in
        "$real_home"/*) log_shared "The git config file $origin is in the shared home under an absolute path, so the review shares it with other jobs" ;;
      esac
      ;;
  esac
done <<< "$origins"

emit "$job_home"
