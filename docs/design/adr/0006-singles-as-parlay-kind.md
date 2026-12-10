# 0006. A single bet is a parlay of kind `single`

- Status: Accepted
- Date: 2026-12-09

## Context

At first only parlays could be saved. Users also wanted to save single bets: one prop, its odds and
the model's chance at the time. A single needs everything a parlay leg already had:

- the player prop or team bet
- the line, side and odds
- the model snapshot
- grading against the box score
- listing under the user's bets

The options were:

- **A new `single_bet` table:** clear, but it copies every leg column and the leg CHECK. Grading,
  listing and deleting would need a UNION, or a second version of the code.
- **A leg without a parlay** (`parlay_id` nullable): no copying, but "who owns this leg" and "what
  odds belong to this bet" would have two answers.
- **A parlay with exactly one leg, marked by a `kind` column.**

## Decision

Add `parlay.kind TEXT NOT NULL DEFAULT 'parlay' CHECK (kind IN ('parlay', 'single'))` (V17). A single is
a parlay row of kind `single` with one leg. The one-leg rule is enforced in the server:

- `POST /api/parlays/singles` creates the parlay and its leg in one request, and deletes the parlay
  again if the leg can't be added.
- Adding a leg to a single or deleting its leg is refused with a message.
- A single's odds are its leg's odds. Updating one updates the other in the same transaction.

The client lists both under "My bets" with an All / Parlays / Singles filter. The "add to parlay"
picker shows only parlays.

## Consequences

- Grading, listing, ownership checks, deleting and the cascade from the user work for singles
  without new code. The migration is one column with a default, so existing rows didn't change.
- **The one-leg rule isn't in the schema.** A CHECK can't count rows in another table, and a trigger
  for it felt heavier than the rule. Any code that writes legs must go through the repository, which
  checks the kind. A direct SQL insert could break the rule.
- Every query that means "parlays only" must filter by `kind`. The picker does, and the listing
  filters on the client.
- If singles ever need fields a parlay doesn't have, a table of their own can still be split out:
  `kind` already marks which rows would move.
