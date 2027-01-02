- `check-stranded-transitions` reads a page that opens with a `---` slide break and a blank line.
  It took the whole page for front matter, so it missed a stranded transition there,
  and it reported an old one when a pull request changed the slide break.
  `check-callout-setup` and `check-crossref-targets` no longer take such a page's first lines for front matter
  ([#3457](https://github.com/Morrison-Lab/gha/issues/3457)).
