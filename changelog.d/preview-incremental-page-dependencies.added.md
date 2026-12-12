- **`incremental-page-dependencies` input on `preview.yml` and the `preview` composite**
  ([lds#3825](https://github.com/Morrison-Lab/lds/issues/3825)).
  Newline-separated `<glob> <page>` pairs declare files that a page reads in a way the include walker cannot follow, such as `knitr::knit_child()` on a path built at render time.
  When an incremental preview sees a matching path change, it re-renders the page as well.
  Before this, a change to lds's glossary figures re-rendered only the pages that include them, so the preview left out the glossary page, which reads them with `knit_child()`.
