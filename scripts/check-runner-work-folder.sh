#!/usr/bin/env bash
# Fail when a self-hosted runner's work folder is under the home directory
# (gha#2325).
#
# Usage: bash scripts/check-runner-work-folder.sh <work folder>
#
# The lab hosts' home is a network disk, where every checkout is slow and all
# hosts share one quota. A runner registered by hand gets the runner's default,
# `_work` inside its own directory, which is usually in the home directory.
# scripts/register-self-hosted-runner.sh runs this before it configures or
# starts a runner, and the job-started hook (scripts/check-runner-disk.sh) runs
# it for each job, so a runner registered another way is caught too.
#
# Links are followed on both sides. RUNNER_ALLOW_HOME_WORK=1 allows such a
# folder, for a host whose home is a local disk. For the hook, put it in the
# runner's .env file.
set -uo pipefail

folder="${1:?name the work folder}"
if [ "${RUNNER_ALLOW_HOME_WORK:-}" = 1 ] || [ -z "${HOME:-}" ]; then exit 0; fi
# A path that cannot be resolved must not stop a job, so it only warns.
if ! real=$(realpath -m -- "$folder") || ! home=$(realpath -m -- "$HOME") || [ -z "$real" ] || [ -z "$home" ]; then
  echo "::warning::Could not resolve the runner's work folder, $folder, or the home directory, so their places were not compared (gha#2325)."
  exit 0
fi
# A home of "/", as some service accounts have, holds every folder.
if [ "$home" = / ]; then exit 0; fi
case "$real/" in
  "$home"/*)
    shown="$folder"
    if [ "$real" != "$folder" ]; then shown="$folder (which is $real)"; fi
    echo "::error::This runner's work folder, $shown, is under the home directory, $home. Checkouts belong on a local disk. Stop the runner, set workFolder in its .runner file to a folder such as /tmp/gha-work/<runner name>, and start it again. If the home is a local disk, set RUNNER_ALLOW_HOME_WORK=1 in the runner's .env file (gha#2325)."
    exit 1
    ;;
esac
