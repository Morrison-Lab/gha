- **`check-nested-python-calls`**
  (`check-nested-python-calls.yml`): flags a function call
  passed straight to another call, such as `f(g(x))`,
  in the Python chunks a pull request edits (gha#2434).
  It blocks by default, and `content-checks` runs it.
