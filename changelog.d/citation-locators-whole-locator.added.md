- **`check-citation-locators`** gains a `whole-locator` input
  ([#2683](https://github.com/Morrison-Lab/gha/issues/2683)), off by default.
  It also flags any other unbraced locator Pandoc does not read whole:
  a label Pandoc does not know (`[@key, Appendix B]`),
  or text after the numbers (`[@key, Section 3.4, equation 3.41]`).
  A numeric style prints that text outside the citation, as in `[2], Appendix B`.
