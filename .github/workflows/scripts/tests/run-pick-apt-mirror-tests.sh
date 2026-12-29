#!/usr/bin/env bash
# Tests for scripts/pick-apt-mirror.sh (gha#2626), with a stand-in curl and sudo.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
script="$root/scripts/pick-apt-mirror.sh"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
list="$tmp/mirrors.txt"
mkdir "$tmp/bin"

fail() { echo "FAIL: $*"; exit 1; }

# The stand-in curl looks its URL's host up in AZURE and ARCHIVE, each
# "<status> <speed>", notes the URL, and fails as the real one does when it
# runs out of time.
cat > "$tmp/bin/curl" <<'EOF'
#!/usr/bin/env bash
url="${*: -1}"
echo "$url" >> "$CALLS"
case "$url" in
  http://azure.*) printf '%s' "$AZURE" ;;
  https://archive.*) printf '%s' "$ARCHIVE" ;;
  *) printf '000 0' ;;
esac
exit 28
EOF
cat > "$tmp/bin/sudo" <<'EOF'
#!/usr/bin/env bash
[ "$SUDO" = "yes" ] || exit 1
shift
exec "$@"
EOF
chmod +x "$tmp/bin/curl" "$tmp/bin/sudo"

write_list() {
  printf 'http://azure.archive.ubuntu.com/ubuntu/\tpriority:1\nhttps://archive.ubuntu.com/ubuntu/\tpriority:2\nhttps://security.ubuntu.com/ubuntu/\tpriority:3\n' > "$list"
}

run() { # run <azure answer> <archive answer> [<sudo: yes or no>]
  : > "$tmp/calls"
  env PATH="$tmp/bin:$PATH" CALLS="$tmp/calls" AZURE="$1" ARCHIVE="$2" SUDO="${3:-yes}" \
    RUNNER_ENVIRONMENT="${RUNNER-github-hosted}" \
    APT_MIRROR_LIST="$list" APT_MIRROR_PROBE="${PROBE-dists/x/Packages.xz}" bash "$script" \
    || fail "exit status $? for: $*"
}

kept() { # kept <what>
  cp "$list" "$tmp/now"
  write_list
  cmp -s "$list" "$tmp/now" || fail "$1: the list changed: $(cat "$tmp/now")"
}

swapped=$'https://archive.ubuntu.com/ubuntu/\tpriority:1\nhttp://azure.archive.ubuntu.com/ubuntu/\tpriority:2\nhttps://security.ubuntu.com/ubuntu/\tpriority:3'

# A fast first mirror is the only one asked, and the list stays.
write_list
run '200 9000000' '200 90000000' > /dev/null
kept "fast first mirror"
[ "$(cat "$tmp/calls")" = 'http://azure.archive.ubuntu.com/ubuntu/dists/x/Packages.xz' ] \
  || fail "asked: $(cat "$tmp/calls")"

# A slow first mirror gives way to a fast one. The security mirror isn't asked.
write_list
run '200 53200.7' '200 9000000' > "$tmp/out"
[ "$(cat "$list")" = "$swapped" ] || fail "slow first mirror: $(cat "$list")"
grep -q '^http://azure.archive.ubuntu.com/ubuntu/: 53 kB/s$' "$tmp/out" || fail "report: $(cat "$tmp/out")"
if grep -q security "$tmp/calls"; then fail "the security mirror was asked"; fi

# A first mirror far below a runner's usual speed is compared too, though it is
# not at a standstill (gha#3192: 596 and 1280 kB/s came before 12-minute installs).
for sluggish in '200 596000' '200 1280000'; do
  write_list
  run "$sluggish" '200 60000000' > /dev/null
  [ "$(cat "$list")" = "$swapped" ] || fail "sluggish first mirror ($sluggish): $(cat "$list")"
done

# One that doesn't answer at all does too, or answers with an error page.
for dead in '000 0' '404 9000000' '' '200 fast'; do
  write_list
  run "$dead" '200 800000' > /dev/null
  [ "$(cat "$list")" = "$swapped" ] || fail "dead first mirror ($dead): $(cat "$list")"
done

# With both slow, the faster one goes first.
write_list
run '200 50000' '200 60000' > /dev/null
[ "$(cat "$list")" = "$swapped" ] || fail "both slow: $(cat "$list")"
write_list
run '200 60000' '200 50000' > /dev/null
kept "both slow, first is faster"

# Nothing answers, sudo asks for a password, the runner is self-hosted, or there
# is no list.
write_list
run '000 0' '000 0' > /dev/null
kept "no answer"
run '200 1000' '200 9000000' no > /dev/null
kept "no sudo"
RUNNER=self-hosted run '200 1000' '200 9000000' > /dev/null
kept "self-hosted runner"
rm "$list"
run '200 1000' '200 9000000' > "$tmp/out"
if [ -e "$list" ]; then fail "a list was created"; fi
grep -q '^No apt mirror list' "$tmp/out" || fail "missing list: $(cat "$tmp/out")"

# A list with one mirror leaves nothing to choose.
printf 'http://azure.archive.ubuntu.com/ubuntu/\tpriority:1\n' > "$list"
run '200 1000' '200 9000000' > /dev/null
[ ! -s "$tmp/calls" ] || fail "one mirror was tested"

# By default the probe is this release's package index.
write_list
if [ -r /etc/os-release ] && command -v dpkg > /dev/null; then
  PROBE='' run '200 9000000' '000 0' > /dev/null
  grep -Eq '/dists/[a-z]+/main/binary-[a-z0-9]+/Packages\.xz$' "$tmp/calls" || fail "probe: $(cat "$tmp/calls")"
fi

echo "All pick-apt-mirror tests passed."
