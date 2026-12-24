# Notes: `check-citation-authors`

## Design

- `check-citation-authors/` (Python, stdlib only, gha#2144, from psw#679) flags an author's surname typed next to a citation of the same source,
  such as `James et al. [@james2021islr, Figure 6.7]`, where `@james2021islr [Figure 6.7]` already prints the names.
  A capitalized word within six words before a citation key is flagged when the key starts with that word in lower case,
  so the match leans on the lab's bib keys starting with the first author's surname.
  The window reaches back onto the previous line of the paragraph and stops at the previous sentence end;
  link text and emphasis are blanked first, since a name there is part of a term or title (`[Cook's distance](#def-x)`, `**Cox proportional hazards**`).
  An author-suppressed `[-@key]`, a crossref, and an email pass.
  It loads `check-write-idiom`'s engine like `check-avoided-words`, so keep `check-write-idiom` and `check-common` beside it.
  It is warn-only by default (`fail: false`), as the issue asks, while the false-positive rate is measured.
  Measured 2026-11-20 over psw, rme, and lds (whole tree): 2, 2, and 190 hits.
  The ones read by hand were nearly all true, mostly video lists in lds (`Starmer explains [x](url) [@starmer2018x]`);
  the false ones were a standard's name (`ISO 80000-2:2019 [@iso80000_2_2019]`) and an eponym outside emphasis (`the Elman recurrent layer [@elman1990time]`).
  A name that is part of what a method, a result, or a work is called now passes (gha#2166): it is a possessive or follows an article, and one of the next four words is a noun in `NAMED_THINGS`, or a capitalized one in `TITLED_WORKS`.
  Measured again 2026-12-22: 139 hits in lds, 15 in pds, 7 in ifp, 6 in sds, and 5 in the other twelve notes repositories, with no such name among those read.
  The allow comment needs a reason: `<!-- check-citation-authors: allow: <reason> -->`.
  Its env vars use the `CCA_` prefix.

## Tests

`check-citation-authors/tests/test_check_citation_authors.py` is a pytest suite over
the flagged forms (`et al.`, a list of authors, a particle, a possessive, an accent, a hyphenated name, and a name on the previous line),
the unflagged ones (`[-@key]`, crossrefs, emails, a name in link text, a name in bold, a name in an earlier sentence, and a name outside the window),
the skips (fences, spans, comments, front matter, and the allow comment, whose reason is required),
`main()`'s exit code with `fail` off (the default) or on, the diff scoping, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
Five mutations were confirmed to turn a case red:
dropping the `[-@key]` exemption, the term masking, the previous-line carry, the guards that keep `et al.` from ending a sentence, or the sentence cut itself.
CI runs it in the `citation-authors` job in `_selftest.yml`, followed by real
`uses: ./check-citation-authors` calls over a staged page.
