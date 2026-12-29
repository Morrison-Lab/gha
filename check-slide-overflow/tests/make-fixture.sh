#!/usr/bin/env bash
# Writes a fixture site for check-slide-overflow into "$1".
# The decks carry a small stand-in for the reveal.js API (getSlides, slide,
# getIndices, getScale, getConfig, isReady), so the check runs without
# reveal.js itself. tall-slides.html has two slides taller than the 700px
# frame; short-slides.html has none. tall-slides.html ends with two reference
# lists: one alone, which must pass, and one below a block that is too tall by
# itself, which must be reported at that block's height.
#
# Each slide of wide-slides.html but the last holds one thing that runs past an
# edge by its own number of pixels, which wide-expected.txt lists. The deck is
# shown at half size, so those numbers also test the scale. The last slide must
# pass: its two code blocks are wide but in a box that scrolls, its image is
# cropped on purpose, its formulas' copies for screen readers and its speaker
# note are never shown, and its full-width table is moved aside only until its
# fragment is shown.
#
# With "$2", also writes there a site whose decks load a math library that is
# missing: mathjax-slides.html and katex-slides.html, where no formula is ever
# typeset, and partial-slides.html, where one of two is not. In its
# stuck-slides.html, MathJax 2's queue never finishes. Its plain-slides.html
# loads no math library, so its formula is as it should be.
set -euo pipefail
out="${1:?usage: make-fixture.sh <dir> [<untypeset-dir>]}"
mkdir -p "$out/chapters"

# deck <slides> [<scale>]
deck() {
  local scale="${2:-1}"
  cat <<EOF
<!doctype html><html><head><meta charset="utf-8"><style>
body{margin:0} section{width:1050px}
.slides{transform:scale($scale);transform-origin:0 0}
.fragment.fade-left{transform:translate(40px,0)}
.fragment.zoom-in{transform:scale(.1)}
</style></head><body><div class="slides">$1</div><script>
window.Reveal = (() => {
  const slides = () => [...document.querySelectorAll(".slides > section")];
  return {
    isReady: () => true,
    getConfig: () => ({ height: 700 }),
    getScale: () => $scale,
    getSlides: slides,
    getIndices: (s) => ({ h: slides().indexOf(s), v: 0 }),
    slide: (h) => slides().forEach((s, i) => { s.style.display = i === h ? "block" : "none"; }),
  };
})();
</script></body></html>
EOF
}

# slide <title> <content>
slide() { printf '<section><h2>%s</h2>%s</section>' "$1" "$2"; }

# box <width>: the innermost part of a formula
box() { printf '<span style="display:inline-block;width:%spx;height:40px">x</span>' "$1"; }

# mathjax4 <width>
mathjax4() { printf '<mjx-container style="display:block"><mjx-math>%s</mjx-math></mjx-container>' "$(box "$1")"; }

refs='<div id="refs" class="references csl-bib-body" style="height:3000px">list</div>'
tall="$(slide 'Fits' '<div style="height:300px">short</div>')"
tall+="$(slide 'Too long' '<div class="remark" id="rem-long" style="height:950px">long</div>')"
tall+="$(slide 'References' "$refs")"
tall+="$(slide 'Reading and references' "<div style=\"height:900px\">long</div>$refs")"
deck "$tall" > "$out/chapters/tall-slides.html"
deck "$(slide 'Fits' '<div style="height:300px">short</div>')" \
  > "$out/chapters/short-slides.html"

hidden='position:absolute;clip:rect(1px,1px,1px,1px);width:1400px;height:40px'
image='<svg xmlns="http://www.w3.org/2000/svg" width="1400" height="40"></svg>'
wide="$(slide 'MathJax 4' "$(mathjax4 1150)")"
# MathJax 2 has replaced the TeX here, but its queue finishes later.
wide+="$(slide 'MathJax 2' '<span class="math display" id="queued"><div class="MathJax_Display MathJax_Processing"></div></span>')"
wide+="$(slide 'KaTeX' "<span class=\"katex-display\" style=\"display:block\"><span class=\"katex\" style=\"display:block\">$(box 1170)</span></span>")"
wide+="$(slide 'Table' '<table style="width:1180px"><tr><td>x</td></tr></table>')"
wide+="$(slide 'Image' '<img alt="" style="display:block;width:1190px;height:40px" src="data:image/gif;base64,R0lGODlhAQABAAAAACw=">')"
wide+="$(slide 'Column' "<div class=\"column\" style=\"width:500px;overflow-x:auto\">$(mathjax4 650)</div>")"
wide+="$(slide 'Zoom-in fragment' "<div class=\"fragment zoom-in\">$(mathjax4 1210)</div>")"
wide+="$(slide 'Typeset late' '<span class="math display" id="late">\[x\]</span>')"
wide+="$(slide 'Not too wide' "
<pre style=\"overflow:auto\"><code style=\"display:block;width:1400px\">long</code></pre>
<div class=\"sourceCode\" style=\"overflow:auto\"><pre><code style=\"display:block;width:1400px\">long</code></pre></div>
<div style=\"overflow:hidden\">$image</div>
<mjx-container style=\"display:block\"><mjx-assistive-mml style=\"$hidden\">x</mjx-assistive-mml></mjx-container>
<span class=\"katex\"><span class=\"katex-mathml\" style=\"$hidden\">x</span></span>
<div class=\"fragment fade-left\"><table style=\"width:100%\"><tr><td>x</td></tr></table></div>
<aside class=\"notes\"><pre style=\"width:1400px\">note</pre></aside>")"
mathjax2="<div class=\"MathJax_Display\"><span class=\"MathJax\" style=\"display:block\"><span class=\"math\">$(box 1160)</span></span></div>"
late="<script>
setTimeout(() => { document.getElementById('late').innerHTML = '$(mathjax4 1220)'; }, 2000);
const queue = new Promise((resolve) => setTimeout(() => {
  document.getElementById('queued').innerHTML = '$mathjax2';
  resolve();
}, 4000));
window.MathJax = { Hub: { Queue: (callback) => queue.then(callback) } };
</script>"
{ deck "$wide" 0.5; printf '%s\n' "$late"; } > "$out/chapters/wide-slides.html"
cat > "$out/wide-expected.txt" <<'EOF'
MathJax 4 100
MathJax 2 110
KaTeX 120
Table 130
Image 140
Column 150
Zoom-in fragment 160
Typeset late 170
EOF

# A page that is not a deck must be ignored.
printf '<!doctype html><html><body><div style="height:3000px">page</div></body></html>\n' > "$out/chapters/tall.html"

if [ -n "${2:-}" ]; then
  mkdir -p "$2"
  missing() { printf '<script src="missing/%s.js"></script>' "$1"; }
  deck "$(slide 'MathJax' '<span class="math display">\[x\]</span>')$(missing mathjax)" > "$2/mathjax-slides.html"
  # Pandoc writes no delimiters for KaTeX.
  deck "$(slide 'KaTeX' '<span class="math display">x</span>')$(missing katex)" > "$2/katex-slides.html"
  deck "$(slide 'Plain' '<span class="math inline">1</span>')" > "$2/plain-slides.html"
  stuck="<script>
document.getElementById('begun').innerHTML = '$(mathjax4 100)';
window.MathJax = { Hub: { Queue: () => {} } };
</script>"
  deck "$(slide 'Stuck' '<span class="math display" id="begun">\[x\]</span>')$stuck" > "$2/stuck-slides.html"
  half="<script>document.getElementById('done').innerHTML = '$(mathjax4 100)';</script>"
  deck "$(slide 'Half typeset' '<span class="math display" id="done">\[y\]</span><span class="math inline">\(x\)</span>')$(missing mathjax)$half" \
    > "$2/partial-slides.html"
fi
