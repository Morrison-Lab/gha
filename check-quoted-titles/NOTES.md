# Notes: `check-quoted-titles`

## Design

- `check-quoted-titles/` (Python, stdlib only, from csci201g#452) flags a quoted string whose text is the title of a titled div or section, where a crossref belongs.
  It generalizes the quoted-title part of csci201g's `tools/check_exercise_titles.py` from exercises to every listed id prefix and to websites.
- Titles come from every `.qmd` and `.md` file under the repository, submodules included, as in `check-crossref-targets`' site scope.
  A div's title is its `title="..."` attribute or the first heading inside it.
  A section's title is a heading that carries a listed id.
  Quotes come only from the files `globs` matches.
- `def` is not a default prefix, and `min-words` defaults to 5.
  The first scan with `def` and a two-word minimum found 46 hits across ten lab repositories, nearly all quoted terms ("if and only if", "random variable") or short phrases that a remark also has as its title.
  With the defaults, a whole-tree scan on 2026-12-26 found six:
  ifp's `functional-programming.qmd` and lds's `big-ideas` exercise and solution cite a remark and an exercise by their quoted titles (true hits);
  mcs's two proof-writing examples quote the statement that an example's title also is (a wrong hit, which the allow comment covers).
  dsc, csci201, psw, sds, mds, pds, acc, and macros had none.
- `group-separator` and `cue-words` carry csci201g's two question-bank rules.
  One flags a quote that starts with a known group ("Squares: ...").
  The other flags a quote with the separator before "above", "below", or "earlier".
  csci201g's assessments with `min-words: 1` and `group-separator: ': '` had no findings, as its own script reports.
- It compares the tree at HEAD with the tree at the merge base (`check-common/basetree.py`), as `check-crossref-targets` does.
  A finding the base lacks is reported.
  Findings are matched by their file and their quote.
  So renaming a title to one that a quote already names is reported too.
- It fails by default, as diff-scoped checks here do.
- The allow comment needs a reason: `<!-- check-quoted-titles: allow: <reason> -->`, on the quote's first line or the line before.
- Its env vars use the `CQT_` prefix.

## Tests

`check-quoted-titles/tests/test_check_quoted_titles.py` is a pytest suite.
It covers both kinds of div title, section titles, what is not read (code, comments, front matter, apostrophes), `min-words`, the group rules, the pragma, the merge-base comparison in a scratch git repository, the skip with no base, and the defaults of the script, `action.yml`, and the reusable workflow.
CI runs it in the `quoted-titles` job in `_selftest-content-checks-2.yml`, followed by real `uses: ./check-quoted-titles` calls over a staged page.
