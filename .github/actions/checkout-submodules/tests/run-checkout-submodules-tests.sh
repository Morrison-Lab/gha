#!/usr/bin/env bash
# Offline tests for checkout-submodules.sh: build a superproject with two local
# submodules in a temp dir and check which ones the script initializes.
# Nothing is committed; the fixture is generated at run time.
set -uo pipefail

script="$(cd "$(dirname "$0")/.." && pwd)/checkout-submodules.sh"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
fails=0

export GIT_CONFIG_GLOBAL="$tmp/gitconfig"
git config --global protocol.file.allow always
git config --global user.name tester
git config --global user.email tester@example.invalid  # phi-allow
git config --global init.defaultBranch main

for name in pub priv; do
  git init -q "$tmp/$name"
  echo "$name" > "$tmp/$name/f.txt"
  git -C "$tmp/$name" add f.txt
  git -C "$tmp/$name" commit -q -m init
done
git init -q "$tmp/super"
git -C "$tmp/super" submodule add -q "$tmp/pub" pub
git -C "$tmp/super" submodule add -q "$tmp/priv" priv
git -C "$tmp/super" commit -q -m subs

fresh_clone() {
  rm -rf "$tmp/work"
  git clone -q "$tmp/super" "$tmp/work"
}

# run_case NAME PATHS EXPECT_PUB EXPECT_PRIV
run_case() {
  local name=$1 paths=$2 want_pub=$3 want_priv=$4
  fresh_clone
  (cd "$tmp/work" && SUBMODULES_TOKEN='' SUBMODULE_PATHS="$paths" bash "$script" > "$tmp/out.txt" 2>&1)
  local rc=$?
  local got_pub=no got_priv=no
  [ -f "$tmp/work/pub/f.txt" ] && got_pub=yes
  [ -f "$tmp/work/priv/f.txt" ] && got_priv=yes
  if [ "$rc" -ne 0 ] || [ "$got_pub" != "$want_pub" ] || [ "$got_priv" != "$want_priv" ]; then
    echo "::error::$name: rc=$rc pub=$got_pub (want $want_pub) priv=$got_priv (want $want_priv)"
    sed 's/^/    /' "$tmp/out.txt"
    fails=$((fails + 1))
  else
    echo "ok: $name"
  fi
}

run_case "empty paths initialize every submodule" "" yes yes
run_case "one path initializes only that submodule" "pub" yes no
run_case "other path initializes only the other" "priv" no yes
run_case "two paths, extra whitespace" "  pub   priv " yes yes
run_case "two paths on separate lines" $'pub\npriv\n' yes yes

# A named path that is not a submodule must fail, not silently check out nothing.
fresh_clone
if (cd "$tmp/work" && SUBMODULES_TOKEN='' SUBMODULE_PATHS="nonexistent" bash "$script" > /dev/null 2>&1); then
  echo "::error::unknown path was accepted"
  fails=$((fails + 1))
else
  echo "ok: unknown path fails"
fi

# Jobs on one self-hosted runner share the home git config (gha#2415). A lock
# held on it by another job must not stop this one, and the token must not be
# written there.
fresh_clone
cp "$GIT_CONFIG_GLOBAL" "$tmp/home-config"
cp "$tmp/home-config" "$tmp/home-config.before"
touch "$tmp/home-config.lock"
mkdir -p "$tmp/runner-temp"
for token in '' new; do
  : > "$tmp/github-env"
  if (cd "$tmp/work" && GIT_CONFIG_GLOBAL="$tmp/home-config" RUNNER_TEMP="$tmp/runner-temp" \
      GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=gha.earlier GIT_CONFIG_VALUE_0=kept \
      GITHUB_ENV="$tmp/github-env" SUBMODULES_TOKEN="$token" SUBMODULE_PATHS='' \
      bash "$script" > "$tmp/out.txt" 2>&1) \
    && [ -f "$tmp/work/pub/f.txt" ] && cmp -s "$tmp/home-config" "$tmp/home-config.before"; then
    echo "ok: a locked home config is left alone (token: ${token:-none})"
  else
    echo "::error::a locked home config broke the checkout or was changed (token: ${token:-none})"
    sed 's/^/    /' "$tmp/out.txt"
    fails=$((fails + 1))
  fi
done
if grep -q 'x-access-token' "$tmp/out.txt" "$tmp/github-env"; then
  echo "::error::the token was printed or put in the environment file"
  fails=$((fails + 1))
fi

# Later steps read the environment file: they, and git inside a submodule, use
# the token, and an earlier GIT_CONFIG_COUNT entry stays.
rm -f "$tmp/home-config.lock"
mapfile -t later < <(cat "$tmp/github-env")
later=(env GIT_CONFIG_GLOBAL="$tmp/home-config" GIT_CONFIG_KEY_0=gha.earlier GIT_CONFIG_VALUE_0=kept
  "${later[@]}")
want="https://x-access-token:new@github.com/o/r"  # phi-allow
got=$("${later[@]}" git ls-remote --get-url https://github.com/o/r)
nested=$("${later[@]}" git -C "$tmp/work" submodule --quiet foreach 'git ls-remote --get-url https://github.com/o/r' | sort -u)
earlier=$("${later[@]}" git config gha.earlier)
if [ "$got" = "$want" ] && [ "$nested" = "$want" ] && [ "$earlier" = kept ]; then
  echo "ok: later steps and submodules get this job's token"
else
  echo "::error::later steps got url=$got submodule=$nested earlier=$earlier"
  fails=$((fails + 1))
fi
# git must not hand that token to the runner user's credential helper, which
# other jobs share (gha#2019). Other hosts keep their helper.
helper_log="$tmp/helper.log"
git config --file "$tmp/home-config" credential.helper "!cat >> '$helper_log'; :"
for host in github.com example.invalid; do
  printf 'protocol=https\nhost=%s\nusername=x-access-token\npassword=new\n\n' "$host" \
    | "${later[@]}" git credential approve
done
if grep -q 'host=example.invalid' "$helper_log" && ! grep -q 'host=github.com' "$helper_log"; then
  echo "ok: the github.com token does not reach the runner's credential helper"
else
  echo "::error::wrong hosts reached the credential helper:"
  sed 's/^/    /' "$helper_log"
  fails=$((fails + 1))
fi
# actions/checkout sets include.path without --add, twice in one job, and
# fails when the global config already holds more than one.
if "${later[@]}" git config --global include.path "$tmp/creds" \
  && "${later[@]}" git config --global include.path "$tmp/creds2"; then
  echo "ok: a later actions/checkout can set its own include"
else
  echo "::error::a later actions/checkout could not set include.path"
  fails=$((fails + 1))
fi

# git before 2.31 ignores GIT_CONFIG_COUNT, so there the rewrite stays global.
mkdir -p "$tmp/old-git"
real_git=$(command -v git)
printf '#!/usr/bin/env bash\nunset GIT_CONFIG_COUNT\nexec "%s" "$@"\n' "$real_git" > "$tmp/old-git/git"
chmod +x "$tmp/old-git/git"
fresh_clone
cp "$tmp/home-config.before" "$tmp/old-config"
(cd "$tmp/work" && PATH="$tmp/old-git:$PATH" GIT_CONFIG_GLOBAL="$tmp/old-config" RUNNER_TEMP="$tmp/runner-temp" \
  SUBMODULES_TOKEN=new SUBMODULE_PATHS='' bash "$script" > "$tmp/out.txt" 2>&1)
if [ "$(GIT_CONFIG_GLOBAL="$tmp/old-config" git ls-remote --get-url https://github.com/o/r)" = "$want" ]; then
  echo "ok: an old git still gets the token"
else
  echo "::error::an old git got no token"
  sed 's/^/    /' "$tmp/out.txt"
  fails=$((fails + 1))
fi

# A checkout owned by another user, as in a container job, where the workspace
# belongs to the runner's user but git runs as root (gha#2345). Only root can
# hand the clone to another user, so the selftest runs this file under sudo.
if [ "$(id -u)" -eq 0 ]; then
  fresh_clone
  chown -R 12345:12345 "$tmp/work"
  # GIT_CONFIG_NOSYSTEM: hosted runners set safe.directory=* in
  # /etc/gitconfig, which would let this case pass without the fix.
  if (cd "$tmp/work" && GIT_CONFIG_NOSYSTEM=1 SUBMODULES_TOKEN='' SUBMODULE_PATHS='' bash "$script" > "$tmp/out.txt" 2>&1) \
    && [ -f "$tmp/work/pub/f.txt" ]; then
    echo "ok: checkout owned by another user"
  else
    echo "::error::checkout owned by another user failed"
    sed 's/^/    /' "$tmp/out.txt"
    fails=$((fails + 1))
  fi
else
  echo "skip: checkout owned by another user (needs root)"
fi

if [ "$fails" -ne 0 ]; then
  echo "::error::$fails case(s) failed"
  exit 1
fi
echo "all cases passed"
