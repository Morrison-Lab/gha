#!/usr/bin/env bash
# Writes a three-deck fixture site for check-slide-overflow into "$1".
# The decks carry a small stand-in for the reveal.js API (getSlides, slide,
# getIndices, getScale, getConfig, isReady), so the check runs without
# reveal.js itself. tall-slides.html has one slide 1000px tall in a 700px
# frame; short-slides.html has none. In wide-slides.html, one slide has a formula
# 1400px wide in a 1050px slide, once as MathJax 4 writes it and once as MathJax 2
# does. Its last slide must pass: its code is as wide but in a box that scrolls,
# its formula's copy for screen readers and its speaker note are never shown, and
# its full-width table is moved aside only until its fragment is shown.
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
formula='<mjx-container style="display:block"><mjx-math style="display:inline-block;width:1400px;height:40px">x</mjx-math></mjx-container>'
assistive='<mjx-container style="display:block;position:relative"><mjx-assistive-mml style="position:absolute;clip:rect(1px,1px,1px,1px);width:1400px;height:40px">x</mjx-assistive-mml></mjx-container>'
code='<div class="sourceCode"><pre style="overflow:auto"><code style="display:block;width:1400px">long</code></pre></div>'
formula2='<div class="MathJax_Display" style="text-align:center"><span class="MathJax"><span style="display:inline-block;width:1400px;height:40px">x</span></span></div>'
fragment='<div class="fragment fade-left" style="transform:translate(40px,0)"><table style="width:100%"><tr><td>x</td></tr></table></div>'
deck "<section><h2>Too wide</h2>$formula</section><section><h2>Too wide, MathJax 2</h2>$formula2</section><section><h2>Not too wide</h2>$code$assistive$fragment<aside class=\"notes\"><pre style=\"width:1400px\">note</pre></aside></section>" \
  > "$out/chapters/wide-slides.html"
# A page that is not a deck must be ignored.
printf '<!doctype html><html><body><div style="height:3000px">page</div></body></html>\n' > "$out/chapters/tall.html"
