- `check-recall-links` and `check-informal-definitions` now read a div whose attribute block goes on to the next line, as Pandoc 3.10 does (#3346).
  The shared helper `mdmask.join_div_attrs` joins the lines up to the closing brace.
  Before, a recall div with a wrapped opening went unjudged, and a wrapped inner div hid the link after it.
