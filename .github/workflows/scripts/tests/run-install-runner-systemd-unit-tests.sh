#!/usr/bin/env bash
# Offline tests for scripts/install-runner-systemd-unit.sh (gha#1543): each
# instance gets a drop-in with ConditionHost for the installing host (or
# RUNNER_HOST), the template unit is copied, each instance is enabled, a missing
# runner directory or a bad host name refuses before anything is written.
#
# Usage: bash .github/workflows/scripts/tests/run-install-runner-systemd-unit-tests.sh
set -uo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "$script_dir/../../../.." && pwd)"
script="$repo_root/scripts/install-runner-systemd-unit.sh"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
failures=0
fail() { echo "::error::$1"; failures=$((failures + 1)); }

# Stub loginctl and systemctl, logging their arguments. The systemctl stub
# makes the default.target.wants link that a real `enable` makes, since the
# installer ends by running check-runner-units.sh over those links (gha#2244).
mkdir -p "$work/bin"
# shellcheck disable=SC2016 # $* belongs to the stub
printf '#!/usr/bin/env bash\necho "loginctl $*" >> "%s/calls"\n' "$work" > "$work/bin/loginctl"
cat > "$work/bin/systemctl" << EOF
#!/usr/bin/env bash
echo "systemctl \$*" >> "$work/calls"
if [ "\$1 \$2" = "--user enable" ]; then
  mkdir -p "\$XDG_CONFIG_HOME/systemd/user/default.target.wants"
  ln -sf ../gha-runner@.service "\$XDG_CONFIG_HOME/systemd/user/default.target.wants/\${3%.service}.service"
fi
EOF
chmod +x "$work/bin/loginctl" "$work/bin/systemctl"
home="$work/home"
for inst in gate-1 gate-2; do
  mkdir -p "$home/actions-runner-private-$inst"
  printf '#!/bin/sh\n' > "$home/actions-runner-private-$inst/run.sh"
  chmod +x "$home/actions-runner-private-$inst/run.sh"
done
run() { env -u RUNNER_HOST HOME="$home" XDG_CONFIG_HOME="$home/.config" PATH="$work/bin:$PATH" "$@" bash "$script" gate-1 gate-2 2>&1; }
units="$home/.config/systemd/user"

out=$(run RUNNER_HOST=cf463-02) || fail "an install should succeed: $out"
[ -f "$units/gha-runner@.service" ] || fail "the template unit should be copied"
grep -q "$repo_root/scripts/run-runner-exclusive.sh" "$units/gha-runner@.service" 2> /dev/null ||
  fail "the unit should start this checkout's run-runner-exclusive.sh"
! grep -q '@GHA_SCRIPTS@' "$units/gha-runner@.service" 2> /dev/null ||
  fail "the unit should carry no unfilled @GHA_SCRIPTS@ placeholder"
for inst in gate-1 gate-2; do
  conf="$units/gha-runner@$inst.service.d/host.conf"
  grep -qx '\[Unit\]' "$conf" 2> /dev/null || fail "$inst's drop-in should open a [Unit] section"
  grep -qx 'ConditionHost=cf463-02' "$conf" 2> /dev/null || fail "$inst's drop-in should pin it to cf463-02"
  grep -qx "systemctl --user enable gha-runner@$inst" "$work/calls" || fail "$inst should be enabled"
done
case "$out" in *"on cf463-02 only"*) ;; *) fail "the summary should name the host: $out" ;; esac

# A rerun on another host moves the instances there, without a second line.
out=$(run RUNNER_HOST=cf463-01) || fail "a rerun should succeed: $out"
[ "$(grep -c '^ConditionHost=' "$units/gha-runner@gate-1.service.d/host.conf")" = 1 ] ||  # phi-allow: a systemd unit name, not an email
  fail "a rerun should replace the host, not add a second one"
grep -qx 'ConditionHost=cf463-01' "$units/gha-runner@gate-1.service.d/host.conf" ||  # phi-allow: a systemd unit name, not an email
  fail "a rerun should pin the instance to the new host"

# The default host is this one.
rm -rf "$units"
out=$(run) || fail "an install without RUNNER_HOST should succeed: $out"
grep -qx "ConditionHost=$(uname -n)" "$units/gha-runner@gate-2.service.d/host.conf" ||  # phi-allow: a systemd unit name, not an email
  fail "the default host should be this host"

# No total cap unless asked for.
[ ! -e "$units/gha-runner-memory-cap-$(uname -n).service" ] ||
  fail "no memory-cap unit should be written without RUNNER_TOTAL_MEMORY_MAX"

# RUNNER_TOTAL_MEMORY_MAX installs, enables and starts a host-pinned cap unit.
rm -rf "$units" "$work/calls"
out=$(run RUNNER_HOST=cf463-02 RUNNER_TOTAL_MEMORY_MAX=4G) || fail "a capped install should succeed: $out"
cap="$units/gha-runner-memory-cap-cf463-02.service"
grep -qx 'ConditionHost=cf463-02' "$cap" 2> /dev/null || fail "the cap unit should be pinned to cf463-02"
grep -q 'set-property --runtime app-gha\\\\x2drunner.slice MemoryHigh=3584M MemoryMax=4G$' "$cap" 2> /dev/null ||
  fail "the cap unit should set MemoryMax=4G and a 7/8 soft limit on the runner slice: $(grep ExecStart "$cap")"
! grep -q '@[A-Z_]*@' "$cap" 2> /dev/null || fail "the cap unit should carry no unfilled placeholder"
grep -qx 'systemctl --user enable gha-runner-memory-cap-cf463-02.service' "$work/calls" ||
  fail "the cap unit should be enabled"
grep -qx 'systemctl --user restart gha-runner-memory-cap-cf463-02.service' "$work/calls" ||
  fail "the cap unit should be applied now"

# An explicit soft limit is kept.
out=$(run RUNNER_HOST=cf463-02 RUNNER_TOTAL_MEMORY_MAX=6G RUNNER_TOTAL_MEMORY_HIGH=5G) ||
  fail "a capped install with a soft limit should succeed: $out"
grep -q 'MemoryHigh=5G MemoryMax=6G$' "$cap" || fail "RUNNER_TOTAL_MEMORY_HIGH should be used as given"

# A bad size, or a soft limit without a max, refuses before writing anything.
for bad in 'RUNNER_TOTAL_MEMORY_MAX=4 G' 'RUNNER_TOTAL_MEMORY_MAX=lots' 'RUNNER_TOTAL_MEMORY_HIGH=3G' \
  'RUNNER_TOTAL_MEMORY_MAX=08G' 'RUNNER_TOTAL_MEMORY_MAX=0' 'RUNNER_TOTAL_MEMORY_MAX=512K' 'RUNNER_TOTAL_MEMORY_MAX=63M'; do
  rm -rf "$units"
  out=$(run RUNNER_HOST=cf463-02 "$bad")
  [ "$?" = 2 ] || fail "'$bad' should exit 2: $out"
  [ ! -e "$units" ] || fail "'$bad' should write nothing"
done

# An instance enabled by hand, with no drop-in, fails the install's final check
# and is named (gha#2244).
rm -rf "$units"
mkdir -p "$units/default.target.wants"
ln -s ../gha-runner@.service "$units/default.target.wants/gha-runner@submit-only-1.service"  # phi-allow: unit name, not an email
out=$(run RUNNER_HOST=cf463-02)
[ "$?" = 1 ] || fail "a hand-enabled instance with no drop-in should fail the install: $out"
case "$out" in *"gha-runner@submit-only-1.service is enabled with no ConditionHost="*) ;;  # phi-allow: unit name, not an email
  *) fail "the failure should name the unpinned instance: $out" ;; esac
case "$out" in *"gha-runner@gate-1.service: pinned to cf463-02"*) ;;  # phi-allow: unit name, not an email
  *) fail "the check should report the installed instances as pinned: $out" ;; esac

# A bad host name refuses before writing anything.
rm -rf "$units"
out=$(run RUNNER_HOST='cf463-02 evil')
[ "$?" = 2 ] || fail "a bad host name should exit 2: $out"
[ ! -e "$units" ] || fail "a bad host name should write nothing"

# A missing runner directory refuses before writing anything.
rm -rf "$home/actions-runner-private-gate-2" "$units"
out=$(run RUNNER_HOST=cf463-02)
[ "$?" = 1 ] || fail "a missing runner should exit 1: $out"
[ ! -e "$units" ] || fail "a missing runner should write nothing"

[ "$failures" = 0 ] && echo "all install-runner-systemd-unit tests passed"
exit "$failures"
