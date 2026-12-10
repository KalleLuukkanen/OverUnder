# 0007. No per-player correction of the model's misses

- Status: Rejected
- Date: 2026-12-09

## Context

The model sees a player through averages. A player who keeps beating them, such as a young player
getting better quickly or someone with a new, bigger role, looks to the model like a hot streak that
will cool down. The model then stays too low on that player game after game. Victor Wembanyama in
2026-27 is the clear example: predicted 26.8 points a game on average, actual 31.6.

The idea was to learn from the model's own misses. Before each game, add part of the player's
earlier average miss (actual − predicted):

```
correction = sum of misses / (games + k)
```

`k` is how many games of doubt there are: with few games the correction stays small, and with many
it approaches the full average miss. `k` and the miss window (season, last 20, last 40) were picked
per stat on the validation seasons and scored on the test seasons ([ml-service/ml/correct.py](../../../ml-service/ml/correct.py)).

## Decision

Don't use it. Every stat picked the largest `k` tried (160) or no correction, which means as little
correction as possible:

| Season | Without | With correction |
|---|---|---|
| 2025-26 (Brier) | 0.2054 | 0.2053 |
| 2026-27 so far (Brier) | 0.2039 | 0.2040 |

For almost every player the misses are noise around zero. A correction large enough to fix the rare
real case hurts all the others more than it helps. An age or years-in-the-league feature was also
checked, and the misses showed no pattern by age (young players are, if anything, predicted
slightly high).

## Consequences

- The model stays as it is. A player who is truly breaking out is underrated for a while, until the
  averages catch up. The page shows the hit rates next to the model so the user can see the gap.
- The code and the result stay in `correct.py` as a record, with a test, so the experiment can be
  re-run when there's more data.
- The most promising fix is a different input: **bookmaker lines**. The market moves quickly on a
  breakout player, and the line as a feature would carry that information. The current data source
  doesn't have lines ([0002](0002-kaggle-dataset-as-data-source.md)), so it's left for later.
