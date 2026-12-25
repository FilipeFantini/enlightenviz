# The finance example

A small dbt project with invented invoices, two boards, and the
[`enlightenviz.toml`](enlightenviz.toml) that turns them into a site:
[the demo](https://filipefantini.github.io/enlightenviz/), which CI builds and publishes
after each change to `main`.

[`dev/example.sh`](../../dev/example.sh) runs it from start to end in containers. The site
stays in `dist/public`. To see it, serve that directory with any file server, such as
`python -m http.server --directory examples/finance/dist/public`.

| File | What it shows |
|---|---|
| [`build.sh`](build.sh) | What a project already runs. `dct exposures` comes before `dbt docs generate`, or dbt does not know the boards. The results of the tests are copied before the next command replaces them. |
| [`charts/`](charts) | Two boards that link to each other. Each has four drawings (light and dark, for a computer and for a phone), which share their queries. |
| [`enlightenviz.toml`](enlightenviz.toml) | What is published. |
