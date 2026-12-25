#!/usr/bin/env bash
# Writes a fixture site for check-accessibility into "$1".
# chapters/clean.html passes axe-core's WCAG 2.1 AA rules.
# chapters/bad.html has one image with no alt text (axe rule image-alt).
# chapters/preview.html carries the banner and change highlight that gha's
# preview adds, and the other-formats banner qwt's sites add, each with a
# contrast failure, so it passes only when the default remove-selectors and
# unwrap-selectors strip them (gha#2545, gha#2843).
# chapters/bad-slides.html would fail too, but deck files are skipped by default.
# site_libs/ is skipped as well.
set -euo pipefail
out="${1:?usage: make-fixture.sh <dir>}"
mkdir -p "$out/chapters" "$out/site_libs"

page() {
  printf '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>%s</title></head><body><main><h1>%s</h1>%s</main></body></html>\n' "$1" "$1" "$2"
}

pixel='data:image/gif;base64,R0lGODlhAQABAAAAACw='
page 'Clean page' '<p>Plain text.</p>' > "$out/chapters/clean.html"
page 'Bad page' "<p>Plain text.</p><img src=\"$pixel\">" > "$out/chapters/bad.html"
banner='<div class="preview-page-changes-banner"><p style="color: #bbbbbb;">Preview changes.</p></div>'
# The other-formats banner that qwt's add-page-banners.py adds (gha#2843).
formats='<div class="preview-page-formats-banner"><p style="color: #bbbbbb;">Other formats.</p></div>'
mark='<mark class="preview-text-added" style="background-color: #000000; color: #222222;">added</mark>'
page 'Preview page' "$banner$formats<p>Plain text with $mark words.</p>" > "$out/chapters/preview.html"
page 'Bad deck' "<img src=\"$pixel\">" > "$out/chapters/bad-slides.html"
page 'Library' "<img src=\"$pixel\">" > "$out/site_libs/lib.html"
