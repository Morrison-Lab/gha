# Notes: `check-sources-record`

## Design

- `check-sources-record/` (Python, stdlib only, gha#2509) fails a PR that adds a new page (a file matching `pages`, default `chapters/*.qmd`, whose base name does not start with `_`) when the sources record (`sources-file`, default `data/sources.csv`) has no row whose `;`-separated `covers` field names it.
  The record is the open-materials survey that Morrison-Lab/ai-config's `shared/workflow/survey-open-materials.md` asks for before new course content (ai-config#6891).
  It also validates the record: the ten-column header, the field count, and the `kind` and `outcome` values, which a `none found` row may leave empty.
  In diff mode it reads the record only when the PR adds a page or edits the record, so a malformed record does not block unrelated work.
  A renamed page is not new, and a missing base skips rather than falling back.
  A file that another file matching `pages` includes is a partial, not a page (gha#2519).
  A page split off from existing pages is not new either (gha#2531): more than half of its lines of text must have left existing pages in the same diff.
  Code, comments, div fences, and lines of fewer than four words do not count, each removed line counts once, and text a changed or renamed page still holds is not moved.
  The text of a subfile the diff adds counts as the page's own, and a page with fewer than five counted lines is never a split.
  Measured on lds 2026-12-19: the new pages of the open page splits took 0.70 to 0.96 of their text from existing pages, and none of the 86 pages with five or more counted lines shared more than 0.38 with another.
  An `adapt-public` row whose `license` holds an `NC` or `SA` token needs that license text in each page it covers or a file the page includes (Ezra's per-item-notice decision of 2026-12-17, ai-config#6892); in diff mode a row is checked only when the PR changes the record, a covered page, or one of its includes.
  Measured 2026-12-17 with `whole-tree: true`, before any record existed: every page reported in mcs (27), ifp (41), csci201 (27), dsc (22), dsa (10), and afl (6), so a caller seeds `data/sources.csv` first.
  It blocks by default (`fail: true`).
  The allow comment needs a reason, anywhere in the page: `<!-- check-sources-record: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  It takes its git and file helpers from `check-common/diffscope.py`, so keep `check-common` beside it.
  Its env vars use the `CSR_` prefix.

## Tests

`check-sources-record/tests/test_check_sources_record.py` is a pytest suite over
what a new page is (an added file matching `pages`, not a subfile, not a rename, not split off from existing pages),
what does not make a split (copied text, shared code, shared slide breaks, a line reused, a renamed page's text),
what covers it (a path in a `;`-separated `covers` field, with or without a leading `./`),
the record's validation (the header, the field count, each row's `kind`, each row's `outcome`, and a `none found` row),
when the record is validated in diff mode,
which rows need a license notice and where a notice counts (the page, a nested include, across case and line breaks),
the allow comment with its required reason,
diff scoping in throwaway git repos, the skip,
and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `sources-record` job in `_selftest-content-checks.yml`,
followed by real `uses: ./check-sources-record` calls over a staged page and record.
