# Design — EnlightenViz

**Status:** approved by the operator on 2026-12-25. A change to sections 3, 4 or 10 is a
new decision of the operator's, not an edit.

**Built so far,** from section 3: the pages of the boards, the tables and the metrics, the
lineage, the health, the search, the JSON next to the pages, errors as JSON, the choice of
projects for each site, light and dark, `login` and `check`. The demo is published before the
look is approved, by the operator's decision of 2026-12-25, so that it can be seen on a phone.
**Not yet,** from section 10: the look, approved by the operator. After it, the first release.

## 1. What this is

A command that reads what dbt already wrote and builds one static website: the
boards, the tables and their columns, the metrics, the lineage and the health of
a data project, in one design.

*Static* means plain files. No server of ours answers a visit, and no query runs
when a page is opened.

It exists because an open source data stack has a tool for each stage
(ingestion, transformation, orchestration, charts) and none for the last one:
the place where a person arrives. Today that place is a set of links to tools
that do not look alike:

- **dbt's own documentation** has the models, the lineage and the metrics, and no
  board in it.
- **dbt Charts** draws boards as code. The open source part has no portal to host
  them: its documentation points to static exports, Streamlit or its paid platform.
- **docglow** (MIT) builds a static catalog from the same files. Its README, read on
  2026-12-25, mentions no boards and no dbt metrics.
- **Lightdash, Superset, Metabase** do much more, as servers with a database of
  their own. That is the right choice for whoever needs to explore data.

This project does not compete with them. It helps the open source data community
with one problem: showing what these tools already produce in one place.

[Lagom](https://github.com/FilipeFantini/lagom) wrote such a portal for itself
(its ADR-0063 and ADR-0066). It is made to measure: it names Lagom's projects,
its tools and its scheduler. This project is that portal as a component.

**For whom:** a person or a small team that runs dbt, wants one address to share,
and does not want to operate another server.

## 2. Principles

- **Few parts.** The safest dependency is the one that is not there. Each one
  added is a decision with a reason (section 8).
- **Read, never run.** It reads files. It does not run dbt, does not run the
  chart tool, does not connect to a database and holds no credential.
- **One look.** A board, a table and a metric are pages of the same site.
- **Configuration, not code.** A second dbt project works by writing one file.
- **Nothing leaves.** The site loads nothing from another host. No telemetry.
- **Fail loudly.** A file that is missing, stale or of an unknown version stops
  the build or is stated on the page. It is never guessed.
- **Private until said otherwise.** What is published is a list of what may be,
  not a list of what may not.

## 3. Scope of v0

- **`enlightenviz build`** reads dbt's files and one `enlightenviz.toml`, and
  writes a directory that any file host can serve.
- **Pages:**
  - the portal: each project with its question, its boards and its health;
  - a table: description, columns, types, tests, owner, and its lineage;
  - a metric: description, type, and the tables it is computed from;
  - a board, inside the same frame, with the tables it reads;
  - health: the last result of each model and test, and the age of each source.
- **Lineage from the source to the board,** by table. A page shows the
  neighbourhood of its subject, not the whole project in one drawing.
- **Search** by name and description, in the browser.
- **With or without login, chosen per site.** One configuration can build
  several sites: a public one and one to be placed behind a login. The login
  itself is the proxy's (section 7).
- **`enlightenviz check <address>`** asks for a page without credentials, and
  fails when a site declared `login = true` answers it.
- **Light and dark,** from 375 to 1440 px, usable by keyboard.

## 4. Not covered, yet

Written down so that a request for any of these is a new decision, not a drift.

- No server, no database, no user accounts or passwords.
- No live data and no query from a visitor. A page is as new as its last build,
  and says when that was.
- No charts of its own. A chart tool draws the boards; dbt Charts is the first.
- No metric definitions of its own. They are written in dbt.
- No editing in the browser.
- No orchestration. The scheduler that runs dbt runs this too.
- No plugin system, and no npm package.

Later, each by its own decision: lineage by column, adapters for a scheduler's
run history (Dagster first), filters in the browser, a page to explore metrics.

## 5. How it works

```
dbt build            -> run_results.json   results of models and tests
dbt source freshness -> sources.json       age of the sources
dbt docs generate    -> manifest.json      models, metrics, exposures, lineage
                        catalog.json       the columns' real types
dct render           -> boards/*.html      the boards, already drawn

enlightenviz build   -> dist/public/       to a public file host
                        dist/internal/     to a file host behind a login
```

- The **manifest** is the file where dbt records everything the project declares.
  An **exposure** is dbt's word for something that consumes tables, such as a
  board; `dct exposures` writes one per board, and that is what joins a board to
  the lineage.
- Only the manifest is required. Without another file, its part of the page says
  what is missing.
- Each dbt command can overwrite `run_results.json`, so the pipeline keeps the
  copy that `dbt build` wrote, and `run_results` names it. The page shows the time
  inside the file. After `dbt docs generate` the file says `success` for every test,
  and no test ran: it only compiled them. A file from a command that runs nothing is
  never read as a result. In its usual place, the page says so; named by `run_results`,
  the build stops.
- **dbt 2** (2.0.20, tried on 2026-12-25 with `jaffle-shop`) writes the same manifest and the
  same results as dbt 1.12. It writes `catalog.json` only with `--write-catalog`, and
  `dbt docs generate` with that option wrote none after a `dbt build`, in every try;
  `dbt compile --write-catalog` always did.
- **A metric's page** has its description, its type, and its path from the sources, through
  the metrics it is made of. How it is computed is SQL, so it is shown when `show` has
  `sql`. A metric that dbt marks as private has no page, since it exists to
  build others, and the path goes on without it. When a filter has a name that is not a key
  of a table in the site, the whole definition is left out.
- The health of a table is its last build, its tests and, for a source, the age of its
  newest row when dbt checked it. The page does not count the hours since, because it
  is as old as its build. dbt's messages are left out: they can hold data and paths.
- The manifest has a schema version. The build accepts the versions it is tested
  with (v12 first, the one dbt 1.12 writes) and stops at any other.
- The lineage is laid out during the build and written as SVG, so the page needs
  no graph library.

**How a board enters the page.** Tried on 2026-12-25 with a board drawn by dbt Charts
1.0.0, in Chromium 149, Firefox 151 and WebKit 26.5, with the network closed:

- **It opens in an `iframe`,** a page inside the page, with a `sandbox`: its scripts run, so
  the tooltips work, and the browser treats it as a stranger to our site.
- **Its size needs no script.** The board is one drawing, and its HTML declares width,
  height, background and the time it was drawn. The build writes the proportion in the
  CSS. At 375, 768 and 1440 px the board was not cut and got no scroll bar of its own.
- **The build adds to the board's file** a policy that forbids it to load or send
  anything, and a script that returns to our page when the file is opened by its own
  address. Without the second, a board opened that way is free of the frame's limits.
- **Dark and phone are other drawings,** because a drawing does not rearrange itself. A board
  1012 px wide shows its 11 px text at under 4 px on a phone. In dbt Charts the variant is
  a short file that `extends` the board. The browser loads only the one it shows. Without
  a phone variant the board keeps its size and scrolls sideways; without a dark one it
  stays light. The two together, dark on a phone, are a fourth drawing, `phone_dark`.
- **The home page shows the top of each board,** small, from the same drawing. There it is a
  picture: its frame runs no script and takes no click, and the card around it leads to the
  board. The cost is the drawing's weight on the home page, once for each board that comes
  into view; opening that board then loads nothing new.
- **A variant is not another board.** `dct exposures` writes one exposure per file, so the
  configuration says which files are the same board, or the lineage would show four.
- `dct exposures` runs before `dbt docs generate`, or the manifest does not have the boards.
- **A link inside a board opens in a new tab,** by the operator's decision of 2026-12-25, to
  be tried. The board only asks: a small script of our page opens the link, after a click
  and with no way back. Allowing the frame to open windows would be simpler, but in
  Firefox 162 a window opened by a hostile board could then replace our page with a false
  one. The cost that remains: a click on a hostile board can open an address that carries
  what the board itself knows.
- **A link to another board opens that board's page,** when it is in the same site. It is
  written as in dbt Charts (`/sales/revenue`, or `revenue.yml` from the same directory), and
  `dct exposures` declares each board's file, so nothing is configured. What follows a `?`
  is dropped, because a drawing cannot be filtered. A link to a board out of the site does
  nothing, and neither does one that is not to a page, such as `mailto:`.
- **A board must be whole on its own.** Lagom's Endurance board takes its colours from the
  CSS of the page made for it, so outside that page it is black, here or anywhere else.
- One board's file is about 750 KB, 420 KB compressed, mostly its fonts.

The configuration. The build refuses any key it does not know:

```toml
title = "EnlightenViz"        # the name at the top of every page
target = "target"             # where dbt writes; this is the default
run_results = "target/build_results.json"   # optional: the copy kept after `dbt build`

[[project]]
id = "finance"
title = "Finance"
question = "How much did we invoice, and how much is still to be paid?"
paths = ["models/staging", "models/marts"]

[[project.board]]
name = "revenue"                        # the exposure
drawing = "renders/revenue.html"
dark = "renders/revenue_dark.html"      # optional
phone = "renders/revenue_phone.html"    # optional
phone_dark = "renders/revenue_phone_dark.html"   # optional

[[site]]
output = "dist/public"
login = false
projects = ["finance"]

[[site]]
output = "dist/internal"
login = true
projects = "all"
show = ["emails", "paths", "sql"]       # optional; none of the three otherwise
```

Each drawing is named, not guessed: `dct render` writes `sales/revenue.yml` and
`hr/revenue.yml` to the same `renders/revenue.html` unless it is told otherwise, and a
guess would publish one under the other's name.

The search is a page with the full list in it, and a script that hides, sorts and shows which
columns matched. So there is no index to load, and without JavaScript the list is still there.

A table's drawing of its lineage has only what is on a path through it. Over 40 boxes, the
farthest are left out and the page says how many.

## 6. Built for agents

- Errors name the file, the key, the rule and the fix, as text or JSON. With `--json`, a
  command prints one JSON document, with what it did and an `error` if there was one.
- The same input gives the same output, byte for byte, so a change can be
  compared.
- The site carries its data as JSON next to the pages, so an agent reads what a
  person sees. `tables/orders.html` has `tables/orders.json` at its side, and each page
  names its own file. `index.json` has the projects, their health and the address of
  every other file; the pages that are lists have no file of their own. The JSON is made
  from the same selection as the pages (section 7), so it cannot show more than they do.

## 7. With or without login

The build makes a separate directory for each site, because hiding is not
enough: a page nobody links to can still be opened by its address, and a search
index lists every name in it.

- **`login = false`:** only the listed projects. A table outside them does not
  appear in a page, in the lineage, in the search index or in the JSON. SQL,
  file paths and owners' e-mails are left out unless asked for, with `show`. Even then,
  the SQL of a table that reads a hidden one is left out, because it names it.
- **What belongs to a project** is the tables and sources declared under its `paths`, and
  the sources those tables read directly. Where a table reads one that is left out, the
  page says how many, and not which. A metric needs no line of its own: it is in the site
  when every table behind it is. A metric, or a test written as a query, that also reads a
  hidden table is counted, not named. A test declared on a table that is shown, such as
  `relationships`, appears by its short name, which does not say the other table. A board
  is what its author drew: the build does not look inside it.
- **`login = true`:** the same build with what the operator chose to include,
  placed behind a proxy that asks who is there: Cloudflare Access, oauth2-proxy,
  or the host's own. **The files do not protect themselves.** Served without the
  proxy, they are public. Only here may `projects` be `"all"`: elsewhere a project
  added later would be published by nobody's decision.
- `login` has no default. Which of the two a site is must be written.
- `check` exists for the sentence in bold. It must be run on every address that
  reaches the files: a file host often gives a second one that the proxy does
  not cover. Each page and each JSON file says which of the two its site was declared to be, so `check`
  recognises it, whatever the address. It passes when every page it asks for is refused
  (401, 403, or a page to sign in), and also when a site declared public answers. A page
  that is missing, or of another site, proves nothing, and fails. What it cannot tell is
  a 403 given for another reason, so it prints what each address said.

Different access for different people means one more site, not a rule per board.

## 8. Security

**No vulnerability can be promised away. What can be chosen is how much there is
to attack.**

| Where | What is there |
|---|---|
| A visit | Files. No process of ours, no query, no credential. |
| The build | Python's standard library, Jinja2 and MarkupSafe. Configuration is TOML and dbt's files are JSON, which the standard library reads. |
| The chart tool | Not a dependency. `dbt-charts` 0.11.1 brings 86 packages as Lagom locks it (itself included); they stay in the pipeline's environment, and this tool reads only the files it wrote. |

On 2026-12-25 the OSV database listed no known vulnerability for the locked
versions of either set (3 packages with PyYAML included, and 86). The difference
is not today's count. It is how many projects must stay healthy for it to remain
zero.

- **The budget is a gate.** CI fails when a third runtime package appears, and
  when a known vulnerability affects one of the two.
- **Text from dbt is data.** Descriptions are escaped. Markdown is limited to a
  small subset with no HTML.
- **A strict content security policy** on our pages: scripts, styles, fonts and
  images only from the site's own files, none inline. A form may only open a page of the
  site, which is how the search box works.
- **A board is another tool's HTML,** with its own scripts. It opens in a
  sandboxed frame, under a policy that lets it load nothing (section 5). A board
  written to attack the page could not read it, its cookies or its storage, fetch from
  it or from another host, open a window, or move the page elsewhere. After a click it
  can have a link opened, as any page can.
- **Releases** are built in CI, signed, with a bill of materials. A
  vulnerability is reported in private ([`SECURITY.md`](../SECURITY.md)).

## 9. Technology

| Piece | Choice | Why, and what it costs |
|---|---|---|
| Language | Python 3.11 or later | dbt's users have it, and Lagom's portal (about 840 lines) is the starting point. Rust would be one binary with no interpreter; the cost would be rewriting that portal and fewer people able to contribute. |
| Pages | Jinja2 | Escapes text by default. dbt 1.x already depends on it, so installing this beside dbt adds only this package. |
| Browser | HTML, CSS, one small script | Everything works without JavaScript, except search and the links inside a board. |
| Lineage | SVG laid out in the build | No graph library. The cost: our own layout code, and no dragging of nodes. |
| Boards | dbt Charts' HTML | The first tool supported. The contract is a file and an exposure, so another tool can fit. |
| License | Apache-2.0 | As now. |

## 10. Done, and abandoned

**v0 is done when:**

1. two dbt projects have their site from configuration alone, with no change to
   the code: Lagom, and `dbt-labs/jaffle-shop`, which is not ours and declares
   metrics;
2. every table, column, metric and exposure in scope is in the site: CI counts
   them in the manifest and in the output;
3. a public site holds no name from outside its projects: a test searches every
   output file for them;
4. the site makes no request to another host, tested in a browser with the
   network closed;
5. there are two runtime packages, and neither has a known vulnerability;
6. a generated project of 1,000 models builds under 256 MiB of peak memory;
7. the operator approves the look, by eye, on a computer and on a phone.

**The project is abandoned when** any of these is true:

- v0 is not done by **2027-01-31**;
- the second project needs code of its own;
- a tool is found that shows boards, tables, metrics, lineage and health in one
  static, open source site.

**Six months after the first release,** if nobody but Lagom uses it, it stays a
component of Lagom and gets fixes only.

## 11. Risks

- **Another project solves it first.** Then the community has it, and section 10
  says to stop. A small v0 and an early release show soon whether this is useful.
- **dbt changes its files.** dbt 2 prefers Parquet and still writes `manifest.json`, but
  already asks for `catalog.json` by an option. Reading Parquet would need a heavy
  package. dbt Charts 1.0.0 still needs dbt 1.
- **dbt Charts moves fast** and accepts no outside contribution. Reading only its
  output limits what can break.
- **A board in a frame** was the largest risk, and it was tried first (section 5). It
  fits. What remains is its look: a board has its own typeface and margins, and only
  its author can change them. The other part of the risk is that the build reads what
  dbt Charts declares in its HTML, which is not a promised format: when a declaration
  is missing, the build stops.
- **A private site is published without its proxy.** `check` finds it only if it
  is run.
- **One maintainer.** Stated in the README until it stops being true.

## 12. Settled

- **No live server,** 2026-12-25. dbt Charts already draws live boards, and a server does
  not fit where this must run: `dct serve` held 386 to 435 MiB in Lagom's
  measurement, on a node with 562 MiB free.
- **The name,** 2026-11-12: `enlightenviz`, written EnlightenViz in text since
  2026-12-25, when it was still free on PyPI and npm.
- **Public, Apache-2.0,** 2026-11-12.
- **The logo,** 2026-12-25: the lit path, chosen by the operator among three.

## 13. Identity and how it is presented

- **One line:** *Shed some light on your dbt project.*
- **The idea** is in the name, en·light·en·Viz: light shows the way. The accent
  colour marks one thing only, the path a number took to reach the reader, and the
  logo is that path. The files, the colours and where a pun may go:
  [`docs/identity/`](identity/README.md).
- **What is claimed,** in this order: one place, one look; no server to run; two
  dependencies. Never "no vulnerabilities".
- **What the repository shows:** one image and the live demo first, then three
  commands that work, then what it does not do.
- **The demo** is a public site rebuilt by CI, from data that may be published.
  `jaffle-shop` has no licence file, so it is used in tests and not copied here.
- **Where it is announced,** after v0 is done: dbt's community Slack,
  r/dataengineering, and an article about Lagom that uses it.
- **dbt is a trademark of dbt Labs.** The text says "for dbt projects"; the name
  and the logo never include it.
