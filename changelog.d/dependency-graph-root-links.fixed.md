- `build-dependency-graph`: node links in a graph whose JSON sits outside the pages' folder (mcs's site-root tree) no longer drop that folder and 404.
  The builder writes a `pages` key, the pages' folder relative to the JSON, and `dependency-graph.js` resolves each link against it.
  The new `check_dependency_links.py` fails when a rendered graph links to a page or anchor the site lacks
  ([Morrison-Lab/mcs#390](https://github.com/Morrison-Lab/mcs/issues/390)).
