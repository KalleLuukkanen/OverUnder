# OverUnder

[![CI](https://github.com/KalleLuukkanen/OverUnder/actions/workflows/ci.yml/badge.svg)](https://github.com/KalleLuukkanen/OverUnder/actions/workflows/ci.yml)

## Description

OverUnder is a general sports site, which includes information about your favorite sports. What makes it special, is the prop checker, to check the probabilities of a bet before you make it. This is a work in progress, so new features are being implemented constantly. 

## Stack

- **Client:** React 19, TypeScript, Vite, Tailwind CSS v4, React Router, lucide-react icons. Tested with Vitest and Testing Library, linted with oxlint.
- **Server:** Node.js 22, Express, TypeScript run with tsx, postgres.js for queries. Tested with Vitest.
- **Auth:** Better Auth with email and password, stored in Postgres through Kysely.
- **Database:** PostgreSQL 17, with migrations run by Flyway.
- **Data collector:** Python 3.12 with kagglehub and psycopg. It loads NBA box scores and schedules from Kaggle and syncs the current season daily.
- **ML service:** Python 3.12, pandas and LightGBM, one model per stat that predicts a player's next game, served to the server by a FastAPI service. Tested with pytest.
- **Infrastructure:** Docker Compose runs every service. GitHub Actions runs the checks on every push.

## Design

```mermaid
flowchart LR
    browser(["Browser"]) --> client["client<br/>React"]
    client -- "REST" --> server["server<br/>Express"]
    server -- "SQL" --> db[("PostgreSQL")]
    server -- "model chance" --> mlapi["ml-api<br/>FastAPI + LightGBM"]
    mlapi -- "SQL" --> db
    sync["nba-sync<br/>daily"] -- "upserts" --> db
    sync --> kaggle[("Kaggle dataset")]
```

The services share data only through Postgres. The one direct call is the server asking ml-api for
a player prop's chance, and the app keeps working with hit rates when the model is unavailable.

The design docs are in [docs/design](docs/design/README.md):

- [Architecture](docs/design/architecture.md): C4 context and container diagrams
- [Prediction flow](docs/design/prediction-flow.md): sequence diagrams from the daily sync to a graded bet
- [Data model](docs/design/data-model.md): ER diagrams of the schema
- [Decision records](docs/design/adr/README.md): why LightGBM, why grade on read, why singles are a parlay kind, and more

## A few screenshots

- Homepage:

![OverUnder Home Page](docs/screenshots/homepage.png)

- Prop checker:

![OverUnder Prop Checker](docs/screenshots/propchecker.png)

- My bets page:

![OverUnder My bets](docs/screenshots/betspage.png)

- Accuracy page:

![OverUnder Accuracy](docs/screenshots/accuracypage.png)

- Stats page:

![OverUnder Stats](docs/screenshots/statspage.png)

- Game page:

![OverUnder Game Page](docs/screenshots/gamepage.png)

- Player page:

![OverUnder Player Page](docs/screenshots/playerpage.png)

- User page:

![OverUnder User Page](docs/screenshots/userpage.png)



## Running locally

### Requirements

- [Docker](https://docs.docker.com/get-docker/) with Docker Compose
- A [Kaggle](https://www.kaggle.com/) account and API token (the NBA data is downloaded from Kaggle)

### 1. Clone the repository

```bash
git clone https://github.com/KalleLuukkanen/OverUnder.git
cd OverUnder
```

### 2. Create `project.env`

Create a file called `project.env` in the project root. It isn't in git because it holds passwords and keys.

```env
POSTGRES_USER=username
POSTGRES_PASSWORD=password
POSTGRES_DB=database

FLYWAY_USER=username
FLYWAY_PASSWORD=password
FLYWAY_URL=jdbc:postgresql://database:5432/database

PGUSER=username
PGPASSWORD=password
PGDATABASE=database
PGHOST=database
PGPORT=5432

BETTER_AUTH_SECRET=<random string, at least 32 characters>
BETTER_AUTH_URL=http://localhost:8000

KAGGLE_USERNAME=<your Kaggle username>
KAGGLE_KEY=<your Kaggle API key>
```

- The database user, password and name must match across the `POSTGRES_`, `FLYWAY_` and `PG` variables. The database name also goes at the end of `FLYWAY_URL`.
- Generate `BETTER_AUTH_SECRET` with, for example, `openssl rand -base64 32`.
- Get the Kaggle key from Kaggle → Settings → API → Create New Token.

### 3. Start the app

```bash
docker compose up -d
```

This starts the following:

- the database, with migrations applied automatically
- the server at http://localhost:8000
- the client at http://localhost:5173
- a daily sync of the current NBA season
- the ML service (ml-api), which gives model chances once a model has been trained (step 5)

### 4. Load NBA data

The database starts empty. This command loads the previous and current season:

```bash
docker compose run --rm nba-ingest
```

To load past seasons for the historical search (all the way back to 1996-97), run:

```bash
docker compose run --rm nba-ingest python -m collectors.nba_collector --since 1996-97
```

The full backfill takes a while. To load only specific seasons, run:

```bash
docker compose run --rm nba-ingest python -m collectors.nba_collector --seasons 2024-25 2025-26
```

### 5. Train the model (optional)

The app works without this step. Every player prop then shows its hit rates, and the model card says
the model hasn't been trained yet. The trained models aren't in git, so to get the model's chances
you train them yourself.

Training uses the seasons from 2016-17 on, so load those first (this takes a while):

```bash
docker compose run --rm nba-ingest python -m collectors.nba_collector --since 2016-17
```

Then train a model per stat, fit their spreads and save a backtest for the accuracy page, and restart
ml-api so it loads them:

```bash
docker compose stop client server nba-sync ml-api  # free memory, training needs about 1.5 GB
docker compose run --rm ml python -m ml.train
docker compose run --rm ml python -m ml.evaluate
docker compose up -d
```

With plenty of memory you can skip stopping the app. The models are
saved in `ml-service/models/` and stay there until you train again. See the
[prediction flow](docs/design/prediction-flow.md#training-manual-offline) for what the steps do.

### 6. Open the app

Go to http://localhost:5173. Sign up for an account to use past seasons and parlays.

### Stopping

```bash
docker compose stop     # stop the app, keep the data (start again with docker compose up -d)
docker compose down -v  # remove the containers and delete the database
```

## Tests

Every push to `main` and every pull request runs [CI](.github/workflows/ci.yml) on GitHub Actions, four jobs in parallel:

| Job | What it checks |
|---|---|
| client | typecheck and production build, oxlint, Vitest + Testing Library (parlay chances, leg labels, the who's-out toggle, saving bets) |
| server | typecheck, Vitest (grading of bets, the same-game parlay rules, the hit rate estimate, calibration scoring, the ML API client) |
| ml | pytest on made-up box scores (features never use the game's own result, teammates out / back from injury, evaluation helpers) |
| migrations | every Flyway migration applied to an empty Postgres, then validated |

None of the tests need the database or the trained models. To run them locally:

```bash
cd client && npx vitest run    # or npm test for watch mode
cd server && npm test
docker compose run --rm ml sh -c "pip install -q -r requirements-dev.txt && python -m pytest"
```
