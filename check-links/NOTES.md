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

  `_BAD_CERTIFICATE_RE` lists the wordings of a wrong or expired certificate, from the same file (gha#3460).
  Such a link is a warning only in a pull request that does not add it.
  A run with no diff base fails on it, unlike on an unreachable host,
  because a certificate fault often lasts for days and somebody should see it.

  `site_is_down()` asks a host for its home page after a 404 (gha#3201).
  A home page that is a 404 too means that the site is down:
  link.springer.com answered 404 for every address on 2026-12-29.
  A host that never had a home page looks the same,
  so a dead link there blocks only the pull request that adds it.
  The request goes to a host that lychee has just asked for the link itself,
  so it reaches nothing that a link in a pull request could not reach already.

## Quarto files

From [0.25.0](https://github.com/lycheeverse/lychee/releases/tag/lychee-v0.25.0),
lychee parses `.qmd` and `.Rmd` files as Markdown.
On its own, it then gives three kinds of wrong result, each measured on 2026-12-28 (gha#3136):

- It resolves a relative link from the directory of the file that holds the link,
  but Quarto resolves a link in an included file from the page that includes it.
  psw had 497 false "File not found" reports, and none with 0.24.2.
- It skips links in math, such as an `\href` beside a derivation step.
  `include_verbatim` does not bring them back.
- With `include_fragments` set, it looks for the anchor of a `page.qmd#fig-1` link from an `.md` or `.html` file,
  and does not find the ids of Quarto's divs and figures.

So `quarto_anchor()` in `classify-lychee-results.py` drops the reports of the third kind,
since lychee reads a link's target without the preprocessor.
It goes by the extension in the link, so it does not cover a config that reaches a Quarto file
through `fallback_extensions` or `index_files`.
GitHub code search found no lab repository with such a config on 2026-12-28.
For the first two, `quarto-as-plain-text.sh` escapes the punctuation in those files, and lychee sees only text.
With it, 0.25.0 found the same links on the same lines as 0.24.2 without it,
in all of psw (694 links) and gha (1553 links).
Do not replace it with a filter on "File not found" reports, which would not restore the math links.

It runs once for every file, not only for Quarto files, at about 3 ms each:
1500 small HTML files took 5 s instead of 0.1 s.

## Changing the lychee version

Change the default in `install-lychee.sh`, its pins, and `lycheeVersion` in `action.yml`;
`run-install-lychee-tests.sh` fails when they differ.
`lychee-action` v2.9.0 installs 0.24.2 unless `lycheeVersion` says otherwise.
Compare the wordings with `reqwest.rs`, and "Cannot find fragment" with `lychee-lib/src/types/error.rs`.
Compare the links that each version finds
(`--offline -vv --format json`) on a Quarto site.

## Tests

`test_quarto_as_plain_text.py` tests the script alone.
In CI, the `quarto` case of the `links-5xx` job runs it with the real lychee:
it fails when a relative link is reported, when a link in math is not,
or when the script itself fails.
