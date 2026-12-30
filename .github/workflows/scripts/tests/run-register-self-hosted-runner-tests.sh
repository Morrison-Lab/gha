#!/usr/bin/env bash
# Offline tests for scripts/register-self-hosted-runner.sh (gha#1212): the
# per-instance names, directories and work folders, and the @reboot crontab
# line. They use DRY_RUN_CONFIG=1, so nothing is registered or downloaded, and
# a stub `crontab` that keeps its table in a file, so no real crontab is read
# or written.
#
# Usage: bash .github/workflows/scripts/tests/run-register-self-hosted-runner-tests.sh
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "$script_dir/../../../.." && pwd)"
script="$repo_root/scripts/register-self-hosted-runner.sh"

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/bin" "$work/home"
cat > "$work/bin/crontab" << 'STUB'
#!/usr/bin/env bash
# Stub: `crontab -l` prints the table (failing when it does not exist yet);
# `crontab -` replaces it with stdin.
table="$STUB_CRONTAB"
case "${1:-}" in
  -l) [ -f "$table" ] && cat "$table" ;;
  -) cat > "$table" ;;
  *) exit 2 ;;
esac
STUB
chmod +x "$work/bin/crontab"

failures=0
cases=0

# check <name> <actual> <expected>
check() {
  cases=$((cases + 1))
  if [[ "$2" != "$3" ]]; then
    echo "::error::$1: expected [$3] but got [$2]"
    failures=$((failures + 1))
  fi
}

# dry <env assignments...>: run the script in dry-run mode on a fresh home.
dry() {
  env -i PATH="$work/bin:$PATH" HOME="$work/home" STUB_CRONTAB="$work/crontab" \
    ORG=Acme DRY_RUN_CONFIG=1 "$@" bash "$script"
}

host=$(hostname -s)
out=$(dry)
check "one instance" "$out" "runner name=private-$host dir=$work/home/actions-runner-private-$host work=/tmp/gha-work/private-$host"

out=$(dry RUNNER_INSTANCES=3)
check "three instances: count" "$(wc -l <<< "$out" | tr -d ' ')" "3"
check "three instances: second" "$(sed -n 2p <<< "$out")" "runner name=private-$host-2 dir=$work/home/actions-runner-private-$host-2 work=/tmp/gha-work/private-$host-2"
check "three instances: third" "$(sed -n 3p <<< "$out")" "runner name=private-$host-3 dir=$work/home/actions-runner-private-$host-3 work=/tmp/gha-work/private-$host-3"

out=$(dry RUNNER_INSTANCES=2 RUNNER_WORK_DIRECTORY=/data/work)
check "explicit work folder: instance 1" "$(sed -n 1p <<< "$out")" "runner name=private-$host dir=$work/home/actions-runner-private-$host work=/data/work"
check "explicit work folder: instance 2 is distinct" "$(sed -n 2p <<< "$out" | sed 's/.* work=//')" "/data/work-2"

if dry RUNNER_INSTANCES=0 > /dev/null 2>&1; then
  check "zero instances is refused" "accepted" "refused"
fi

# No crontab line unless asked.
dry RUNNER_INSTANCES=3 > /dev/null
check "no crontab without INSTALL_REBOOT_CRON" "$([ -f "$work/crontab" ] && echo present || echo absent)" "absent"

# One line, however many times it runs, and other lines are kept.
echo "0 3 * * * echo keep-me" > "$work/crontab"
dry RUNNER_INSTANCES=3 INSTALL_REBOOT_CRON=1 > /dev/null
dry RUNNER_INSTANCES=3 INSTALL_REBOOT_CRON=1 > /dev/null
check "crontab: one @reboot line after two runs" "$(grep -c '^@reboot' "$work/crontab")" "1"
check "crontab: unrelated line kept" "$(grep -c 'keep-me' "$work/crontab")" "1"
check "crontab: line content" "$(grep '^@reboot' "$work/crontab" | sed -e "s| bash .*| bash SCRIPT|" -e 's| PATH=[^ ]*||')" "@reboot ORG=Acme RUNNER_INSTANCES=3 bash SCRIPT"
check "crontab: PATH is carried" "$(grep -c ' PATH=' "$work/crontab")" "1"

# An organization whose name starts with another's keeps its own line.
dry ORG=Acme2 RUNNER_INSTANCES=1 INSTALL_REBOOT_CRON=1 > /dev/null
dry RUNNER_INSTANCES=3 INSTALL_REBOOT_CRON=1 > /dev/null
check "crontab: Acme and Acme2 each keep one line" "$(grep -c '^@reboot' "$work/crontab")" "2"
check "crontab: Acme2 line survives an Acme rerun" "$(grep -c 'ORG=Acme2 ' "$work/crontab")" "1"

# Settings the caller gave are repeated on the line.
dry RUNNER_INSTANCES=3 RUNNER_GROUP=my-group INSTALL_REBOOT_CRON=1 > /dev/null
check "crontab: RUNNER_GROUP is carried" "$(grep -c 'ORG=Acme .*RUNNER_GROUP=my-group ' "$work/crontab")" "1"
check "crontab: unset settings are not added" "$(grep 'ORG=Acme ' "$work/crontab" | grep -c RUNNER_LABELS)" "0"
dry RUNNER_INSTANCES=2 INSTALL_REBOOT_CRON=1 > /dev/null
check "crontab: a rerun with a new count replaces the line" "$(grep '^@reboot ORG=Acme ' "$work/crontab" | sed 's/.*RUNNER_INSTANCES=\([0-9]*\).*/\1/')" "2"
check "crontab: still one Acme line" "$(grep -c '^@reboot ORG=Acme ' "$work/crontab")" "1"

# Starting from no crontab at all.
rm -f "$work/crontab"
dry INSTALL_REBOOT_CRON=1 > /dev/null
check "crontab: created when none existed" "$(grep -c '^@reboot' "$work/crontab")" "1"

# The helpers are called after the script cd-s into the runner directory, so their
# path must be absolute; a relative one fails to find them.
check "helpers: dirname of BASH_SOURCE appears only in SCRIPT_DIR" "$(grep -c 'dirname "${BASH_SOURCE' "$script")" "1"
check "helpers: every call goes through SCRIPT_DIR" "$(grep -c '"${SCRIPT_DIR}/' "$script")" "8"

# A work folder under the home directory is refused before anything is
# registered or started (gha#2325). The stub `gh` records that it was reached.
cat > "$work/bin/gh" << 'STUB'
#!/usr/bin/env bash
echo "gh was reached"
exit 7
STUB
chmod +x "$work/bin/gh"
# real_run <env assignments...>: run past the dry-run exit; prints "refused",
# "went on" or the whole output.
real_run() {
  local out
  out=$(env -i PATH="$work/bin:$PATH" HOME="$work/home" ORG=Acme "$@" bash "$script" 2>&1) || true
  case "$out" in
    *"is under the home directory"*"gh was reached"*) echo "both: $out" ;;
    *"is under the home directory"*) echo refused ;;
    *) if [ -z "$out" ]; then echo "went on"; else echo "$out"; fi ;;
  esac
}
check "work folder: a new runner under the home is refused" "$(real_run RUNNER_WORK_DIRECTORY="$work/home/_work")" "refused"
check "work folder: the default is accepted" "$(real_run)" "went on"
mkdir -p "$work/home/r"
echo '{"agentName": "x", "workFolder": "_work"}' > "$work/home/r/.runner"
check "work folder: a configured runner with the runner's default is refused" "$(real_run RUNNER_DIR="$work/home/r")" "refused"
check "work folder: RUNNER_ALLOW_HOME_WORK=1 accepts it" "$(real_run RUNNER_DIR="$work/home/r" RUNNER_ALLOW_HOME_WORK=1)" "went on"
echo '{"agentName": "x", "workFolder": "/tmp/gha-work/x"}' > "$work/home/r/.runner"
check "work folder: a configured runner on local disk is accepted" "$(real_run RUNNER_DIR="$work/home/r")" "went on"

# check-runner-work-folder.sh itself, with links on either side.
folder_check="$repo_root/scripts/check-runner-work-folder.sh"
# folder_status <home> <folder>: its exit status.
folder_status() {
  local rc=0
  HOME="$1" bash "$folder_check" "$2" > /dev/null || rc=$?
  echo "$rc"
}
ln -s "$work/home" "$work/home-link"
ln -s "$work/home/r" "$work/work-link"
check "folder check: the home itself" "$(folder_status "$work/home" "$work/home")" "1"
check "folder check: a link into the home" "$(folder_status "$work/home" "$work/work-link")" "1"
check "folder check: a home that is a link" "$(folder_status "$work/home-link" "$work/home/r")" "1"
check "folder check: a sibling whose name starts like the home" "$(folder_status "$work/home" "$work/home2/w")" "0"
check "folder check: a home of / holds nothing" "$(folder_status / /tmp/w)" "0"
check "folder check: a folder with a space" "$(folder_status "$work/home" "$work/home/a b/w")" "1"
mkdir "$work/no-realpath"
printf '%s\n' '#!/usr/bin/env bash' 'exit 1' > "$work/no-realpath/realpath"
chmod +x "$work/no-realpath/realpath"
check "folder check: a failing realpath does not fail it" "$(PATH="$work/no-realpath:$PATH" folder_status "$work/home" "$work/home/r")" "0"
rm "$work/bin/gh"

# A whole registration, with stub downloads and a stub config.sh that records
# its arguments and token (gha#3246). The script runs from a copy of scripts/
# whose helpers that change the host or start a listener do nothing.
reg="$work/reg"
mkdir -p "$reg/scripts" "$reg/bin" "$reg/pkg" "$reg/home"
cp "$repo_root"/scripts/{register-self-hosted-runner,check-runner-work-folder,runner-group-is-private,pin-runner-path}.sh "$reg/scripts/"
for helper in seed-runner-python-toolcache install-runner-cleanup-hook run-runner-exclusive; do
  echo 'exit 0' > "$reg/scripts/$helper.sh"
done
cat > "$reg/pkg/config.sh" << 'STUB'
#!/usr/bin/env bash
printf '%s\n' "$@" > args
echo "$ACTIONS_RUNNER_INPUT_TOKEN" > token-seen
echo "$PATH" > .path
echo '{"agentName": "x", "workFolder": "/tmp/gha-work/x"}' > .runner
STUB
chmod +x "$reg/pkg/config.sh"
tar czf "$reg/runner.tar.gz" -C "$reg/pkg" config.sh
reg_sha=$(sha256sum "$reg/runner.tar.gz" | cut -d ' ' -f 1)
jq -n --arg b "actions-runner-linux-x64-9.9.9.tar.gz $reg_sha
actions-runner-linux-arm64-9.9.9.tar.gz $reg_sha" '{tag_name: "v9.9.9", body: $b}' > "$reg/release.json"
cat > "$reg/bin/curl" << 'STUB'
#!/usr/bin/env bash
case "${@: -1}" in
  https://api.github.com/repos/actions/runner/releases/latest) cat "$REG/release.json" ;;
  https://github.com/actions/runner/releases/download/*) cp "$REG/runner.tar.gz" runner.tar.gz ;;
  *) exit 22 ;;
esac
STUB
cat > "$reg/bin/gh" << 'STUB'
#!/usr/bin/env bash
echo "$*" >> "$REG/gh-calls"
case "$*" in
  *registration-token*) echo minted ;;
  *runner-groups*) echo '{"runner_groups": [{"name": "private-runners", "allows_public_repositories": false}]}' ;;
  *releases/latest*) cat "$REG/release.json" ;;
esac
STUB
chmod +x "$reg/bin/curl" "$reg/bin/gh"
# register <standard input> <env assignments...>: one run on an empty home.
# Prints the output and "rc=<status>".
register() {
  rm -rf "${reg:?}/home"
  mkdir "$reg/home"
  register_again "$@"
}
# register_again <standard input> <env assignments...>: one more run on that home.
register_again() {
  local input=$1 rc=0
  shift
  rm -f "$reg/gh-calls"
  printf '%s' "$input" | env -i PATH="$reg/bin:$PATH" HOME="$reg/home" REG="$reg" ORG=Acme \
    RUNNER_DIR="$reg/home/r" "$@" bash "$reg/scripts/register-self-hosted-runner.sh" 2>&1 || rc=$?
  echo "rc=$rc"
}
from_stdin=(RUNNER_TOKEN_STDIN=1 RUNNER_GROUP_IS_PRIVATE=1)

out=$(register "" RUNNER_NAME=x)
check "register: with gh, the minted token is used" "$(tail -n 1 <<< "$out") $(cat "$reg/home/r/token-seen")" "rc=0 minted"
check "register: with gh, the default labels stay" "$(grep -c -- '--no-default-labels' "$reg/home/r/args")" "0"
check "register: without RUNNER_PATH, config.sh's PATH stays" "$(cat "$reg/home/r/.path")" "$reg/bin:$PATH"

out=$(register $'from-stdin\n' "${from_stdin[@]}" RUNNER_NAME=x)
check "register: a token on standard input is used" "$(tail -n 1 <<< "$out") $(cat "$reg/home/r/token-seen")" "rc=0 from-stdin"
check "register: with a token given, gh is never called" "$([ -e "$reg/gh-calls" ] && cat "$reg/gh-calls" || echo none)" "none"
check "register: the token is not printed" "$(grep -c from-stdin <<< "$out")" "0"
check "register: the token is on no command line" "$(grep -c from-stdin "$reg/home/r/args")" "0"
register "from-stdin" "${from_stdin[@]}" > /dev/null
check "register: a token with no final newline is used" "$(cat "$reg/home/r/token-seen")" "from-stdin"

register $'from-stdin\n' "${from_stdin[@]}" RUNNER_INSTANCES=3 > /dev/null
check "register: every instance gets the one token" "$(cat "$reg/home/r/token-seen" "$reg/home/r-2/token-seen" "$reg/home/r-3/token-seen" | tr '\n' ' ')" "from-stdin from-stdin from-stdin "

out=$(register "" "${from_stdin[@]}")
check "register: an empty standard input is refused" "$(grep -c 'holds no token' <<< "$out") $(tail -n 1 <<< "$out")" "1 rc=1"
out=$(register $'from-stdin\n' RUNNER_TOKEN_STDIN=1)
check "register: an unchecked group is refused" "$(grep -c 'set RUNNER_GROUP_IS_PRIVATE=1' <<< "$out") $(tail -n 1 <<< "$out")" "1 rc=1"
out=$(register $'from-stdin\n' "${from_stdin[@]}" INSTALL_REBOOT_CRON=1)
check "register: a token cannot serve a reboot line" "$(grep -c 'nothing gives the script a token' <<< "$out") $(tail -n 1 <<< "$out")" "1 rc=1"

register $'from-stdin\n' "${from_stdin[@]}" RUNNER_NO_DEFAULT_LABELS=1 RUNNER_LABELS=self-hosted,cluster-submit > /dev/null
check "register: a submit-only runner has only the labels given" "$(grep -A 2 -x -- '--labels' "$reg/home/r/args" | tr '\n' ' ')" "--labels self-hosted,cluster-submit --no-default-labels "
out=$(register $'from-stdin\n' "${from_stdin[@]}" RUNNER_NO_DEFAULT_LABELS=1)
check "register: no default labels and no list is refused" "$(grep -c 'needs RUNNER_LABELS' <<< "$out") $(tail -n 1 <<< "$out")" "1 rc=1"

# A typed token must not show, so this run needs a terminal. The token is sent
# after the prompt, once the script has turned the terminal's echo off.
cat > "$reg/type-token.py" << 'TYPE'
import os
import pty
import sys
import time

pid, terminal = pty.fork()
if pid == 0:
    os.execvp("bash", ["bash", sys.argv[1]])
shown = b""
while b"token: " not in shown:
    shown += os.read(terminal, 1024)
time.sleep(1)
os.write(terminal, b"typed-token\n")
try:
    while chunk := os.read(terminal, 1024):
        shown += chunk
except OSError:  # Linux reports the closed terminal this way.
    pass
os.waitpid(pid, 0)
sys.stdout.buffer.write(shown)
TYPE
rm -rf "${reg:?}/home"
mkdir "$reg/home"
out=$(env -i PATH="$reg/bin:$PATH" HOME="$reg/home" REG="$reg" ORG=Acme RUNNER_DIR="$reg/home/r" "${from_stdin[@]}" \
  timeout 60 python3 "$reg/type-token.py" "$reg/scripts/register-self-hosted-runner.sh")
check "register: a typed token is used" "$(cat "$reg/home/r/token-seen")" "typed-token"
check "register: a typed token is not shown" "$(grep -c typed-token <<< "$out")" "0"

register $'from-stdin\n' "${from_stdin[@]}" RUNNER_INSTANCES=2 > /dev/null
out=$(register_again "" "${from_stdin[@]}" RUNNER_INSTANCES=2)
check "register: configured instances start with no token" "$(grep -c 'already configured' <<< "$out") $(tail -n 1 <<< "$out")" "2 rc=0"
out=$(register_again "" "${from_stdin[@]}" RUNNER_INSTANCES=3)
check "register: an instance to add needs a token" "$(grep -c 'holds no token' <<< "$out") $(tail -n 1 <<< "$out")" "1 rc=1"
out=$(register_again $'second\n' "${from_stdin[@]}" RUNNER_INSTANCES=3)
check "register: only the added instance uses the token" "$(cat "$reg/home/r/token-seen" "$reg/home/r-2/token-seen" "$reg/home/r-3/token-seen" | tr '\n' ' ')$(tail -n 1 <<< "$out")" "from-stdin from-stdin second rc=0"
rm "$reg/home/r-2/.runner" "$reg/home/r-3/.runner"
register_again $'third\n' "${from_stdin[@]}" RUNNER_INSTANCES=3 > /dev/null
check "register: two added instances share the token" "$(cat "$reg/home/r/token-seen" "$reg/home/r-2/token-seen" "$reg/home/r-3/token-seen" | tr '\n' ' ')" "from-stdin third third "

register "" RUNNER_PATH="/opt/a b/bin:/usr/bin" > /dev/null
check "register: RUNNER_PATH is recorded and pinned" "$(cat "$reg/home/r/.path") $(grep '^PATH=' "$reg/home/r/.env")" "/opt/a b/bin:/usr/bin PATH=/opt/a b/bin:/usr/bin"

echo LANG=C.UTF-8 >> "$reg/home/r/.env"
register_again "" > /dev/null
check "register: a rerun without RUNNER_PATH keeps the PATH" "$(cat "$reg/home/r/.path") $(tr '\n' ' ' < "$reg/home/r/.env")" "/opt/a b/bin:/usr/bin PATH=/opt/a b/bin:/usr/bin LANG=C.UTF-8 "
register_again "" RUNNER_PATH=/second/bin > /dev/null
check "register: RUNNER_PATH replaces a configured runner's PATH" "$(cat "$reg/home/r/.path") $(tr '\n' ' ' < "$reg/home/r/.env")" "/second/bin LANG=C.UTF-8 PATH=/second/bin "

# A second run on a configured runner starts it, with no gh and no group check.
again=$(register_again $'from-stdin\n' "${from_stdin[@]}")
check "register: a configured runner is only started" "$(grep -c 'already configured' <<< "$again") $(tail -n 1 <<< "$again")" "1 rc=0"
check "register: starting a configured runner calls no gh either" "$([ -e "$reg/gh-calls" ] && cat "$reg/gh-calls" || echo none)" "none"

# A host with no gh at all: a PATH that holds only the tools the script needs.
mkdir "$reg/no-gh"
# Each is a wrapper that runs the real one with the full PATH, since a tool can
# call others.
ln -s "$BASH" "$reg/no-gh/bash"
for tool in cat curl cut dirname grep head hostname jq mkdir nohup pgrep realpath rm sha256sum tail tar uname; do
  printf '#!%s\nPATH=%q\nexec %s "$@"\n' "$BASH" "$reg/bin:$PATH" "$tool" > "$reg/no-gh/$tool"
  chmod +x "$reg/no-gh/$tool"
done
out=$(register $'from-stdin\n' "${from_stdin[@]}" PATH="$reg/no-gh")
check "register: with a token given, gh need not be installed" "$(tail -n 1 <<< "$out")" "rc=0"
out=$(register "" PATH="$reg/no-gh")
check "register: without a token, a missing gh is named" "$(grep -c 'gh is not installed' <<< "$out") $(tail -n 1 <<< "$out")" "1 rc=1"

# The reboot line repeats the two new settings.
dry RUNNER_NO_DEFAULT_LABELS=1 RUNNER_LABELS=a RUNNER_PATH=/x/bin INSTALL_REBOOT_CRON=1 > /dev/null
check "crontab: the new settings are carried" "$(grep -c 'RUNNER_NO_DEFAULT_LABELS=1 RUNNER_PATH=/x/bin ' "$work/crontab")" "1"

# pin-runner-path.sh copies .path into .env (gha#1341).
pin="$repo_root/scripts/pin-runner-path.sh"
rd="$work/runner"
mkdir "$rd"
echo "/opt/quarto/bin:/usr/bin" > "$rd/.path"
printf 'LANG=C.UTF-8' > "$rd/.env"
RUNNER_DIR="$rd" bash "$pin" > /dev/null
check "pin: PATH line added" "$(grep '^PATH=' "$rd/.env")" "PATH=/opt/quarto/bin:/usr/bin"
check "pin: existing line kept on its own line" "$(head -n 1 "$rd/.env")" "LANG=C.UTF-8"
RUNNER_DIR="$rd" bash "$pin" > /dev/null
check "pin: idempotent" "$(grep -c '^PATH=' "$rd/.env")" "1"
printf 'PATH=/custom\n' > "$rd/.env"
RUNNER_DIR="$rd" bash "$pin" > /dev/null
check "pin: a PATH set by hand is kept" "$(cat "$rd/.env")" "PATH=/custom"
rm "$rd/.env"
RUNNER_DIR="$rd" bash "$pin" > /dev/null
check "pin: .env created when missing" "$(cat "$rd/.env")" "PATH=/opt/quarto/bin:/usr/bin"
# pin_fails <name> <.path contents, or "missing">: the pin must exit non-zero,
# say why, and leave .env alone. A blank PATH= line would unset PATH.
pin_fails() {
  rm -f "$rd/.path" "$rd/.env"
  if [ "$2" != missing ]; then printf '%s' "$2" > "$rd/.path"; fi
  echo "LANG=C.UTF-8" > "$rd/.env"
  local err rc=0
  err=$(RUNNER_DIR="$rd" bash "$pin" 2>&1 > /dev/null) || rc=$?
  check "pin: $1 exits non-zero" "$([ "$rc" -ne 0 ] && echo nonzero || echo zero)" "nonzero"
  check "pin: $1 says why" "$err" "No PATH recorded in $rd/.path."
  check "pin: $1 leaves .env alone" "$(cat "$rd/.env")" "LANG=C.UTF-8"
}
nl=$'\n'
pin_fails "missing .path" missing
pin_fails "blank .path" "$nl"
pin_fails "blank first line" "$nl/usr/bin$nl"

# install-runner-cleanup-hook.sh sets the job-completed hook in .env (gha#1352).
hook_installer="$repo_root/scripts/install-runner-cleanup-hook.sh"
prune="$repo_root/scripts/prune-runner-workdir.sh"
printf 'LANG=C.UTF-8' > "$rd/.env"
RUNNER_DIR="$rd" bash "$hook_installer" > /dev/null
check "hook: line added" "$(grep '^ACTIONS_RUNNER_HOOK_JOB_COMPLETED=' "$rd/.env")" "ACTIONS_RUNNER_HOOK_JOB_COMPLETED=$prune"
check "hook: existing line kept on its own line" "$(head -n 1 "$rd/.env")" "LANG=C.UTF-8"
RUNNER_DIR="$rd" bash "$hook_installer" > /dev/null
check "hook: idempotent" "$(grep -c '^ACTIONS_RUNNER_HOOK_JOB_COMPLETED=' "$rd/.env")" "1"
printf 'ACTIONS_RUNNER_HOOK_JOB_COMPLETED=/custom.sh\n' > "$rd/.env"
RUNNER_DIR="$rd" bash "$hook_installer" > /dev/null
check "hook: a hook set by hand is kept" "$(grep '^ACTIONS_RUNNER_HOOK_JOB_COMPLETED=' "$rd/.env")" "ACTIONS_RUNNER_HOOK_JOB_COMPLETED=/custom.sh"
check "hook: the job-started hook is added" "$(grep '^ACTIONS_RUNNER_HOOK_JOB_STARTED=' "$rd/.env")" "ACTIONS_RUNNER_HOOK_JOB_STARTED=$repo_root/scripts/check-runner-disk.sh"
# A hand-set job-completed hook on a last line with no newline stays intact.
printf 'ACTIONS_RUNNER_HOOK_JOB_COMPLETED=/custom.sh' > "$rd/.env"
RUNNER_DIR="$rd" bash "$hook_installer" > /dev/null
check "hook: the job-started line starts on its own line" "$(grep -c '^ACTIONS_RUNNER_HOOK_JOB_COMPLETED=/custom.sh$' "$rd/.env")" "1"

# prune-runner-workdir.sh, against a stub df whose free space grows by 1 GB for
# each checkout removed: free = STUB_BASE_KB - 1 GB per non-underscore folder.
cat > "$work/bin/df" << 'STUB'
#!/usr/bin/env bash
dir="${@: -1}"
n=$(find "$dir" -mindepth 1 -maxdepth 1 -type d ! -name '_*' | wc -l)
echo "Filesystem 1024-blocks Used Available Capacity Mounted"
echo "stub 0 0 $((STUB_BASE_KB - n * 1048576)) 0% /"
STUB
chmod +x "$work/bin/df"
gb=1048576
# new_work: a work folder with checkouts a (oldest) .. d and the current job's
# checkout cur, plus the runner's own _tool.
new_work() {
  w="$work/gha-work"
  rm -rf "$w"
  mkdir -p "$w/_tool" "$w/cur/cur"
  for r in a b c d; do mkdir -p "$w/$r/$r"; done
  touch -d '3 days ago' "$w/a"; touch -d '2 days ago' "$w/b"
  touch -d '1 day ago' "$w/c"; touch -d '10 days ago' "$w/_tool"
}
# The runner runs a .sh hook as `bash -e -o pipefail`, so the tests do too.
run_prune() {
  env PATH="$work/bin:$PATH" SWEEP_TMP_DIRS="$work/home" GITHUB_WORKSPACE="$w/cur/cur" "$@" bash --noprofile --norc -e -o pipefail "$prune"
}
left() { find "$w" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | sort | tr '\n' ' '; }

new_work
touch -d '10 days ago' "$w/a"
run_prune STUB_BASE_KB=$((100 * gb)) > /dev/null
check "prune: a checkout unused for over a week is removed, nothing else" "$(left)" "_tool b c cur d "

new_work
# 5 checkouts + _tool: free starts at 13 - 5 = 8 GB; removing a and b reaches 10.
run_prune STUB_BASE_KB=$((13 * gb)) > /dev/null
check "prune: low space removes the oldest checkouts until 10 GB are free" "$(left)" "_tool c cur d "

new_work
out=$(run_prune STUB_BASE_KB=$((6 * gb)))
check "prune: the current checkout and _tool survive when space stays low" "$(left)" "_tool cur "
check "prune: still-low space is reported" "$(grep -c 'GB free, under 10 GB' <<< "$out")" "1"

new_work
out=$(env PATH="$work/bin:$PATH" SWEEP_TMP_DIRS="$work/home" GITHUB_WORKSPACE=relative STUB_BASE_KB=$((6 * gb)) bash -e -o pipefail "$prune"; echo "rc=$?")
check "prune: a malformed workspace removes nothing" "$(left)" "_tool a b c cur d "
check "prune: a malformed workspace warns and exits 0" "$(grep -c '^::warning::.*nothing pruned' <<< "$out") $(tail -n 1 <<< "$out")" "1 rc=0"

new_work
touch -d '10 days ago' "$w/cur"
run_prune STUB_BASE_KB=$((100 * gb)) > /dev/null
check "prune: the current checkout is not aged out" "$(left)" "_tool a b c cur d "
# The 7-day boundary: 6.5 days unused is kept, 7.5 days is removed.
new_work
touch -d '156 hours ago' "$w/a"; touch -d '180 hours ago' "$w/b"
run_prune STUB_BASE_KB=$((100 * gb)) > /dev/null
check "prune: the age boundary is 7 days" "$(left)" "_tool a c cur d "

# The toolcache is cleared once, when the recorded work folder differs (gha#1569).
new_work
mkdir -p "$w/_tool/Python/3.13.5"
run_prune STUB_BASE_KB=$((100 * gb)) > /dev/null
check "prune: with no marker the toolcache is kept and the path recorded" "$(ls "$w/_tool/Python") $(cat "$w/_tool/.work-folder")" "3.13.5 $w"
run_prune STUB_BASE_KB=$((100 * gb)) > /dev/null
check "prune: a marker naming this folder keeps the toolcache" "$(ls "$w/_tool/Python")" "3.13.5"
mkdir -p "$w/_tool/node/20.0.0"
echo /var/tmp/gha-work > "$w/_tool/.work-folder"
out=$(run_prune STUB_BASE_KB=$((100 * gb)))
check "prune: a marker naming another folder clears only the Python toolcache" "$(ls -A "$w/_tool" | tr '\n' ' ')$(grep -c 'removed the Python toolcache .*(built for /var/tmp/gha-work)' <<< "$out")" ".work-folder node 1"
check "prune: the cleared toolcache records the new folder" "$(cat "$w/_tool/.work-folder")" "$w"

# A directory that is not a checkout (r-lib/setup-r's R library, R/library)
# is never removed, however old it is or however low space is.
new_work
mkdir -p "$w/R/library"; touch -d '10 days ago' "$w/R"
run_prune STUB_BASE_KB=$((6 * gb)) > /dev/null
check "prune: an old non-checkout directory survives" "$(left)" "R _tool cur "
new_work
mkdir -p "$w/R/library"
run_prune STUB_BASE_KB=$((6 * gb)) > /dev/null
check "prune: a recent non-checkout directory survives low space" "$(left)" "R _tool cur "

# The low-space warning names the folder, filesystem and mount it measured.
new_work
out=$(run_prune STUB_BASE_KB=$((6 * gb)))
check "prune: the warning names the measured folder and mount" "$(grep -c "measured $w on stub mounted on /: [0-9]* GB free" <<< "$out")" "1"
new_work
mkdir -p "$w/_actions/x"
run_prune STUB_BASE_KB=$((6 * gb)) > /dev/null
check "prune: _actions is never removed" "$(left)" "_actions _tool cur "

# A failing df stops pruning with a warning and still exits 0 under -e.
new_work
mv "$work/bin/df" "$work/bin/df.ok"
printf '#!/usr/bin/env bash\nexit 1\n' > "$work/bin/df"
chmod +x "$work/bin/df"
out=$(run_prune STUB_BASE_KB=$((6 * gb)); echo "rc=$?")
mv "$work/bin/df.ok" "$work/bin/df"
check "prune: a failing df removes nothing" "$(left)" "_tool a b c cur d "
check "prune: a failing df warns and exits 0" "$(grep -c 'could not read free space' <<< "$out") $(tail -n 1 <<< "$out")" "1 rc=0"

new_work
out=$(run_prune STUB_BASE_KB=$((100 * gb)) PRUNE_MAX_AGE_DAYS=0)
check "prune: an age of 0 days is refused" "$(left) $(grep -c 'at least 1' <<< "$out")" "_tool a b c cur d  1"

# The mark is what lets a later job of another repository age it correctly.
check "prune: the current checkout is marked as used now" "$(find "$w" -maxdepth 1 -name cur -mmin -5 | wc -l)" "1"

echo "$cases cases, $failures failures"
[[ "$failures" -eq 0 ]]
