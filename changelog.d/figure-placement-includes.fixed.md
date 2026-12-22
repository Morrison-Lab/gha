- `check-figure-placement` reads each page with its `include` subfiles in place,
  so a citation in the subfile that includes a figure counts (gha#2529),
  and a figure included after the example that alone cites it is flagged
  (gha#2001).
  A citation in a comment, a code block, or a code span no longer counts,
  so a figure cited nowhere else is now flagged.
- The include expansion that `check-forward-crossrefs` and the dependency graph
  share no longer expands an `include` inside a `~~~` or nested code block,
  and no longer stops on a page that is not UTF-8.
