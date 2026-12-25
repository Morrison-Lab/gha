- **`check-nav-sync` now compares the pages that stand outside every menu
  and section** (#2861).
  A page listed on its own in the navbar or the sidebar was never compared,
  so dsc's Planar Graphs page could leave the sidebar with the check still
  passing.
  Such pages are now compared as top-level pages, Home still is not, and a
  site with only one of the two lists is not held to it.
  A site that lists a top-level page in one list on purpose names it in the
  `ignore` input.
