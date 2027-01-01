- In `altdoc-multiversion-docs.yml`, a `legacy-paths` entry for a file at the site root,
  such as `NEWS.html=dev/NEWS.html`, redirects to that file.
  The redirect used to end in `/dev/NEWS.html/`, which does not exist
  ([#3388](https://github.com/Morrison-Lab/gha/issues/3388)).
