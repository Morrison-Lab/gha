- `check-code-similarity` installs Java with `actions/setup-java` v6.3.0
  (it was v6.2.0).
  That release no longer turns Java compiler messages into annotations by default.
  JPlag is run, not compiled, so the check loses nothing (#2069).
