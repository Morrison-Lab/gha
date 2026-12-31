- **`annotation-gate` tries a dropped API read again**
  ([#3315](https://github.com/Morrison-Lab/gha/issues/3315)):
  when GitHub closes the connection or answers with a 5xx status,
  the gate waits and reads again, up to three times.
  Before, one dropped connection turned the gate red on a commit with nothing wrong.
