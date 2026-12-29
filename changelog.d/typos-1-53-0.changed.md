- `check-typos` now installs crate-ci/typos 1.53.0 by default, up from 1.52.2 (gha#3137).
  The release only updates the dictionary.
  It finds the same 103 misspellings in this repository as 1.52.2.
  A caller that sets only one of `version` and `checksums-sha256` must set both.
