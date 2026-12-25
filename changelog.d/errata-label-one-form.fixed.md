- **`check-errata-label` accepts only the correction line that csci201's `tools/errata.py` reads**
  ([gha#2860](https://github.com/Morrison-Lab/gha/issues/2860)).
  A line with a bullet or in bold, or one that links a page outside `https://morrison-lab.github.io/`,
  passed the check and then stopped the weekly Corrections update.
  A labeled PR also fails when a comment or a code block in its description has a line that starts with `Errata:`,
  since the script reads that line too.
