# build-dependency-graph

Graphs of definitions and results by prerequisite and postrequisite.
An edge from A to B means A uses B, so B is a prerequisite of A and A is a postrequisite of B.
Edges come from the `@id`, `page.qmd#id`, and cross-site links already inside each `#def-`, `#thm-`, `#lem-`, `#prp-`, and `#cor-` div,
and inside a `::: proof` div written right after it, since what a proof cites is what its result depends on.
An `@id` or `#id` whose div is on another page of the site points at that page,
as the notes sites' `cross-page-refs.lua` filter links it.
A cross-site link is an address, such as `https://morrison-lab.github.io/lds/chapters/big-ideas.html#def-risk`,
or a label, such as `@sds:def-bias` or `[the bias](@sds:def-bias)`.
A label names no page, so the builder reads the page and title from the other site's published `anchor-index.json`.
An address names a page, but the definition can have moved since the link was written,
so the builder looks up that id too, and keeps the page in the address when the index lacks the id.
A title that holds math is replaced by the words of the id, since the graph prints no math.
It keeps each index for an hour in `.quarto/cross-site-xrefs/`,
where the notes sites' `cross-site-xrefs.lua` filter keeps the same files, so a render fetches each site once.
When an index can't be read, the builder uses an older cached copy.
With no copy either, the addresses into that site keep their pages, and the labels add no edge, which a warning says.
No hand-written tags are needed.
Lean `leanblueprint` and KnowTeX build the same kind of graph from hand-written `\uses` tags.

## Use in a Quarto website

1. Run the action before the render.
   It writes into `chapters/` by default.

   ```yaml
   - uses: Morrison-Lab/gha/build-dependency-graph@v3
   ```

   For local renders, vendor `build_dependency_graph.py` and run it as a `pre-render` step, as `Morrison-Lab/lds` does.

   Pages that sit at the repository root instead of `chapters/` need `pages-dir: .` and `out-dir: .`
   (the script's flag is `--pages .`).

   A page that the `render:` list of `_quarto.yml` or `_quarto-website.yml` excludes with `"!path.qmd"` is left out,
   since the site does not publish it.
   Its results then belong only to the page that includes it.

2. List `chapters/dependency-graph.js` and `chapters/dependency-graph.json` under `resources:`.

3. Add `- text: '<script src="dependency-graph.js" defer></script>'` to the HTML format's `include-after-body` list.

4. After the render, check that every node link reaches its page and anchor:

   ```bash
   python3 check_dependency_links.py --site _site --json chapters/dependency-graph.json
   ```

   `--json` is the graph's path inside the rendered site.
   The check fails on a link to a missing page or a missing id, and reports how many links it examined.

The JSON may sit outside the pages' folder, as `Morrison-Lab/mcs` puts it at the site root beside its `dependency-tree.qmd`.
The graph's `pages` key, the pages' folder relative to the JSON, keeps the links right there.

Every definition and result div then ends with a "Dependencies" block, folded by default.
It holds one graph focused on that div, read top to bottom: prerequisites above, postrequisites below, two levels each way.
Each box takes the color of its div type, matching the notes' div colors.

In every graph, hovering over a box or dot, or tabbing to it, outlines what it uses in solid blue and what uses it in dashed orange.

| Gesture on a box or dot | Mouse or pen | Touch |
| --- | --- | --- |
| Click or tap | Keeps the outline on | Keeps the outline on |
| Second, separate click or tap | Turns the outline off | Opens the definition |
| Double-click | Opens the definition | As two taps |
| Ctrl-click, Cmd-click, or middle-click | Opens the definition in a new tab | |

A click or tap on the background also turns the outline off.
While an outline is kept on, hovering changes nothing, so a chain can be followed across the tree.
Tabbing to a node still outlines that node, and Enter opens it.

The outline follows whole chains.
Checking "Only direct parents and children" stops it one arrow away, in every graph on the page.

Optional: an element with id `dependency-graph-page` gets one more folded block, a graph of every definition and result on that page.
An element with id `dependency-graph-prereqs` gets a folded graph of every definition and result on other pages that its page builds on.
An element with id `dependency-graph-site` gets one tree of every definition and result on the site.
An element with id `dependency-graph-all` and a `data-json` attribute,
a comma-separated list of several sites' `dependency-graph.json` URLs,
gets one tree of all those sites.
When the data for either tree cannot be loaded, its element says so in a sentence,
and a tree of several sites names the ones it leaves out.
Add `data-focus="<site>"`, one of those sites' names, to give that tree a Show menu.
By default the tree then holds only that site's definitions and results and what they use, directly or through a chain,
and "All notes" in the menu shows every site's.
Those two large trees have a Layout menu (radial, the default, rings, or layered) and a Group-by menu.
They also have a Curvature slider, from straight arrows (0) to the bend of earlier versions (1), at 0.3 by default.
Every other graph draws its arrows at that default.
The single-site tree groups by module and page.
The graph's `modules` are the sidebar sections of `_quarto-website.yml`, in reading order.
A page listed beside the sections is a one-page module, titled by its sidebar text or else its page title,
since a module of one page is linked directly rather than given a section.
A section with a page of its own (`href:` beside `contents:`) has that page first in its module.
Reading them needs PyYAML, which the action installs.
Without it the tree groups by page.
The menu and captions call a section a "module" unless the site names it otherwise:
`--group-noun chapter` (the action's `group-noun` input) writes `groupNoun` into the graph,
and the tree then says "Chapter and page" and "Each wedge ... is a chapter"
([gha#3311](https://github.com/Morrison-Lab/gha/issues/3311)).

The script prints cycles and forward references.
A forward reference is a div that uses one defined later on its page.
