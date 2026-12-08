- `check-merge-drops` no longer reads a file blob or tree that git cannot read as an empty file.
  An incomplete clone made it report every line either side added to that file as dropped (Morrison-Lab/lds#3319);
  such a merge is now skipped with the "could not examine" warning.
