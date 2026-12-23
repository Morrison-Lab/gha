- **`check-secrets` passes over `exclude-keys` lines only in workflow and action files** (#2116).
  The exemption for BibTeX keys used to apply to such a line in any file.
  An `exclude-keys:` or `bib-exclude-keys:` line outside `.github/workflows/` and `.github/actions/`
  is now scanned like any other.
  The new tests run gitleaks itself under the generated config.
