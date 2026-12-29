# Notes: `check-links`

## Design

  `check-links/` bundles `lychee.default.toml`;

  `classify-lychee-results.py` reads lychee's English error text,
  since its JSON report has no error kind.
  `_UNREACHABLE_RE` lists the wordings that mean the host did not answer,
  copied from `lychee-lib/src/utils/reqwest.rs` at lychee 0.25.0 (gha#3120).
  A missing host name also gets the words "Connection failed",
  so `missing_host()` looks the name up (gha#3121).
  When the pinned lychee version changes, compare the list with that file again:
  a wording that is missing fails `main` and files a false "Broken links" issue.

## Quarto files

  From [0.25.0](https://github.com/lycheeverse/lychee/releases/tag/lychee-v0.25.0),
  lychee parses `.qmd` and `.Rmd` files as Markdown.
  That broke two things, both measured on 2026-12-28 (gha#3136):

- It resolves a relative link from the directory of the file that holds the link,
  but Quarto resolves a link in an included file from the page that includes it.
  psw had 497 false "File not found" reports, and none with 0.24.2.
- It skips links in math, such as an `\href` beside a derivation step.
  `include_verbatim` does not bring them back.

  So `quarto-as-plain-text.sh` escapes the punctuation in those files, and lychee sees only text.
  With it, 0.25.0 found the same links on the same lines as 0.24.2 without it,
  in all of psw (694 links) and gha (1553 links).
  Do not replace it with a filter on "File not found" reports, which would not restore the math links.

  It runs once per file, which took 6 s for gha's 1553 links instead of 0.3 s.

## Changing the lychee version

  Change the default in `install-lychee.sh`, its pins, and `lycheeVersion` in `action.yml`;
  `run-install-lychee-tests.sh` fails when they differ.
  `lychee-action` v2.9.0 installs 0.24.2 unless `lycheeVersion` says otherwise.
  Compare the wordings with `reqwest.rs`, and compare the links that each version finds
  (`--offline -vv --format json`) on a Quarto site.

## Tests

  `test_quarto_as_plain_text.py` tests the script alone.
  In CI, the `quarto` case of the `links-5xx` job runs it with the real lychee:
  it fails when a relative link is reported, or when the link in math is not.
