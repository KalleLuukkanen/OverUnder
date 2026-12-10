# Data model

The PostgreSQL schema as built by the Flyway migrations in
[database-migrations/](../../database-migrations/) (V1 to V17). It falls into three areas, each with
one owner that writes it:

| Area | Tables | Written by |
|---|---|---|
| NBA data | `nba_team`, `nba_team_season`, `nba_player`, `nba_game`, `nba_player_game`, `nba_team_game`, `nba_player_season` | nba-sync (upserts) |
| Users and bets | `app_user`, `session`, `account`, `verification`, `parlay`, `parlay_leg`, `watchlist` | server (Better Auth and the REST API) |
| Model evaluation | `model_prediction`, `estimate_backtest` | ml-api (predictions), `ml.evaluate` and `backtestEstimate.ts` (backtests) |

Each table has one writer, so no two services ever update the same rows.

The diagrams show the keys and the columns that matter for the design. Wide stat tables are cut down
(`pts … fta` means the rest of the box-score columns).

## NBA data

```mermaid
erDiagram
    nba_team ||--o{ nba_team_season : "name in a season"
    nba_team |o--o{ nba_player : "current team"
    nba_team ||--o{ nba_game : "home"
    nba_team ||--o{ nba_game : "away"
    nba_game ||--o{ nba_player_game : "box score"
    nba_player ||--o{ nba_player_game : "played"
    nba_team ||--o{ nba_player_game : "played for"
    nba_game ||--o{ nba_team_game : "team line"
    nba_team ||--o{ nba_team_game : ""
    nba_player ||..o{ nba_player_season : "season totals (no FK)"

    nba_team {
        int id PK "nba.com id, e.g. 1610612750"
        text abbreviation UK "today's, e.g. MIN"
        text name
    }
    nba_team_season {
        int team_id PK, FK
        text season PK "e.g. 2007-08"
        text abbreviation "e.g. SEA"
        text name
    }
    nba_player {
        int id PK "nba.com person id"
        text name
        int team_id FK "NULL = free agent"
        date birth_date
        text position "plus height, draft, school ..."
    }
    nba_game {
        text id PK "e.g. 0022500123"
        date game_date
        text season "e.g. 2026-27"
        int home_team_id FK
        int away_team_id FK
        timestamptz start_time
        smallint home_score "NULL until played"
        smallint away_score
        smallint overtime_periods
    }
    nba_player_game {
        int player_id PK, FK
        text game_id PK, FK
        int team_id FK
        int opponent_id FK
        bool is_home
        numeric minutes
        smallint pts "reb ast stl blk tov fgm ... fta"
    }
    nba_team_game {
        text game_id PK, FK
        int team_id PK, FK
        smallint q1 "q2 q3 q4 ot1 ot2"
        smallint season_wins
        smallint reb "and other team stats"
    }
    nba_player_season {
        int player_id PK
        text season_type PK "regular / playoffs"
        text season PK
        text teams "e.g. PHX/CLE"
        smallint games
        int pts "season totals"
    }
```

- **The natural keys come from the source.** Teams, players and games use the nba.com ids from the
  dataset instead of surrogate keys, so the sync can upsert by id and re-running it never makes
  duplicates. `nba_player_game` and `nba_team_game` use composite keys (player + game, game + team)
  for the same reason.
- **A game exists before it's played.** The schedule is imported ahead, so a future game is a row with
  `start_time` and NULL scores. "Upcoming" means `home_score IS NULL`. Model predictions and bet legs
  point at these future games.
- **Teams change names.** `nba_team` holds today's name and `nba_team_season` the name in each past
  season (Seattle SuperSonics → Oklahoma City). The SQL functions `nba_team_abbreviation(team_id,
  season)` and `nba_team_name(...)` fall back to today's name when no season row exists.
- **`nba_player_game.team_id` is the team in that game,** not the player's current team, so traded
  players' old games stay with the right team.
- **`nba_player_season` has no foreign key.** It holds career totals going back further than the
  players the app has imported, so some ids have no `nba_player` row.
- **Derived columns were backfilled in the migration.** V3 (scores) and V7 (overtime) add a column
  and fill it from the existing box scores in the same migration, so an existing database didn't
  need a re-import.

## Users and bets

```mermaid
erDiagram
    app_user ||--o{ session : ""
    app_user ||--o{ account : ""
    app_user ||--o{ parlay : "owns"
    app_user ||--o{ watchlist : "follows"
    parlay ||--o{ parlay_leg : "legs (a single has exactly one)"
    nba_game |o--o{ parlay_leg : "the leg's game"
    nba_player |o--o{ parlay_leg : "player prop"
    nba_team |o--o{ parlay_leg : "team bet"
    nba_player |o--o{ watchlist : ""
    nba_team |o--o{ watchlist : ""

    app_user {
        text id PK
        text name
        text email UK
    }
    session {
        text id PK
        text token UK
        text userId FK
        timestamptz expiresAt
    }
    account {
        text id PK
        text userId FK
        text providerId "credential"
        text password "hashed"
    }
    parlay {
        serial id PK
        text user_id FK "ON DELETE CASCADE"
        text kind "parlay | single"
        text name
        numeric odds "total decimal odds, optional"
        timestamptz created_at
    }
    parlay_leg {
        serial id PK
        int parlay_id FK "ON DELETE CASCADE"
        text game_id FK
        int player_id FK "player prop ..."
        text stat "pts, pra, ..."
        int team_id FK "... or team bet"
        text market "win, spread, total, ..."
        numeric line
        text side "over | under"
        numeric odds "optional"
        text model "e.g. lgbm-v3, snapshot"
        real model_chance "0-1, the leg's side"
        real model_mean
    }
    watchlist {
        serial id PK
        text user_id FK "ON DELETE CASCADE"
        int player_id FK "player ..."
        int team_id FK "... or team"
    }
```

- **Better Auth owns four tables.** `app_user`, `session`, `account` and `verification` follow Better
  Auth's schema (camelCase columns) and are written only by the library. The user table is renamed
  from `user` because that's a reserved word in Postgres.
- **One leg table for two kinds of legs.** A leg is either a player prop (`player_id` + `stat`) or a
  team bet (`team_id` + `market`). The CHECK `parlay_leg_player_or_team` makes sure exactly one of the
  pairs is set. The other option, two leg tables, would have made "all legs of a parlay", ordering
  and grading a UNION everywhere.
- **Singles are a parlay kind** (`parlay.kind`, V17), not a table of their own. A single is a parlay
  with one leg, and the same grading, odds and listing code works for both. The one-leg rule is
  enforced in the server: a single is created with its leg in one request, and legs can't be added
  to or removed from it. See the ADRs.
- **Results aren't stored.** There's no status column on `parlay` or `parlay_leg`. Grading joins the
  leg with `nba_player_game` / `nba_game` when the bets are read
  ([prediction-flow.md](prediction-flow.md#4-saving-a-leg-and-grading-it)).
- **The model's chance is a snapshot.** `model`, `model_chance` and `model_mean` are copied onto the
  leg when it's saved, so the bet keeps the chance the user saw even after the model is retrained.
- **Deleting a user deletes their data.** `ON DELETE CASCADE` from `app_user` covers sessions,
  accounts, parlays (and through them the legs) and the watchlist.
- **A watchlist entry is a player or a team.** The CHECK `(player_id IS NULL) <> (team_id IS NULL)`
  enforces this, and two partial unique indexes stop the same player or team from being followed
  twice.

## Model evaluation

```mermaid
erDiagram
    nba_game ||--o{ model_prediction : ""
    nba_player ||--o{ model_prediction : ""

    model_prediction {
        serial id PK
        text game_id FK
        int player_id FK
        text stat
        numeric line
        text model "e.g. lgbm-v3"
        real mean "expected value"
        real model_chance "0-1, over"
        real blend_chance "0-1, blend-v1, for comparison"
        timestamptz updated_at
    }
    estimate_backtest {
        serial id PK
        text model "lgbm-v3, blend-v1"
        jsonb report "seasons, line rule, scores per bet type"
        timestamptz created_at
    }
```

- **`model_prediction` is the live track record.** UNIQUE `(game_id, player_id, stat, line, model)`
  lets ml-api upsert the same prediction every time it rebuilds, until the game starts. The last
  prediction before tip-off is the one that stays. `model` in the key keeps each model version's
  record separate.
- **No outcome column here either.** The accuracy page joins the prediction with the box score when
  it's read, the same way bets are graded.
- **`estimate_backtest` stores reports as JSONB.** Each backtest run is one row, and the accuracy page
  shows the newest one per model. The report's shape (seasons, buckets, scores per bet type) changed
  while the model was developed. JSONB let it change without a migration each time, and nothing
  queries inside it.

## Access rule

Old seasons are member-only, but only for browsing game lists (`openFrom(req)` in
[server/access.ts](../../server/access.ts)). That rule lives in the server, not the schema. Hit rates,
the backtest and the ML features always use all the data, so a signed-out user gets the same chances
as a member.
