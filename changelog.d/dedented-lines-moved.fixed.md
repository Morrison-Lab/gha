- The diff-scoped checks no longer judge a line as new when it only lost some of its indent (gha#3175).
  Turning the items of a list into sections takes the indent off every line of them,
  so each check used to report the old text.
  A line that gained indent is still new, and a check of where a line stands, such as `check-heading-levels`, still reads a dedented one.
