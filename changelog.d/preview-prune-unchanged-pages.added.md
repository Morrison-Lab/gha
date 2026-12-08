- **`prune-unchanged-pages` input on `preview`**, off by default.
  It uploads only the HTML pages that differ from the published site,
  with every non-page file,
  so a preview holds the pages a PR changes rather than a full copy of the site.
  Morrison-Lab/lds held 19 full previews of about 287 MB each,
  about 5.8 GB in all,
  and its GitHub Pages deploys hit the 10-minute timeout;
  pruning lds#3613's preview this way took it from 279 MB to 58 MB
  ([gha#2307](https://github.com/Morrison-Lab/gha/issues/2307)).
  A caller that turns it on needs a root `404.html` that sends a missing preview page
  to the same page on the main site.
