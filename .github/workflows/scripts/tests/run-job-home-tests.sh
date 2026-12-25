#!/usr/bin/env bash
# Offline tests for run-claude-review-attempt/make-job-home.sh (gha#2824).
#
# The script gives the review session a home whose git config files are this
# job's own copies, so another job's write to the shared ~/.gitconfig during
# the review no longer sets off claude-code-action's restore warning. These
# checks pin that:
#   1. off a self-hosted runner it prints the real home and builds nothing;
#   2. on one, every other entry of the home (dotfiles too) is a link to the
#      real entry, so tools and libraries resolve as before;
#   3. ~/.gitconfig and ~/.config/git are copies, and a write to the shared
#      ~/.gitconfig after the copy does not reach the job's copy;
#   4. other ~/.config entries stay links;
#   5. with XDG_CONFIG_HOME set, ~/.config stays a link, with a log line;
#   6. when RUNNER_TEMP is missing it falls back to the real home;
#   7. it writes the chosen path to GITHUB_OUTPUT as `path=`;
#   8. files that ~/.gitconfig includes from the home (relative or ~/) are
#      copies too, even under a linked directory, and git reads no shared file;
#      an absolute include into the home stays a link, logged once, and the
#      checkout's own .git/config is not logged;
#   9. a home with no git config, and one whose .config is a link, work;
#  10. action.yml hands the path to the claude-code-action step as HOME, and
#      the pinned Claude Code path from the claude-bin step to the home step;
#  11. a failed copy of ~/.gitconfig or of an included file falls back to the
#      real home;
#  12. when git cannot list the includes, it logs that and keeps the job home;
#  13. with no pinned Claude Code binary it keeps the real home and builds
#      nothing;
#  14. an include whose path has a .. is left alone, with a log line.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../../../.." && pwd)"
script="$root/.github/actions/run-claude-review-attempt/make-job-home.sh"
failures=0
ran=0
fail() { echo "::error::$1"; failures=$((failures + 1)); }
check() {
  ran=$((ran + 1))
  if ! eval "$1"; then fail "$2"; fi
}

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
# The action passes the pinned Claude Code path; every case but 13 has one.
export CLAUDE_BIN_PATH=/usr/bin/true

make_home() {
  local home=$1
  mkdir -p "$home/.config/git" "$home/.config/gh" "$home/.local/bin" "$home/.claude" "$home/R"
  printf '[user]\n\tname = shared\n' > "$home/.gitconfig"
  printf '[core]\n\tautocrlf = false\n' > "$home/.config/git/config"
  printf 'x\n' > "$home/.claude.json"
}

# 1. Not self-hosted: the real home, nothing built.
home="$tmp/hosted-home"
make_home "$home"
mkdir -p "$tmp/hosted-temp"
out=$(HOME="$home" RUNNER_ENVIRONMENT=github-hosted RUNNER_TEMP="$tmp/hosted-temp" GITHUB_OUTPUT="$tmp/hosted-output" bash "$script")
check '[ "$out" = "$home" ]' "hosted runner: expected the real home, got $out"
check '[ -z "$(ls -A "$tmp/hosted-temp")" ]' "hosted runner: built something in RUNNER_TEMP"
check 'grep -qx "path=$home" "$tmp/hosted-output"' "hosted runner: GITHUB_OUTPUT lacks path=$home"

# 2-4, 7. Self-hosted.
home="$tmp/shared-home"
make_home "$home"
mkdir -p "$tmp/temp"
out=$(env -u XDG_CONFIG_HOME HOME="$home" RUNNER_ENVIRONMENT=self-hosted RUNNER_TEMP="$tmp/temp" GITHUB_OUTPUT="$tmp/output" bash "$script")
check '[ "$out" != "$home" ] && [[ "$out" == "$tmp/temp/"* ]] && [ -d "$out" ]' "self-hosted: expected a new home in RUNNER_TEMP, got $out"
check 'grep -qx "path=$out" "$tmp/output"' "self-hosted: GITHUB_OUTPUT lacks path=$out"
for name in .local .claude .claude.json R; do
  check '[ -L "$out/$name" ] && [ "$(readlink "$out/$name")" = "$home/$name" ]' "self-hosted: $name is not a link to the real entry"
done
check '[ -f "$out/.gitconfig" ] && [ ! -L "$out/.gitconfig" ]' "self-hosted: .gitconfig is not a copy"
check 'cmp -s "$out/.gitconfig" "$home/.gitconfig"' "self-hosted: .gitconfig copy differs"
check '[ -d "$out/.config" ] && [ ! -L "$out/.config" ]' "self-hosted: .config is not a directory of its own"
check '[ -f "$out/.config/git/config" ] && [ ! -L "$out/.config/git" ]' "self-hosted: .config/git is not a copy"
check '[ -L "$out/.config/gh" ]' "self-hosted: .config/gh is not a link"
printf '[safe]\n\tdirectory = /elsewhere\n' >> "$home/.gitconfig"
check '! grep -q elsewhere "$out/.gitconfig"' "self-hosted: a later shared write reached the job copy"
check '[ "$(HOME="$out" git config --global user.name)" = shared ]' "self-hosted: git does not read the copied .gitconfig"

# 5. XDG_CONFIG_HOME set: ~/.config is only linked, with a log line.
mkdir -p "$tmp/temp-xdg"
out=$(env -u GIT_CONFIG_GLOBAL HOME="$home" XDG_CONFIG_HOME="$tmp/xdg" RUNNER_ENVIRONMENT=self-hosted RUNNER_TEMP="$tmp/temp-xdg" bash "$script" 2> "$tmp/xdg-stderr")
check '[ -L "$out/.config" ]' "XDG_CONFIG_HOME set: .config should stay a link"
check 'grep -q "XDG_CONFIG_HOME is set" "$tmp/xdg-stderr"' "XDG_CONFIG_HOME set: no log line"

# 5b. GIT_CONFIG_GLOBAL set: the file it names stays shared, with a log line.
mkdir -p "$tmp/temp-global"
out=$(env -u XDG_CONFIG_HOME HOME="$home" GIT_CONFIG_GLOBAL="$home/.gitconfig" RUNNER_ENVIRONMENT=self-hosted RUNNER_TEMP="$tmp/temp-global" bash "$script" 2> "$tmp/global-stderr")
check 'grep -q "GIT_CONFIG_GLOBAL is set" "$tmp/global-stderr"' "GIT_CONFIG_GLOBAL set: no log line"

# 5c. A home whose ~/.config is a relative link: the job's .config holds
#     absolute links into the real directory, so none dangles.
home="$tmp/relative-home"
make_home "$home"
mv "$home/.config" "$home/dotconfig"
ln -s dotconfig "$home/.config"
mkdir -p "$tmp/temp-relative"
out=$(env -u XDG_CONFIG_HOME -u GIT_CONFIG_GLOBAL HOME="$home" RUNNER_ENVIRONMENT=self-hosted RUNNER_TEMP="$tmp/temp-relative" bash "$script")
check '[ -e "$out/.config/gh" ] && [ -L "$out/.config/gh" ]' "relative ~/.config: .config/gh dangles or is not a link"
check '[ -f "$out/.config/git/config" ] && [ ! -L "$out/.config/git" ]' "relative ~/.config: .config/git is not a copy"

# 8. An include in ~/.gitconfig, relative and ~/, is copied too, even when it
#    sits under a linked directory.
home="$tmp/include-home"
make_home "$home"
mkdir -p "$home/dots"
printf '[include]\n\tpath = .gitconfig.local\n\tpath = ~/dots/extra\n' >> "$home/.gitconfig"
printf '[user]\n\temail = local@example.invalid\n' > "$home/.gitconfig.local"  # phi-allow
printf '[core]\n\tpager = less\n' > "$home/dots/extra"
printf 'keep\n' > "$home/dots/other"
mkdir -p "$tmp/temp-include"
out=$(env -u XDG_CONFIG_HOME -u GIT_CONFIG_GLOBAL HOME="$home" RUNNER_ENVIRONMENT=self-hosted RUNNER_TEMP="$tmp/temp-include" bash "$script")
check '[ -f "$out/.gitconfig.local" ] && [ ! -L "$out/.gitconfig.local" ]' "include: relative include is not a copy"
check '[ -d "$out/dots" ] && [ ! -L "$out/dots" ] && [ -f "$out/dots/extra" ] && [ ! -L "$out/dots/extra" ]' "include: ~/ include under a linked directory is not a copy"
check '[ -L "$out/dots/other" ]' "include: a sibling of the included file should stay a link"
check '[ "$(cd "$tmp" && HOME="$out" git config --global --includes core.pager)" = less ]' "include: git does not read the copied include"
shared=$(cd "$tmp" && HOME="$out" git config --list --includes --show-origin --name-only -z | tr "\0" "\n" | sed -n "s/^file://p" | while IFS= read -r f; do case "$(readlink -f "$f")" in "$home"/*) echo "$f";; esac; done)
check '[ -z "$shared" ]' "include: git still reads shared files: $shared"

# 8b. An absolute include into the real home stays a link, with one log line.
#     The checkout's own .git/config, printed as a relative origin, gets none,
#     even when the checkout sits inside the real home.
home="$tmp/abs-home"
make_home "$home"
printf '[core]\n\teditor = vi\n\tpager = less\n' > "$home/abs-inc"
printf '[include]\n\tpath = %s/abs-inc\n' "$home" >> "$home/.gitconfig"
git init -q "$home/work/repo"
git -C "$home/work/repo" config core.filemode false
git -C "$home/work/repo" config core.bare false
mkdir -p "$tmp/temp-abs"
out=$(cd "$home/work/repo" && env -u XDG_CONFIG_HOME -u GIT_CONFIG_GLOBAL HOME="$home" RUNNER_ENVIRONMENT=self-hosted RUNNER_TEMP="$tmp/temp-abs" bash "$script" 2> "$tmp/abs-stderr")
check '[ -L "$out/abs-inc" ]' "absolute include: abs-inc should stay a link"
check '[ "$(grep -c "abs-inc is in the shared home" "$tmp/abs-stderr")" = 1 ]' "absolute include: expected one log line, got: $(cat "$tmp/abs-stderr")"
check '! grep -q "\.git/config" "$tmp/abs-stderr"' "absolute include: the checkout's .git/config was logged as shared"

# 9. A home with no .gitconfig and no .config, and one whose .config is a link.
home="$tmp/bare-home"
mkdir -p "$home/.local" "$tmp/temp-bare"
out=$(env -u XDG_CONFIG_HOME HOME="$home" RUNNER_ENVIRONMENT=self-hosted RUNNER_TEMP="$tmp/temp-bare" bash "$script")
check '[ "$out" != "$home" ] && [ -L "$out/.local" ] && [ ! -e "$out/.gitconfig" ] && [ ! -e "$out/.config" ]' "bare home: unexpected layout in $out"
home="$tmp/linked-config-home"
make_home "$tmp/dotfiles"
mkdir -p "$home"
ln -s "$tmp/dotfiles/.config" "$home/.config"
mkdir -p "$tmp/temp-linked"
out=$(env -u XDG_CONFIG_HOME HOME="$home" RUNNER_ENVIRONMENT=self-hosted RUNNER_TEMP="$tmp/temp-linked" bash "$script")
check '[ -d "$out/.config" ] && [ ! -L "$out/.config" ] && [ -f "$out/.config/git/config" ] && [ ! -L "$out/.config/git" ] && [ -L "$out/.config/gh" ]' "linked .config: git config is not this job's own"

# 10. The action passes the path to the claude-code-action step as HOME.
action="$root/.github/actions/run-claude-review-attempt/action.yml"
wired=$(python3 - "$action" << 'PY'
import sys, yaml
steps = yaml.safe_load(open(sys.argv[1]))["runs"]["steps"]
ids = [s.get("id") for s in steps]
run = next(s for s in steps if str(s.get("uses", "")).startswith("anthropics/claude-code-action@"))
ok = "home" in ids and ids.index("home") < steps.index(run) and (run.get("env") or {}).get("HOME") == "${{ steps.home.outputs.path }}"
print("yes" if ok else "no")
PY
)
check '[ "$wired" = yes ]' "action.yml: the claude-code-action step does not take HOME from steps.home.outputs.path"
# The home step gets the pinned binary's path from the claude-bin step, which
# runs before it. Without it the script would always keep the real home.
bin_wired=$(python3 - "$action" << 'PY'
import sys, yaml
steps = yaml.safe_load(open(sys.argv[1]))["runs"]["steps"]
ids = [s.get("id") for s in steps]
home = steps[ids.index("home")] if "home" in ids else {}
ok = "claude-bin" in ids and ids.index("claude-bin") < ids.index("home") and (home.get("env") or {}).get("CLAUDE_BIN_PATH") == "${{ steps.claude-bin.outputs.path }}"
print("yes" if ok else "no")
PY
)
check '[ "$bin_wired" = yes ]' "action.yml: the home step does not take CLAUDE_BIN_PATH from an earlier claude-bin step"

# 11. A failed copy falls back to the real home: ~/.gitconfig, and an
#     included file. A cp shim fails only on the named path.
real_cp=$(command -v cp)
real_git=$(command -v git)
mkdir -p "$tmp/shim"
cat > "$tmp/shim/cp" << SHIM
#!/usr/bin/env bash
[ -n "\${FAIL_CP_MATCH:-}" ] && for a in "\$@"; do case "\$a" in *"\$FAIL_CP_MATCH") exit 1 ;; esac; done
exec "$real_cp" "\$@"
SHIM
cat > "$tmp/shim/git" << SHIM
#!/usr/bin/env bash
for a in "\$@"; do [ "\$a" = --show-origin ] && [ -n "\${FAIL_GIT_LIST:-}" ] && exit 1; done
exec "$real_git" "\$@"
SHIM
chmod +x "$tmp/shim/cp" "$tmp/shim/git"
home="$tmp/failcp-home"
make_home "$home"
printf 'x\n' > "$home/dotgit"
rm "$home/.gitconfig"
ln -s dotgit "$home/.gitconfig"
mkdir -p "$tmp/temp-failcp"
out=$(env -u XDG_CONFIG_HOME -u GIT_CONFIG_GLOBAL PATH="$tmp/shim:$PATH" FAIL_CP_MATCH=dotgit HOME="$home" RUNNER_ENVIRONMENT=self-hosted RUNNER_TEMP="$tmp/temp-failcp" bash "$script" 2> /dev/null)
check '[ "$out" = "$home" ]' "failed .gitconfig copy: expected the real home, got $out"
home="$tmp/failinc-home"
make_home "$home"
mkdir -p "$home/incdir"
printf '[core]\n\tpager = less\n' > "$home/incdir/inc-target"
printf '[include]\n\tpath = ~/inc-link\n' >> "$home/.gitconfig"
ln -s incdir/inc-target "$home/inc-link"
mkdir -p "$tmp/temp-failinc"
out=$(cd "$tmp" && env -u XDG_CONFIG_HOME -u GIT_CONFIG_GLOBAL PATH="$tmp/shim:$PATH" FAIL_CP_MATCH=inc-target HOME="$home" RUNNER_ENVIRONMENT=self-hosted RUNNER_TEMP="$tmp/temp-failinc" bash "$script" 2> /dev/null)
check '[ "$out" = "$home" ]' "failed include copy: expected the real home, got $out"

# 12. When git cannot list the includes, a log line says they stay shared,
#     and the job home is still used.
mkdir -p "$tmp/temp-faillist"
out=$(cd "$tmp" && env -u XDG_CONFIG_HOME -u GIT_CONFIG_GLOBAL PATH="$tmp/shim:$PATH" FAIL_GIT_LIST=1 HOME="$home" RUNNER_ENVIRONMENT=self-hosted RUNNER_TEMP="$tmp/temp-faillist" bash "$script" 2> "$tmp/faillist-stderr")
check '[[ "$out" == "$tmp/temp-faillist/"* ]]' "failed include listing: expected the job home, got $out"
check 'grep -q "could not list the files" "$tmp/faillist-stderr"' "failed include listing: no log line"

# 6. No RUNNER_TEMP: the real home.
out=$(HOME="$home" RUNNER_ENVIRONMENT=self-hosted RUNNER_TEMP="$tmp/missing" bash "$script" 2> "$tmp/stderr")
check '[ "$out" = "$home" ]' "missing RUNNER_TEMP: expected the real home, got $out"
check 'grep -q "gha#2824" "$tmp/stderr"' "missing RUNNER_TEMP: no log line"

# 13. No pinned Claude Code binary: the action would install one under HOME,
#     so the session keeps the real home and nothing is built.
mkdir -p "$tmp/temp-nobin"
out=$(env -u XDG_CONFIG_HOME CLAUDE_BIN_PATH= HOME="$home" RUNNER_ENVIRONMENT=self-hosted RUNNER_TEMP="$tmp/temp-nobin" bash "$script" 2> "$tmp/nobin-stderr")
check '[ "$out" = "$home" ]' "no Claude Code binary: expected the real home, got $out"
check '[ -z "$(ls -A "$tmp/temp-nobin")" ]' "no Claude Code binary: built something in RUNNER_TEMP"
check 'grep -q "no pinned Claude Code binary" "$tmp/nobin-stderr"' "no Claude Code binary: no log line"

# 14. An include whose path climbs out of the home with .. is left alone:
#     the link it names outside the job home stays a link.
home="$tmp/dotdot-home"
make_home "$home"
mkdir -p "$tmp/temp-dotdot"
printf '[core]\n\teditor = vi\n' > "$tmp/dotdot-target"
ln -s "$tmp/dotdot-target" "$tmp/temp-dotdot/outside-inc"
printf '[include]\n\tpath = ~/../outside-inc\n' >> "$home/.gitconfig"
out=$(cd "$tmp" && env -u XDG_CONFIG_HOME -u GIT_CONFIG_GLOBAL HOME="$home" RUNNER_ENVIRONMENT=self-hosted RUNNER_TEMP="$tmp/temp-dotdot" bash "$script" 2> "$tmp/dotdot-stderr")
check '[[ "$out" == "$tmp/temp-dotdot/"* ]]' "dotdot include: expected the job home, got $out"
check '[ -L "$tmp/temp-dotdot/outside-inc" ]' "dotdot include: the link outside the job home was replaced"
check 'grep -q "has a .. in its path" "$tmp/dotdot-stderr"' "dotdot include: no log line"

echo "make-job-home tests: $ran checks, $failures failed"
[ "$failures" -eq 0 ]
