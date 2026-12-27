- `check-def-title-synonyms` now reads a definition that sits inside another div,
  such as a callout or a tabset, when it looks for a term defined twice.
  Before, it passed such a definition silently,
  and a `:::` line inside a code fence or an HTML comment
  could hide every later definition on the page.
  It no longer reads titles or phrases inside code fences and HTML comments,
  it counts `\doteq`, `align`, and `\ba ... \ea` displays as defining equations,
  and an empty `title=""` no longer stops it with an error
  ([#1347](https://github.com/Morrison-Lab/gha/issues/1347)).
- `check-definition-equations` no longer takes a `#def-` name
  inside a quoted attribute, such as `title="On #def-a"`, for the id of a definition
  ([#1347](https://github.com/Morrison-Lab/gha/issues/1347)).
