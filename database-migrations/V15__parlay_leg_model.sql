-- The ML model's chance of a player prop leg (ml-service), saved when the leg is added:
-- the model only predicts a player's next game, so it can't be worked out again after the game.
-- NULL = no model chance (team bet, a stat without a model, or the model wasn't available)
ALTER TABLE parlay_leg
    ADD COLUMN model        TEXT,   -- the model's name, e.g. 'lgbm-v1'
    ADD COLUMN model_chance REAL,   -- 0-1, the chance of the leg's side (over or under)
    ADD COLUMN model_mean   REAL;   -- the number the model expected, e.g. 23.1 points
