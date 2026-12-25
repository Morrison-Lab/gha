#!/usr/bin/env bash
# The "Plan the cluster render" step of preview/action.yml: writes the `steps`
# output for condor-batch from the render step's environment variables.
# The job has no runner environment, so each variable becomes a quoted
# assignment on the command line (gha#1618).
set -euo pipefail
cp "$GITHUB_ACTION_PATH/render-site.sh" .gha-render-site.sh
# redirect-stubs.py imports per_file/ from its own directory.
rm -rf .gha-stubs
mkdir -p .gha-stubs
cp "$GITHUB_ACTION_PATH/../quarto-publish/redirect-stubs.py" .gha-stubs/
cp "$GITHUB_ACTION_PATH/../quarto-publish/render-per-file.py" .gha-stubs/
cp -r "$GITHUB_ACTION_PATH/../quarto-publish/per_file" .gha-stubs/per_file
rm -rf .gha-stubs/per_file/__pycache__
cp "$GITHUB_ACTION_PATH/../quarto-publish/install-cluster-r-packages.R" .gha-install-r-packages.R
cp "$GITHUB_ACTION_PATH/../scripts/hold-knitr.R" .gha-hold-knitr.R
assign=""
for name in PROJECT_PATH RENDER_PROFILE OUTPUT_DIR FORMATS SKIP_DOCX \
  DOCX_TRACKED_CHANGES TINYTEX HAS_LABEL_PDF HAS_LABEL_DOCX \
  HAS_LABEL_REVEALJS SETUP_JULIA INCREMENTAL_MODE INCREMENTAL_PAGES \
  SKIP_PROJECT_RENDER PER_FILE_FORMATS PER_FILE_JOBS PER_FILE_WITHOUT_LABEL PER_FILE_PAGES PER_FILE_UNDECLARED; do
  assign+=" $name=$(printf '%q' "${!name}")"
done
# The image has its own R library, so install the caller's `r-packages` that
# it lacks into a library in the job's scratch directory first (gha#2007),
# and put knitr 1.52 there when the installed knitr is broken (gha#2733).
install=""; rlib=""
if [ -n "${R_PACKAGES:-}" ]; then
  printf '%s\n' "$R_PACKAGES" > .gha-r-packages.txt
  install="Rscript .gha-install-r-packages.R \"\$PWD/.gha-rlib\" .gha-r-packages.txt && Rscript .gha-hold-knitr.R \"\$PWD/.gha-rlib\""
  rlib=" R_LIBS=\"\$PWD/.gha-rlib\""
fi
# A PDF render needs a writable TeX cache under the checkout.
render="mkdir -p \"\$PWD/.texvar\" && env TEXMFVAR=\"\$PWD/.texvar\" TEXMFCACHE=\"\$PWD/.texvar\"$rlib$assign REDIRECT_STUBS_SCRIPT=.gha-stubs/redirect-stubs.py PER_FILE_SCRIPT=.gha-stubs/render-per-file.py bash .gha-render-site.sh"
# condor-batch bundles two or more steps; the second one fails the job when
# the render left no output directory.
check="test -d $(printf '%q' "$PROJECT_PATH/$OUTPUT_DIR")"
{
  echo "steps<<GHA_CLUSTER_STEPS"
  [ -z "$install" ] || echo "$install"
  echo "$render"
  echo "$check"
  echo "GHA_CLUSTER_STEPS"
} >> "$GITHUB_OUTPUT"
