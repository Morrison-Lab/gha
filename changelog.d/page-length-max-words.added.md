- `check-page-length` has a new input, `max-words`, that limits the words of prose on a page (#3356).
  It is off by default (`'0'`), so no caller's run changes until it sets one.
  A limit that is not a whole number, such as `10k`, now stops the check with an error instead of being replaced by the default.
