- **`run-caller-checks.py` gives `check-term-links` and `check-undefined-notation` the sites that CI gives them** (#3449).
  It clones them with the workflow's own step, and lists the check as not run when it cannot.
