- `quarto-publish.yml` and the `quarto-publish` composite take `incremental` (default `false`),
  which renders only the pages that changed since the last publish, onto that publish's output (gha#1989).
  A page that embeds or reads a changed page or notebook renders too.
  The whole site still renders on a `schedule` or `workflow_dispatch` event, when no cache is found,
  and when a change can reach other pages: configuration, the caller's workflow file, a script, the set of pages,
  changed front matter (the title included), or any page of a book.
  The number inside an unchanged page's link to another page can be old until the next full render,
  so give the caller a weekly `schedule`.
