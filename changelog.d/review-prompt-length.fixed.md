- The Claude review no longer fails before it starts with
  "Exceeded max expression length 21000" (gha#2394).
  The prompt's static rules now live in
  `run-claude-review-attempt/review-rules.txt` and reach the prompt as a step
  output, and `run-review-job-split-tests.py` fails a review step whose
  `with:` value reaches the cap.
