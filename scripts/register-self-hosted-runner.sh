#!/usr/bin/env bash
# check-one-function-per-file: allow-multiple
# Register self-hosted GitHub Actions runners for an organization (one by
# default, RUNNER_INSTANCES=<n> for n), on a Linux machine (a lab-managed host, or WSL), as the current user with no sudo.
#
# Usage: ORG=<org> bash scripts/register-self-hosted-runner.sh
#
# The workflows that take a `runs-on` input (the check-* and lint-* ones) can
# then target the runner with the label `private-runner`.
#
# Idempotent: if a runner is already configured in $RUNNER_DIR, it checks the
# runner group again (unless RUNNER_TOKEN_STDIN=1) and only starts the runner
# process when none is running.
#
# Needs jq, and, unless RUNNER_TOKEN_STDIN=1, the gh CLI logged in as an
# organization owner (admin:org scope). Creating a runner group needs the
# GitHub Team plan or higher.
# The registration token is minted here, or read from standard input. It is
# passed to the runner through its environment (not its command line, which
# other users of the host can read), and never printed or written to disk.
#
# On a host where gh is not logged in, set RUNNER_TOKEN_STDIN=1 and give the
# token on standard input. The script then never calls gh, so it neither
# creates the runner group nor looks at it. Create the group first, check that
# it admits private repositories only (scripts/runner-group-is-private.sh reads
# its JSON), then say so with RUNNER_GROUP_IS_PRIVATE=1. One token serves every
# instance, for an hour. A runner that is already configured needs no token.
#   gh api -X POST orgs/<org>/actions/runners/registration-token --jq .token |
#     ssh <host> 'ORG=<org> RUNNER_TOKEN_STDIN=1 RUNNER_GROUP_IS_PRIVATE=1 bash <this script>'
# Do not put the token itself on a command line or in a file.
#
# RUNNER_NO_DEFAULT_LABELS=1 leaves out the labels that config.sh adds by itself
# (self-hosted, Linux, X64), so RUNNER_LABELS, which it then requires, is the
# whole list. A runner that only submits to the clusters takes
# RUNNER_LABELS=self-hosted,cluster-submit. Register one such runner, read its
# labels from the API, then register the rest.
#
# RUNNER_PATH=<path> is the PATH its jobs get. Without it config.sh records this
# shell's PATH, which over ssh is often a short one. It replaces the PATH of a
# runner that is already configured too, from that runner's next start.
#
# Safety: the runner joins a runner group that admits PRIVATE repositories
# only, because a pull request from a fork of a public repository can run
# arbitrary code on this machine. Unless RUNNER_TOKEN_STDIN=1, the script creates
# the group if missing and refuses to use an existing group that admits public
# repositories. A group
# with visibility `all` is accepted only when `allows_public_repositories` is
# exactly the boolean `false`, since "all" then means every non-public
# repository; scripts/runner-group-is-private.sh makes that decision.
#
# RUNNER_INSTANCES=<n> (default 1) sets up n runners, so n jobs run at once on
# the host. Instance 1 uses RUNNER_DIR and RUNNER_NAME as above; instance k > 1
# uses "<RUNNER_DIR>-k" and "<RUNNER_NAME>-k", with the same labels and group.
# The default RUNNER_DIR is "~/actions-runner-private-<host>"; an existing runner
# in the old default, "~/actions-runner-private", with this host's name is kept.
# Each is a separate runner, with its own directory, work folder and process.
# Raising n later adds the new instances and leaves the existing ones alone.
#
# RUNNER_WORK_DIRECTORY (default /tmp/gha-work/<runner name>) is the local
# folder the runner checks out into; see the comment where it is set. The script
# refuses to configure or start a runner whose folder is under the home directory
# (scripts/check-runner-work-folder.sh), unless RUNNER_ALLOW_HOME_WORK=1.
#
# The runner process is started with nohup and does not survive a reboot:
# run this script again after one, or run it once with INSTALL_REBOOT_CRON=1 to
# add an @reboot crontab line that does so (one line, replaced on a rerun).
# DRY_RUN_CONFIG=1 prints the names and directories a run would use and exits.
# If a runner with the same name is already registered, configuration fails:
# remove the old one in the organization's runner settings first.
#
# A runner that stays off for weeks loses its registration on GitHub, and its
# unit then stops with exit 78 (scripts/run-runner-exclusive.sh). This script
# does not repair that, because the old .runner file makes it skip configuration.
# These steps did, for two runners on 2026-12-23 (gha#2774):
#   1. In the runner directory, move .runner, .runner_migrated, .credentials and
#      .credentials_rsaparams into a mode-700 backup folder, and copy .env and
#      .path there.
#   2. Mint a registration token on a machine whose gh has admin:org, and pipe it
#      over ssh standard input into ACTIONS_RUNNER_INPUT_TOKEN, so that it never
#      appears on a command line.
#   3. Run ./config.sh --unattended with the old name, group, labels and work
#      folder. A submit-only runner also needs --no-default-labels.
#   4. Compare .path with the copy and restore it, since config.sh rewrites it.
#   5. Check the labels and the group, then start the unit.
set -euo pipefail

# Absolute, because the script cd-s into the runner directory before it calls its helpers.
SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ORG="${ORG:?set ORG to the organization name}"
# The settings the caller chose, so the @reboot line can repeat them.
forwarded=""
for v in RUNNER_DIR RUNNER_NAME RUNNER_LABELS RUNNER_GROUP RUNNER_WORK_DIRECTORY RUNNER_ALLOW_HOME_WORK \
  RUNNER_NO_DEFAULT_LABELS RUNNER_PATH; do
  if [ -n "${!v:-}" ]; then forwarded+=" $v=$(printf '%q' "${!v}")"; fi
done
if [ "${RUNNER_NO_DEFAULT_LABELS:-}" = 1 ] && [ -z "${RUNNER_LABELS:-}" ]; then
  echo "RUNNER_NO_DEFAULT_LABELS=1 needs RUNNER_LABELS, the runner's whole list of labels." >&2
  exit 1
fi
if [ "${RUNNER_TOKEN_STDIN:-}" = 1 ]; then
  if [ "${RUNNER_GROUP_IS_PRIVATE:-}" != 1 ]; then
    echo "RUNNER_TOKEN_STDIN=1 skips the check of the runner group. Check that it admits private repositories only, then set RUNNER_GROUP_IS_PRIVATE=1." >&2
    exit 1
  fi
  if [ "${INSTALL_REBOOT_CRON:-}" = 1 ]; then
    echo "INSTALL_REBOOT_CRON=1 cannot go with RUNNER_TOKEN_STDIN=1: at boot nothing gives the script a token." >&2
    exit 1
  fi
fi
RUNNER_NAME="${RUNNER_NAME:-private-$(hostname -s)}"
# The default directory carries the host name, so two hosts that share a home
# directory (NFS) do not share a runner. A runner an earlier version of this
# script configured in the old default directory keeps working there.
if [ -z "${RUNNER_DIR:-}" ] && [ -f "$HOME/actions-runner-private/.runner" ] &&
  command -v jq > /dev/null &&
  [ "$(jq -r .agentName "$HOME/actions-runner-private/.runner")" = "$RUNNER_NAME" ]; then
  RUNNER_DIR="$HOME/actions-runner-private"
fi
RUNNER_DIR="$(realpath -m "${RUNNER_DIR:-$HOME/actions-runner-private-$(hostname -s)}")"
RUNNER_LABELS="${RUNNER_LABELS:-private-runner,$(hostname -s)}"
RUNNER_GROUP="${RUNNER_GROUP:-private-runners}"
# The work folder (checkouts, renders) is on local disk, not in RUNNER_DIR:
# RUNNER_DIR is on the NFS home, where a shallow clone took 10 s against 0.6 s
# locally and creating 5000 files 8 s against 0.1 s (cf463-02, 2026-10-23).
# /tmp, not /var/tmp: /var is a small partition shared with the system on some
# hosts (cf463-01: 28 GB, and one lds checkout is about 10 GB, gha#1564), while
# /tmp has hundreds of GB. A checkout is cheap to recreate, so clearing at boot
# costs one fresh clone. It takes effect when a runner is configured; an
# already-configured runner keeps its work folder.
RUNNER_WORK_DIRECTORY="${RUNNER_WORK_DIRECTORY:-/tmp/gha-work/$RUNNER_NAME}"

# With INSTALL_REBOOT_CRON=1, put one @reboot line in the user's crontab that
# runs this script again with the same ORG, RUNNER_INSTANCES, PATH and any
# RUNNER_* setting the caller gave, so the runners come back after a reboot (an
# already-configured runner is only started). The rerun needs `gh` logged in
# in a way a cron job can use, `jq`, the network and the home directory at
# boot; if it cannot, the failure is in the runner directory's log or cron's
# mail, and the runners are started by hand. The line ends with a tag naming
# the organization, so running this again replaces that organization's line
# instead of adding a second, and another organization's line (even one whose
# name starts with this one's) and other crontab lines are left alone.
install_reboot_cron() {
  [ "${INSTALL_REBOOT_CRON:-}" = 1 ] || return 0
  local tag="# gha-self-hosted-runners ${ORG}"
  local script line current
  script=$(realpath "${BASH_SOURCE[0]}")
  line="@reboot ORG=${ORG} RUNNER_INSTANCES=${RUNNER_INSTANCES} PATH=$(printf '%q' "$PATH")${forwarded} bash ${script} ${tag}"
  # `crontab -l` fails when there is no crontab yet; that is an empty one.
  current=$(crontab -l 2> /dev/null || true)
  # Drop only lines that end with exactly this tag.
  { awk -v t="$tag" '{ n = length(t); if (substr($0, length($0) - n + 1) != t) print }' <<< "$current"
    echo "$line"; } | crontab -
  echo "Installed the @reboot crontab line (${tag})."
}

# Set `token` from the first line of standard input, with RUNNER_TOKEN_STDIN=1.
token=""
read_token() {
  [ "${RUNNER_TOKEN_STDIN:-}" = 1 ] || return 0
  # -s: a token pasted in a terminal is not shown, and -p asks only there.
  read -r -s -p "Registration token: " token || true
  if [ -t 0 ]; then echo >&2; fi
  if [ -z "$token" ]; then
    echo "RUNNER_TOKEN_STDIN=1, but standard input holds no token." >&2
    exit 1
  fi
}

# Run this script for one instance, with the settings in the environment.
# The first instance would otherwise read the token that the others need too.
# printf is a shell builtin, so the token is on no command line, and a pipe
# keeps it off the disk, where a here-string can write it.
run_instance() {
  if [ -n "$token" ]; then
    printf '%s\n' "$token" | bash "${BASH_SOURCE[0]}"
  else
    bash "${BASH_SOURCE[0]}"
  fi
}

# Whether every instance is configured already, so that none needs a token.
all_configured() {
  local k suffix=""
  for ((k = 1; k <= RUNNER_INSTANCES; k++)); do
    [ -f "${RUNNER_DIR}${suffix}/.runner" ] || return 1
    suffix="-$((k + 1))"
  done
}

RUNNER_INSTANCES="${RUNNER_INSTANCES:-1}"
case "$RUNNER_INSTANCES" in
  '' | *[!0-9]* | 0) echo "RUNNER_INSTANCES must be a positive integer." >&2; exit 1 ;;
esac
if [ "$RUNNER_INSTANCES" -gt 1 ]; then
  # Run this script once per instance, so each keeps the single-runner flow.
  # One instance failing does not stop the others from starting; the exit
  # status reports that any failed.
  failed=0
  if [ "${DRY_RUN_CONFIG:-}" != 1 ] && ! all_configured; then read_token; fi
  for ((k = 1; k <= RUNNER_INSTANCES; k++)); do
    if [ "$k" -eq 1 ]; then
      INSTALL_REBOOT_CRON=0 RUNNER_INSTANCES=1 run_instance || failed=1
    else
      INSTALL_REBOOT_CRON=0 RUNNER_INSTANCES=1 RUNNER_DIR="${RUNNER_DIR}-${k}" \
        RUNNER_NAME="${RUNNER_NAME}-${k}" \
        RUNNER_WORK_DIRECTORY="${RUNNER_WORK_DIRECTORY}-${k}" \
        run_instance || failed=1
    fi
  done
  install_reboot_cron
  exit "$failed"
fi

# DRY_RUN_CONFIG=1 prints what this run would use and touches nothing else
# (with INSTALL_REBOOT_CRON=1 it still writes the crontab line).
if [ "${DRY_RUN_CONFIG:-}" = 1 ]; then
  echo "runner name=${RUNNER_NAME} dir=${RUNNER_DIR} work=${RUNNER_WORK_DIRECTORY}"
  install_reboot_cron
  exit 0
fi

# With a token on standard input, gh is not used.
tools=(gh jq)
if [ "${RUNNER_TOKEN_STDIN:-}" = 1 ]; then tools=(jq); fi
for tool in "${tools[@]}"; do
  command -v "$tool" > /dev/null || { echo "$tool is not installed" >&2; exit 1; }
done

# The work folder that a configured runner uses, as recorded in .runner.
configured_work_folder() {
  local folder
  folder=$(jq -r .workFolder "$RUNNER_DIR/.runner")
  case "$folder" in /*) echo "$folder" ;; *) echo "$RUNNER_DIR/$folder" ;; esac
}

if [ -f "$RUNNER_DIR/.runner" ]; then
  bash "${SCRIPT_DIR}/check-runner-work-folder.sh" "$(configured_work_folder)" >&2 || exit 1
else
  bash "${SCRIPT_DIR}/check-runner-work-folder.sh" "$RUNNER_WORK_DIRECTORY" >&2 || exit 1
fi
if [ "${RUNNER_TOKEN_STDIN:-}" != 1 ]; then gh auth status > /dev/null; fi

# With RUNNER_PATH, make it the PATH of the runner in the current directory,
# over one that .env already sets, which pin-runner-path.sh would keep.
record_runner_path() {
  [ -n "${RUNNER_PATH:-}" ] || return 0
  printf '%s\n' "$RUNNER_PATH" > .path
  if [ -f .env ]; then sed -i '/^PATH=/d' .env; fi
  RUNNER_DIR="$RUNNER_DIR" bash "${SCRIPT_DIR}/pin-runner-path.sh"
}

start_runner() {
  # The runner's tool cache is <work folder>/_tool, so seed that one.
  work=$(configured_work_folder)
  RUNNER_DIR="$RUNNER_DIR" RUNNER_TOOL_CACHE="$work/_tool" \
    bash "${SCRIPT_DIR}/seed-runner-python-toolcache.sh" ||
    echo "warning: Python toolcache seeding failed; Python-based checks may fail" >&2
  cd "$RUNNER_DIR"
  record_runner_path
  # The listener's command line holds the physical path.
  physical_dir=$(pwd -P)
  if pgrep -f "${physical_dir}/(run.sh|bin/Runner.Listener)" > /dev/null; then
    echo "Runner already running."
    return 0
  fi
  # nohup ./run.sh passes on this shell's PATH (at reboot, cron's), not the
  # one recorded in .path; pinning it in .env keeps the tools found there.
  RUNNER_DIR="$RUNNER_DIR" bash "${SCRIPT_DIR}/pin-runner-path.sh" ||
    echo "warning: the runner's PATH was not pinned; jobs get the PATH it starts with" >&2
  # The runner never removes a checkout, so without this hook the work folder
  # grows until the disk is full (gha#1352).
  RUNNER_DIR="$RUNNER_DIR" bash "${SCRIPT_DIR}/install-runner-cleanup-hook.sh" ||
    echo "warning: no cleanup hook installed; old checkouts will accumulate" >&2
  # The wrapper refuses a second listener if another start races this one
  # between the check above and here (gha#1370).
  RUNNER_DIR="$RUNNER_DIR" nohup bash "${SCRIPT_DIR}/run-runner-exclusive.sh" > runner.log 2>&1 &
  echo "Runner started (log: $RUNNER_DIR/runner.log)."
}

# Print the runner group's JSON, or nothing when it does not exist.
find_group() {
  gh api "orgs/${ORG}/actions/runner-groups" --paginate \
    | jq -c --arg name "$RUNNER_GROUP" '.runner_groups[] | select(.name == $name)' \
    | head -n 1
}

# Refuse a group that may admit any public repository.
refuse_unless_private() {
  local group=$1
  if ! bash "${SCRIPT_DIR}/runner-group-is-private.sh" <<< "$group"; then
    echo "Runner group ${RUNNER_GROUP} may admit public repositories; refusing." >&2
    exit 1
  fi
}

if [ -f "$RUNNER_DIR/.runner" ]; then
  echo "Runner already configured in $RUNNER_DIR."
  if [ "${RUNNER_TOKEN_STDIN:-}" != 1 ]; then
    group=$(find_group)
    if [ -z "$group" ]; then
      echo "Runner group ${RUNNER_GROUP} does not exist; refusing to start the runner." >&2
      exit 1
    fi
    refuse_unless_private "$group"
  fi
  start_runner
  install_reboot_cron
  exit 0
fi

case "$(uname -m)" in
  x86_64) arch=x64 ;;
  aarch64 | arm64) arch=arm64 ;;
  *) echo "Unsupported architecture: $(uname -m)" >&2; exit 1 ;;
esac

if [ "${RUNNER_TOKEN_STDIN:-}" = 1 ]; then
  read_token
  release=$(curl -sSLf https://api.github.com/repos/actions/runner/releases/latest)
else
  # Mint the token first, so a missing admin:org scope fails before any download
  # or group change.
  token=$(gh api -X POST "orgs/${ORG}/actions/runners/registration-token" --jq .token)

  group=$(find_group)
  if [ -z "$group" ]; then
    gh api -X POST "orgs/${ORG}/actions/runner-groups" \
      -f name="$RUNNER_GROUP" -f visibility=private > /dev/null
    echo "Created runner group ${RUNNER_GROUP} (private repositories only)."
  else
    refuse_unless_private "$group"
  fi

  release=$(gh api repos/actions/runner/releases/latest)
fi
version=$(jq -r .tag_name <<< "$release")
version=${version#v}
asset="actions-runner-linux-${arch}-${version}.tar.gz"
# GitHub publishes each tarball's SHA-256 in the release notes.
sha=$(jq -r .body <<< "$release" \
  | grep -F "$asset" | grep -o '[0-9a-f]\{64\}' | head -n 1 || true)
if [ -z "$sha" ]; then
  echo "No SHA-256 for ${asset} in the release notes; refusing to run an unchecked download." >&2
  exit 1
fi

mkdir -p "$RUNNER_DIR"
cd "$RUNNER_DIR"
curl -sSLf -o runner.tar.gz \
  "https://github.com/actions/runner/releases/download/v${version}/${asset}"
if ! echo "${sha}  runner.tar.gz" | sha256sum --check --status; then
  echo "SHA-256 mismatch for ${asset}; refusing to run it." >&2
  rm -f runner.tar.gz
  exit 1
fi
tar xzf runner.tar.gz
rm runner.tar.gz

label_options=(--labels "$RUNNER_LABELS")
if [ "${RUNNER_NO_DEFAULT_LABELS:-}" = 1 ]; then label_options+=(--no-default-labels); fi
# The runner reads the token from this variable and removes it from its
# environment, so it never appears in the process list.
ACTIONS_RUNNER_INPUT_TOKEN="$token" ./config.sh --unattended \
  --url "https://github.com/${ORG}" \
  --name "$RUNNER_NAME" \
  "${label_options[@]}" \
  --runnergroup "$RUNNER_GROUP" \
  --work "$RUNNER_WORK_DIRECTORY"
unset token

start_runner
install_reboot_cron
