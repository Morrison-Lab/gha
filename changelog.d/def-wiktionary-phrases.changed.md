- `check-def-wiktionary` now asks for each word and subphrase of a defined phrase to link its Wiktionary entry, longest subphrase first, and for a content word with no entry to be marked `<!-- wiktionary-link: no-entry: <word> -->`.
  It gains `DWK_FIX`, `DWK_LIST_TITLES`, and `DWK_CACHE` for fixing a corpus where Wiktionary is unreachable, and batches its lookups.
  Its "could not reach Wiktionary" warning now names the error, its requests carry a User-Agent with a contact URL, and a term whose words are all marked `no-entry` is not looked up.
