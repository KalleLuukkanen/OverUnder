# 0002. NBA data from a public Kaggle dataset, imported daily

- Status: Accepted
- Date: 2026-11-13

## Context

The app needs every player's box score for every game, team game lines, the upcoming schedule and
player bios, both for the current season and going back decades for career pages and model training.

The options were:

- **The NBA's own stats endpoints.** These are undocumented and not meant for third-party use, and
  they turn away automated clients. Using them would have meant imitating a browser to get around
  that, which is not acceptable for this project.
- **A paid sports-data API.** Reliable and often live, but costly for a portfolio project, and usually
  limited in history or request count.
- **A public dataset.** The Kaggle dataset "Historical NBA Data and Player Box Scores" (CC0 licence,
  refreshed nightly) has box scores back to 1946, team stats, the schedule and player bios.

## Decision

Use the Kaggle dataset through `kagglehub`. A full import loads the history once. After that,
nba-sync downloads the dataset every day (18:00 UTC by default) and upserts only the current season.

## Consequences

- Free, licensed for reuse, and the same source for history and the current season, so the model
  trains on exactly the kind of data it is later asked about.
- **The data is a day behind, not live.** In-game updates are out of scope. A box score appears after
  the dataset's nightly refresh and the next sync.
- **The app depends on one maintainer's dataset.** If it's late, the model would quietly predict from
  stale inputs. ml-api therefore checks for recent games without box scores and pauses its answers
  until they arrive (see [prediction-flow.md](../prediction-flow.md)). If the dataset stopped, only
  the collector would have to change, because the rest of the app reads the database
  ([0001](0001-database-as-integration-point.md)).
- The dataset's quirks are handled in one place, the collector: US Eastern times without an offset,
  team nicknames instead of ids, game ids with and without leading zeros, and DNP rows.
- No bookmaker lines come with it. The user types in the line and odds, and the model can't use
  the market's line as a feature.
