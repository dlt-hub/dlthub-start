# Jaffle Shop on Snowflake

A dltHub workspace whose jobs run in your Snowflake account:

| Job | What it does |
|---|---|
| `load_jaffle_shop` | loads customers, products and orders from the public Jaffle Shop demo API, 4 times a day |
| `transform_jaffle_shop_cdm` | builds a small star schema after each successful load |

`ingestion.py` has the source, `transformations/` the star schema, `pipelines.py` the jobs. `__deployment__.py` lists
the jobs to deploy.

## Run it on this machine

The `dev` profile loads into DuckDB and needs no credentials:

```bash
uv run dlthub local run load_jaffle_shop
uv run dlthub local run transform_jaffle_shop_cdm
```

## Run it on Snowflake

dltHub on Snowflake is in Private Preview: contact dltHub for access. A Snowflake admin sets up the account once: they
install the dltHub app and set up its `prod` environment. After that, everyone with the granted role can deploy. Your
coding agent has a skill for each step:

1. The admin, once per account: `admin-init-context-runner`
2. Check that the jobs are ready: `prepare-deployment`
3. Choose the Snowflake connection and name the workspace: `setup-snowflake-workspace`
4. Choose where the jobs load data: `setup-snowflake-data-connection`
5. Deploy and run: `deploy-snowflake-workspace`

`uv run dlthub snowflake --help` lists the commands that the skills use.

## Profiles

`.dlt/dev.config.toml` sends the `warehouse` destination to DuckDB, and `.dlt/prod.config.toml` to Snowflake. The jobs
on Snowflake run with `prod`.

## Notebooks

The packages for notebooks and dashboards are in the `interactive` dependency group, which `uv sync` leaves out. To
install them, run `uv sync --group interactive`. A workspace for Cortex Code comes without `marimo`: add it with
`uv add --group interactive marimo`.
