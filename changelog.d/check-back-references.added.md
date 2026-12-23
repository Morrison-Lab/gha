- **`check-back-references`**
  (`check-back-references.yml`): flags a sentence that says the notes already did something,
  such as "we showed earlier" or "the previous exercises",
  with no link, citation, or cross-reference (gha#2586).
  It is diff-scoped, warns by default, and `content-checks` runs it.
