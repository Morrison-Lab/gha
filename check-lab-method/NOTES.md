# Notes: `check-lab-method`

## Design

- `check-lab-method/` (Python, stdlib only, gha#3078, from gha#2687 and psw's rule "Write labs for both languages and any computer") warns when a lab section's `exr-` divs never use the method the section's heading names.
  It reads `check-common` (diff scoping, includes) beside it, so keep that directory.
  Its env vars use the `CLM_` prefix.
- **The heading-to-method mapping is a heuristic**, so the check is warn-only by default (`fail: false`) and diff-scoped.
  Measured 2026-12-28 with `CLM_WHOLE_TREE=true` over lds (12 pages, 47 sections) and sds (1 page, 5 sections): two warnings, both wrong, because the exercises used the method under another name (gha#3079).
  `DEFAULT_TERMS` holds those names, and the same run now gives none, so no real hit has been seen and the default stays warn-only.
  Add a name there only for a measured wrong warning that any site could meet.
  A caller adds its own through `terms`.
- **Callers.**
  The `content-checks` bundle runs this check, so a repository that calls the bundle needs no caller of its own.
- **Stem rule.**
  A heading's content words are what is left after `STOPWORDS`.
  A word matches an exercise word that starts the same, after `stem()` drops up to three trailing letters of a word of five or more.
  So "clustering" matches "cluster", and `lda(` matches a heading about LDA.
  A new stop word makes the check miss every section that uses it, so add one only when a measured wrong warning needs it, or let a caller add it through `stopwords`.
- **Exemption reach.**
  `<!-- lab-method-ok: reason -->` exempts a section when it sits on the heading line or within the three lines after it (`EXEMPT_REACH`), and the search stops at the next heading or div opener.
  A comment with no reason does not exempt.
- **A heading inside a div that is not an exercise** (such as `.content-visible`) opens no section, so it is never flagged.
  That is a miss, not a wrong warning, which fits a warn-only check.
- **An umbrella heading defers to its subsections**: "Classification" is not flagged when its "LDA" and "KNN" subsections each use their method.

## Tests

- Run `python3 -m pytest check-lab-method/tests`.
- Keep a test for each of these, since each one was a wrong warning in the first review of gha#3078: a heading inside an exercise or callout div, front matter, an HTML comment, `$...$` in a heading, a hyphenated name (K-means), a plural acronym (SVMs), an umbrella heading, and a `/`-rooted include.
- The `stopwords` and `prefixes` inputs each have a test that reaches the script through `main()`, and one that reads `action.yml` and the reusable workflow, so a renamed environment variable or a dropped `with:` line fails a test.
- CI adds the `lab-method` job in `_selftest-content-checks-2.yml`, which stages a lab page at runtime in `_ci-lab-method/`, runs the composite on it, and expects the failure.
