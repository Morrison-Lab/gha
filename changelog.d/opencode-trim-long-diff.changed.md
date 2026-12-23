- `opencode-code-review.yml` now trims a diff over 400,000 bytes before cutting it (gha#2558).
It first replaces the per-commit patches with the net diff,
then replaces each run of unchanged context lines with one `~` line and tells the model so.
Every line of the net change stays, so a clean verdict on the result counts.
Only a diff still over the cap is cut, and a clean verdict on a cut diff is still refused.
At commit bed7f731, Morrison-Lab/ai-config#7115, a small edit on 349 lines beside long strings,
goes from 782,836 bytes as a net diff to 200,858 trimmed.
