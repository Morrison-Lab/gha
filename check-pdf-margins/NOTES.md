# Notes: `check-pdf-margins`

## Design

- `check-pdf-margins/` (Python, poppler's `pdftotext -bbox`, from dds#186) reports a line of a PDF handout that the edge of a page cuts off.
  LaTeX's own `Overfull \hbox` log lines would also name lines that stay on the page, and the preview artifact holds no logs.
- `pdftotext` drops a character that lies wholly off the page.
  The check therefore reads a copy of each PDF whose pages have 3000 points added on every side, which pikepdf makes.
  Poppler has no option for this.
- When a page has text wholly below it, all the text at and below its bottom edge is one finding, named by a caption when there is one,
  because a figure that runs off the page can put dozens of lines there.
- A PDF under `<page>_files/figure-<format>/` is skipped.
  knitr leaves each vector figure there, its labels end at its edge, and 15 of them were reported on pds#733.
- The page's size comes from pikepdf, because `pdftotext -bbox` turns the words of a rotated page but prints its size unturned.
- The limits were measured on 65 published handouts of eight sites on 2026-12-27.
  Every line that ended within 18 points of a side was cut off, so `side-margin` is 18.
  cie prints its page numbers 6 points from the bottom edge, so `bottom-margin` is 4, which also serves for the top edge.
- Lines are matched to the baseline's by PDF, edge, and text up to the edge, as a multiset.
  The page is left out, because a page added earlier moves every line after it.
- The Python script writes the comment's body into the report, and `post_comment.mjs` only posts it through `check-common/sticky_comment.mjs`.

## Tests

`tests/test_check_pdf_margins.py` is a pytest suite over small PDFs that `check-common/tests/pdf_fixture.py` writes.
`check-answer-space`'s tests use the same writer.
The suite pins one finding for each line, all four edges, both margins as inputs, the baseline comparison, text wholly off the page, a rotated page, an unreadable PDF, a site with no PDF, and the comment's escaping.
CI sets `PDFM_REQUIRE_POPPLER`, so a runner without poppler fails rather than skipping every case.
The `pdf-margins` job in `_selftest.yml` also runs the local composite on the two handouts that `tests/make_fixture.py` writes.
