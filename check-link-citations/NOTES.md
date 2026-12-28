# Notes: `check-link-citations`

## Design

- `check-link-citations/` (Python, stdlib only, from Morrison-Lab/ai-config#6605) flags a sentence that ends in parentheses holding only links to outside web pages, in a repository that keeps a bibliography.
  It loads `check-write-idiom`'s engine like `check-swallowed-citations`, so keep `check-write-idiom` and `check-common` beside it.
  It reads `.qmd` files only, because the lab's `.md` files are guides that link instead of citing.
  It passes a repository where `git grep` finds no `bibliography:` key.
  It blocks by default (`fail: true`).
  Measured 2026-12-28 with `whole-tree: true` over 15 sites: 20 hits, of which 18 credit a source and 2 (an lds link to Quarto's speaker view, a psc link to a GitLab group) send the reader to a page.
  The allow comment needs a reason: `<!-- check-link-citations: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CLC_` prefix.

## Tests

`check-link-citations/tests/test_check_link_citations.py` is a pytest suite over
the flagged forms (one link, several links, "see", a URL that holds parentheses),
the unflagged ones (a link in the sentence, other words in the parentheses, a citation on the line, a skipped host),
the skips (fences, spans, comments, front matter, and the allow comment, whose reason is required),
the repository with no bibliography, `main()`'s exit codes, the diff scoping,
and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `link-citations` job in `_selftest-content-checks-2.yml`, followed by real
`uses: ./check-link-citations` calls over a staged page.
