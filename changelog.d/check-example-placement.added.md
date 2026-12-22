- **`check-example-placement`**
  (`check-example-placement.yml`): flags a definition or result
  that no example or exercise follows,
  an example placed after a later definition than the one it links to,
  and an example left behind when its definition or result moves
  (gha#2500, gha#2411).
  It reports only what a pull request introduces, warns by default,
  and `content-checks` runs it.
