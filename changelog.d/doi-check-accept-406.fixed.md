- **`check-bibliography-dois` accepts a 406 from a publisher for a DOI Crossref knows.**
  JSTOR began answering the runners' requests for `10.2307/2344614` with 406 Not Acceptable,
  which failed the check on Morrison-Lab/mds pull requests and on its `main` (Morrison-Lab/mds#958).
  Unlike a 403 or 405, which pass outright, a 406 passes only when Crossref has a record of the DOI.
  It passes with a not-verified warning when Crossref answers 429 or 5xx,
  and still fails when Crossref does not know the DOI.
