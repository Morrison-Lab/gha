- `check-def-wiktionary` now asks a definition to cite the Wiktionary entry or Wikipedia article of each longest run of a defined name's words as an ordinary `[@key]` citation, and flags a defined name whose bold still links to either wiki.
  Ezra asked for this on 2026-12-16, and Morrison-Lab/psw#835 states the rule.
  A citation counts when its bibliography entry has the entry's URL.
  The new `bib` input names the bibliography files, and by default the check reads every tracked `*.bib` file.
  `DWK_FIX` now removes the wiki links, inserts the citations at the end of the defining sentence, and appends the `@misc` entries to `DWK_BIB_FILE` (default `references.bib`).
