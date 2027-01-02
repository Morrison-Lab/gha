# Notes: `check-removed-content`

## Design

- `check-removed-content/` (Python, stdlib only) takes its git calls, flag reader, and path decoding from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It keeps its own diff parser, because that also collects the removed lines with their old line numbers.
- `dropped_formulas.py` beside it finds the formulas of code comments and plot labels (gha#2841).
  Math in the text was tried with the same matching over 250 merges of rme and left out:
  most findings were math rewritten in another form, which the letters-free comparison cannot tell from a loss.
- `lost_items.py` beside it finds the ids, functions, and code files that a change removes (gha#1211).
  It searches the whole tree at HEAD with one `git grep`, not only the changed files, because a second definition elsewhere keeps an id or a function alive.
  A renamed id is reported on purpose: a page's ids are addresses that other sites link to.
- `outside_links.py` beside it finds the links that leave the lab's sites, for the definition links sent outside (gha#3437).
  No marker excuses such a link, because in [sds#877](https://github.com/Morrison-Lab/sds/pull/877) the pull request body excused exactly the change that Ezra then ruled out.

## How to fix a definition link that was sent outside

For the writer and the reviewer, after Ezra (2027-01-01):
"don't use external links to avoid loops; solve them properly".

- Link the lab's definition of the sense that the sentence uses, as [sds#878](https://github.com/Morrison-Lab/sds/pull/878) did.
- When there is none, write one on the site that comes first.
- When two definitions depend on each other, reword the earlier one so that it does not use the later one.
  ai-config's `shared/writing/definition-loops.md` gives the steps.

Reviewers: the check sees only a link whose words stay the same.
A definition link that is dropped for plain words is the dropped-link finding, which a marker can excuse, so read the reason.
