#!/usr/bin/env bash
# Offline tests for scripts/run-runner-exclusive.sh (gha#1370): it starts
# run.sh when nothing else runs the runner, refuses while another start holds
# the lock, refuses while a listener started some other way is running from the
# same directory, ignores a listener from a different directory, sets the
# runner's missing job hooks before run.sh starts (gha#1205), passes
# run.sh's exit status through, and forwards SIGTERM to run.sh.
#
# Usage: bash .github/workflows/scripts/tests/run-run-runner-exclusive-tests.sh
set -uo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "$script_dir/../../../.." && pwd)"
script="$repo_root/scripts/run-runner-exclusive.sh"
work=$(mktemp -d)
pids=()
# shellcheck disable=SC2329 # invoked by the EXIT trap
cleanup() {
  for pid in "${pids[@]}"; do kill -KILL "$pid" 2> /dev/null || true; done
  rm -rf "$work"
}
trap cleanup EXIT
failures=0
fail() { echo "::error::$1"; failures=$((failures + 1)); }

# make_runner <dir> <run.sh body>: a fake runner directory. The listener is a
# symlink to python3 named Runner.Listener, so pgrep -x and its argv[0] match
# the real one's. A copy of `sleep` does not work on ubuntu-26.04, where sleep
# is a multi-call coreutils binary that refuses to run under another name.
make_runner() {
  mkdir -p "$1/bin"
  ln -sf "$(command -v python3)" "$1/bin/Runner.Listener"
  printf '#!/usr/bin/env bash\n%s\n' "$2" > "$1/run.sh"
  chmod +x "$1/run.sh"
}

# A free runner starts run.sh, and the exit status comes back.
make_runner "$work/a" 'echo started > ran; exit 3'
RUNNER_DIR="$work/a" bash "$script" > /dev/null 2>&1
status=$?
[ "$status" = 3 ] || fail "run.sh's exit status should pass through, got $status"
[ -f "$work/a/ran" ] || fail "a free runner should start run.sh"

# While another start holds the lock, a second start refuses with 75.
make_runner "$work/b" 'echo started >> ran; sleep 30'
RUNNER_DIR="$work/b" bash "$script" > /dev/null 2>&1 &
pids+=($!)
for _ in $(seq 50); do [ -f "$work/b/ran" ] && break; sleep 0.1; done
out=$(RUNNER_DIR="$work/b" bash "$script" 2>&1)
status=$?
[ "$status" = 75 ] || fail "a start while the lock is held should exit 75, got $status"
case "$out" in *".listener.lock"*) ;; *) fail "the refusal should name the lock: $out" ;; esac
[ "$(wc -l < "$work/b/ran")" = 1 ] || fail "a refused start should not run run.sh"

# A listener started without the wrapper is found by its path, and named.
make_runner "$work/c" 'echo started > ran'
(cd "$work/c" && exec "$(pwd -P)/bin/Runner.Listener" -c 'import time; time.sleep(30)') &
listener=$!
pids+=("$listener")
sleep 0.3
out=$(RUNNER_DIR="$work/c" bash "$script" 2>&1)
status=$?
[ "$status" = 75 ] || fail "a running listener should make the start exit 75, got $status"
case "$out" in *"$listener"*) ;; *) fail "the refusal should name PID $listener: $out" ;; esac
[ ! -f "$work/c/ran" ] || fail "a start beside a running listener should not run run.sh"

# A listener from another runner directory does not block this one.
make_runner "$work/d" 'echo started > ran'
RUNNER_DIR="$work/d" bash "$script" > /dev/null 2>&1 ||
  fail "another directory's listener should not block a start"
[ -f "$work/d/ran" ] || fail "another directory's listener should not stop run.sh"

# SIGTERM to the wrapper reaches run.sh, which exits through its own trap.
make_runner "$work/e" 'trap "echo stopped > stopped; exit 0" TERM; echo started > ran; while :; do sleep 0.1; done'
RUNNER_DIR="$work/e" bash "$script" > /dev/null 2>&1 &
wrapper=$!
pids+=("$wrapper")
for _ in $(seq 50); do [ -f "$work/e/ran" ] && break; sleep 0.1; done
kill -TERM "$wrapper"
for _ in $(seq 50); do kill -0 "$wrapper" 2> /dev/null || break; sleep 0.1; done
kill -0 "$wrapper" 2> /dev/null && fail "the wrapper should exit after SIGTERM"
[ -f "$work/e/stopped" ] || fail "SIGTERM should reach run.sh"

# The lock is released once run.sh exits, so the next start succeeds.
rm -f "$work/e/ran"
make_runner "$work/e" 'echo started > ran'
RUNNER_DIR="$work/e" bash "$script" > /dev/null 2>&1 ||
  fail "a start after the runner stopped should succeed"
[ -f "$work/e/ran" ] || fail "a start after the runner stopped should run run.sh"

# Under systemd (RUNNER_INSTANCE set), an instance with no ConditionHost=
# drop-in refuses with 78 and starts nothing (gha#2244).
config="$work/config"
make_runner "$work/f" 'echo started > ran'
out=$(XDG_CONFIG_HOME="$config" RUNNER_INSTANCE=f RUNNER_DIR="$work/f" bash "$script" 2>&1)
status=$?
[ "$status" = 78 ] || fail "an instance with no drop-in should exit 78, got $status"
case "$out" in *"gha-runner@f has no ConditionHost="*) ;; *) fail "the refusal should name the instance: $out" ;; esac
[ ! -f "$work/f/ran" ] || fail "an unpinned instance should not run run.sh"

# A drop-in with an empty ConditionHost= is still no pin.
mkdir -p "$config/systemd/user/gha-runner@f.service.d"  # phi-allow: unit name, not an email
printf '[Unit]\nConditionHost=\n' > "$config/systemd/user/gha-runner@f.service.d/host.conf"  # phi-allow: unit name, not an email
XDG_CONFIG_HOME="$config" RUNNER_INSTANCE=f RUNNER_DIR="$work/f" bash "$script" > /dev/null 2>&1
status=$?
[ "$status" = 78 ] || fail "an empty ConditionHost= should exit 78, got $status"

# With the drop-in, the instance starts.
printf '[Unit]\nConditionHost=cf463-02\n' > "$config/systemd/user/gha-runner@f.service.d/host.conf"  # phi-allow: unit name, not an email
XDG_CONFIG_HOME="$config" RUNNER_INSTANCE=f RUNNER_DIR="$work/f" bash "$script" > /dev/null 2>&1 ||
  fail "a pinned instance should start"
[ -f "$work/f/ran" ] || fail "a pinned instance should run run.sh"

# GitHub deleted the registration: the listener logs it and run.sh exits 0 (gha#2774).
gone='[ERR  Terminal] WRITE ERROR: Failed to create a session. The runner registration has been deleted from the server, please re-configure.'
make_runner "$work/g" "mkdir -p _diag; sleep 0.05; echo \"$gone\" > _diag/Runner_new.log"
out=$(RUNNER_DIR="$work/g" bash "$script" 2>&1)
status=$?
[ "$status" = 78 ] || fail "a deleted registration should exit 78, got $status"
case "$out" in *"register-self-hosted-runner.sh"*) ;; *) fail "the exit should say how to register again: $out" ;; esac

# The same error in an earlier run's log, or in a job's log, does not count.
make_runner "$work/h" 'sleep 0.05; echo "Listening for Jobs" > _diag/Runner_new.log; cp job.log _diag/Worker_new.log'
mkdir -p "$work/h/_diag"
echo "$gone" | tee "$work/h/job.log" > "$work/h/_diag/Runner_old.log"
sleep 0.05
RUNNER_DIR="$work/h" bash "$script" > /dev/null 2>&1 ||
  fail "an earlier run's error should not stop a runner that is registered again"

# A runner with no job hooks gets both in .env before run.sh starts (gha#1205).
# run.sh copies .env, since the listener reads the file only when it starts.
make_runner "$work/i" 'cp .env seen'
printf 'LANG=C.UTF-8' > "$work/i/.env"
RUNNER_DIR="$work/i" bash "$script" > /dev/null 2>&1 || fail "a runner with no hooks should start"
grep -qx "ACTIONS_RUNNER_HOOK_JOB_STARTED=$repo_root/scripts/check-runner-disk.sh" "$work/i/seen" ||
  fail "the job-started hook should be in .env before run.sh starts"
grep -qx "ACTIONS_RUNNER_HOOK_JOB_COMPLETED=$repo_root/scripts/prune-runner-workdir.sh" "$work/i/seen" ||
  fail "the job-completed hook should be in .env before run.sh starts"
grep -qx 'LANG=C.UTF-8' "$work/i/seen" || fail "what .env held should be kept"

# A second start adds nothing, and a hook set by hand is kept.
printf 'ACTIONS_RUNNER_HOOK_JOB_STARTED=/my/hook.sh\n' > "$work/i/.env"
for _ in 1 2; do RUNNER_DIR="$work/i" bash "$script" > /dev/null 2>&1; done
[ "$(grep -c '^ACTIONS_RUNNER_HOOK_JOB_STARTED=' "$work/i/seen")" = 1 ] || fail "a hook set by hand should not get a second line"
grep -qx 'ACTIONS_RUNNER_HOOK_JOB_STARTED=/my/hook.sh' "$work/i/seen" || fail "a hook set by hand should be kept"
[ "$(grep -c '^ACTIONS_RUNNER_HOOK_JOB_COMPLETED=' "$work/i/seen")" = 1 ] || fail "a second start should not add the hook again"

# A relative RUNNER_DIR and script path still name this runner's .env and this checkout's hooks.
make_runner "$work/j" 'cp .env seen'
(cd "$repo_root" && RUNNER_DIR=$(realpath --relative-to=. "$work/j") bash scripts/run-runner-exclusive.sh) > /dev/null 2>&1 || fail "a relative RUNNER_DIR should start"
grep -qx "ACTIONS_RUNNER_HOOK_JOB_STARTED=$repo_root/scripts/check-runner-disk.sh" "$work/j/seen" ||
  fail "a relative RUNNER_DIR should get the hook in its own .env"

# When .env cannot be written, the runner still starts, with a warning.
make_runner "$work/k" 'echo started > ran'
mkdir "$work/k/.env"
out=$(RUNNER_DIR="$work/k" bash "$script" 2>&1) || fail "a failed hook setup should not stop the start"
[ -f "$work/k/ran" ] || fail "a failed hook setup should not stop run.sh"
case "$out" in *"job hooks were not set in $(cd "$work/k" && pwd -P)/.env"*) ;; *) fail "a failed hook setup should warn: $out" ;; esac

# The unit passes the instance and keeps exit 78 from restarting.
unit="$repo_root/scripts/gha-runner@.service"
grep -q 'RUNNER_INSTANCE=%i ' "$unit" || fail "the unit should pass RUNNER_INSTANCE=%i"
grep -qx 'RestartPreventExitStatus=78' "$unit" || fail "the unit should not restart on exit 78"

[ "$failures" = 0 ] && echo "all run-runner-exclusive tests passed"
exit "$failures"
