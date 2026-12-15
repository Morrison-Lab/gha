- `check-page-length` no longer flags a long page when the diff only moves lines or repoints their inline links.
  It now drops each added line whose text the diff also deleted (`diffscope.DeletedTexts`), as the other diff-scoped checks do,
  so a link-only PR across many long pages (Morrison-Lab/sds#715, Morrison-Lab/lds#4012) is not told to split them.
