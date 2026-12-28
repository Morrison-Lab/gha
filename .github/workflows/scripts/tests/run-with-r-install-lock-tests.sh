#!/usr/bin/env bash
# Tests for scripts/with-r-install-lock.sh (gha#1311, gha#1409, gha#2807, gha#1424):
# stale 00LOCK* are removed, fresh ones and those of a running install kept,
# concurrent runs never overlap, a library of the job's own needs no lock,
# and the remains of a package replaced while in use do not block an install.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
script="$root/scripts/with-r-install-lock.sh"
tmp="$(mktemp -d)"
install=""
trap 'if [ -n "$install" ]; then kill "$install"; fi; rm -rf "$tmp"' EXIT

export R_INSTALL_LOCK_FILE="$tmp/lock"
export R_INSTALL_LIB_DIRS="$tmp/lib"
unset R_LIBS R_LIBS_USER RUNNER_TEMP
mkdir -p "$tmp/lib/00LOCK-old" "$tmp/lib/00LOCK-new" "$tmp/lib/keep"
touch -d '2 hours ago' "$tmp/lib/00LOCK-old"

bash "$script" true
[ ! -e "$tmp/lib/00LOCK-old" ] || { echo "FAIL: stale lock kept"; exit 1; }
[ -d "$tmp/lib/00LOCK-new" ] || { echo "FAIL: fresh lock removed"; exit 1; }
[ -d "$tmp/lib/keep" ] || { echo "FAIL: unrelated directory removed"; exit 1; }

# A stale-looking lock stays while an R CMD INSTALL runs outside the script, and
# goes once that install ends. The stand-in has the command line of a real one.
mkdir -p "$tmp/R/exec" "$tmp/lib/00LOCK-slow"
touch -d '2 hours ago' "$tmp/lib/00LOCK-slow"
cp "$(command -v bash)" "$tmp/R/exec/R"
mkfifo "$tmp/never"
"$tmp/R/exec/R" -c 'read -r _ <>"$1"' R "$tmp/never" --no-restore --no-echo --args nextArg. &
install=$!
until pgrep -f "^$tmp/R/exec/R " >/dev/null; do sleep 0.1; done
bash "$script" true
[ -d "$tmp/lib/00LOCK-slow" ] || { echo "FAIL: the lock of a running install was removed"; exit 1; }
kill "$install"
wait "$install" || true
install=""
bash "$script" true
[ ! -e "$tmp/lib/00LOCK-slow" ] || { echo "FAIL: stale lock kept after the install ended"; exit 1; }

# The command's exit status passes through.
if bash "$script" false; then echo "FAIL: exit status lost"; exit 1; fi

# The remains of a package deleted while in use (only .nfs* files) are moved
# away before the command runs. Other folders stay, whatever they hold.
lib="$tmp/lib"
mkdir -p "$lib/gone/libs" "$lib/used/libs" "$lib/mixed"
touch "$lib/gone/libs/.nfs01" "$lib/used/DESCRIPTION" "$lib/used/libs/.nfs02" "$lib/mixed/.nfs03" "$lib/mixed/notes.txt"
bash "$script" bash -c "ls '$lib' >'$tmp/seen'"
if grep -qx gone "$tmp/seen"; then echo "FAIL: remains not moved before the command"; exit 1; fi
[ -n "$(find "$lib/_gha-removed" -name .nfs01)" ] || { echo "FAIL: the file in use was deleted"; exit 1; }
[ -e "$lib/used/libs/.nfs02" ] || { echo "FAIL: an installed package was moved"; exit 1; }
[ -e "$lib/mixed/notes.txt" ] || { echo "FAIL: a folder with other files was moved"; exit 1; }
[ -d "$lib/keep" ] || { echo "FAIL: an empty folder was moved"; exit 1; }

# Once the process that held the file ends, the next run clears the folder.
find "$lib/_gha-removed" -name .nfs01 -delete
bash "$script" true
[ -z "$(ls "$lib/_gha-removed")" ] || { echo "FAIL: empty remains kept"; exit 1; }

# An install that fails because it left such remains runs once more.
cat >"$tmp/install" <<'EOF'
#!/usr/bin/env bash
# Deletes the old package, leaving a file in use, then renames the new one in.
echo run >>"$2"
if [ -e "$1/pkg/DESCRIPTION" ]; then rm "$1/pkg/DESCRIPTION"; touch "$1/pkg/libs/.nfs04"; fi
mkdir -p "$1/_new"
touch "$1/_new/DESCRIPTION"
mv -T "$1/_new" "$1/pkg"
EOF
mkdir -p "$lib/pkg/libs"
touch "$lib/pkg/DESCRIPTION"
bash "$script" bash "$tmp/install" "$lib" "$tmp/runs" >"$tmp/output" || { echo "FAIL: install not run again"; exit 1; }
[ "$(wc -l <"$tmp/runs")" -eq 2 ] || { echo "FAIL: expected two runs"; exit 1; }
grep -q 'libs/.nfs04' "$tmp/output" || { echo "FAIL: the folder left behind was not listed"; exit 1; }
[ -e "$lib/pkg/DESCRIPTION" ] || { echo "FAIL: new package not installed"; exit 1; }

# A script on standard input cannot run twice, so its failure is reported.
mkdir -p "$lib/pkg/libs"
if bash "$script" bash -s - "$lib" "$tmp/runs2" <"$tmp/install"; then
  echo "FAIL: a script on standard input was run again"; exit 1
fi
[ "$(wc -l <"$tmp/runs2")" -eq 1 ] || { echo "FAIL: expected one run"; exit 1; }

# A failure that leaves no remains is not tried again.
: >"$tmp/plain"
if bash "$script" bash -c "echo run >>'$tmp/plain'; exit 3"; then echo "FAIL: failure hidden"; exit 1; fi
[ "$(wc -l <"$tmp/plain")" -eq 1 ] || { echo "FAIL: plain failure run again"; exit 1; }

# Concurrent runs are serialized: no two critical sections overlap.
log="$tmp/log"
: >"$log"
for i in 1 2 3 4; do
  bash "$script" bash -c "echo start >>'$log'; sleep 0.3; echo end >>'$log'" &
done
wait
expected=$(printf 'start\nend\n%.0s' 1 2 3 4)
[ "$(cat "$log")" = "$expected" ] || { echo "FAIL: runs overlapped"; cat "$log"; exit 1; }

# A wait past the timeout fails instead of hanging.
exec 8>"$R_INSTALL_LOCK_FILE"
flock 8
if R_INSTALL_LOCK_TIMEOUT=1 bash "$script" true; then echo "FAIL: no timeout"; exit 1; fi

# While another process holds the lock, a job whose library is its own runs at
# once, and any other library waits.
mkdir -p "$tmp/temp/Library" "$tmp/temp"'\Library' "$tmp/temp-shared"
own() { env RUNNER_TEMP="$tmp/temp" R_INSTALL_LOCK_TIMEOUT=1 "$@" bash "$script" true; }
for library in "$tmp/temp/Library" "$tmp/temp"'\Library'; do
  own R_LIBS_USER="$library" || { echo "FAIL: waited for the lock with $library"; exit 1; }
done
for shared in "R_LIBS_USER=$tmp/lib" "R_LIBS_USER=$tmp/temp-shared" "R_LIBS_USER=$tmp/temp/missing" "R_LIBS_USER="; do
  if own "$shared"; then echo "FAIL: no wait with $shared"; exit 1; fi
done
if own R_LIBS="$tmp/lib" R_LIBS_USER="$tmp/temp/Library"; then echo "FAIL: no wait with R_LIBS set"; exit 1; fi
echo "with-r-install-lock tests passed"
