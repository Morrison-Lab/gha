# Notes: `check-cross-site-cycles`

## Design

- `check-cross-site-cycles/` (Python, stdlib only, lds#4541) finds a cycle of definitions and results that passes through two or more notes sites.
  Each site's own graph shows only the cycles inside that site.
- `check-dependency-graph.yml` calls it, so every site that calls that workflow runs it.
- It replaces a script that ran only in lds.
  On 2027-01-01 a link in sds closed a cycle with no failing check there, and then the job failed on every open pull request in lds (lds#4539).
- It merges the graph built from the checkout with the graphs that the other sites publish,
  then does the same with the graph that this site publishes now.
  Only a cycle that the second merge lacks fails the check.
  A cycle that is already published is printed in the log, with no annotation, since an annotation of any level fails a pull request in the sites that run the annotation gate.
- It compares cycles by site and id, not by page, so a definition that moves to another page does not make its cycle new.
- A site whose graph cannot be read is named in the log and left out, so that one site's outage does not stop the others.
  When no other site's graph can be read, the check fails, since it checked nothing.
- The list of sites is `build-dependency-graph/published-graphs.txt`, which the browser test of the published graphs reads too.
  Add a site there when it starts to publish a `dependency-graph.json`.

## How to fix a cycle

- Decide which of the terms comes first, and reword its definition so that it does not use the later one.
  Use a more basic term that the lab already defines, or define the missing basic term on the earliest site that needs it.
- When a link goes to the wrong sense of a word, link the lab definition of the right sense (sds#878).
- When the definition only mentions the later term in an aside, move the aside to a remark beside the later term.
- Do not point a link at Wikipedia, Wiktionary, or another page outside the lab to end a cycle, and do not unlink the term.
  Both hide the cycle from this check, and the two definitions still depend on each other
  (Ezra, 2027-01-01: "don't use external links to avoid loops;
  solve them properly").

## Known gaps

- The check cannot tell a solved cycle from one that an outside link hides, so the reviewer looks for that.
- Two pull requests in two sites can each pass and close a cycle together.
  The next run in either site prints that cycle as already published.
- Each site runs its own copy of `build_dependency_graph.py`, so a link that an older copy does not read is missing from that site's published graph.

## Tests

Run `python3 check-cross-site-cycles/tests/test_check_cross_site_cycles.py`.
The selftest job also calls the action on two small graphs and on the real published ones.
