- `check-def-wiktionary` now asks for each word and subphrase of a defined phrase to link its Wiktionary entry, longest subphrase first, and for a content word with no entry to be marked `<!-- wiktionary-link: no-entry: <word> -->`.
  It gains `DWK_FIX`, `DWK_LIST_TITLES`, and `DWK_CACHE` for fixing a corpus where Wiktionary is unreachable, and batches its lookups.
