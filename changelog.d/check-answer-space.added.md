- **New `check-answer-space` composite action and reusable workflow** fail an exam whose rendered student PDF leaves less than `min-space` (default `2in`) after a question,
  or less than `ratio` (default 1.5) times that question's answer length in the key PDF, read with poppler (gha#2266).
