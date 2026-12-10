# Architecture

How OverUnder is split into services and how they talk to each other. The diagrams follow the
[C4 model](https://c4model.com/): first the system and its surroundings (level 1), then the
containers inside it (level 2). They are drawn as Mermaid flowcharts so GitHub renders them.

## Level 1: system context

```mermaid
flowchart LR
    user(["<b>Bettor</b><br/>checks hit rates and model chances,<br/>saves parlays and single bets"])
    overunder["<b>OverUnder</b><br/>NBA prop research app"]
    kaggle[("<b>Kaggle dataset</b><br/>historical NBA box scores<br/>and schedule, refreshed nightly")]

    user -- "uses (browser)" --> overunder
    overunder -- "downloads the current season daily" --> kaggle
```

OverUnder depends on one outside system: a public Kaggle dataset (CC0) with NBA box scores and the
schedule. There's no betting-site integration. The user types in the line and odds themselves.

## Level 2: containers

```mermaid
flowchart TB
    user(["Bettor<br/>(browser)"])

    subgraph compose["Docker Compose"]
        client["<b>client</b><br/>React + Vite + TypeScript<br/>:5173"]
        server["<b>server</b><br/>Express + TypeScript<br/>REST API, auth, grading<br/>:8000"]
        mlapi["<b>ml-api</b><br/>FastAPI + LightGBM<br/>next-game prop chances<br/>:8001 (internal only)"]
        sync["<b>nba-sync</b><br/>Python scheduler<br/>daily import"]
        db[("<b>database</b><br/>PostgreSQL 17")]
        flyway["<b>database-migrations</b><br/>Flyway, runs once at start-up"]
        ml["<b>ml</b> (profile, on demand)<br/>training and evaluation jobs"]
    end

    kaggle[("Kaggle dataset")]
    models[/"ml-service/models/<br/>model files + spreads"/]

    user -- "HTTP" --> client
    client -- "REST /api/*, cookies" --> server
    server -- "SQL (postgres.js)" --> db
    server -- "GET /players/{id}/chance<br/>5 s timeout" --> mlapi
    mlapi -- "SQL: features, logs predictions" --> db
    mlapi -. "loads at start-up" .-> models
    sync -- "upserts games, box scores, rosters" --> db
    sync -- "kagglehub download" --> kaggle
    flyway -- "schema V1..V17" --> db
    ml -- "reads history, saves backtests" --> db
    ml -. "writes" .-> models
```

| Container | Tech | Responsibility |
|---|---|---|
| client | React 19, Vite, TypeScript | Pages for games, players, teams, the prop checker, "My bets" and the accuracy page. Talks only to the server. |
| server | Express 4, TypeScript, postgres.js, Better Auth | REST API under `/api`: NBA data, hit rates and splits, parlays and singles, the watchlist and calibration. Grades saved bets against box scores. Proxies model chances from ml-api. |
| ml-api | FastAPI, LightGBM, pandas | Keeps a table of next-game features in memory and answers "chance of over X" for one player and stat. Logs its predictions for the live track record. |
| nba-sync | Python, kagglehub, psycopg | Imports the current season once at start-up and then every day (18:00 UTC by default). Every write is an upsert, so a re-run is safe. |
| database | PostgreSQL 17.5 | The single source of truth: NBA data, users, bets, predictions and backtest reports. |
| database-migrations | Flyway 11 | Applies `database-migrations/V*.sql` before the server, sync and ml-api start. |
| ml | Python (same image as ml-api) | One-off jobs: `ml.train`, `ml.evaluate`, `ml.compare`. Not started by `docker compose up`. |

## Design points

- **The database is the integration point.** nba-sync writes, and the server and ml-api read. The
  services never call each other except server → ml-api. A slow or failed import can't break page
  loads. It only makes the data older.
- **The ML model is optional at runtime.** The server calls ml-api with a 5-second timeout and turns
  every failure into a 503 with a message ([server/mlClient.ts](../../server/mlClient.ts)). The page
  then shows the historical hit rate without the model card, and everything else works.
- **ml-api is not exposed to the host.** Only the server reaches it, by service name inside the
  compose network, so the model needs no authentication of its own.
- **Features are built in the background.** ml-api checks a small data fingerprint every 5 minutes
  (schedule, box-score count, rosters) and rebuilds the feature table only when it changed or is
  6 hours old. Requests read the last finished table and never wait for a build. See
  [prediction-flow.md](prediction-flow.md).
- **Training is offline.** Models are trained by hand with the `ml` profile and saved as files. The
  live service only loads them. Training needs more memory than the development machine (3.9 GB in
  WSL) has with the app running, so it runs with the app stopped.
- **Schema changes go only through Flyway.** No service creates tables. CI runs `migrate` and
  `validate` on an empty Postgres for every push.

## Deployment

All of this currently runs locally with Docker Compose. The memory limits in
[compose.yaml](../../compose.yaml) (`ml` 1500 MB, `ml-api` 700 MB) are set so the stack fits on a
small machine.
