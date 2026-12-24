- **`check-accessibility` also removes `.preview-changes-banner` before axe runs**,
  the banner that the qwt-based sites add to a preview with their own
  `add-page-banners.py`.
  The published site never has it, so on a dsc PR its dark-theme contrast was
  reported as a new violation on every page
  ([gha#2827](https://github.com/Morrison-Lab/gha/issues/2827)).
