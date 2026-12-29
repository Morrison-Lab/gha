#!/usr/bin/env bash
# Put a mirror that answers quickly first in apt's mirror list (gha#2626).
#
# A GitHub-hosted Ubuntu runner reads its mirrors from /etc/apt/apt-mirrors.txt,
# with Azure's mirror first. apt moves on to the next one only when a mirror
# fails, not when it is slow, so on a bad day an install that takes seconds
# ran at 50 kB/s until the job's time limit.
#
# This script downloads the release's package index (1 to 2 MB) from each
# mirror in turn, for a few seconds at most, and stops at the first one that is
# fast enough. When that isn't the first in the list, it rewrites the list with
# that mirror first and the others behind it. When none is fast enough, the
# fastest goes first.
#
# It never fails a job: without a mirror list (macOS, Windows, a container),
# without passwordless sudo, or without an answer from any mirror, it leaves
# everything as it is. So does a self-hosted runner, whose list would stay
# rewritten after the job.
#
# Environment:
#   APT_MIRROR_LIST       the list to read and rewrite
#                         (default: /etc/apt/apt-mirrors.txt)
#   APT_MIRROR_MIN_SPEED  bytes per second that counts as fast enough
#                         (default: 5000000). A healthy mirror gives a runner
#                         10 to 105 MB/s. Two that the probe measured at 0.6
#                         and 1.3 MB/s then took minutes to install (gha#3192).
#   APT_MIRROR_SECONDS    longest time to spend on one mirror (default: 5)
#   APT_MIRROR_PROBE      path to download below each mirror
#                         (default: the release's package index)
set -uo pipefail

list="${APT_MIRROR_LIST:-/etc/apt/apt-mirrors.txt}"
min_speed="${APT_MIRROR_MIN_SPEED:-5000000}"
seconds="${APT_MIRROR_SECONDS:-5}"

if [ "${RUNNER_ENVIRONMENT:-}" = "self-hosted" ]; then
  echo "A self-hosted runner keeps its own apt mirror list."
  exit 0
fi
if [ ! -r "$list" ]; then
  echo "No apt mirror list at $list; nothing to choose."
  exit 0
fi
if ! sudo -n true 2>/dev/null; then
  echo "No passwordless sudo; leaving the apt mirror list as it is."
  exit 0
fi

probe="${APT_MIRROR_PROBE:-}"
if [ -z "$probe" ]; then
  # shellcheck source=/dev/null
  codename="$(. /etc/os-release && echo "${VERSION_CODENAME:-}")"
  probe="dists/$codename/main/binary-$(dpkg --print-architecture)/Packages.xz"
fi

# The security mirror holds only the security updates, so it can't come first.
mapfile -t mirrors < <(awk '/^[[:space:]]*https?:/ { print $1 }' "$list" | grep -v '://security\.')
if [ "${#mirrors[@]}" -lt 2 ]; then
  echo "Fewer than two mirrors in $list; nothing to choose."
  exit 0
fi

best=""
best_speed=0
for mirror in "${mirrors[@]}"; do
  # With --max-time a slow download ends with an error, but curl still prints
  # how fast it was. A mirror that doesn't answer gives another status than 200.
  result="$(curl -sL --connect-timeout "$seconds" --max-time "$seconds" -o /dev/null \
    -w '%{http_code} %{speed_download}' "${mirror%/}/$probe" 2>/dev/null)"
  read -r status speed <<< "$result"
  speed="${speed%%.*}"
  if [ "${status:-}" != "200" ] || ! [[ "${speed:-}" =~ ^[0-9]+$ ]]; then
    echo "$mirror: no answer"
    continue
  fi
  echo "$mirror: $((speed / 1000)) kB/s"
  if [ "$speed" -gt "$best_speed" ]; then
    best="$mirror"
    best_speed="$speed"
  fi
  [ "$speed" -lt "$min_speed" ] || break
done

if [ -z "$best" ]; then
  echo "No mirror answered; leaving the apt mirror list as it is."
  exit 0
fi
if [ "$best" = "${mirrors[0]}" ]; then
  echo "Keeping $best first."
  exit 0
fi

# apt tries the lowest priority number first, and wants a tab before it.
new="$(awk -v best="$best" '
  !/^[[:space:]]*https?:/ { next }
  $1 == best { next }
  { rest[++n] = $1 }
  END {
    printf "%s\tpriority:1\n", best
    for (i = 1; i <= n; i++) printf "%s\tpriority:%d\n", rest[i], i + 1
  }' "$list")"
if printf '%s\n' "$new" | sudo -n tee "$list" > /dev/null; then
  echo "Put $best first in $list."
else
  echo "Could not write $list; leaving the apt mirror list as it is."
fi
exit 0
