- `check-geometric-figures` no longer reads an include shortcode's path as a geometric claim,
  so an include of `_thm-hyperplane-graph.qmd` needs no figure.
- `check-one-div-per-subfile` (through `check-common/diffscope.py`'s `is_repointed_include`) treats an include line
  whose only change is a leading `/` on its target as moved, not new,
  so rooting a subfile's includes at the project root does not judge the subfile's layout.
