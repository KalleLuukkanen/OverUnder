# 0003. Bets are graded when read, results aren't stored

- Status: Accepted
- Date: 2026-11-19

## Context

A saved leg (for example "Edwards over 26.5 points") is won or lost once its game has a box score. A
parlay is won when all its legs are. The result could be stored:

- **Store it:** a job or a trigger writes `status` on legs and parlays after each sync. Reads are
  simple, but something has to run at the right time, and a box score corrected by a later sync would
  leave a wrong stored result unless the job runs again.
- **Compute it:** every time bets are loaded, join the legs with the box scores and decide the result
  in code.

A user has tens of bets, not millions, and the join is on primary keys.

## Decision

No result columns. `getParlays` joins each leg with `nba_player_game` / `nba_game` and grades it in
TypeScript:

- `gradeLeg` / `gradeTeamLeg` give each leg hit, miss, push, void or pending.
- `gradeParlay` gives the bet won, lost, pending or void.

The rules live in [server/parlayRules.ts](../../../server/parlayRules.ts) as pure functions with no
database access, and they are unit-tested. The model's live track record (`model_prediction`) is
scored the same way.

## Consequences

- A grade is never out of date: a new or corrected box score changes it on the next page load.
  There's no grading job to schedule, monitor or re-run.
- A rule change (for example how a player who didn't play is voided) applies to every bet at
  once, past ones included, without a migration. For an app that tracks bets, not one that pays them
  out, that's what is wanted.
- The rules are easy to test, because they take rows and return statuses.
- The cost is a join per read, which is fine at this size. Reports over all users' bets (e.g. a
  leaderboard) would need the grading in SQL or a materialized result.
- If the box scores were ever deleted, the grades would go with them. The sync only upserts, so they
  aren't.
