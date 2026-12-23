# shellcheck shell=bash
# check-one-function-per-file: allow-multiple
# Sourced by quarto-publish/render-site.sh and preview/render-site.sh. It sits
# in per_file/ because both cluster jobs copy that directory.
#
# Quarto files a page's frozen result by output extension, so html and revealjs
# share `execute-results/html.json`, and revealjs hides code by default. A
# project render of the slides before the html one froze a result with no code,
# which the html render then reused (gha#2540). So the slides pass gets the
# frozen results as they were, and they are put back when it ends.
# Later formats still render last, since their copy of a shared file wins.

FROZEN_RESULTS_STASH=""

# frozen_results_stash PROJECT FORMAT [LATER_FORMAT ...]
# Set the frozen results aside when FORMAT is slides and html, or an
# extension of it such as acm-html, comes after it.
frozen_results_stash() {
  local project="$1" fmt="$2"
  shift 2
  case "$fmt" in revealjs | *-revealjs) ;; *) return 0 ;; esac
  case " $* " in *" html "* | *"-html "*) ;; *) return 0 ;; esac
  FROZEN_RESULTS_PROJECT="$project"
  FROZEN_RESULTS_STASH=$(mktemp -d)
  if [ -d "$project/_freeze" ]; then
    cp -a "$project/_freeze" "$FROZEN_RESULTS_STASH/"
  fi
}

# Put the stashed results back, if any. Safe to call twice, so an EXIT trap can
# call it too: a cache saved after a failed render must not hold the slides'.
frozen_results_restore() {
  [ -n "$FROZEN_RESULTS_STASH" ] || return 0
  rm -rf "${FROZEN_RESULTS_PROJECT:?}/_freeze"
  if [ -d "$FROZEN_RESULTS_STASH/_freeze" ]; then
    cp -a "$FROZEN_RESULTS_STASH/_freeze" "$FROZEN_RESULTS_PROJECT/"
  fi
  rm -rf "$FROZEN_RESULTS_STASH"
  FROZEN_RESULTS_STASH=""
}
