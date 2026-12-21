- `check-outtakes-duplicates`:
  add a composite action and a reusable workflow for a diff-scoped, blocking
  check that flags text a pull request adds to a live page while an outtakes
  file still holds it, or adds to an outtakes file while a live page still
  holds it ([#2445](https://github.com/Morrison-Lab/gha/issues/2445)).
  Content copied back from the outtakes is deleted from the outtakes file, and
  content sent to the outtakes is deleted from the live page, in the same pull
  request.
  Only added text is scored, run by run, with `check-source-overlap`'s
  shielding and word 6-grams, so code, comments (and so disabled includes),
  math, and short boilerplate are not compared.
  Only new duplication counts, so editing, reflowing, or moving an existing
  duplicate passes.
  `<!-- outtakes-duplicate-ok: reason -->` exempts a paragraph.
  `paths-ignore` skips live pages only, so a shared ignore list holding
  `**/outtakes/**` still leaves the outtakes readable.
  A `whole-tree` run counted 35 duplicated paragraphs in 24 live files of
  Morrison-Lab/lds on 2026-12-14.
