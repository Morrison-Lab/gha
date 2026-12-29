# Notes: `check-nav-sync`

## Design

- `check-nav-sync/` (Python, PyYAML, gha#2398) fails when a website's navbar menus and sidebar sections list different pages, order, or names.
  It reads the whole config file, since a page added to one list leaves the other list's lines untouched.
  It walks the YAML node tree, which keeps line numbers and repeated keys.
  It has no `base-ref` input, so `content-checks` does not run it: a site opts in with its own caller.
  Its env vars use the `NAVS_` prefix.
  A menu header (text, no link or list) also files the pages after it under its text, and a page above every header as top-level, so ifp's one "Modules" menu matches its sidebar sections (gha#2902).
  The menu's own name still matches, because csci201's menus carry headers while its sidebar uses the menu names.
  A section number in front of a name is not compared, because vcods numbers its sidebar sections and not its menus (gha#2800).
  A sidebar with no sections at all is compared by page and order only, because cie lists its pages flat (gha#2800).

## Tests

`check-nav-sync/tests/test_check_nav_sync.py` is a pytest suite over
each difference the check reports, nested sections, several sidebars, the `ignore` input,
the choice of config file, and a file it cannot read.
CI runs it in the `nav-sync` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-nav-sync` calls over a staged site.
