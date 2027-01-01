- `altdoc-multiversion-docs.yml` publishes the `.nojekyll` file that it writes.
  The step that hands the site to the deploy job left hidden files out,
  so GitHub Pages ran Jekyll over the site ([#3392](https://github.com/Morrison-Lab/gha/issues/3392)).
  It publishes no `.gitignore` file, which would make the deploy step skip the files that it names.
