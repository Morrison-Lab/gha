- `preview` and `quarto-publish`: a page is now rendered again when a file changes that it uses only through a script (Morrison-Lab/dds#76).
  `prune-stale-freeze.py` looked for the changed file's name in the page and its includes alone,
  so a page that sources `use-torch.R` kept its frozen results when the `import_torch.py` that script runs changed.
  A script that mentions a changed file now counts as changed too, however long the chain,
  and the incremental preview planner picks its stale pages by the same rule.
  A changed file that no page names itself still gets a full render there, as before.
  The scripts followed are R, Python, Julia, JavaScript, TypeScript, Lua, shell, SQL, and Stan files,
  and a mention needs the file name, so `import helper` does not lead to `helper.py`.
