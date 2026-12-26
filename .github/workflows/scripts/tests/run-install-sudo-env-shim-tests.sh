#!/usr/bin/env bash
# Offline tests for scripts/install-sudo-env-shim.sh (gha#2357).
# A stub `sudo` stands in for sudo-rs: it ignores -E and resets the environment.
set -uo pipefail

repo=$(cd "$(dirname "$0")/../../../.." && pwd)
script="$repo/scripts/install-sudo-env-shim.sh"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
fails=0

check() { # name, expected, actual
  if [ "$2" = "$3" ]; then
    echo "ok   - $1"
  else
    echo "::error::FAIL - $1: expected [$2], got [$3]"
    fails=$((fails + 1))
  fi
}

make_stub() { # dir, version text
  mkdir -p "$1"
  cat > "$1/sudo" <<STUB
#!/usr/bin/env bash
if [ "\${1:-}" = "--version" ]; then echo "$2"; exit 0; fi
while [ \$# -gt 0 ]; do
  case "\$1" in
    -E | --preserve-env=*) shift ;;
    -u) shift 2 ;;
    *) break ;;
  esac
done
exec env -i PATH="\$PATH" "\$@"
STUB
  chmod +x "$1/sudo"
}

probe='echo "[${R_LIB_FOR_PAK-unset}]"'
export R_LIB_FOR_PAK="/opt/lib with space"
export RUNNER_TEMP="$work/tmp"
export GITHUB_PATH="$work/ghpath"
export SUDO_SHIM_DIR="$work/shim"
mkdir -p "$RUNNER_TEMP"
: > "$GITHUB_PATH"

make_stub "$work/rs" "sudo-rs 0.2.0"
export PATH="$work/rs:$PATH"
check "before shim, -E loses the variable" "[unset]" \
  "$(sudo -E --preserve-env=PATH env sh -c "$probe")"

bash "$script" > /dev/null
export PATH="$work/shim:$PATH"
check "shim directory is appended to GITHUB_PATH" "$work/shim" "$(cat "$GITHUB_PATH")"
check "after shim, the pak call shape keeps the variable" "[/opt/lib with space]" \
  "$(sudo -E --preserve-env=PATH env sh -c "$probe")"
# A value that ends in part of a UTF-8 character must not cost the next variable,
# as it does with a plain `read -d ''` in a UTF-8 locale (gha#2928).
count_kept() { # <first value> <second value>: how many variables reach the command
  Y_VALUE="$1" Z_VALUE="$2" LC_ALL=C.UTF-8 sudo -E env -0 | tr -dc '\0' | wc -c
}
check "after shim, a value that is not UTF-8 costs no other variable" \
  "$(count_kept y z)" "$(count_kept $'y\xe9' $'z\xe9')"
check "a call without -E passes through" "[unset]" \
  "$(sudo env sh -c "$probe")"
check "a -E that belongs to the command is kept" "a.b" \
  "$(printf 'a.b\nxyz\n' | sudo -E grep -E 'a.b')"
check "another option goes to the real sudo unchanged" "[unset]" \
  "$(sudo -E -u root env sh -c "$probe")"

bash "$script" > /dev/null
check "a second run does not make the shim call itself" "[/opt/lib with space]" \
  "$(timeout 20 sudo -E env sh -c "$probe")"
check "the second run left the real sudo in the shim" "1" \
  "$(grep -c "real_sudo=\"$work/rs/sudo\"" "$work/shim/sudo")"

rm -rf "$work/shim"
: > "$GITHUB_PATH"
make_stub "$work/classic" "Sudo version 1.9.16"
PATH="$work/classic:$(printf '%s' "$PATH" | sed "s#$work/rs:##; s#$work/shim:##")" \
  bash "$script" > /dev/null
check "classic sudo gets no shim" "absent" \
  "$([ -e "$work/shim/sudo" ] && echo present || echo absent)"

if [ "$fails" -gt 0 ]; then
  echo "::error::$fails case(s) failed"
  exit 1
fi
echo "All cases passed."
