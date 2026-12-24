# Notes: `check-bitmap-figures`

## Design

- `check-bitmap-figures/` (Python, stdlib only, Morrison-Lab/lds#3086) flags a new bitmap figure where a script-generated vector graph would do (Ezra, 2026-11-21): a bitmap file the diff adds, an added image reference to one, and an added raster figure device (`fig-format: png`, `dev: png`, or a `ggsave()` or `savefig()` call that writes a bitmap).
  Images, `<img>` tags, fences, and HTML comments count only in a markup file (`.qmd`, `.Rmd`, `.md`, `.html`).
  A script or YAML file is read as code, for `include_graphics()` and the devices.
  `paths-ignore` allows a screenshot directory, both its files and references that resolve into it.
  It takes the diff model of `check-exm-figures` (moved lines exempt, skip-not-fall-back), finds added files with `git diff --diff-filter=A -M` so a rename is not new, and blocks by default (`fail: true`).
  It takes its fence and comment parsing from `check-one-div-per-subfile`, and its git helpers and code-span masking from `check-common`, so keep the three directories together.
  The allow comment needs a reason, on the flagged line or the line above: `<!-- check-bitmap-figures: allow: <reason> -->`.
  Its env vars use the `CBF_` prefix.

## Tests

`check-bitmap-figures/tests/test_check_bitmap_figures.py` is a pytest suite over
each of the three findings (a new bitmap file, a reference, and a raster device),
and over the clean forms beside them (an SVG, a reference in a fence, comment, or code span,
a Markdown image in a script, a renamed bitmap, and a moved line).
It also covers the allow comment with its required reason.
It covers `paths-ignore` over both files and image targets.
It covers diff scoping in throwaway git repos, the skip,
and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `bitmap-figures` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-bitmap-figures` calls over a staged image and page.
