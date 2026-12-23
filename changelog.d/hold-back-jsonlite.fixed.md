- **The preview and publish actions hold jsonlite at 2.0.0** (#2737).
  jsonlite 2.1.0 prints a warning in the page for each formula in a plotly R figure.
  A caller whose `r-packages` names its own version or source keeps it.
  A cluster render now installs a `pkg@version` entry, which it used to skip.
