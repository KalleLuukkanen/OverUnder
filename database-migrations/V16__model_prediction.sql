-- The ML model's daily prediction log (ml-service/ml/log.py): for every rotation player's upcoming game,
-- three lines per stat around their last 20 average (like the backtest), the model's and blend-v1's chance of over.
-- Rows are updated until the game starts and then stay as they were: a live track record graded from the box scores.
CREATE TABLE model_prediction (
    id           SERIAL PRIMARY KEY,
    game_id      TEXT          NOT NULL REFERENCES nba_game(id),
    player_id    INTEGER       NOT NULL REFERENCES nba_player(id),
    stat         TEXT          NOT NULL,          -- 'pts', 'pra', ...
    line         NUMERIC(5, 1) NOT NULL,
    model        TEXT          NOT NULL,          -- 'lgbm-v1'
    mean         REAL          NOT NULL,          -- the number the model expected
    model_chance REAL          NOT NULL,          -- 0-1, the model's chance of over
    blend_chance REAL,                            -- 0-1, blend-v1's chance of over, NULL if it had no games
    updated_at   TIMESTAMPTZ   NOT NULL DEFAULT now(),
    UNIQUE (game_id, player_id, stat, line, model)
);

CREATE INDEX idx_model_prediction_game ON model_prediction (game_id);
