- **`README.md` and `CLAUDE.md` no longer list every capability**
  ([#1862](https://github.com/Morrison-Lab/gha/issues/1862)).
  They link to the website's Workflows, Permissions, and Versioning pages,
  whose lists are written from the workflows, stubs, and reference pages at render time.
  The website's sidebar takes every page in `reference/` by a glob, in alphabetical order.
  A new check now edits no list by hand.
