- **A review that is only a Stopping Point declaration and a verdict no longer posts as complete.**
  `check-review-execution.sh` drops a `**Stopping Point**` paragraph from the review text before posting.
  `run-review-guard` then fails the check with `failure_kind=too-short` when less than 400 non-space characters remain.
  Round 4 on
  [`Morrison-Lab/ai-config#1724`](https://github.com/Morrison-Lab/ai-config/pull/1724)
  posted 518 characters against 5876 to 6685 in rounds 1 to 3
  ([ai-config#1736](https://github.com/Morrison-Lab/ai-config/issues/1736)).
  The script's own default floor is 0 (off), and `MIN_REVIEW_CHARS` sets it.
