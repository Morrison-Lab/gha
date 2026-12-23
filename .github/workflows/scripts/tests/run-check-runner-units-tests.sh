#!/usr/bin/env bash
# Offline tests for scripts/check-runner-units.sh (gha#2244): an enabled
# instance with a ConditionHost= drop-in and a current template passes; an
# instance with no drop-in, a drop-in with no ConditionHost= line, a stale
# template, or a missing template fails and is named; no enabled instance
# exits 2 rather than passing over nothing. A pin to a host that is not in the
# known list warns and still passes (gha#2550).
#
# Usage: bash .github/workflows/scripts/tests/run-check-runner-units-tests.sh
set -uo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "$script_dir/../../../.." && pwd)"
script="$repo_root/scripts/check-runner-units.sh"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
failures=0
fail() { echo "::error::$1"; failures=$((failures + 1)); }

units="$work/config/systemd/user"
run() { env XDG_CONFIG_HOME="$work/config" bash "$script" 2>&1; }
# setup: a current template and two enabled instances pinned to cf463-02.
setup() {
  rm -rf "$work/config"
  mkdir -p "$units/default.target.wants"
  sed "s#@GHA_SCRIPTS@#$repo_root/scripts#g" "$repo_root/scripts/gha-runner@.service" \
    > "$units/gha-runner@.service"
  for inst in gate-1 gate-2; do
    ln -s ../gha-runner@.service "$units/default.target.wants/gha-runner@$inst.service"
    mkdir -p "$units/gha-runner@$inst.service.d"
    printf '[Unit]\nConditionHost=cf463-02\n' > "$units/gha-runner@$inst.service.d/host.conf"
  done
}

setup
out=$(run) || fail "pinned instances and a current template should pass: $out"
case "$out" in *"gha-runner@gate-2.service: pinned to cf463-02."*) ;;  # phi-allow: unit name, not an email
  *) fail "a pass should name each instance's host: $out" ;; esac

case "$out" in *"::warning::"*) fail "a known host should not warn: $out" ;; esac

# pin <host>: pin gate-1 to it and leave gate-2 on cf463-02.
pin() {
  setup
  printf '[Unit]\nConditionHost=%s\n' "$1" > "$units/gha-runner@gate-1.service.d/host.conf"  # phi-allow: unit name, not an email
}
# A typo, and names that only contain or start like a known one, warn once.
for host in cf463-2 cf463-021 463-02 cf463; do
  pin "$host"
  out=$(run) || fail "a pin to the unknown host $host should warn, not fail: $out"
  case "$out" in *"::warning::gha-runner@gate-1.service is pinned to '$host'"*) ;;  # phi-allow: unit name, not an email
    *) fail "a pin to $host should warn and name gate-1: $out" ;; esac
  [ "$(grep -c '::warning::' <<< "$out")" = 1 ] || fail "only gate-1 should warn for $host: $out"
done
# Every listed host, one with its domain, and this host itself are known.
for host in cf463-01 csci-lab-head cf463-02.cs.example.edu "$(uname -n)"; do
  pin "$host"
  out=$(run) || fail "a pin to $host should pass: $out"
  case "$out" in *"::warning::"*) fail "a pin to $host should not warn: $out" ;; esac
done
# RUNNER_HOSTS replaces the list.
pin newhost
out=$(RUNNER_HOSTS="cf463-02 newhost" run) || fail "a host in RUNNER_HOSTS should pass: $out"
case "$out" in *"::warning::"*) fail "a host in RUNNER_HOSTS should not warn: $out" ;; esac

# An instance with no drop-in fails, named.
setup
rm -rf "$units/gha-runner@gate-2.service.d"  # phi-allow: unit name, not an email
out=$(run)
[ "$?" = 1 ] || fail "an instance with no drop-in should exit 1: $out"
case "$out" in *"gha-runner@gate-2.service is enabled with no ConditionHost="*) ;;  # phi-allow: unit name, not an email
  *) fail "the failure should name gate-2: $out" ;; esac

# A drop-in without a ConditionHost= line is no pin.
setup
printf '[Service]\nNice=10\n' > "$units/gha-runner@gate-1.service.d/host.conf"  # phi-allow: unit name, not an email
out=$(run)
[ "$?" = 1 ] || fail "a drop-in with no ConditionHost= should exit 1: $out"

# An empty ConditionHost= is no pin either.
setup
printf '[Unit]\nConditionHost=\n' > "$units/gha-runner@gate-1.service.d/host.conf"  # phi-allow: unit name, not an email
out=$(run)
[ "$?" = 1 ] || fail "an empty ConditionHost= should exit 1: $out"

# A stale template (the old one ran ./run.sh directly) fails, with the diff.
setup
sed -i 's#exec /bin/bash .*run-runner-exclusive.sh#exec ./run.sh#' "$units/gha-runner@.service"
out=$(run)
[ "$?" = 1 ] || fail "a stale template should exit 1: $out"
case "$out" in *"differs from this checkout"*"run-runner-exclusive.sh"*) ;;
  *) fail "a stale template should be reported with its diff: $out" ;; esac

# A missing template fails.
setup
rm "$units/gha-runner@.service"
out=$(run)
[ "$?" = 1 ] || fail "a missing template should exit 1: $out"

# No enabled instance is not a pass.
setup
rm "$units/default.target.wants/"*
out=$(run)
[ "$?" = 2 ] || fail "no enabled instance should exit 2: $out"

# Other units in default.target.wants are not runner instances.
setup
ln -s ../x.service "$units/default.target.wants/gha-runner-memory-cap-cf463-02.service"
out=$(run) || fail "a memory-cap unit should not be read as a runner instance: $out"

[ "$failures" = 0 ] && echo "all check-runner-units tests passed"
exit "$failures"
