# Notes: `check-callout-setup`

## Design

- `check-callout-setup/` (Python with PyYAML, from gha#3248) fails when a change adds a lab callout whose class the site's configuration does not set up.
- It reads the configuration with `check-common/quarto_filters.py`, which `check-crossref-targets` uses too.
- A setup found anywhere in the repository counts everywhere.
  A box often sits in a subfile, and working out every page that includes it would add a second include resolver for a rare case: a class set up on one page and used on another.
- `watch-callouts.lua` is not required for `.videos` and `.reading`.
  It makes a box foldable and gives it an id, and the box appears without it.
  A caller that wants it passes `classes: 'videos:watch-callouts.lua reading:watch-callouts.lua'`.
- An unknown class is not flagged, because a class can be styled in CSS or mark content for another tool.
- Its env vars use the `CALLOUT_SETUP_` prefix.

## Tests

`check-callout-setup/tests/test_check_callout_setup.py` is a pytest suite.
CI runs it in the `callout-setup` job in `_selftest-content-checks-2.yml`, followed by real `uses: ./check-callout-setup` calls on a fixture.
