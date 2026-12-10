- `check-def-wiktionary` now links a defined phrase by its longest whole-word subphrases that have a Wiktionary entry or, where Wiktionary has none, a Wikipedia article (not a disambiguation page), and asks for a content word with neither to be marked `<!-- wiktionary-link: no-entry: <word> -->`.
  It gains `DWK_FIX`, `DWK_LIST_TITLES`, and `DWK_CACHE` (Wikipedia titles carry a `wikipedia:` prefix) for fixing a corpus where the wikis are unreachable, and batches its lookups.
  Its "could not reach" warning now names the error, and its requests carry a User-Agent with a contact URL, as Wikimedia's policy asks.
  `<!-- wiktionary-link: wrong-sense: <phrase> -->` names a subphrase whose entry has another meaning, and the check splits it into shorter spans.
