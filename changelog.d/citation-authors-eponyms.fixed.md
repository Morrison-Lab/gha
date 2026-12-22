- `check-citation-authors` builds its suggestion from the citation on the line,
  so it no longer tells an author to write "Figure 6.7" or "et al." where the line has neither.
  It also passes a name that is part of what something is called,
  such as `Holm's step-down procedure`, `the Stan User's Guide`, or `ISO 80000-2:2019` (gha#2166).
