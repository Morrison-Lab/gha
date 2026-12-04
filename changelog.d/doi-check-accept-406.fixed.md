- **`check-bibliography-dois` accepts a 406 from a publisher for a DOI Crossref knows.**
  JSTOR began answering the runners' requests for `10.2307/2344614` with 406 Not Acceptable,
  which failed the check on every Morrison-Lab/mds pull request and on `main` (Morrison-Lab/mds#958).
  A 406 now passes like a 403 or 405 when Crossref has a record of the DOI,
  and still fails when Crossref does not.
