- **`annotation-gate` allows GitHub's macOS runner capacity notice by default** (#2695).
  GitHub adds "Due to capacity constraints, jobs targeting macOS arm64 runners may experience longer queue times."
  to each job on a hosted macOS runner,
  so every commit with a passing macOS job failed the gate.
