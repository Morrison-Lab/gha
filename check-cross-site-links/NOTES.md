# Notes: `check-cross-site-links`

## Design

- `check-cross-site-links/` (Python, stdlib only, gha#2758, from Ezra's question of 2026-12-23 in the CSCI 481 project) flags a link to a label on another lab site that uses the full address, on a line a PR adds, and suggests the short form `[text](@site:id)` that qwx's `cross-site-xrefs.lua` reads.
  It is quiet where the page's Quarto project does not load the filter, where the other site publishes no `anchor-index.json`, and where the index does not hold the label.
  A label on another page than the address names counts only when it has a Quarto prefix and sits on one page, since two pages can share an id.
  Measured 2026-12-23 with `whole-tree: true` over 14 sites: 10,888 hits in ten of them (6,223 in lds), of which 2,330 name a page the label has since left.
  It also flags a short link, `[text](@site:id)` or `@site:id`, whose id the site's index lacks (Morrison-Lab/rme#1989), and names the other lab sites that hold it.
  Those are read only for a missing id, from the same list as the filter's `fallback-sites`.
  Measured 2026-12-28 with `whole-tree: true`: 31 such links in rme (20 of them one id, all in its open correction pull requests), 1 in pds, 1 in dds, and none in sds, mds, mcs, or lds.
  It loads `check-write-idiom`'s engine like `check-title-references`, with `judges_links` set, so a line whose only change is to a link counts as new.
  Keep `check-write-idiom` and `check-common` beside it.
  It is warn-only by default (`fail: false`) while pull requests try it out.
  The allow comment needs a reason: `<!-- check-cross-site-links: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CCSL_` prefix.
