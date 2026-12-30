# Notes: `check-crossref-targets`

## Design

- `check-crossref-targets/` (Python, stdlib only, from csci201g#452) flags a Quarto crossref whose id nothing defines, which the render prints as `?@id`, and a link to such an id, `[text](#id)`, which goes nowhere and which no build reports (gha#1273).
  `check-quarto-links` covers a link that names the page, `[text](page.qmd#id)`.
  It generalizes the dangling-crossref part of csci201g's `tools/check_exercise_titles.py` to every crossref prefix and to websites.
- Two scopes.
  `document` asks for the id in the same document, as Quarto numbers a crossref only inside the document it renders: the case for homework and exams.
  `site`, the default, asks for it in any `.qmd` or `.md` file under the repository, submodules included, since a site's cross-page-refs filter resolves an id on another page.
- A document is a matched `.qmd` whose name does not start with `_`, read with its includes expanded by `build-dependency-graph`'s `expand_traced`, so keep `build-dependency-graph` and `check-common` beside it.
- Like `check-example-placement`, it reads the tree at HEAD and at the merge base (`check-common/basetree.py`) and reports the findings the base lacks, matched by document, id, and the line's text.
  A crossref that a dropped include or a renamed id leaves dangling sits on a line no diff touches, which is why it is not line-scoped.
- A numbered subfigure id (`fig-x-2`) counts as defined when its chunk label (`fig-x`) is, and `lst-label:` defines an id too.
  Both were wrong hits in the first scan (mcs subfigures, lds listings).
- Measured 2026-12-26 with `whole-tree: true`, site scope, after those two fixes: no findings in mcs, dsc, ifp, csci201, psw, sds, mds, pds, lds, or acc.
  csci201g in document scope over its assessment folders: no findings, as its own check also reports.
- Links were measured the same way on 2026-12-27, on the `main` of fifteen sites.
  lds had four findings, each a dead link on its published pages, and the others none.
  A stale rme checkout had eleven more, all to one renamed id that rme has fixed since.
- An `aliases="def-old"` attribute defines the ids it lists, since qwx's cross-page-refs filter sends them to the div.
- A crossref inside a formula is a finding too, defined or not, in a document that does not load qwx's `math-xrefs.lua` (gha#3238).
  Quarto resolves none there, so rme's page on additive models printed `@eq-edf-sensitivity-one` to readers.
  It is a rule here rather than a new check because it asks the same question, whether the crossref resolves, of the same documents.
- `check-common/quarto_filters.py` decides whether a document loads the filter.
  It parses the front matter and each config file with PyYAML, follows `metadata-files`,
  and looks in each extension that the document uses as a filter, a format, or a project type.
  Vendoring an extension is not enough: rme vendors qwx and loads two of its other filters by path.
  The first version read the YAML line by line and missed four valid spellings, so do not go back to that.
  A site that loads the filter for one format or one profile counts as loading it, and so misses the others.
  When a config file is not valid YAML, no formula is reported.
- A document that loads the filter passes whatever the id,
  although the filter leaves a figure, a table, a section, or an equation on another page as written, and logs a warning in the render.
- `formulas.py` reads a whole paragraph by the rules of Pandoc's Markdown reader,
  since a price such as `$5`, or a shell's `$$`, opens a formula only when something closes it.
  Code spans are filled with letters there, because a space before the closing `$` of ``$`r b`$`` would shift every later pair.
  `mdmask.math_spans` reads one line at a time and cannot tell.
  Compared with `quarto pandoc -t json` on 2026-12-30 over 700 pages of the sites, it found the same 734 ids in formulas.
  Not handled: a formula in an indented code block, in a fence inside a blockquote, or in raw HTML such as `<pre>` is read as a formula.
- A pragma above a `$$` display covers all of it, because a comment inside the display would be part of the formula.
- Measured 2026-12-30 with `whole-tree: true` on fifteen sites: the two ids in rme, and no other change from the version before.
  Five other sites (lads, mds, pds, sds, vcods) hold 733 ids inside formulas and load the filter.
- It warns by default (`fail: false`), since in site scope an id can come from a submodule that the run did not check out.
- The allow comment needs a reason: `<!-- check-crossref-targets: allow: <reason> -->`, on the crossref's line or the line before.
- Its env vars use the `CXT_` prefix.

## Tests

`check-crossref-targets/tests/test_check_crossref_targets.py` is a pytest suite.
It covers each way of defining an id, links, what is not a crossref (code, comments, front matter, email addresses, cross-site refs), formulas (displays, inline math, prices, each way of loading the filter, and the lookalikes that do not load it), the pragma, both scopes, the merge-base comparison in a scratch git repository, the skip with no base, and the defaults of the script, `action.yml`, and the reusable workflow.
CI runs it in the `crossref-targets` job in `_selftest-content-checks-2.yml`, followed by real `uses: ./check-crossref-targets` calls over a staged page.
