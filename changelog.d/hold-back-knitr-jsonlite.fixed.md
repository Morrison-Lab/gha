- **The preview and publish actions hold knitr at 1.52 and jsonlite at 2.0.0** (#2733, #2737).
  knitr 1.53 stops a render at a hidden Python chunk with no output,
  and jsonlite 2.1.0 prints a warning in the page for each formula in a plotly R figure.
  A caller whose `r-packages` names its own version or source keeps it.
  A cluster render now installs a `pkg@version` entry, which it used to skip.
