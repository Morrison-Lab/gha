- **`check-ojs-blocks`**
  (`check-ojs-blocks.yml`): flags an unnamed block cell in an `{ojs}` chunk that returns no value,
  so the page prints `undefined` where the cell is (gha#2591).
  It is diff-scoped, blocks by default, and `content-checks` runs it.
