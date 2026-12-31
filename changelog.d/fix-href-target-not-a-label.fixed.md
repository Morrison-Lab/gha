- **`check-forward-crossrefs` and `check-crossref-targets` no longer read a link target in a formula as a definition** (gha#3301).
  Both took the `#def-risk` in `\href{https://.../risk.html#def-risk}{risk}` or `\href{#def-risk}{risk}` for the id of a div.
  `check-forward-crossrefs` could then report a citation of a definition on an earlier page as a forward reference,
  and `check-crossref-targets` could miss a crossref to an id that nothing defines.
  An id in the argument of `\href` no longer counts.
