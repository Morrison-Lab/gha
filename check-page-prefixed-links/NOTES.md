# Notes: `check-page-prefixed-links`

## Design

- `check-page-prefixed-links/` (Python, stdlib only, ai-config#7498) flags an added link that names a page in front of an id.
  It came from pds#707 (Ezra: "why still using page based crossrefs"), which added 58 such links.
  lds had the same check in its own `tools/` since 2026-11-26, where no other site could use it.
- It runs only where the site's Quarto config lists a filter that finds an id's page.
  Elsewhere a bare link to another page is dead, so advice to drop the page name would break the link.
- Only a filter at the top level of the config, or under `format: html:`, turns the check on (gha#3188).
  On 2026-12-29 seven sites (mds, lads, acc, itds, ids, psw, and psc) listed `cross-page-refs.lua` only under `pdf` and `docx`,
  so their web pages did not run it.
  The script reads the config by its indentation, since it uses only the standard library.
  It does not read a filter list written on one line, `filters: [a, b]`, so the check skips there.
- It indexes ids much as the site's filter does, so that the bare link it advises works.
  Known gap: an id only in content hidden from the website counts as held, though lds's index leaves it out.
  Some ids are not read, so their links are missed: qwx's `aliases`, lds's `gl-` glossary ids, and an id on a code fence.
  `cross-page-refs.lua` (qwx, as of 0.11.2) reads fenced divs and `sec-` headings.
  lds's `site-xrefs.lua` also reads equations, chunk labels, and more.
  When either filter learns a new kind of id, change `ids_of` with it.
- An id that two pages hold keeps its page name, since the page name picks the target.
- A link the diff also deletes is not new, so a reflowed line does not bring old links into scope.
  Each deleted copy excuses one added copy.
- `whole-tree` counts what a site holds; the old links are filed as issues, not fixed here.
- Its env vars use the `CPP_` prefix.

## Tests

`check-page-prefixed-links/tests/test_check_page_prefixed_links.py` is a pytest suite over throwaway git sites.
It covers the filters that turn the check on, where the config lists them, the ids each one finds,
includes, ids that two pages hold, code, comments,
moved links, the allow comment with its required reason, the skips, `main()`'s exit codes,
and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `page-prefixed-links` job in `_selftest-content-checks-2.yml`,
followed by real `uses: ./check-page-prefixed-links` calls over a committed page.
