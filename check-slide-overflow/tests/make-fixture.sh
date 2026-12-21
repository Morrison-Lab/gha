#!/usr/bin/env bash
# Writes a two-deck fixture site for check-slide-overflow into "$1".
# The decks carry a small stand-in for the reveal.js API (getSlides, slide,
# getIndices, getScale, getConfig, isReady), so the check runs without
# reveal.js itself. tall-slides.html has one slide 1000px tall in a 700px
# frame; short-slides.html has none.
set -euo pipefail
out="${1:?usage: make-fixture.sh <dir>}"
mkdir -p "$out/chapters"

stub='<script>
window.Reveal = (() => {
  const slides = () => [...document.querySelectorAll(".slides > section")];
  return {
    isReady: () => true,
    getConfig: () => ({ height: 700 }),
    getScale: () => 1,
    getSlides: slides,
    getIndices: (s) => ({ h: slides().indexOf(s), v: 0 }),
    slide: (h) => slides().forEach((s, i) => { s.style.display = i === h ? "block" : "none"; }),
  };
})();
</script>'

deck() {
  printf '<!doctype html><html><head><meta charset="utf-8"><style>body{margin:0} section{width:1050px}</style></head><body><div class="slides">%s</div>%s</body></html>\n' "$1" "$stub"
}

deck '<section><h2>Fits</h2><div style="height:300px">short</div></section><section><h2>Too long</h2><div class="remark" id="rem-long" style="height:950px">long</div></section>' \
  > "$out/chapters/tall-slides.html"
deck '<section><h2>Fits</h2><div style="height:300px">short</div></section>' \
  > "$out/chapters/short-slides.html"
# A page that is not a deck must be ignored.
printf '<!doctype html><html><body><div style="height:3000px">page</div></body></html>\n' > "$out/chapters/tall.html"
