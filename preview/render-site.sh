#!/usr/bin/env bash
# check-one-function-per-file: allow-multiple
# The "Render Quarto site" step of preview/action.yml passes its inputs in the
# environment. It is a file so a cluster job can run it (gha#1563).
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

# Tracked changes compare rendered Word files, so without docx in the
# render that step has nothing to compare (gha#1059). Treat it as a
# `preview:docx` label, which every branch below already honours. An
# explicit `formats` list without docx is left as the caller wrote it.
if [ "$DOCX_TRACKED_CHANGES" = "true" ] && [ "$HAS_LABEL_DOCX" != "true" ]; then
  HAS_LABEL_DOCX=true
  # Say so only where it changes the render.
  case " ${FORMATS:-} " in
    "  ") restored=true ;;
    *" docx "*) restored="$SKIP_DOCX" ;;
    *) restored=false ;;
  esac
  if [ "$restored" = "true" ]; then
    echo "docx-tracked-changes is on, so the preview renders docx as if labelled preview:docx."
  fi
fi

LOG_FILE="_quarto_preview_render.log"
rm -f "$LOG_FILE"

# shellcheck source=quarto-publish/per_file/frozen-results.sh
source "$(dirname "$REDIRECT_STUBS_SCRIPT")/per_file/frozen-results.sh"

# Each `quarto render --to <fmt>` of the project deletes the `site_libs`
# files its own format does not use, so a preview rendering html and then
# revealjs served its pages with no CSS or JavaScript (mds#942). Collect
# every render's files as it is written, and put the union back once all
# renders are done, as quarto-publish/render-site.sh does.
SITE_LIBS="$PROJECT_PATH/$OUTPUT_DIR/site_libs"
SITE_LIBS_STAGE=$(mktemp -d)
stage_site_libs() {
  if [ -d "$SITE_LIBS" ]; then
    cp -a "$SITE_LIBS/." "$SITE_LIBS_STAGE/"
  fi
}
restore_site_libs() {
  if [ -n "$(ls -A "$SITE_LIBS_STAGE")" ]; then
    mkdir -p "$SITE_LIBS"
    cp -a "$SITE_LIBS_STAGE/." "$SITE_LIBS/"
  fi
  rm -rf "$SITE_LIBS_STAGE"
}

# A page with `redirect-stub: true` or `html-only: true` builds html only (gha#1544): a
# profile that leaves such pages out is used for every other format.
STUB_PROFILE=gha-skip-stubs
STUB_PROFILE_FILE="$PROJECT_PATH/_quarto-$STUB_PROFILE.yml"
rm -f "$STUB_PROFILE_FILE"
trap 'rm -f "$STUB_PROFILE_FILE"; rm -rf "$SITE_LIBS_STAGE"; frozen_results_restore' EXIT
# An explicit --profile replaces QUARTO_PROFILE and the project's
# `profile: default:`, so the skip render names the active profiles too, as
# quarto-publish/render-site.sh does.
if ACTIVE_PROFILES=$(python3 "$REDIRECT_STUBS_SCRIPT" --active "$PROJECT_PATH" "${RENDER_PROFILE:-}"); then
  STUB_COUNT=$(python3 "$REDIRECT_STUBS_SCRIPT" "$PROJECT_PATH" "$STUB_PROFILE" "$ACTIVE_PROFILES")
else
  STUB_COUNT=0
fi
set_format_profile() {
  FMT_PROFILE_ARG=("${PROFILE_ARG[@]}")
  if [ "$1" != "html" ] && [ "$STUB_COUNT" != "0" ]; then
    echo "Skipping $STUB_COUNT redirect stub(s) in the $1 render."
    FMT_PROFILE_ARG=(--profile "${ACTIVE_PROFILES:+$ACTIVE_PROFILES,}$STUB_PROFILE")
  fi
}

# A render of one page ignores the skip profile's render list, so
# an incremental preview skips a stub's non-html render itself.
skip_stub_target() {
  [ "$2" != "html" ] && [ -f "$1" ] && python3 "$REDIRECT_STUBS_SCRIPT" --is-stub "$1" \
    && echo "Skipping the $2 render of redirect stub $1."
}

# Render one target: the whole project (`first` true cleans the
# output directory) or, for an incremental preview, one page, whose
# render leaves every other output in place (`first` false).
render_target() {
local target="$1" first="$2" i fmt
if [ -z "${FORMATS:-}" ]; then
  # Default legacy behavior: derive formats from labels and tinytex input
  FORMAT_LIST=()
  if [ "$TINYTEX" = "true" ] || [ "$HAS_LABEL_PDF" = "true" ]; then
    FORMAT_LIST+=("pdf")
  fi
  if [ "$HAS_LABEL_DOCX" = "true" ]; then
    FORMAT_LIST+=("docx")
  fi
  if [ "$HAS_LABEL_REVEALJS" = "true" ]; then
    FORMAT_LIST+=("revealjs")
  fi
  FORMAT_LIST+=("html")

  for i in "${!FORMAT_LIST[@]}"; do
    fmt="${FORMAT_LIST[i]}"
    if skip_stub_target "$target" "$fmt"; then continue; fi
    set_format_profile "$fmt"
    if [ "$target" = "$PROJECT_PATH" ]; then
      frozen_results_stash "$PROJECT_PATH" "$fmt" "${FORMAT_LIST[@]:i+1}"
    fi
    if [ "$first" = true ]; then
      quarto render "$target" "${FMT_PROFILE_ARG[@]}" --to "$fmt" --output-dir "$OUTPUT_DIR" 2>&1 | tee -a "$LOG_FILE"
      first=false
    else
      quarto render "$target" "${FMT_PROFILE_ARG[@]}" --to "$fmt" --no-clean --output-dir "$OUTPUT_DIR" 2>&1 | tee -a "$LOG_FILE"
    fi
    frozen_results_restore
    stage_site_libs
  done
elif [ "$FORMATS" = "default" ]; then
  # Bare render: let _quarto.yml decide. skip-docx cannot apply here:
  # quarto render --to takes one format, so a comma-joined list such
  # as "html,pdf" fails with "Unknown format", and one invocation per
  # format would prune the other formats' supporting files.
  if [ "$SKIP_DOCX" = "true" ] && [ "$HAS_LABEL_DOCX" != "true" ]; then
    # A plain log line, not an annotation: skip-docx defaults to true, so every
    # caller with formats: default would otherwise fail the annotation gate on a
    # by-design condition (gha#1062).
    echo "skip-docx does not apply to formats: default; rendering every declared format."
  fi
  if [ "$target" = "$PROJECT_PATH" ]; then # a one-page render reuses no frozen result
    QUARTO_PROFILE="${RENDER_PROFILE:-${QUARTO_PROFILE:-}}" \
      python3 "$(dirname "$REDIRECT_STUBS_SCRIPT")/per_file/warn_slides_first.py" "$PROJECT_PATH"
  fi
  quarto render "$target" "${PROFILE_ARG[@]}" --output-dir "$OUTPUT_DIR" 2>&1 | tee -a "$LOG_FILE"
else
  # User-specified format list (first format clean, subsequent --no-clean)
  FORMAT_LIST=()
  for word in $FORMATS; do
    if [ "$word" = "docx" ] && [ "$SKIP_DOCX" = "true" ] && [ "$HAS_LABEL_DOCX" != "true" ]; then
      echo "Skipping docx in the preview render (skip-docx)."
      continue
    fi
    FORMAT_LIST+=("$word")
  done

  if [ ${#FORMAT_LIST[@]} -eq 0 ]; then
    echo "::error::formats input was specified but contained no valid format words."
    exit 1
  fi

  for i in "${!FORMAT_LIST[@]}"; do
    fmt="${FORMAT_LIST[i]}"
    if skip_stub_target "$target" "$fmt"; then continue; fi
    set_format_profile "$fmt"
    if [ "$target" = "$PROJECT_PATH" ]; then
      frozen_results_stash "$PROJECT_PATH" "$fmt" "${FORMAT_LIST[@]:i+1}"
    fi
    if [ "$first" = true ]; then
      quarto render "$target" "${FMT_PROFILE_ARG[@]}" --to "$fmt" --output-dir "$OUTPUT_DIR" 2>&1 | tee -a "$LOG_FILE"
      first=false
    else
      quarto render "$target" "${FMT_PROFILE_ARG[@]}" --to "$fmt" --no-clean --output-dir "$OUTPUT_DIR" 2>&1 | tee -a "$LOG_FILE"
    fi
    frozen_results_restore
    stage_site_libs
  done
fi
}

# A per-file format renders one file at a time, in its own Quarto process,
# so a long PDF build cannot exhaust one process's heap (gha#2241). A
# preview leaves it out unless the PR asks for it, as it does the
# whole-project formats: pdf and revealjs need their `preview:` label, and
# docx needs its label or `skip-docx: false`. A caller whose previews always
# hold the PDFs sets `per-file-without-label` (gha#2869).
per_file_wanted() {
  case "$1" in
    pdf) [ "$HAS_LABEL_PDF" = "true" ] || [ "${PER_FILE_WITHOUT_LABEL:-}" = "true" ] ;;
    docx) [ "$HAS_LABEL_DOCX" = "true" ] || [ "$SKIP_DOCX" != "true" ] ;;
    revealjs) [ "$HAS_LABEL_REVEALJS" = "true" ] || [ "${PER_FILE_WITHOUT_LABEL:-}" = "true" ] ;;
    *) true ;;
  esac
}
PER_FILE_LIST=()
for fmt in ${PER_FILE_FORMATS:-}; do
  if per_file_wanted "$fmt"; then
    PER_FILE_LIST+=("$fmt")
  else
    echo "Skipping the per-file $fmt render: the PR does not carry preview:$fmt."
  fi
done

# With PER_FILE_PAGES set, it renders the pages that file lists, and no others.
render_per_file_formats() {
  [ ${#PER_FILE_LIST[@]} -gt 0 ] || return 0
  QUARTO_PROFILE="${RENDER_PROFILE:-}" python3 "$PER_FILE_SCRIPT" "$PROJECT_PATH" "$OUTPUT_DIR" "${PER_FILE_LIST[@]}" 2>&1 | tee -a "$LOG_FILE"
  stage_site_libs
}

if [ "${INCREMENTAL_MODE:-}" = "incremental" ]; then
  # The output directory already holds the deployed site, libraries included.
  stage_site_libs
  while IFS= read -r page || [ -n "$page" ]; do
    [ -n "$page" ] || continue
    render_target "$PROJECT_PATH/$page" false
    # Rendering one page is already one file per process.
    for fmt in "${PER_FILE_LIST[@]}"; do
      # The listed pages render after this loop.
      [ -z "${PER_FILE_PAGES:-}" ] || break
      if skip_stub_target "$PROJECT_PATH/$page" "$fmt"; then continue; fi
      quarto render "$PROJECT_PATH/$page" "${PROFILE_ARG[@]}" --to "$fmt" --no-clean --output-dir "$OUTPUT_DIR" 2>&1 | tee -a "$LOG_FILE"
      stage_site_libs
    done
    # Quarto files a page's frozen result by output extension, so html and
    # revealjs share `execute-results/html.json`. A project render executes
    # the page once and reuses that result, but a one-page render executes
    # it for each format, and the last one wins: a revealjs run, which hides
    # code by default, left the html page with no code in the next full
    # render (gha#2539). Drop the result, so that render executes the page.
    rm -rf "${PROJECT_PATH:?}/_freeze/${page%.*}"
  done < "$INCREMENTAL_PAGES"
  # The pages list-per-file-pages.py listed, for `per-file-sample-pages`.
  if [ -n "${PER_FILE_PAGES:-}" ]; then render_per_file_formats; fi
else
  # Under parallel-formats, another job renders the whole-project formats
  # (gha#2907). With no page in a per-file format there is no output directory.
  if [ "${SKIP_PROJECT_RENDER:-}" = "true" ]; then
    mkdir -p "$PROJECT_PATH/$OUTPUT_DIR"
  else
    render_target "$PROJECT_PATH" true
  fi
  render_per_file_formats
fi
restore_site_libs
