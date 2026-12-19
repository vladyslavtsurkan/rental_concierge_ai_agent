# Rental Concierge

Learning project: an agent for short-term rental search on open data.

## Data attribution
Data: [Inside Airbnb](https://insideairbnb.com/get-the-data/), CC BY 4.0.
City: Seattle. Snapshots: 2026-06-15 and 2026-09-20.

## Quick start
    cp .env.example .env      # fill in secrets
    docker compose up -d
    uv sync
    uv run alembic upgrade head   # create the tables
    uv run concierge ingest       # load every snapshot found in data/raw/seattle/ (safe to run again, about 3 minutes)
                                  # reviews: last 2 years, names masked, append-only. To re-mask: TRUNCATE reviews, then ingest
    uv run concierge --help

## Tests
    uv run pytest tests/unit      # fast, needs nothing: no Docker, no network, no API keys
    uv run pytest                 # everything; needs `docker compose up -d` (Postgres)
    uv run pytest -m "not integration"   # same as unit plus the architecture test

`tests/unit/` mirrors `src/concierge` (cli, services, ingest, db). `tests/integration/` runs against a throwaway
`concierge_test` database that the real Alembic migration builds, and never touches your dev data. Everything under
`integration/` is marked `integration` automatically and is skipped when Postgres is not running.
Fixtures sit next to the tests that use them (`conftest.py` per folder); helpers are factory fixtures.
