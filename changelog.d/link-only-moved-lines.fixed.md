- `check-hybrid-sentences` and `check-term-links` now treat a line whose only change is a link target as moved, as `check-common`'s `DeletedTexts` intends (gha#2133).
  `check-hybrid-sentences` read no moved lines at all, and `check-term-links` copied the deleted set into a plain set, which dropped the link-free comparison.
  A page split that repoints links no longer reflags the old prose around it.
