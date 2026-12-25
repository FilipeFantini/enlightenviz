<p align="center">
  <img src="docs/identity/banner.svg" alt="EnlightenViz" width="720">
</p>

<p align="center"><b>Shed some light on your dbt project.</b></p>

EnlightenViz puts the boards, tables, metrics, lineage and health of your dbt project in one
static website, all with the same look. It reads the files that dbt already writes,
so the information is there, it's just in the dark.

**[See the demo](https://filipefantini.github.io/enlightenviz/):** the site of the
[finance example](examples/finance), with invented data.

> **Status: early, and not released.** Boards, tables, metrics, lineage, health and
> search work today. The configuration may still change. The plan, and when I'd give up
> on it, is in the [design](docs/design.md).

<p align="center">
  <img src="docs/table-page.png" alt="A table's page: its description, its owner, its lineage from the source to the board, the metrics computed from it, its columns with their types, and the result of each test" width="720">
  <br><sub>A page of the <a href="https://filipefantini.github.io/enlightenviz/">demo</a>.</sub>
</p>

## Why

An open source data stack has a good tool for each step: one to ingest, one to
transform, one to orchestrate, one to draw the charts. The problem is the last step,
when a person actually wants to see something. What they get is a set of links, and each
one opens a tool with its own interface.

I built a portal to solve this for [Lagom](https://github.com/FilipeFantini/lagom), my
data platform, but it was tailor-made: it knows Lagom's projects and tools by name. The
idea here is to have the same thing as a component, so any dbt project can use it by
writing one configuration file.

## How it works

```
dbt build, dbt docs generate, dct render     what you already run
                  |
          enlightenviz build                 reads their files
                  |
        a folder with your site              put it on any file host
```

- **One path, all lit.** Lineage goes from the source to the board, and you can follow
  it by clicking.
- **Nothing to leave on.** The result is plain files. There is no server, no database,
  and no query runs when someone opens a page.
- **You choose who sees the light.** The same configuration can build a public site and
  another one to go behind a login, and the public one doesn't even name what it leaves
  out. The login belongs to the proxy in front (Cloudflare Access or oauth2-proxy, for
  example), because files don't protect themselves.
- **Light on dependencies too.** Two at runtime, Jinja2 and MarkupSafe. That doesn't mean
  it will never have a vulnerability, but there is a lot less to keep an eye on.

## Try it

You need Python 3.11 or later, and a project where `dbt docs generate` already ran. In dbt 2,
run `dbt compile --write-catalog` instead, or the columns have no types. The boards are
optional.

```
uv tool install git+https://github.com/FilipeFantini/enlightenviz
enlightenviz build
```

It reads an `enlightenviz.toml` like this one, at the root of your dbt project:

```toml
title = "Our data"
run_results = "target/build_results.json"   # see below

[[project]]
id = "finance"
title = "Finance"
question = "How much did we invoice, and how much is still to be paid?"
paths = ["models/staging", "models/marts"]

[[project.board]]
name = "revenue"                       # the exposure that `dct exposures` wrote
drawing = "renders/revenue.html"       # what `dct render --format html` drew
dark = "renders/revenue_dark.html"     # optional, and so are `phone` and `phone_dark`

[[site]]
output = "dist/public"
login = false                          # true for a site that you put behind a login
projects = ["finance"]
show = ["paths", "sql"]                # optional; `emails` of the owners is the third
```

Only the tables and sources under `paths` are published, with the sources they read and the
metrics computed from them alone. The
[finance example](examples/finance) is a whole project, with two boards, each drawn for
light, dark and phone.

**For a site behind a login,** write `login = true`, put your proxy in front, and then ask
for the site as a stranger would:

```
enlightenviz check https://data.example.com --site dist/internal
```

It fails if any page or data file answers. Run it on every address that reaches the files, because a
file host often gives a second one that the proxy doesn't cover.

**For the health page,** copy `target/run_results.json` right after `dbt build`, and point
`run_results` to the copy. Every dbt command writes over that file, and after
`dbt docs generate` it says "success" for tests that didn't run. The age of the sources
comes from `dbt source freshness`. Without these files the page says what is missing.

**For a program, or an agent,** each page has its data at its side: `tables/orders.json` next
to `tables/orders.html`, and `index.json` leads to all of them. `build` and `check` answer in
JSON too, with `--json`.

## Not covered, yet

Live data, ad-hoc queries, a visual editor, user accounts and lineage by column. The first
version is small on purpose, and the [design](docs/design.md) says what is in it.

The idea is not to compete with BI tools or data catalogs: there are great ones, and they
solve much bigger problems. It's to help the open source data community with one of its
million problems. The boards are drawn by
[dbt Charts](https://github.com/dbt-labs/dbt-charts) and the metrics are defined in dbt:
EnlightenViz brings them together.

## Contributing

Ideas, questions and "this doesn't fit my project because..." are all welcome:
[`CONTRIBUTING.md`](CONTRIBUTING.md) says how. For a vulnerability, please use
[`SECURITY.md`](SECURITY.md).

## About

Maintained by one person, with AI agents writing the code. The rules they follow are in
[`AGENTS.md`](AGENTS.md), and the logo, the colours and the rules for puns (yes, there are
rules) are in [`docs/identity/`](docs/identity/README.md).

EnlightenViz is an independent project, not affiliated with dbt Labs. dbt is a trademark of
dbt Labs.

## License

[Apache-2.0](LICENSE).
