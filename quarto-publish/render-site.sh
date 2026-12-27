#!/usr/bin/env bash
# check-one-function-per-file: allow-multiple
# The "Render Quarto project" step of quarto-publish/action.yml passes its
# inputs in the environment. It is a file so a cluster job can run it (gha#1563).
set -euo pipefail
# See "Set up JuliaCall and its Julia dependencies" for why.
if [ "$SETUP_JULIA" = "true" ] && command -v R >/dev/null 2>&1; then
  R_LD_LIBRARY_PATH="$(R RHOME)/lib"
  export R_LD_LIBRARY_PATH
fi
PROFILE_ARG=()
if [ -n "${RENDER_PROFILE:-}" ]; then
  PROFILE_ARG=(--profile "$RENDER_PROFILE")
fi

# Parse formats (whitespace-separated). A format also listed in
# per-file-formats renders only in the per-file pass, one file per process,
# since one process over a large project runs Deno out of heap (mds#964).
FORMAT_LIST=()
DROPPED_FORMATS=0
PER_FILE_WORDS=" "
for word in ${PER_FILE_FORMATS:-}; do
  PER_FILE_WORDS+="$word "
done
for word in ${FORMATS:-}; do
  case "$PER_FILE_WORDS" in
    *" $word "*)
      echo "Rendering $word one file at a time only (it is also in per-file-formats)."
      DROPPED_FORMATS=$((DROPPED_FORMATS + 1))
      ;;
    *) FORMAT_LIST+=("$word") ;;
  esac
done

LOG_FILE=$(mktemp)

# shellcheck source=quarto-publish/per_file/frozen-results.sh
source "$(dirname "$REDIRECT_STUBS_SCRIPT")/per_file/frozen-results.sh"

if [ "${INCREMENTAL_MODE:-}" = "incremental" ]; then
  # The output directory holds the last publish; render only the planned pages
  # onto it (gha#1989). Each one goes through the formats in the order the
  # whole-project passes would take, so the same format writes a file last.
  if [ "${SKIP_PROJECT_RENDER:-false}" = "true" ]; then
    echo "::error::incremental cannot be combined with skip-project-render."
    exit 1
  fi
  SITE_LIBS="$PROJECT_PATH/$OUTPUT_DIR/site_libs"
  SITE_LIBS_STAGE=$(mktemp -d)
  if [ -d "$SITE_LIBS" ]; then
    cp -a "$SITE_LIBS/." "$SITE_LIBS_STAGE/"
  fi
  # With no `formats`, one render makes every format the page declares.
  PAGE_FORMATS=("${FORMAT_LIST[@]}")
  if [ ${#FORMAT_LIST[@]} -eq 0 ] && [ "$DROPPED_FORMATS" -eq 0 ]; then
    PAGE_FORMATS=("")
  fi
  while IFS= read -r page <&3 || [ -n "$page" ]; do
    [ -n "$page" ] || continue
    for fmt in "${PAGE_FORMATS[@]}"; do
      if [ -n "$fmt" ] && [ "$fmt" != "html" ] && python3 "$REDIRECT_STUBS_SCRIPT" --is-stub "$PROJECT_PATH/$page"; then
        echo "Skipping the $fmt render of redirect stub $page."
        continue
      fi
      quarto render "$PROJECT_PATH/$page" "${PROFILE_ARG[@]}" --output-dir "$OUTPUT_DIR" ${fmt:+--to "$fmt"} --no-clean 2>&1 | tee -a "$LOG_FILE"
      if [ -d "$SITE_LIBS" ]; then
        cp -a "$SITE_LIBS/." "$SITE_LIBS_STAGE/"
      fi
    done
  done 3< "$INCREMENTAL_PAGES"
  if [ -n "$(ls -A "$SITE_LIBS_STAGE")" ]; then
    mkdir -p "$SITE_LIBS"
    cp -a "$SITE_LIBS_STAGE/." "$SITE_LIBS/"
  fi
  rm -rf "$SITE_LIBS_STAGE"
elif [ "${SKIP_PROJECT_RENDER:-false}" = "true" ]; then
  # A parallel publish gives the per-file pass a job of its own (gha#1420),
  # so that job renders no whole-project format.
  if [ -z "${PER_FILE_FORMATS:-}" ]; then
    echo "::error::skip-project-render is true but per-file-formats is empty, so nothing would render."
    exit 1
  fi
  echo "Skipping the whole-project render; rendering only $PER_FILE_FORMATS one file at a time."
elif [ ${#FORMAT_LIST[@]} -eq 0 ] && [ "$DROPPED_FORMATS" -gt 0 ]; then
  echo "Every format in formats is also in per-file-formats; rendering one file at a time only."
elif [ ${#FORMAT_LIST[@]} -eq 0 ]; then
  # Single render invocation
  QUARTO_PROFILE="${RENDER_PROFILE:-${QUARTO_PROFILE:-}}" \
    python3 "$(dirname "$REDIRECT_STUBS_SCRIPT")/per_file/warn_slides_first.py" "$PROJECT_PATH"
  quarto render "$PROJECT_PATH" "${PROFILE_ARG[@]}" --output-dir "$OUTPUT_DIR" 2>&1 | tee "$LOG_FILE"
else
  # Per-format split render. Each later render deletes the `site_libs`
  # files its own format does not use, which left the HTML pages with
  # no CSS or JavaScript (mds). Collect every format's files as it is
  # written, and put the union back once all renders are done.
  SITE_LIBS="$PROJECT_PATH/$OUTPUT_DIR/site_libs"
  SITE_LIBS_STAGE=$(mktemp -d)
  # Each render also rewrites sitemap.xml and llms.txt with its own pages
  # only (gha#2875): keep every pass's copy and join them at the end.
  INDEX_STAGE=$(mktemp -d)
  first=true
  STUB_PROFILE=gha-skip-stubs
  STUB_PROFILE_FILE="$PROJECT_PATH/_quarto-$STUB_PROFILE.yml"
  rm -f "$STUB_PROFILE_FILE"
  trap 'rm -f "$STUB_PROFILE_FILE"; frozen_results_restore' EXIT
  # An explicit --profile replaces QUARTO_PROFILE and the project's
  # `profile: default:`, so the skip render names the active profiles too.
  # Without them a project whose render list sits in its default profile
  # (mds) rendered nothing in every non-html format, and exited 0.
  if ACTIVE_PROFILES=$(python3 "$REDIRECT_STUBS_SCRIPT" --active "$PROJECT_PATH" "${RENDER_PROFILE:-}"); then
    STUB_COUNT=$(python3 "$REDIRECT_STUBS_SCRIPT" "$PROJECT_PATH" "$STUB_PROFILE" "$ACTIVE_PROFILES")
  else
    STUB_COUNT=0
  fi
  for i in "${!FORMAT_LIST[@]}"; do
    fmt="${FORMAT_LIST[i]}"
    # A page with `redirect-stub: true` or `html-only: true` builds html only (gha#1544):
    # leave it out of every other format's render.
    FMT_PROFILE_ARG=("${PROFILE_ARG[@]}")
    if [ "$fmt" != "html" ] && [ "$STUB_COUNT" != "0" ]; then
      echo "Skipping $STUB_COUNT redirect stub(s) in the $fmt render."
      FMT_PROFILE_ARG=(--profile "${ACTIVE_PROFILES:+$ACTIVE_PROFILES,}$STUB_PROFILE")
    fi
    frozen_results_stash "$PROJECT_PATH" "$fmt" "${FORMAT_LIST[@]:i+1}"
    if [ "$first" = true ]; then
      quarto render "$PROJECT_PATH" "${FMT_PROFILE_ARG[@]}" --output-dir "$OUTPUT_DIR" --to "$fmt" 2>&1 | tee "$LOG_FILE"
      first=false
    else
      quarto render "$PROJECT_PATH" "${FMT_PROFILE_ARG[@]}" --output-dir "$OUTPUT_DIR" --to "$fmt" --no-clean 2>&1 | tee -a "$LOG_FILE"
    fi
    frozen_results_restore
    if [ -d "$SITE_LIBS" ]; then
      cp -a "$SITE_LIBS/." "$SITE_LIBS_STAGE/"
    fi
    for index in sitemap.xml llms.txt; do
      if [ -f "$PROJECT_PATH/$OUTPUT_DIR/$index" ]; then
        cp "$PROJECT_PATH/$OUTPUT_DIR/$index" "$INDEX_STAGE/$i-$index"
      fi
    done
  done
  mkdir -p "$SITE_LIBS"
  cp -a "$SITE_LIBS_STAGE/." "$SITE_LIBS/"
  python3 "$(dirname "$REDIRECT_STUBS_SCRIPT")/per_file/merge_site_indexes.py" "$PROJECT_PATH/$OUTPUT_DIR" "$INDEX_STAGE"
  rm -rf "$INDEX_STAGE"
fi

PER_FILE_PAGES=""
if [ "${INCREMENTAL_MODE:-}" = "incremental" ]; then
  PER_FILE_PAGES="$INCREMENTAL_PAGES"
fi
if [ -n "${PER_FILE_FORMATS:-}" ]; then
  # Word-split on purpose: the formats are whitespace-separated.
  # shellcheck disable=SC2086
  QUARTO_PROFILE="${RENDER_PROFILE:-}" PER_FILE_PAGES="$PER_FILE_PAGES" python3 "$PER_FILE_SCRIPT" "$PROJECT_PATH" "$OUTPUT_DIR" $PER_FILE_FORMATS 2>&1 | tee -a "$LOG_FILE"
fi

if [ "${INCREMENTAL_MODE:-}" = "incremental" ]; then
  # A one-page render executes the page for each format and the last one's
  # result stays (gha#2539). Drop it, so the next full render runs the page.
  while IFS= read -r page || [ -n "$page" ]; do
    [ -z "$page" ] || rm -rf "${PROJECT_PATH:?}/_freeze/${page%.*}"
  done < "$INCREMENTAL_PAGES"
fi

# Annotates every warning; fails only when fail-on-render-warning is on.
# The script sits beside this one, here and in a cluster job's helper copy.
FAIL_ON_WARN="${FAIL_ON_WARN:-true}" ALLOW_PATTERNS="${ALLOW_PATTERNS:-}" \
  python3 "$(dirname "${BASH_SOURCE[0]}")/check-render-warnings.py" "$LOG_FILE"

if [ -n "${FORBID_PATTERNS:-}" ]; then
  while IFS= read -r pattern || [ -n "$pattern" ]; do
    trimmed_pattern=$(echo "$pattern" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')
    if [ -n "$trimmed_pattern" ]; then
      if grep -F "$trimmed_pattern" "$LOG_FILE"; then
        echo "::error::Quarto render log contains forbidden pattern '$trimmed_pattern'."
        exit 1
      fi
    fi
  done <<< "$FORBID_PATTERNS"
fi
