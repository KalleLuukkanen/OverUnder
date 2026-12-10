# Design documentation

How OverUnder is built and why. The diagrams are Mermaid, so they render on GitHub and in most
Markdown previews.

| Document | What it covers |
|---|---|
| [Architecture](architecture.md) | The system and its seven services (C4 context and container diagrams), what each one does, and the principles that hold them together |
| [Prediction flow](prediction-flow.md) | How a box score becomes a model chance: the daily sync, the feature rebuild in ml-api, a request from the browser to the model, saving and grading a bet, and training |
| [Data model](data-model.md) | ER diagrams of the NBA data, users and bets, and model evaluation tables, with the reasons behind the keys and constraints |
| [Decision records](adr/README.md) | Seven ADRs: the database as the link between services, the data source, grading on read, LightGBM over the hit-rate blend, offline training, singles as a parlay kind and a rejected model correction |

## Where to start

- **For an overview,** read [Architecture](architecture.md), then the decision records' index.
- **For the ML part,** read [Prediction flow](prediction-flow.md), then
  [ADR 0004](adr/0004-lightgbm-over-hit-rate-blend.md) (why a model, and its scores) and
  [ADR 0007](adr/0007-no-per-player-miss-correction.md) (an idea that was tested and dropped).
- **Before changing the schema,** read [Data model](data-model.md). Changes go in a new Flyway
  migration in [database-migrations/](../../database-migrations/), never by editing an applied one.
  CI validates that.

## Keeping it current

- A new service or a new link between services → update the container diagram.
- A new table or relationship → update the data model in the same pull request as the migration.
- A decision that's hard to reverse, or one that someone will later ask "why?" about → add an ADR
  with the next number. Don't edit an old one. Mark it "Superseded by NNNN" instead.
