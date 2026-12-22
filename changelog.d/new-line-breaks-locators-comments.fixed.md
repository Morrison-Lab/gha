- `check-new-line-breaks` no longer reads the dot in a lowercase locator
  (`[@key, sec. 4.2]`, and `ch.`, `eq.`, `fig.`, `vol.`, and `no.` before a digit)
  as the end of a sentence (gha#2042).
  It also ignores punctuation inside an HTML comment that closes on the same line,
  so the reason in an allow comment may hold a semicolon (gha#2324).
