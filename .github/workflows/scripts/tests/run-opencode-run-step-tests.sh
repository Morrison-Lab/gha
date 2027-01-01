#!/usr/bin/env bash
# Offline tests for the "Run OpenCode review" step's bounded retry loop
# (gha#600): extract the step's `run:` block from the workflow YAML and run
# it against a stub installer and a stub opencode CLI, asserting the
# exitcode/attempts outputs per scenario.
#
# The load-bearing case is (b): an auth-style failure must NOT retry -- the
# positive signature match is what keeps auth/quota failures single-shot,
# so this suite fails if that negative direction regresses. The other cases
# pin the loop bounds and the happy path.
#
# The YAML is extracted by line scan rather than a YAML library because the
# review-fail-check job installs only bash/jq (the same constraint as the
# check-new-line-breaks defaults test).
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
workflow="$here/../../opencode-code-review.yml"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

# --- extraction ---------------------------------------------------------
awk '
  /^      - name: Run OpenCode review$/ { in_step = 1 }
  in_step && /^        run: \|/ { in_body = 1; next }
  in_body && /^          / { sub(/^          /, ""); print; next }
  in_body { exit }
' "$workflow" > "$tmp/run-step.sh"
if [[ ! -s "$tmp/run-step.sh" ]]; then
  echo "FAIL: could not extract the Run OpenCode review run block" >&2
  exit 1
fi
bash -n "$tmp/run-step.sh" || { echo "FAIL: extracted script does not parse" >&2; exit 1; }

# --- permissions --------------------------------------------------------
# gha#2673: every permission the reviewer must not have is an explicit
# `deny`. One left at its `ask` default ends a headless run with exit 0 and
# no review as soon as the agent needs it.
config=$(sed -n "s/^          OPENCODE_CONFIG_CONTENT: '\(.*\)'\$/\1/p" "$workflow")
# websearch would send text the model writes to a search service (gha#2682).
for perm in edit webfetch websearch bash external_directory; do
  if [[ "$(jq -r --arg p "$perm" '.permission[$p]' <<< "$config")" != deny ]]; then
    echo "FAIL [permissions]: $perm is not denied in OPENCODE_CONFIG_CONTENT: '$config'" >&2
    exit 1
  fi
done
# gha#2688: `.env` reads default to `ask` too. OpenCode applies the last rule
# that matches, so the exception for examples has to come last.
if [[ "$(jq -c '.permission.read | to_entries | map([.key, .value])' <<< "$config")" \
      != '[["*.env","deny"],["*.env.*","deny"],["*.env.example","allow"]]' ]]; then
  echo "FAIL [permissions]: .env reads are not denied in OPENCODE_CONFIG_CONTENT: '$config'" >&2
  exit 1
fi
# gha#2692: doom_loop must be `allow`: both its `ask` default and a `deny`
# end the run when the agent repeats a tool call.
if [[ "$(jq -r '.permission.doom_loop' <<< "$config")" != allow ]]; then
  echo "FAIL [permissions]: doom_loop is not allowed in OPENCODE_CONFIG_CONTENT: '$config'" >&2
  exit 1
fi
# gha#3318: without this, each start installs the CLI's plugin package in the
# CLI's own process, which doubled its memory in a local test. The setting
# must be in the `env:` of the step that runs the CLI.
run_env=$(sed -n '/^      - name: Run OpenCode review$/,/^        run: |$/p' "$workflow")
if ! grep -qx "          npm_config_offline: 'true'" <<< "$run_env"; then
  echo "FAIL [npm]: npm_config_offline is not 'true' in the review step's env" >&2
  exit 1
fi
# gha#2836: with the catalog's `reasoning_details`, the free model's provider
# rejects every request after the first tool call.
if [[ "$(jq -r '.provider["opencode-go"].models["iceman-contributor-free"].interleaved' <<< "$config")" \
      != reasoning_content ]]; then
  echo "FAIL [free-model]: earlier reasoning is not sent as reasoning_content: '$config'" >&2
  exit 1
fi
echo "pass [permissions]"

# --- stubs --------------------------------------------------------------
# Stub curl: emits an "installer" that writes a fake opencode CLI which
# fails per its state file: one line per attempt naming the failure kind to
# emit ("ok", "net", "auth"). The first INSTALL_FAILS downloads fail as a 503
# does, and an INSTALL_EMPTY installer installs nothing (gha#2933). The first
# INSTALL_SLOW installer hangs for 10 s before it installs (gha#2985).
mkdir "$tmp/bin"
cat > "$tmp/bin/curl" <<'STUB'
#!/usr/bin/env bash
echo x >> "$RETRY_TEST_STATE.downloads"
if [ "$(wc -l < "$RETRY_TEST_STATE.downloads")" -le "${INSTALL_FAILS:-0}" ]; then
  echo "curl: (22) The requested URL returned error: 503" >&2; exit 22
fi
while [ "$1" != -o ]; do shift; done
exec > "$2"
if [ -n "${INSTALL_EMPTY:-}" ]; then echo 'exit 1'; exit; fi
if [ -n "${INSTALL_SLOW:-}" ] && [ "$(wc -l < "$RETRY_TEST_STATE.downloads")" -eq 1 ]; then echo 'sleep 10'; fi
cat <<'INSTALLER'
mkdir -p "$HOME/.opencode/bin"
cat > "$HOME/.opencode/bin/opencode" <<'FAKE'
#!/usr/bin/env bash
state="$RETRY_TEST_STATE"
echo "$XDG_DATA_HOME|$XDG_STATE_HOME" >> "$state.dirs"
echo "$0" >> "$state.bins"
prev=""
for a in "$@"; do
  [ "$prev" = "-m" ] && echo "$a" >> "$state.models"
  [ "$prev" = "-f" ] && echo "$a" >> "$state.files"
  prev="$a"
done
n=$(( $(cat "$state.count" 2>/dev/null || echo 0) + 1 ))
echo "$n" > "$state.count"
kind=$(sed -n "${n}p" "$state")
case "$kind" in
  net)  echo "Error: Provider finish_reason: network_error" >&2; exit 1 ;;
  auth) echo "Error: 401 Unauthorized" >&2; exit 1 ;;
  # gha#2810: the CLI's message for a model the provider dropped.
  missing) printf '\033[91m\033[1mError: \033[0mModel not found: %s. Did you mean: x?\n' \
             "$(tail -n 1 "$state.models")" >&2; exit 1 ;;
  # gha#706: the marker appears ONLY in stdout (review text quoting it);
  # the real failure is a different stderr error. Must NOT retry.
  textnet) printf 'The retry greps for finish_reason: network_error here.\n'
           echo "Error: 500 Internal" >&2; exit 1 ;;
  # gha#2573: the session banner on stderr, then silence.
  # The real CLI (1.18.21) puts a color-reset code alone on the line before
  # and after the banner (gha#2634).
  hang) printf '\033[0m\n> plan * model\n\033[0m\n' >&2
        # Far longer than any stall window here: on a slow runner a 4 s hang
        # ended by itself before the watchdog looked.
        sleep "${HANG_SECONDS:-20}"; exit 1 ;;
  # A hang whose log names a network error, which the notes then quote.
  hangnet) printf '> plan * model\n' >&2
        mkdir -p "$XDG_DATA_HOME/opencode/log"
        echo 'level=ERROR message="stream error" small=false agent=plan error.error="Provider finish_reason: network_error"' > "$XDG_DATA_HOME/opencode/log/run.log"
        sleep 20; exit 1 ;;
  # gha#2734: a hang that ignores SIGTERM.
  stubborn) printf '> plan * model\n' >&2
        trap '' TERM; echo "$$" > "$state.pid"; exec sleep 40 ;;
  # gha#2642: the limit is only in the CLI's log. The title request
  # (small=true) reaching it must not stop a review that works.
  limit) printf '\033[0m\n> plan * model\n\033[0m\n' >&2
         mkdir -p "$XDG_DATA_HOME/opencode/log"
         echo 'level=ERROR message="stream error" small=false agent=plan error.error="AI_APICallError: Free usage limit reached. Details: https://example.test/wrk_1/go"' > "$XDG_DATA_HOME/opencode/log/run.log"
         sleep 20; exit 1 ;;
  # gha#2804: a rate limit, also only in the log. `ratelimit` never
  # recovers; `rateclears` answers once the limit clears.
  ratelimit|rateclears)
         printf '\033[0m\n> plan * model\n\033[0m\n' >&2
         mkdir -p "$XDG_DATA_HOME/opencode/log"
         echo 'level=ERROR message="stream error" small=false agent=plan error.error="AI_APICallError: Rate limit exceeded. Please try again later."' > "$XDG_DATA_HOME/opencode/log/run.log"
         if [ "$kind" = ratelimit ]; then sleep 20; exit 1; fi
         sleep 4; printf '# review\n\n### Verdict\nAPPROVE\n'; exit 0 ;;
  # Reaches the limit after it has printed part of the review.
  latelimit) printf '\033[0m\n> plan * model\n\033[0m\n\033[0mread file\n' >&2; echo '# review'; sleep 3
         mkdir -p "$XDG_DATA_HOME/opencode/log"
         echo 'level=ERROR message="stream error" small=false agent=plan error.error="Free usage limit reached."' > "$XDG_DATA_HOME/opencode/log/run.log"
         sleep 20; exit 1 ;;
  title) mkdir -p "$XDG_DATA_HOME/opencode/log"
         echo 'level=ERROR message="stream error" small=true agent=title error.error="Free usage limit reached."' > "$XDG_DATA_HOME/opencode/log/run.log"
         printf '\033[0m\n> plan * model\n\033[0m\n\033[0mread file\n' >&2; sleep 3
         printf '# review\n\n### Verdict\nAPPROVE\n'; exit 0 ;;
  # Narrates on stderr but takes longer than the stall window: must not
  # be killed.
  chatty) printf '\033[0m\n> plan * model\n\033[0m\n\033[0mread file\n' >&2; sleep 2
          printf '# review\n\n### Verdict\nAPPROVE\n'; exit 0 ;;
  # Silent past the plain stall window, then answers.
  slow) printf '> plan * model\n' >&2; sleep 3
        printf '# review\n\n### Verdict\nAPPROVE\n'; exit 0 ;;
  # gha#2904: grows past the memory limit, after a line on stderr and one in
  # its log (gha#3318) that GitHub would read as workflow commands.
  greedy) printf '> plan * model\n::error::grep big.json\n' >&2
          mkdir -p "$XDG_DATA_HOME/opencode/log"
          {
            printf 'timestamp=1 level=INFO message=evaluated permission=grep\n'
            printf 'timestamp=1 level=INFO a\r::error::see https://example.test/wrk_1/go now\n'
            printf 'timestamp=1 level=INFO ##[error]key %s\n' "$OPENCODE_API_KEY"
            printf 'timestamp=1 level=INFO odd\000 \377 bytes\n'
            printf 'timestamp=1 level=ERROR request="x level=INFO diff"\n'
          } > "$XDG_DATA_HOME/opencode/log/opencode.log"
          big="$(head -c 90000000 /dev/zero | tr '\0' a)"
          sleep 20; echo "${#big}"; exit 1 ;;
  # gha#2558: the CLI's log line when it summarizes a full session.
  compacts) mkdir -p "$XDG_DATA_HOME/opencode/log"
         echo 'level=INFO message=stream agent=compaction' > "$XDG_DATA_HOME/opencode/log/run.log"
         printf '# review\n\n### Verdict\nAPPROVE\n'; exit 0 ;;
  # gha#3183: the same, with the verdict in the review's data block.
  compactsclean|compactschanges) mkdir -p "$XDG_DATA_HOME/opencode/log"
         echo 'level=INFO message=stream agent=compaction' > "$XDG_DATA_HOME/opencode/log/run.log"
         verdict=CLEAN; [ "$kind" = compactsclean ] || verdict=NOT_CLEAN
         echo 'The prompt asks for "verdict": "CLEAN" or a list of findings.'
         printf '# review\n\n### Verdict\nx\n<!-- review-data:\n{\n  "verdict": "%s"\n}\n-->\n' "$verdict"; exit 0 ;;
  compactsnet) mkdir -p "$XDG_DATA_HOME/opencode/log"
         echo 'level=INFO message=stream agent=compaction' > "$XDG_DATA_HOME/opencode/log/run.log"
         echo "Error: Provider finish_reason: network_error" >&2; exit 1 ;;
  ok)   printf '# review\n\n### Verdict\nAPPROVE\n' ; exit 0 ;;
  *)    echo "unknown kind '$kind'" >&2; exit 70 ;;
esac
FAKE
chmod +x "$HOME/.opencode/bin/opencode"
INSTALLER
STUB
chmod +x "$tmp/bin/curl"

have_timeout=true
if ! command -v timeout >/dev/null 2>&1; then
  have_timeout=false
  cat > "$tmp/bin/timeout" <<'TIMEOUT_STUB'
#!/usr/bin/env bash
while [[ "$1" == -* ]]; do shift; done
shift
exec "$@"
TIMEOUT_STUB
  chmod +x "$tmp/bin/timeout"
fi

run_scenario() {
  local name="$1" attempts="$2" state_file="$3"
  mkdir -p "$tmp/home-$name"
  (
    export HOME="$tmp/home-$name"
    export PATH="$tmp/bin:$PATH"
    export OPENCODE_API_KEY=test-key OPENCODE_VERSION=0 OPENCODE_MODEL="${MODEL:-m}" \
      OPENCODE_ATTEMPTS="$attempts" RETRY_SLEEP_SECONDS="${RETRY_SLEEP:-0}" \
      JOB_START="${JOB_START:-$(date +%s)}" JOB_MINUTES="${JOB_MINUTES:-30}" \
      RESERVE_SECONDS="${RESERVE:-240}" \
      RATE_LIMIT_SECONDS="${RATE:-60}" KILL_AFTER_SECONDS=2 \
      OPENCODE_STALL_SECONDS="${STALL:-0}" OPENCODE_FALLBACK_MODEL="${FALLBACK:-}" \
      REPO_IS_PUBLIC="${PUBLIC:-false}" \
      PROMPT_FILE=/dev/null DIFF_FILE="${DIFF:-/dev/null}" INSTALL_SLEEP_SECONDS=0 \
      RETRY_TEST_STATE="$state_file" HANG_SECONDS="${HANG_SECONDS:-20}" \
      GITHUB_OUTPUT="$tmp/gho-$name.txt"
    work="$(mktemp -d "$tmp/work.XXXXXX")"
    echo "$work" > "$tmp/work-$name.txt"
    cd "$work"
    # The extracted step script exits non-zero by design in several
    # scenarios; capture that as data rather than letting it abort the
    # suite here.
    bash "$tmp/run-step.sh" || true
  ) > "$tmp/out-$name.txt" 2>&1
}

assert_outputs() {
  local name="$1" want_rc="$2" want_attempts="$3"
  local got_rc got_att
  got_rc=$(sed -n 's/^exitcode=//p' "$tmp/gho-$name.txt")
  got_att=$(sed -n 's/^attempts=//p' "$tmp/gho-$name.txt")
  if [[ "$got_rc" != "$want_rc" || "$got_att" != "$want_attempts" ]]; then
    echo "FAIL [$name]: expected exitcode=$want_rc attempts=$want_attempts, got exitcode=$got_rc attempts=$got_att" >&2
    sed 's/^/    /' "$tmp/out-$name.txt" >&2
    exit 1
  fi
  echo "pass [$name] exitcode=$got_rc attempts=$got_att"
}

# --- cases ----------------------------------------------------------------
printf 'net\nnet\nok\n'   > "$tmp/s-recover.tsv"
run_scenario recover 3 "$tmp/s-recover.tsv"
assert_outputs recover 0 3

printf 'auth\nauth\nauth\n' > "$tmp/s-auth.tsv"
run_scenario auth 3 "$tmp/s-auth.tsv"
assert_outputs auth 1 1

printf 'net\nnet\nnet\nnet\nnet\n' > "$tmp/s-exhaust.tsv"
run_scenario exhaust 3 "$tmp/s-exhaust.tsv"
assert_outputs exhaust 1 3

printf 'ok\n'             > "$tmp/s-clean.tsv"
run_scenario clean 3 "$tmp/s-clean.tsv"
assert_outputs clean 0 1

# gha#2639: runners on one host share a home folder, so each run needs a
# session database of its own; attempts within a run may share it.
recover_dirs="$(sort -u "$tmp/s-recover.tsv.dirs")"
clean_dirs="$(sort -u "$tmp/s-clean.tsv.dirs")"
if [[ "$recover_dirs" != /*opencode-data.*"|"/*opencode-data.*/state ||
      "$recover_dirs" == *$'\n'* || "$recover_dirs" == "$clean_dirs" ]]; then
  echo "FAIL [data-dirs]: want one data folder per run, got '$recover_dirs' and '$clean_dirs'" >&2
  exit 1
fi
echo "pass [data-dirs]"

# gha#2679: the install must not write the shared home folder, where one
# job's install overwrote the binary another job was running; each run
# runs a binary of its own.
recover_bins="$(sort -u "$tmp/s-recover.tsv.bins")"
clean_bins="$(sort -u "$tmp/s-clean.tsv.bins")"
if [[ -e "$tmp/home-clean/.opencode" ||
      "$recover_bins" != /*opencode-home.*/.opencode/bin/opencode ||
      "$recover_bins" == *$'\n'* || "$recover_bins" == "$clean_bins" ]]; then
  echo "FAIL [install-dirs]: want one install per run outside HOME, got '$recover_bins' and '$clean_bins'" >&2
  exit 1
fi
echo "pass [install-dirs]"

# gha#2558: a long diff is attached in its parts, in order, on every attempt,
# and a diff with no parts is attached itself.
mkdir "$tmp/input"
touch "$tmp/input/pr.diff" "$tmp/input/pr-part-001.diff" "$tmp/input/pr-part-002.diff"
printf 'net\nok\n' > "$tmp/s-parts.tsv"
DIFF="$tmp/input/pr.diff" run_scenario parts 3 "$tmp/s-parts.tsv"
assert_outputs parts 0 2
want="$tmp/input/pr-part-001.diff"$'\n'"$tmp/input/pr-part-002.diff"
if [[ "$(cat "$tmp/s-parts.tsv.files")" != "$want"$'\n'"$want" ||
      "$(cat "$tmp/s-clean.tsv.files")" != /dev/null ]]; then
  echo "FAIL [parts]: attached $(cat "$tmp/s-parts.tsv.files" "$tmp/s-clean.tsv.files")" >&2
  exit 1
fi
echo "pass [attached-parts]"

# A long diff that the CLI replaced with a summary is reported, and the
# report step reads that. A diff that fits in one read is not reported, and
# neither is a summary in an attempt that was retried.
printf 'compacts\n' | tee "$tmp/s-compacts.tsv" > "$tmp/s-compacts-short.tsv"
DIFF="$tmp/input/pr.diff" run_scenario compacts 3 "$tmp/s-compacts.tsv"
assert_outputs compacts 0 1
run_scenario compacts-short 3 "$tmp/s-compacts-short.tsv"
assert_outputs compacts-short 0 1
printf 'compactsnet\nok\n' > "$tmp/s-compacts-retried.tsv"
DIFF="$tmp/input/pr.diff" run_scenario compacts-retried 3 "$tmp/s-compacts-retried.tsv"
assert_outputs compacts-retried 0 2
# shellcheck disable=SC2016  # the workflow's own expression
report='diff-truncated: ${{ steps.run.outputs.summarized || steps.prep-diff.outputs.diff-truncated }}'
if ! grep -qx 'summarized=1' "$tmp/gho-compacts.txt" ||
   ! grep -qF "$report" "$workflow" ||
   grep -q '^summarized=' "$tmp"/gho-{parts,compacts-short,compacts-retried}.txt; then
  echo "FAIL [summarized]: want it for the long diff alone, and in the report step" >&2
  exit 1
fi
echo "pass [summarized]"

# gha#3183: a clean review of a long diff whose session was summarized does not
# count, so the next model reads the diff, never the same model again. A diff
# that fits in one read is exempt.
long_diff() { DIFF="$tmp/input/pr.diff" run_scenario "$@"; }
printf 'compactsclean\nok\n' | tee "$tmp"/s-compacts-{next,once,one}.tsv > /dev/null
FALLBACK='m fb1 fb2' long_diff compacts-next 3 "$tmp/s-compacts-next.tsv"
assert_outputs compacts-next 0 2
if [[ "$(cat "$tmp/s-compacts-next.tsv.models")" != $'m\nfb1' ]] ||
   ! grep -qx 'model=fb1' "$tmp/gho-compacts-next.txt" ||
   grep -q '^summarized=' "$tmp/gho-compacts-next.txt"; then
  echo "FAIL [compacts-next]: want m, then fb1, and no summarized output" >&2
  exit 1
fi
echo "pass [compacts-next]"
FALLBACK='fb1' run_scenario compacts-one 3 "$tmp/s-compacts-one.tsv"
assert_outputs compacts-one 0 1

# With no attempt or no other model left, the review is reported as summarized,
# and so is one that asks for changes, which the next model must not replace.
FALLBACK='fb1' long_diff compacts-once 1 "$tmp/s-compacts-once.tsv"
assert_outputs compacts-once 0 1
printf 'compactsclean\ncompactsclean\nok\n' > "$tmp/s-compacts-all.tsv"
FALLBACK='fb1' long_diff compacts-all 3 "$tmp/s-compacts-all.tsv"
assert_outputs compacts-all 0 2
printf 'compactschanges\nok\n' > "$tmp/s-compacts-changes.tsv"
printf 'compacts\nok\n' > "$tmp/s-compacts-nodata.tsv"
FALLBACK='fb1' long_diff compacts-changes 3 "$tmp/s-compacts-changes.tsv"
assert_outputs compacts-changes 0 1
# A review with no data block is refused for that, so it does not move on.
FALLBACK='fb1' long_diff compacts-nodata 3 "$tmp/s-compacts-nodata.tsv"
assert_outputs compacts-nodata 0 1
for name in compacts-{once,all,changes,nodata}; do
  if [[ "$(grep -cx 'summarized=1' "$tmp/gho-$name.txt")" != 1 ]]; then
    echo "FAIL [$name]: want summarized=1 once" >&2
    exit 1
  fi
done
echo "pass [compacts-stands]"

# When the next model fails, the run fails with that model's own error, and a
# usage limit is not waived, since the first model did review.
printf 'compactsclean\nauth\n' > "$tmp/s-compacts-auth.tsv"
FALLBACK='fb1' long_diff compacts-auth 3 "$tmp/s-compacts-auth.tsv"
assert_outputs compacts-auth 1 2
printf 'compactsclean\nlimit\n' > "$tmp/s-compacts-limit.tsv"
FALLBACK='fb1' STALL=30 long_diff compacts-limit 3 "$tmp/s-compacts-limit.tsv"
assert_outputs compacts-limit 124 2
if ! grep -q '401 Unauthorized' "$(cat "$tmp/work-compacts-auth.txt")/review-error.log" ||
   ! grep -qx 'limited=false' "$tmp/gho-compacts-limit.txt" ||
   ! grep -q '(m) gave a clean review, which does not count' "$(cat "$tmp/work-compacts-auth.txt")/review-error.log" ||
   ! grep -q '(m) gave a clean review, which does not count' "$(cat "$tmp/work-compacts-limit.txt")/review-error.log"; then
  echo "FAIL [compacts-then-failure]: want the note on the first model, the later error, and no waiver" >&2
  exit 1
fi
echo "pass [compacts-then-failure]"

# The notes quote the first attempt's network error. It must not make the
# second attempt's auth failure look like one, and they appear once.
printf 'hangnet\nauth\nok\n' > "$tmp/s-notes.tsv"
STALL=2 run_scenario notes 3 "$tmp/s-notes.tsv"
assert_outputs notes 1 2
if [[ "$(grep -c 'hung with no output' "$(cat "$tmp/work-notes.txt")/review-error.log")" != 1 ]]; then
  echo "FAIL [notes]: want the first attempt's note once" >&2
  exit 1
fi
echo "pass [notes]"

# gha#2933: a failed download of the installer is tried again. When every try
# fails, or the installer installs nothing, the review fails once, and the
# report says that the install failed.
printf 'ok\n' > "$tmp/s-install.tsv"
INSTALL_FAILS=4 run_scenario install 3 "$tmp/s-install.tsv"
assert_outputs install 0 1
printf 'ok\n' > "$tmp/s-noinstall.tsv"
INSTALL_FAILS=9 run_scenario noinstall 3 "$tmp/s-noinstall.tsv"
assert_outputs noinstall 127 1
printf 'ok\n' > "$tmp/s-emptyinstall.tsv"
INSTALL_EMPTY=1 run_scenario emptyinstall 3 "$tmp/s-emptyinstall.tsv"
assert_outputs emptyinstall 127 1
for name in noinstall emptyinstall; do
  if [[ "$(wc -l < "$tmp/s-$name.tsv.downloads")" -ne 5 ]] ||
     ! grep -q 'could not be installed in 5 tries' "$(cat "$tmp/work-$name.txt")/review-error.log" ||
     ! grep -qx 'limited=false' "$tmp/gho-$name.txt"; then
    echo "FAIL [$name]: want 5 tries and a report that names the install" >&2
    sed 's/^/    /' "$tmp/out-$name.txt" >&2
    exit 1
  fi
done
echo "pass [install-retry]"

# gha#2985: an install that hangs is stopped at its limit and tried again.
# Without the limit the slow first try installs, and there is one download.
if [[ "$have_timeout" == true ]]; then
  printf 'ok\n' > "$tmp/s-slowinstall.tsv"
  INSTALL_SLOW=1 INSTALL_LIMIT_SECONDS=2 run_scenario slowinstall 3 "$tmp/s-slowinstall.tsv"
  assert_outputs slowinstall 0 1
  if [[ "$(wc -l < "$tmp/s-slowinstall.tsv.downloads")" -ne 2 ]]; then
    echo "FAIL [slowinstall]: want the hung install stopped and one more download" >&2
    exit 1
  fi
  echo "pass [install-limit]"
fi

# gha#706: the signature quoted in UNTRUSTED stdout must not trigger the
# retry -- only stderr counts. Pre-fix (grep over both files) this retried
# to exhaustion; post-fix it is single-shot like any non-network failure.
printf 'textnet\ntextnet\ntextnet\n' > "$tmp/s-textnet.tsv"
run_scenario textnet 3 "$tmp/s-textnet.tsv"
assert_outputs textnet 1 1

printf 'ok\n'             > "$tmp/s-badinput.tsv"
run_scenario badinput 99 "$tmp/s-badinput.tsv"
# Validation fires inside the captured region before any attempt runs, so
# rc=2 with attempts still emitted (defined) and no CLI invocation.
assert_outputs badinput 2 1

# gha#2573: a silent hang is killed after the stall window and retried,
# on the fallback model when one is set.
printf 'hang\nok\n' > "$tmp/s-hang.tsv"
STALL=1 FALLBACK=fb run_scenario hang 3 "$tmp/s-hang.tsv"
assert_outputs hang 0 2
got_models=$(tr '\n' ' ' < "$tmp/s-hang.tsv.models")
if [[ "$got_models" != "m fb " ]]; then
  echo "FAIL [hang]: expected models 'm fb ', got '$got_models'" >&2
  exit 1
fi

printf 'hang\nhang\nhang\n' > "$tmp/s-hangall.tsv"
STALL=1 run_scenario hangall 3 "$tmp/s-hangall.tsv"
assert_outputs hangall 124 3
if [[ "$(sort -u "$tmp/s-hangall.tsv.models")" != "m" ]]; then
  echo "FAIL [hangall]: with no fallback every attempt must use opencode-model" >&2
  exit 1
fi

# gha#2734: a hung CLI that ignores SIGTERM is killed, so the next model
# still runs. The stand-in for a missing `timeout` cannot do this.
if [[ "$have_timeout" == true ]]; then
  printf 'stubborn\nok\n' > "$tmp/s-stubborn.tsv"
  SECONDS=0
  STALL=1 FALLBACK=fb run_scenario stubborn 3 "$tmp/s-stubborn.tsv"
  assert_outputs stubborn 0 2
  # A killed process can stay listed as a zombie (state Z) until it is reaped.
  cli_state="$(ps -o stat= -p "$(cat "$tmp/s-stubborn.tsv.pid")" || true)"
  if [[ "$SECONDS" -ge 20 ]] || ! grep -qx 'model=fb' "$tmp/gho-stubborn.txt" ||
     [[ -n "$cli_state" && "$cli_state" != Z* ]]; then
    echo "FAIL [stubborn]: took ${SECONDS}s, or the CLI is still running" >&2
    exit 1
  fi
fi

# gha#2642: a usage limit stops the attempt well inside the stall window,
# moves to the fallback model, and reports the model that ran.
printf 'limit\nok\n' > "$tmp/s-limit.tsv"
SECONDS=0
STALL=60 FALLBACK=fb run_scenario limit 3 "$tmp/s-limit.tsv"
assert_outputs limit 0 2
if [[ "$SECONDS" -ge 15 ]] || ! grep -qx 'model=fb' "$tmp/gho-limit.txt"; then
  echo "FAIL [limit]: took ${SECONDS}s, outputs: $(cat "$tmp/gho-limit.txt")" >&2
  exit 1
fi

# With no other model left, a limit ends the run and names the reason,
# without the account's link.
printf 'limit\nlimit\nlimit\n' > "$tmp/s-limitall.tsv"
STALL=60 FALLBACK=fb run_scenario limitall 3 "$tmp/s-limitall.tsv"
assert_outputs limitall 124 2
limit_error="$(cat "$(cat "$tmp/work-limitall.txt")/review-error.log")"
if [[ "$limit_error" != *'(fb) reached a usage limit.'*'Free usage limit reached. Details: (link)'* ||
      "$limit_error" == *wrk_1* ]]; then
  echo "FAIL [limitall]: got review-error.log: $limit_error" >&2
  exit 1
fi
# psw#908: the run reports the limit so the review is waived, with the
# CLI's reason and no link; the retry onto the fallback model is a notice,
# since a warning reddens a caller's annotation-gate.
if ! grep -qx 'limited=true' "$tmp/gho-limitall.txt" ||
   ! grep -qx 'limit-reason="AI_APICallError: Free usage limit reached. Details: (link)"' "$tmp/gho-limitall.txt"; then
  echo "FAIL [limitall]: want limited=true and the reason, got: $(cat "$tmp/gho-limitall.txt")" >&2
  exit 1
fi
if ! grep -q '^::notice::OpenCode attempt 1/4 reached a usage limit; retrying with fb\.$' "$tmp/out-limitall.txt" ||
   grep -q '^::warning::.*usage limit' "$tmp/out-limitall.txt"; then
  echo "FAIL [limitall]: the usage-limit retry must be a notice:" >&2
  sed 's/^/    /' "$tmp/out-limitall.txt" >&2
  exit 1
fi
echo "pass [limitall-waiver]"

# With no fallback model the first limit ends the run, and is waived too.
printf 'limit\n' > "$tmp/s-limitnofb.tsv"
STALL=60 run_scenario limitnofb 3 "$tmp/s-limitnofb.tsv"
assert_outputs limitnofb 124 1
if ! grep -qx 'limited=true' "$tmp/gho-limitnofb.txt"; then
  echo "FAIL [limitnofb]: want limited=true, got: $(cat "$tmp/gho-limitnofb.txt")" >&2
  exit 1
fi

# A limit on the first model that the fallback recovers from is a review,
# not a waiver; neither is a hang or an ordinary failure.
for name in limit hangall auth clean; do
  if ! grep -qx 'limited=false' "$tmp/gho-$name.txt"; then
    echo "FAIL [$name]: want limited=false, got: $(cat "$tmp/gho-$name.txt")" >&2
    exit 1
  fi
done
# A hang keeps its warning.
if ! grep -q '^::warning::OpenCode attempt 1/3 hung' "$tmp/out-hangall.txt"; then
  echo "FAIL [hangall]: the hang retry must stay a warning" >&2
  exit 1
fi
echo "pass [limited-false]"

# gha#2709: big-pickle may be trained on what it is sent, so only a
# repository known to be public starts on it. The stubs cannot evaluate a
# GitHub expression, so pin its text, and the empty default without which
# the visibility test is never reached.
want="          OPENCODE_MODEL: \${{ inputs.opencode-model || (github.event.repository.visibility == 'public' && 'opencode/big-pickle' || 'opencode-go/deepseek-v4.1-flash') }}"
if ! grep -qxF -- "$want" "$workflow"; then
  echo "FAIL [private-model]: the run step does not set: $want" >&2
  exit 1
fi
model_default="$(awk '/^      opencode-model:$/ { on = 1; next }
  on && /^      [a-z]/ { exit }
  on && /^        default:/ { print $2 }' "$workflow")"
if [[ "$model_default" != "''" ]]; then
  echo "FAIL [private-model]: the opencode-model default is $model_default, not empty" >&2
  exit 1
fi

# gha#2699: the fallback is a list, tried in order. A model at its limit is
# not tried again, even when the list names it twice.
printf 'limit\nlimit\nok\n' > "$tmp/s-limitlist.tsv"
STALL=60 FALLBACK='fb1  m fb1 fb2' run_scenario limitlist 3 "$tmp/s-limitlist.tsv"
assert_outputs limitlist 0 3
got_models=$(tr '\n' ' ' < "$tmp/s-limitlist.tsv.models")
if [[ "$got_models" != "m fb1 fb2 " ]]; then
  echo "FAIL [limitlist]: expected models 'm fb1 fb2 ', got '$got_models'" >&2
  exit 1
fi

# Every model at its limit: the run ends and names each one.
printf 'limit\nlimit\nlimit\nlimit\n' > "$tmp/s-limitlistall.tsv"
STALL=60 FALLBACK=$'fb1\nfb2' run_scenario limitlistall 5 "$tmp/s-limitlistall.tsv"
assert_outputs limitlistall 124 3
limit_error="$(cat "$(cat "$tmp/work-limitlistall.txt")/review-error.log")"
if [[ "$limit_error" != *'(m) reached a usage limit.'*'(fb1) reached a usage limit.'*'(fb2) reached a usage limit.'*'No fallback model is left to try.'*'> plan'* ||
      "$(grep -c '(link)' <<< "$limit_error")" -ne 3 ]]; then
  echo "FAIL [limitlistall]: got review-error.log: $limit_error" >&2
  exit 1
fi
if ! grep -qx 'limited=true' "$tmp/gho-limitlistall.txt"; then
  echo "FAIL [limitlistall]: want limited=true, got: $(cat "$tmp/gho-limitlistall.txt")" >&2
  exit 1
fi

# Only a run whose every attempt ended at a limit is waived. A hang or a
# network drop before the limit is another failure.
printf 'hang\nlimit\n' > "$tmp/s-hanglimit.tsv"
STALL=2 FALLBACK=fb run_scenario hanglimit 3 "$tmp/s-hanglimit.tsv"
assert_outputs hanglimit 124 2
printf 'net\nlimit\n' > "$tmp/s-netlimit.tsv"
STALL=60 run_scenario netlimit 3 "$tmp/s-netlimit.tsv"
assert_outputs netlimit 124 2
for name in hanglimit netlimit; do
  if ! grep -qx 'limited=false' "$tmp/gho-$name.txt"; then
    echo "FAIL [$name]: want limited=false, got: $(cat "$tmp/gho-$name.txt")" >&2
    exit 1
  fi
done
echo "pass [limited-only-by-limits]"

# gha#2953: an attempt that ends at a limit is not counted, so the last model
# still gets every attempt when the models before it are all at theirs. One
# attempt is enough to reach it, and its own failures still end the run.
printf 'limit\nlimit\nok\n' > "$tmp/s-limitfree.tsv"
STALL=60 FALLBACK='fb1 fb2' run_scenario limitfree 1 "$tmp/s-limitfree.tsv"
assert_outputs limitfree 0 3
printf 'limit\nlimit\nnet\nok\n' > "$tmp/s-limitretry.tsv"
STALL=60 FALLBACK='fb1 fb2' run_scenario limitretry 2 "$tmp/s-limitretry.tsv"
assert_outputs limitretry 0 4
printf 'limit\nmissing\nnet\nnet\nnet\nok\n' > "$tmp/s-limitbound.tsv"
STALL=60 FALLBACK='fb1 fb2' run_scenario limitbound 3 "$tmp/s-limitbound.tsv"
assert_outputs limitbound 1 5
if ! grep -q '^::warning::OpenCode attempt 4/5 died with' "$tmp/out-limitbound.txt" ||
   ! grep -qx 'limited=false' "$tmp/gho-limitbound.txt"; then
  echo "FAIL [limitbound]: want three counted attempts after two uncounted ones" >&2
  sed 's/^/    /' "$tmp/out-limitbound.txt" >&2
  exit 1
fi

# gha#2810: a model the CLI does not know is skipped. When every other model
# is at its limit the run is waived, and the reason names the missing one.
printf 'missing\nok\n' > "$tmp/s-missingfirst.tsv"
STALL=60 FALLBACK=fb run_scenario missingfirst 3 "$tmp/s-missingfirst.tsv"
assert_outputs missingfirst 0 2
if ! grep -q '^::notice::OpenCode attempt 1/4 was not found; retrying with fb\.$' "$tmp/out-missingfirst.txt"; then
  echo "FAIL [missingfirst]: want a notice naming the cause" >&2
  sed 's/^/    /' "$tmp/out-missingfirst.txt" >&2
  exit 1
fi
printf 'limit\nmissing\n' > "$tmp/s-missinglast.tsv"
STALL=60 FALLBACK=fb run_scenario missinglast 3 "$tmp/s-missinglast.tsv"
assert_outputs missinglast 1 2
printf 'missing\nlimit\n' > "$tmp/s-missinglimit.tsv"
STALL=60 FALLBACK=fb run_scenario missinglimit 3 "$tmp/s-missinglimit.tsv"
assert_outputs missinglimit 124 2
for pair in missinglast:fb missinglimit:m; do
  name="${pair%%:*}"
  if ! grep -qx 'limited=true' "$tmp/gho-$name.txt" ||
     ! grep -q "^limit-reason=.*usage limit.* Not found: ${pair##*:}\.\$" "$tmp/gho-$name.txt"; then
    echo "FAIL [$name]: want a waiver naming the missing model, got: $(cat "$tmp/gho-$name.txt")" >&2
    exit 1
  fi
done
# With no limit there is nothing to waive, and a hang still counts.
printf 'missing\nmissing\n' > "$tmp/s-missingall.tsv"
STALL=60 FALLBACK=fb run_scenario missingall 3 "$tmp/s-missingall.tsv"
assert_outputs missingall 1 2
printf 'limit\nhang\nmissing\n' > "$tmp/s-missinghang.tsv"
STALL=2 FALLBACK='fb1 fb2' run_scenario missinghang 3 "$tmp/s-missinghang.tsv"
assert_outputs missinghang 1 3
for name in missingall missinghang; do
  if ! grep -qx 'limited=false' "$tmp/gho-$name.txt"; then
    echo "FAIL [$name]: want limited=false, got: $(cat "$tmp/gho-$name.txt")" >&2
    exit 1
  fi
done
echo "pass [missing-model]"

# A fallback equal to opencode-model means never switch.
printf 'limit\nok\n' > "$tmp/s-limitsame.tsv"
STALL=60 FALLBACK=m run_scenario limitsame 3 "$tmp/s-limitsame.tsv"
assert_outputs limitsame 124 1

# gha#2804: a rate limit that keeps the attempt silent moves to the next
# model well inside the stall window, with a notice that names the cause.
printf 'ratelimit\nok\n' > "$tmp/s-ratelimit.tsv"
SECONDS=0
STALL=60 RATE=1 FALLBACK=fb run_scenario ratelimit 3 "$tmp/s-ratelimit.tsv"
assert_outputs ratelimit 0 2
if [[ "$SECONDS" -ge 15 ]] || ! grep -qx 'model=fb' "$tmp/gho-ratelimit.txt" ||
   ! grep -q '^::notice::OpenCode attempt 1/3 was rate-limited; retrying with fb\.$' "$tmp/out-ratelimit.txt"; then
  echo "FAIL [ratelimit]: took ${SECONDS}s, outputs: $(cat "$tmp/gho-ratelimit.txt")" >&2
  sed 's/^/    /' "$tmp/out-ratelimit.txt" >&2
  exit 1
fi

# One that clears in time is left to finish.
printf 'rateclears\n' > "$tmp/s-rateclears.tsv"
STALL=60 RATE=10 FALLBACK=fb run_scenario rateclears 3 "$tmp/s-rateclears.tsv"
assert_outputs rateclears 0 1

# It never lengthens the stall window, and a run that ends on one fails
# rather than being waived, since a rate limit clears. The free fallback's
# rate limit after a usage limit is the exception (gha#3421).
printf 'ratelimit\nlimit\n' > "$tmp/s-ratelast.tsv"
STALL=2 RATE=60 FALLBACK=fb run_scenario ratelast 3 "$tmp/s-ratelast.tsv"
assert_outputs ratelast 124 2
printf 'ratelimit\n' > "$tmp/s-rateonly.tsv"
STALL=60 RATE=1 run_scenario rateonly 1 "$tmp/s-rateonly.tsv"
assert_outputs rateonly 124 1
for name in ratelast rateonly; do
  if ! grep -qx 'limited=false' "$tmp/gho-$name.txt"; then
    echo "FAIL [$name]: want limited=false, got: $(cat "$tmp/gho-$name.txt")" >&2
    exit 1
  fi
done
if ! grep -q '(m) was rate-limited\.' "$(cat "$tmp/work-rateonly.txt")/review-error.log"; then
  echo "FAIL [rateonly]: the failure comment's log does not name the rate limit" >&2
  exit 1
fi
echo "pass [rate-not-waived]"

# Hangs move along the list too, and stay on its last model.
printf 'hang\nhang\nhang\nok\n' > "$tmp/s-hanglist.tsv"
STALL=1 FALLBACK='fb1 fb2' run_scenario hanglist 4 "$tmp/s-hanglist.tsv"
assert_outputs hanglist 0 4
got_models=$(tr '\n' ' ' < "$tmp/s-hanglist.tsv.models")
if [[ "$got_models" != "m fb1 fb2 fb2 " ]]; then
  echo "FAIL [hanglist]: expected models 'm fb1 fb2 fb2 ', got '$got_models'" >&2
  exit 1
fi

# The free fallback runs only in a public repository.
free=opencode-go/iceman-contributor-free
printf 'limit\nlimit\nok\n' > "$tmp/s-public.tsv"
PUBLIC=true STALL=60 FALLBACK="fb1 $free" run_scenario public 3 "$tmp/s-public.tsv"
assert_outputs public 0 3
printf 'limit\nlimit\nok\n' > "$tmp/s-private.tsv"
STALL=60 FALLBACK="fb1 $free" run_scenario private 3 "$tmp/s-private.tsv"
assert_outputs private 124 2
if grep -qF "$free" "$tmp/s-private.tsv.models"; then
  echo "FAIL [private]: the public-only model ran in a private repository" >&2
  exit 1
fi
printf 'ok\n' > "$tmp/s-privatefirst.tsv"
MODEL="$free" run_scenario privatefirst 3 "$tmp/s-privatefirst.tsv"
assert_outputs privatefirst 2 1
if ! grep -q 'visibility == .public.' "$workflow"; then
  echo "FAIL [visibility]: REPO_IS_PUBLIC must test visibility == 'public'" >&2
  exit 1
fi

# gha#3421: the other models at a usage limit and the free fallback
# rate-limited on every try is waived, and the reason says so.
printf 'limit\nlimit\nratelimit\nratelimit\nratelimit\n' > "$tmp/s-freerate.tsv"
PUBLIC=true STALL=60 RATE=1 FALLBACK="fb1 $free" run_scenario freerate 3 "$tmp/s-freerate.tsv"
assert_outputs freerate 124 5
if ! grep -qx 'limited=true' "$tmp/gho-freerate.txt" ||
   ! grep -q '^limit-reason=.*usage limit.* The free fallback was rate-limited\.$' "$tmp/gho-freerate.txt"; then
  echo "FAIL [freerate]: want a waiver naming the rate limit, got: $(cat "$tmp/gho-freerate.txt")" >&2
  exit 1
fi
# With no usage limit there is nothing to waive, and a hang still counts.
printf 'ratelimit\n' > "$tmp/s-freerateonly.tsv"
PUBLIC=true MODEL="$free" STALL=60 RATE=1 run_scenario freerateonly 1 "$tmp/s-freerateonly.tsv"
assert_outputs freerateonly 124 1
printf 'limit\nratelimit\nhang\n' > "$tmp/s-freeratehang.tsv"
PUBLIC=true STALL=2 RATE=1 FALLBACK="$free" run_scenario freeratehang 2 "$tmp/s-freeratehang.tsv"
assert_outputs freeratehang 124 3
for name in freerateonly freeratehang; do
  if ! grep -qx 'limited=false' "$tmp/gho-$name.txt"; then
    echo "FAIL [$name]: want limited=false, got: $(cat "$tmp/gho-$name.txt")" >&2
    exit 1
  fi
done
echo "pass [free-fallback-rate-limit]"

# It may be slow, so it gets three times the stall window: a pause
# longer than the plain window must not kill it.
printf 'slow\n' > "$tmp/s-slow.tsv"
PUBLIC=true MODEL="$free" STALL=2 run_scenario slow 1 "$tmp/s-slow.tsv"
assert_outputs slow 0 1

# Its rate-limit window is three times as long too (gha#2804): the answer
# comes after the plain window and inside the longer one.
printf 'rateclears\n' > "$tmp/s-slowrate.tsv"
PUBLIC=true MODEL="$free" STALL=60 RATE=2 run_scenario slowrate 1 "$tmp/s-slowrate.tsv"
assert_outputs slowrate 0 1

# A limit reached after the stall window has passed is caught too.
printf 'latelimit\nok\n' > "$tmp/s-latelimit.tsv"
SECONDS=0
STALL=1 FALLBACK=fb run_scenario latelimit 3 "$tmp/s-latelimit.tsv"
assert_outputs latelimit 0 2
if [[ "$SECONDS" -ge 15 ]]; then
  echo "FAIL [latelimit]: took ${SECONDS}s" >&2
  exit 1
fi

printf 'title\n' > "$tmp/s-title.tsv"
STALL=60 run_scenario title 3 "$tmp/s-title.tsv"
assert_outputs title 0 1

# A review narrating its tool calls is slow, not hung.
printf 'chatty\n' > "$tmp/s-chatty.tsv"
STALL=1 run_scenario chatty 3 "$tmp/s-chatty.tsv"
assert_outputs chatty 0 1

# opencode-stall-seconds 0 turns the watchdog off: the hang fails once.
printf 'hang\nok\n' > "$tmp/s-nostall.tsv"
HANG_SECONDS=2 STALL=0 run_scenario nostall 3 "$tmp/s-nostall.tsv"
assert_outputs nostall 1 1

printf 'ok\n' > "$tmp/s-badstall.tsv"
STALL=x run_scenario badstall 3 "$tmp/s-badstall.tsv"
assert_outputs badstall 2 1

# gha#2873: with under a minute of the job left, no attempt starts, and the
# review fails (124) instead of running into the job timeout.
printf 'ok\n' > "$tmp/s-nodeadline.tsv"
JOB_START=$(( $(date +%s) - 3600 )) run_scenario nodeadline 3 "$tmp/s-nodeadline.tsv"
assert_outputs nodeadline 124 1
if [[ -e "$tmp/s-nodeadline.tsv.count" ]]; then
  echo "FAIL [nodeadline]: an attempt started with no time left" >&2
  exit 1
fi
if ! grep -q 'gha#2873' "$(cat "$tmp/work-nodeadline.txt")/review-error.log"; then
  echo "FAIL [nodeadline]: review-error.log does not say why no attempt ran" >&2
  exit 1
fi

# gha#2873: the deadline is checked before each retry too. 70 seconds are
# left at the start and the retry sleep spends 15, so attempt 2 never
# starts. Each side has about 10 seconds of slack for a slow runner.
printf 'net\nok\n' > "$tmp/s-latedeadline.tsv"
JOB_START=$(( $(date +%s) + 10 )) JOB_MINUTES=1 RESERVE=0 RETRY_SLEEP=15 \
  run_scenario latedeadline 3 "$tmp/s-latedeadline.tsv"
assert_outputs latedeadline 124 2
if [[ "$(cat "$tmp/s-latedeadline.tsv.count")" != 1 ]]; then
  echo "FAIL [latedeadline]: expected one attempt to run" >&2
  exit 1
fi

# gha#2904: each attempt logs the runner's memory while it runs, and the
# logging ends with the attempt.
if [[ -r /proc/meminfo ]]; then
  printf 'slow\n' > "$tmp/s-memory.tsv"
  MEMORY_LOG_SECONDS=1 run_scenario memory 3 "$tmp/s-memory.tsv"
  assert_outputs memory 0 1
  readings="$(grep -cE '^Runner at [0-9:]{8}: [0-9]+ MB memory available, [0-9]+ MB disk free; largest processes: .+ [0-9]+ MB$' "$tmp/out-memory.txt" || true)"
  sleep 2
  later="$(grep -c '^Runner at ' "$tmp/out-memory.txt" || true)"
  if [[ "$readings" -lt 2 || "$later" != "$readings" ]]; then
    echo "FAIL [memory]: $readings readings during the attempt, $later two seconds after it" >&2
    sed 's/^/    /' "$tmp/out-memory.txt" >&2
    exit 1
  fi
  echo "pass [memory] $readings readings"

  # An attempt that uses too much memory is stopped and tried again, and the
  # log keeps the last lines it wrote.
  printf 'greedy\nok\n' > "$tmp/s-greedy.tsv"
  started=$SECONDS
  MEMORY_LOG_SECONDS=1 MEMORY_LIMIT_MB=60 run_scenario greedy 3 "$tmp/s-greedy.tsv"
  assert_outputs greedy 0 2
  if (( SECONDS - started >= 18 )); then
    echo "FAIL [greedy]: the attempt ran to its own end at 20 s instead of being stopped" >&2
    exit 1
  fi
  for line in '^OpenCode is using [0-9]+ MB, over the 60 MB limit' \
              '^stderr: ::error::grep big\.json$' \
              '^log: timestamp=1 level=INFO message=evaluated permission=grep$' \
              '^log: timestamp=1 level=INFO odd' \
              '^log: timestamp=1 level=INFO # #\[error\]key \(key\)$' \
              '^log: ::error::see \(link\) now$' \
              '^::notice::OpenCode attempt 1/3 used more than 60 MB of memory; retrying with '; do
    if ! grep -aqE "$line" "$tmp/out-greedy.txt"; then
      echo "FAIL [greedy]: no line matches '$line'" >&2
      sed 's/^/    /' "$tmp/out-greedy.txt" >&2
      exit 1
    fi
  done
  if grep -aqE '^::error::(grep|see)|##\[' "$tmp/out-greedy.txt"; then
    echo "FAIL [greedy]: the CLI's text reached the job log as a workflow command" >&2
    exit 1
  fi
  if grep -aq 'level=ERROR' "$tmp/out-greedy.txt"; then
    echo "FAIL [greedy]: an ERROR line, which can quote the request, reached the job log" >&2
    exit 1
  fi

  # With no attempt left, the review fails and the report says why.
  printf 'greedy\n' > "$tmp/s-greedylast.tsv"
  MEMORY_LOG_SECONDS=1 MEMORY_LIMIT_MB=60 run_scenario greedylast 1 "$tmp/s-greedylast.tsv"
  assert_outputs greedylast 124 1
  if ! grep -q 'used more than 60 MB of memory' "$(cat "$tmp/work-greedylast.txt")/review-error.log"; then
    echo "FAIL [greedylast]: review-error.log does not name the memory limit" >&2
    exit 1
  fi
fi

echo "All opencode run-step retry scenarios passed."
