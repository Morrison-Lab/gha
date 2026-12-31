- **`check-raw-operatorname`**:
  also flag a hat typed on a symbol that has its own estimate macro,
  as in `\hat{\rate}`, which `\erate` prints.
  Only a macro in the macros file named `\e` plus the symbol's name counts,
  and only when it prints the same hat, so the page looks the same after the change.
  Only lines a pull request adds count.
