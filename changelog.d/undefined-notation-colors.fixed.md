- `check-undefined-notation` no longer reports a color or layout macro as undefined
  when a pull request changes the color of a definition.
  The removal rule now skips the macros in `layout-macros.txt` and in `macros-ignore-file`,
  and `layout-macros.txt` lists the shared color macros.
