<p align="center">
  <img src="docs/identity/banner.svg" alt="EnlightenViz" width="720">
</p>

<p align="center"><b>Shed some light on your dbt project.</b></p>

EnlightenViz is going to put your boards, tables, metrics, lineage and health in one
static website, all with the same look. It reads the files that dbt already writes, so
the information is there, it's just in the dark.

> **Status: designed and approved, no code yet.** There is nothing to install today.
> What comes first, and when I'd give up on it, is in the [design](docs/design.md).

<p align="center">
  <img src="docs/identity/page-mockup.png" alt="Mock-up of a table's page: its description, its lineage from the source to the board, and its columns" width="720">
  <br><sub>A mock-up, not a screenshot.</sub>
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

## How it will work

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
  another one to go behind a login. The login belongs to the proxy in front (Cloudflare
  Access or oauth2-proxy, for example), because files don't protect themselves.
- **Light on dependencies too.** Two at runtime, Jinja2 and MarkupSafe. That doesn't mean
  it will never have a vulnerability, but there is a lot less to keep an eye on.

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
