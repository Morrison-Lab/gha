#!/usr/bin/env bash
# Initialize the caller's git submodules (all of them, or only the paths in
# SUBMODULE_PATHS). Kept as a script so tests can run it against throwaway
# repositories. See action.yml for the inputs.
set -euo pipefail

# With a token, rewrite submodule URLs to authenticate the clone.
# Without one, note and proceed: public submodules clone anonymously,
# and a truly private submodule will fail naturally at checkout.
if [ -z "${SUBMODULES_TOKEN:-}" ]; then
  echo "::notice::SUBMODULES_TOKEN is empty; cloning submodules anonymously (works for public submodules; a private one will fail at checkout)."
else
  # The rewrite must also apply to the nested clones from `--recursive`, which
  # run in each submodule's own repo context and would not see a
  # superproject-local insteadOf. Jobs on one self-hosted runner share
  # ~/.gitconfig: they race on its lock (gha#2415), and a token written there
  # outlives the job. So the rewrite goes in a file of this job's own, which git
  # includes through GIT_CONFIG_COUNT and hands on to submodules.
  # Do not use GIT_CONFIG_GLOBAL for this: a later actions/checkout with
  # submodules writes its own token to the global config, and fails or loses it.
  rewrite="url.https://x-access-token:${SUBMODULES_TOKEN}@github.com/.insteadOf"
  n=${GIT_CONFIG_COUNT:-0}
  if [ "$(env GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=gha.probe GIT_CONFIG_VALUE_0=yes git config gha.probe || true)" = yes ]; then
    # The runner empties RUNNER_TEMP when the job ends.
    temp=${RUNNER_TEMP:-${TMPDIR:-/tmp}}
    job_config=$(mktemp "${temp//\\//}/submodules-gitconfig.XXXXXX")
    git config --file "$job_config" "$rewrite" "https://github.com/"
    # git hands a token from a URL to the runner user's credential helper, which
    # every job on that runner shares. The empty value resets the helpers for
    # github.com, where the rewrite already supplies the token (gha#2019).
    git config --file "$job_config" credential.https://github.com.helper ""
    settings=("GIT_CONFIG_COUNT=$((n + 1))" "GIT_CONFIG_KEY_$n=include.path" "GIT_CONFIG_VALUE_$n=$job_config")
    export "${settings[@]}"
    # Later steps need it too: bump-submodule.yml fetches the submodule again.
    [ -z "${GITHUB_ENV:-}" ] || printf '%s\n' "${settings[@]}" >> "$GITHUB_ENV"
  else
    # git before 2.31, as in an Ubuntu 20.04 container, ignores GIT_CONFIG_COUNT.
    git config --global "$rewrite" "https://github.com/"
  fi
fi

# Trust the checkout. In a container job the workspace belongs to the
# runner's user while git runs as root, so git refuses it as "dubious
# ownership"; actions/checkout trusts it only for its own git calls and
# removes that in its post step (gha#2345). A container job has a home of its
# own. Elsewhere git already trusts the checkout, so the shared ~/.gitconfig is
# left alone (gha#2415).
if ! git rev-parse --git-dir > /dev/null 2>&1; then
  git config --global --add safe.directory "$PWD"
fi

# git prints the path of each submodule, which a pull request controls, and a
# path can hold a workflow command, so GitHub ignores commands here (gha#2948).
# shellcheck source=../../../check-common/command_names.sh
source "$(dirname "${BASH_SOURCE[0]}")/../../../check-common/command_names.sh"

# Split the whitespace-separated path list into an array; an empty list
# leaves the array empty, which selects every submodule.
# Newlines count as separators too, so a multi-line YAML block works.
read -r -a paths <<< "$(printf '%s' "${SUBMODULE_PATHS:-}" | tr -s '[:space:]' ' ')"
if [ "${#paths[@]}" -gt 0 ]; then
  echo "Initializing submodules: ${paths[*]}"
  without_commands git submodule update --init --recursive --depth 1 -- "${paths[@]}"
else
  without_commands git submodule update --init --recursive --depth 1
fi
