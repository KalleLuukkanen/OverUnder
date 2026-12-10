# Prediction flow

How a box score from last night becomes "42 % chance of over 28.5" on the prop checker. There are
four parts, each running on its own schedule:

1. **Daily sync**: nba-sync imports the season into Postgres.
2. **Feature rebuild**: ml-api notices the new data and rebuilds its next-game feature table.
3. **Model chance request**: a user checks a prop and the chance is computed from that table.
4. **Saving and grading**: a saved leg keeps the chance it was shown, and it is graded once the box
   score arrives.

Training is a fifth, manual part. It's described at the end.

## 1. Daily sync

```mermaid
sequenceDiagram
    autonumber
    participant S as nba-sync<br/>(scheduler.py)
    participant K as Kaggle dataset
    participant DB as Postgres

    Note over S: at start-up, then every day at NBA_SYNC_HOUR_UTC (18:00)
    S->>K: kagglehub download (box scores, team stats, schedule, bios)
    K-->>S: CSV files
    S->>S: keep only the current season, parse minutes, times (US Eastern → UTC)
    S->>DB: upsert teams, games, box scores, season totals, team game lines, bios
    Note over S,DB: every write is INSERT ... ON CONFLICT DO UPDATE,<br/>so a re-run or a half-finished run is safe
    alt the download or a write fails
        S->>S: print the traceback, try again tomorrow
    end
```

The sync is the only writer of NBA data. Nothing waits for it: the other services just see newer
rows when it's done.

## 2. Feature rebuild in ml-api

```mermaid
sequenceDiagram
    autonumber
    participant L as ml-api<br/>refresh_loop (thread)
    participant DB as Postgres
    participant M as memory<br/>(_table, _rotation, _freshness)

    loop every 5 minutes
        L->>DB: data_version(): schedule hash, box-score count, rosters hash (~50 ms)
        DB-->>L: fingerprint
        alt same fingerprint and the table is younger than 6 h
            L->>L: sleep
        else changed (or 6 h old)
            L->>DB: data_freshness(): games 2–30 days old without box scores
            L->>DB: next_game_features(): history → rolling averages, rest days, absences
            DB-->>L: rows
            L->>M: swap in the new tables in one assignment
            opt no box scores missing
                L->>DB: log_predictions(): today's and tomorrow's games → model_prediction (upsert)
            end
        end
    end
    Note over L,DB: a failed build keeps the old table and retries in 1 minute
```

- **Why a fingerprint:** building the features takes a few seconds of CPU and a few hundred MB of
  memory, while the fingerprint takes ~50 ms. New data reaches the model within 5 minutes of the sync
  without rebuilding all day for nothing.
- **Why a whole-table swap:** requests read `_table` without a lock. Replacing the reference in one
  step means a request sees either the old table or the new one, never half of each.
- **Why the freshness check:** if recent games have no box scores, the features are wrong without
  any error (old averages, too many rest days) and the model would still sound confident. ml-api
  refuses to answer in that state (see 3). It also skips logging, so the track record isn't filled
  with predictions made from stale data.

## 3. Model chance request

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant C as client<br/>useModelChance
    participant SV as server<br/>nbaModelController
    participant MC as mlClient.ts
    participant A as ml-api<br/>GET /players/{id}/chance

    U->>C: opens the prop checker (player, stat, line)
    C->>SV: POST /api/nba/players/:id/model-chance { stat, line, out?, back? }
    SV->>SV: validate id, stat, line, out/back lists (max 20 ids)
    SV->>MC: getModelChance(id, stat, line, { out, back })
    MC->>A: GET ?stat=pts&line=28.5&out=…&back=… (5 s timeout)
    alt no model for the stat / no upcoming game / < 3 recent games
        A-->>MC: 404 { detail }
    else still starting / box scores behind
        A-->>MC: 503 { detail }
    else ok
        A->>A: take the player's row, apply who's out / back to the absence features
        A->>A: LightGBM → expected mean, negative binomial → P(over), P(under), P(push)
        A-->>MC: 200 { mean, over, under, push, game, teammates }
    end
    alt timeout or connection refused
        MC-->>SV: { ok: false, 503, "The model is not available right now" }
    else
        MC-->>SV: the answer, or its status and message
    end
    SV-->>C: 200 JSON, or { error } with 404 / 503 / 502
    C-->>U: model card with the chance and the who's-out toggle,<br/>or the message in place of the card
```

- **The model predicts a mean, not a yes/no.** LightGBM gives the expected value (e.g. 27.4
  points). A negative binomial with a spread fitted per stat in `ml.evaluate` turns that into a
  probability for any line. One model per stat therefore covers every line the user types.
- **Who's out:** without `out`, the model guesses that whoever missed the team's latest game is still
  out. The toggle sends the user's own list instead. Only rotation players count, as in training.
  Long-term absentees can be marked `back`, and the model then gets their averages from before the
  absence.
- **Failure is a normal answer.** `getModelChance` never throws. Every failure ends up as a status and
  a message the client shows in place of the card. The hit rates on the same page come from the
  server's own SQL and don't depend on ml-api.
- **Changing who's out doesn't flash the card.** The client hook keeps the previous answer on screen
  (`refreshing`) while the new one loads.

## 4. Saving a leg and grading it

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant SV as server<br/>parlayRepository
    participant A as ml-api
    participant DB as Postgres

    U->>SV: POST /api/parlays/:id/legs (or /api/parlays/singles) { player, stat, line, side, odds, lineup }
    SV->>DB: the player's next game
    SV->>DB: same-game rules (parlayRules.ruleOf): no clashing legs
    SV->>A: the chance with the user's lineup (3 s timeout)
    A-->>SV: chance, or nothing
    SV->>DB: INSERT parlay_leg (… model, model_chance, model_mean)
    Note over SV,DB: the chance is a snapshot: the leg keeps what the user saw,<br/>even after the model or the data changes

    Note over DB: later: nba-sync writes the box score

    U->>SV: GET /api/parlays
    SV->>DB: legs joined with box scores and game scores
    SV->>SV: gradeLeg / gradeTeamLeg → hit, miss, push, void, pending<br/>gradeParlay → won, lost, pending, void
    SV-->>U: My bets with statuses
```

- **Grading happens on read.** Results aren't stored. They're computed from the box score every
  time the bets are loaded. A corrected box score from the sync therefore fixes the grade, and there's
  no grading job to schedule or keep in step. The rules are pure functions in
  [server/parlayRules.ts](../../server/parlayRules.ts) and are unit-tested.
- **The model call has a shorter timeout here** (3 s instead of 5 s): adding a leg shouldn't feel slow,
  and a leg without a model chance is still a valid bet.
- **The model only predicts the next game.** If the model's next game for the player isn't the leg's
  game, no chance is saved.

## The live track record

`log_predictions` in step 2 writes the model's chance for three lines per stat (around the player's
last-20 average) for every rotation player (20+ minutes) with a game today or tomorrow. Rows are
upserted until the game starts, so the last prediction before tip-off is the one that counts. The
accuracy page joins `model_prediction` with the finished box scores and scores them (Brier score,
calibration buckets). This is the out-of-sample check: these predictions were made before the games
were played.

## Training (manual, offline)

```mermaid
flowchart LR
    db[(Postgres<br/>all seasons)] --> train["ml.train<br/>features + LightGBM per stat<br/>split by season"]
    train --> files[/"models/*.txt"/]
    files --> evaluate["ml.evaluate<br/>fit the spread (alpha) per stat,<br/>backtest vs blend-v1"]
    evaluate --> alphas[/"models/alphas.json"/]
    evaluate --> report[(estimate_backtest)]
    files & alphas --> restart["restart ml-api<br/>(loads them at start-up)"]
```

Run with the app stopped, because of the memory limit:
`docker compose run --rm ml python -m ml.train`, then `ml.evaluate`. The model name (`lgbm-v3`) is
stored with every logged prediction and saved leg, so a new version's track record starts fresh
instead of mixing with the old one.
