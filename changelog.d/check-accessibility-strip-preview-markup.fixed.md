- `check-accessibility` no longer reports the markup that gha's preview adds as new violations on every pull request (#2545).
  Before axe runs, it removes the preview's page and home banners and unwraps its change highlights,
  so the text inside a highlight is still checked in the page's own colors.
  The new `remove-selectors` and `unwrap-selectors` inputs set what is removed and unwrapped;
  an empty value turns either off.
