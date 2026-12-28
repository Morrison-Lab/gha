# Notes: `check-links`

## Design

  `check-links/` bundles `lychee.default.toml`;

  `classify-lychee-results.py` reads lychee's English error text,
  since its JSON report has no error kind.
  `_UNREACHABLE_RE` lists the wordings that mean the host did not answer,
  copied from `lychee-lib/src/utils/reqwest.rs` at lychee 0.24.2 (gha#3120).
  A missing host name also gets the words "Connection failed",
  so `missing_host()` looks the name up (gha#3121).
  When the pinned lychee version changes, compare the list with that file again:
  a wording that is missing fails `main` and files a false "Broken links" issue.
