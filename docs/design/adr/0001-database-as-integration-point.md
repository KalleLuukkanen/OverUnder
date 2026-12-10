# 0001. The database is the only link between the services

- Status: Accepted
- Date: 2026-11-13 (extended to ml-api 2026-12-08)

## Context

OverUnder has three kinds of work that run on different schedules and in different languages:

- importing NBA data once a day (Python, because of the data libraries)
- serving the web app on every request (TypeScript)
- computing model chances (Python, because of pandas and LightGBM)

They could talk to each other directly. For example, the sync could tell the server or ml-api when
it's done, or the server could ask the sync for fresh data. Every direct link is something that can
fail, has to be versioned and must be up at the same time as the other side.

The app runs on one small machine with Docker Compose, and every part of it already needs Postgres.

## Decision

The services share data only through Postgres, and each table has one writer:

- nba-sync writes the NBA tables.
- The server writes users, bets and the watchlist.
- ml-api writes `model_prediction`.
- The offline ML jobs write `estimate_backtest`.

Readers poll or query when they need something. The one direct call is server → ml-api for a model
chance, because that is a computation on request, not a data hand-off.

ml-api notices new data by itself: every 5 minutes it reads a cheap fingerprint of the tables
(~50 ms) and rebuilds its features only when the fingerprint changed.

## Consequences

- A failed or slow import can't break page loads. The data is only older. The services can be
  started, restarted and deployed in any order after the migrations.
- There's no message queue, no internal API between the sync and the rest, and no shared code
  between Python and TypeScript. The schema is the contract, and Flyway migrations, checked in CI,
  are where it changes.
- One writer per table means no two services ever update the same rows. Upserts make the sync safe to
  re-run.
- The cost: changes reach ml-api with up to 5 minutes' delay instead of right away, and every reader
  depends on the schema. A column rename is a change in several services at once.
- It fits one machine and one database. With much more traffic, the reads would need replicas or
  caching, but the one-writer split would stay.
