# Architecture decision records

Short records of the decisions that shaped OverUnder: what the situation was, what was chosen and
what that costs. They follow Michael Nygard's format (Context, Decision, Consequences). A record
isn't edited when things change. A newer record supersedes it.

| # | Decision | Status | Date |
|---|---|---|---|
| [0001](0001-database-as-integration-point.md) | The database is the only link between the services | Accepted | 2026-11-13 |
| [0002](0002-kaggle-dataset-as-data-source.md) | NBA data from a public Kaggle dataset, imported daily | Accepted | 2026-11-13 |
| [0003](0003-grade-bets-on-read.md) | Bets are graded when read, results aren't stored | Accepted | 2026-11-19 |
| [0004](0004-lightgbm-over-hit-rate-blend.md) | A LightGBM model per stat replaces the hit-rate blend for player props | Accepted | 2026-12-07 |
| [0005](0005-offline-training-small-model-api.md) | Models are trained offline and served by a small FastAPI service | Accepted | 2026-12-08 |
| [0006](0006-singles-as-parlay-kind.md) | A single bet is a parlay of kind `single` | Accepted | 2026-12-09 |
| [0007](0007-no-per-player-miss-correction.md) | No per-player correction of the model's misses | Rejected | 2026-12-09 |

## Template

```markdown
# NNNN. Title

- Status: Proposed | Accepted | Rejected | Superseded by NNNN
- Date: YYYY-MM-DD

## Context
What forces were at play: the problem, the constraints, the options.

## Decision
What was decided, stated plainly.

## Consequences
What becomes easier and what becomes harder, including the costs that were accepted.
```
