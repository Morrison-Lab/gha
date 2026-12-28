- `student-copy-render` starts its cluster job by installing the packages that `renv.lock` lists and the image lacks,
  at the lockfile's versions,
  so a pull request that adds a package passes before anybody rebuilds the image
  ([#3087](https://github.com/Morrison-Lab/gha/issues/3087)).
