- **`check-raw-operatorname`**:
  also flag a transpose typed by hand, as `^\top` or `^{\top}`,
  when the macros file defines a macro that prints one, such as `\tp{...}`.
  Only lines a pull request adds count.
  `^T` still passes, since it can also be the last time step of a sum.
