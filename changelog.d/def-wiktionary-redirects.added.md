- **`check-def-wiktionary` flags a Wikipedia redirect that may lead to another topic.**
  "Big-Omega" redirects to "Omega function", a function in number theory, and the fix mode cited it.
  When a redirect's target shares no word with the name, the check now asks for the article's own URL
  or a `wrong-sense` note, and the fix mode leaves the name alone.
  A redirect to a disambiguation page no longer counts as an article (gha#2389).
