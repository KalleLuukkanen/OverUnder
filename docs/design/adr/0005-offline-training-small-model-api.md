# 0005. Models are trained offline and served by a small FastAPI service

- Status: Accepted
- Date: 2026-12-08

## Context

The models from [0004](0004-lightgbm-over-hit-rate-blend.md) need Python (pandas, LightGBM, scipy).
The web server is TypeScript. The machine has 3.9 GB of memory for everything (WSL), and training on
several seasons takes well over a gigabyte.

The questions were:

1. **Where do predictions run?**
   - Export the trees and evaluate them in Node.
   - Precompute every chance into a table.
   - Run a Python service.
2. **When does training run?**
   - On a schedule inside the service.
   - By hand.

Precomputing doesn't work well: the line is free text, and the who's-out toggle gives each player
thousands of possible lineups. Evaluating LightGBM in Node would mean rebuilding the feature
pipeline in TypeScript, and two copies of the features would drift apart.

## Decision

- **Serving:** ml-api, a FastAPI service with a single endpoint, `GET /players/{id}/chance`. It loads
  the model files at start-up. It also keeps every player's next-game features in memory and rebuilds
  them in a background thread when the data changes. It uses the same feature code as training
  (`ml.features`), so training and serving can't disagree.
- **Training:** by hand, with `docker compose run --rm ml python -m ml.train` and then `ml.evaluate`,
  with the app stopped. The models and their spreads are saved as files under `ml-service/models/`,
  in a folder per version.
- **Isolation:** ml-api has no published port. Only the server calls it, inside the compose network,
  with a timeout. Any failure becomes a 503 that the page handles.
- **Memory limits:** ml-api has `mem_limit: 700m` and the training job `1500m`.

## Consequences

- One feature pipeline in one language. Training and serving use the same code, and the pytest
  suite checks it, for example that a game's features use only earlier games.
- Requests are fast (one row through the trees, no database query), and none of them waits for a
  feature build.
- Retraining is a decision, not a cron job. A new model goes live only after it has been compared with
  the old one, and the version name changes so its track record starts fresh. The cost is that the
  model doesn't learn by itself: new games change its inputs (averages, absences) every day, but not
  its trees.
- The app works without the model. If ml-api is down or starting, player props fall back to hit
  rates.
- There's one more service to run and watch. The model files aren't in git, so a fresh clone has
  none. *Update 2026-12-10:* ml-api now starts without them and answers 503 ("hasn't been trained
  yet") until they're trained, so training is an optional step when running the app locally.
