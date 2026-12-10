# 0004. A LightGBM model per stat replaces the hit-rate blend for player props

- Status: Accepted
- Date: 2026-12-07 (live 2026-12-08, current version lgbm-v3)

## Context

The first estimator, **blend-v1** ([server/estimate.ts](../../../server/estimate.ts)), is a
weighted mix of hit rates: last 10 games 40 %, season 40 %, against the opponent 20 %, each pulled
toward 50 % when the sample is small. It's easy to explain and it shows on the page next to the raw
hit rates. It doesn't know about:

- minutes trends
- rest days
- home or away
- the opponent's defence
- **which teammates are out**, often the biggest factor for a single game

It also has to be recomputed for every line, because a hit rate is tied to a line.

Options considered:

- **Tune the blend:** more weights and more samples. It still can't use teammates or rest.
- **A linear model (Ridge):** built as a baseline next to "his recent average". A linear model
  can't easily capture interactions, for example a teammate being out matters more for a high-usage
  player.
- **Gradient-boosted trees (LightGBM)**, one per stat: good with tabular data of this size
  (around 100k training rows), fast to train on a laptop, and small model files.

## Decision

Train one LightGBM regressor per stat (points, rebounds, combos like PRA, and so on). It predicts the
player's **expected value** in the next game, not a yes/no for one line. A negative binomial
distribution around that mean, with a spread fitted per stat on the validation seasons, turns it
into P(over) and P(under) for any line.

Seasons are split by time, never randomly: train 2018-19 to 2022-23, validate on 2023-24 and
2024-25 (early stopping and the spreads), and test on 2025-26 and later, which the model never saw.

The model is compared with blend-v1 on exactly the same bets (three lines per player and stat
around the last-20 average).

Result on 2025-26 (test season), all player props:

| Estimator | Brier score (lower is better) |
|---|---|
| blend-v1 | 0.2134 |
| lgbm-v3 | 0.2065 |

Versions were compared with `ml.compare`:
- lgbm-v2 added teammates out (Brier 0.2071 → 0.2055).
- lgbm-v3 added teammates returning from a long absence (0.2055 → 0.2054, and 0.2023 → 0.2018 on
  the bets where that applies).

## Consequences

- Player props use the model. blend-v1 stays for team bets, for stats the model isn't live for (`ftm`
  was too confident in calibration) and as the fallback when ml-api is down.
- One model per stat covers every line, and a user can mark teammates out or back with the who's-out
  toggle and get a new chance from the same model.
- It's harder to explain than "7 of the last 10". The page still shows the hit rates beside the model
  so users can see both.
- It adds a Python service with its own memory and start-up time
  ([0005](0005-offline-training-small-model-api.md)).
- Backtests aren't proof. Every prediction is logged before its game (`model_prediction`) and scored
  on the accuracy page once the game is played, as a live out-of-sample check.
- Each model version has a name (`lgbm-v3`) that is stored with every prediction and saved leg, so
  versions are never mixed in the scores.
