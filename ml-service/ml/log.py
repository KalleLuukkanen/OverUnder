"""
The daily prediction log: the model's and blend-v1's chances for the upcoming games, saved so they can be
graded after the games (the accuracy page's live track record). Same bets as the backtest: rotation players,
three lines per stat around their last 20 average, the over side.

The API runs it after every feature rebuild (hourly). A game's rows are updated until it starts,
so the saved chance is the last one before tip-off, and nothing changes after that.

    python -m ml.log   # logs once, prints how many rows
"""

import json

import lightgbm as lgb
import numpy as np
import pandas as pd
import psycopg

from ml.data import STATS, load_player_games
from ml.evaluate import ALPHAS_FILE, MIN_GAMES, MIN_MINUTES, bet_lines, blend_v1, games_in_window, model_chance
from ml.features import add_combos
from ml.train import FEATURES, LIVE_TARGETS, MODEL_DIR, MODEL_NAME

# games on today's or tomorrow's date get logged (further ahead the predictions would only be overwritten)
AHEAD_DAYS = 1

# the columns of a played game, like data.py's player games query
GAME_COLUMNS = ["player_id", "team_id", "opponent_id", "is_home", "game_date", "season", "minutes", *STATS]

# blend-v1's "vs opponent" sample is the last 10 meetings ever: the ones older than the loaded seasons
# come from here (row_number counts each player's meetings from the newest)
OLDER_MEETINGS_SQL = f"""
    SELECT {", ".join(GAME_COLUMNS)} FROM (
        SELECT pg.player_id, pg.team_id, pg.opponent_id, pg.is_home, g.game_date, g.season, pg.minutes,
            {", ".join(f"pg.{s}" for s in STATS)},
            row_number() OVER (PARTITION BY pg.player_id ORDER BY g.game_date DESC) AS rn
        FROM nba_player_game pg
        JOIN nba_game g ON g.id = pg.game_id
        JOIN unnest(%(players)s::int[], %(opponents)s::int[]) AS t(player_id, opponent_id)
            ON t.player_id = pg.player_id AND t.opponent_id = pg.opponent_id
        WHERE pg.minutes > 0 AND g.season < %(from_season)s
    ) m
    WHERE rn <= 10
"""

# a game's rows are replaced until it starts; ON CONFLICT = the same game, player, stat, line and model
UPSERT_SQL = """
    INSERT INTO model_prediction (game_id, player_id, stat, line, model, mean, model_chance, blend_chance)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT (game_id, player_id, stat, line, model) DO UPDATE SET
        mean = EXCLUDED.mean,
        model_chance = EXCLUDED.model_chance,
        blend_chance = EXCLUDED.blend_chance,
        updated_at = now()
"""


# '2026-27' -> '2025-26'
def season_before(season: str) -> str:
    start = int(season[:4]) - 1
    return f"{start}-{(start + 1) % 100:02d}"


# the games to log: on today's or tomorrow's date, not started yet, a rotation player's
def games_to_log(table: pd.DataFrame) -> pd.DataFrame:
    now = pd.Timestamp.now(tz="UTC")
    today = now.tz_convert(None).normalize()
    soon = table["game_date"] <= today + pd.Timedelta(days=AHEAD_DAYS)
    # start time unknown: the date alone decides
    not_started = table["start_time"].isna() | (table["start_time"] > now)
    rotation = table["min_last10"] >= MIN_MINUTES
    return table[soon & not_started & rotation]


# every player's history for blend-v1 with the next game as their last row:
# this season and last (last 10, season and the backtest's games window) + older meetings with the next opponent
# returns the frame sorted by player and date, and each logged player's next-game row in it
def history_with_next(sel: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    season = str(sel["season"].iloc[0])
    from_season = season_before(season)
    players = sel.index.to_numpy()

    recent = load_player_games(from_season=from_season)
    recent = recent[recent["player_id"].isin(players)]
    with psycopg.connect() as conn:
        older = pd.DataFrame(
            conn.execute(OLDER_MEETINGS_SQL, {
                "players": players.tolist(),
                "opponents": sel["opponent_id"].astype(int).tolist(),
                "from_season": from_season,
            }).fetchall(),
            columns=GAME_COLUMNS,
        )
    older["game_date"] = pd.to_datetime(older["game_date"])

    # the next game as a row with unknown stats, like predict.py does
    nxt = sel.reset_index()[["player_id", "team_id", "opponent_id", "is_home", "game_date", "season"]].assign(is_next=True)
    df = pd.concat([older.assign(is_next=False), recent.assign(is_next=False), nxt], ignore_index=True)
    df["season"] = df["season"].astype(str)
    df[STATS] = df[STATS].astype("float32")  # the next row's stats are NaN
    df = df.sort_values(["player_id", "game_date", "is_next"], kind="stable").reset_index(drop=True)
    df = add_combos(df)

    next_row = pd.Series(df.index[df["is_next"]], index=df.loc[df["is_next"], "player_id"].to_numpy())
    return df, next_row


# the model's and blend-v1's chances for the soon-starting games, saved to model_prediction
# table = predict.next_game_features(), models = the live models by stat, alphas = their spreads
# returns how many rows were written
def log_predictions(table: pd.DataFrame, models: dict, alphas: dict) -> int:
    sel = games_to_log(table)
    if sel.empty:
        return 0

    df, next_row = history_with_next(sel)
    start_year = df["season"].str[:4].astype(int)
    window = pd.Series(games_in_window(df, start_year)[next_row.to_numpy()], index=next_row.index)
    # the backtest's rule: 10+ games this season and last before the game
    sel = sel[window.reindex(sel.index).fillna(0).to_numpy() >= MIN_GAMES]
    if sel.empty:
        return 0
    start_year = start_year.to_numpy()

    rows = []
    for t, model in models.items():
        avg = sel[f"{t}_last20"].to_numpy()
        ok = ~np.isnan(avg)
        players = sel.index.to_numpy()[ok]
        lines = bet_lines(avg[ok])                      # (players, 3)
        mean = model.predict(sel.loc[ok, FEATURES])     # one prediction per player, used for all 3 lines

        bets = pd.DataFrame({
            "player": np.repeat(players, 3),
            "row": np.repeat(next_row.loc[players].to_numpy(), 3),
            "line": lines.ravel(),
            "mean": np.repeat(mean, 3),
            "game_id": np.repeat(sel.loc[ok, "game_id"].to_numpy(), 3),
        })
        bets = bets[bets["line"] >= 0.5].sort_values("row", kind="stable").reset_index(drop=True)  # blend_v1 wants rows in order
        over = model_chance(bets["mean"].to_numpy(), bets["line"].to_numpy(), alphas[t])
        blend = blend_v1(df, bets, t, start_year)

        for b, m, bl in zip(bets.itertuples(), over, blend):
            rows.append((b.game_id, int(b.player), t, float(b.line), MODEL_NAME, float(b.mean), float(m),
                         None if np.isnan(bl) else float(bl)))

    with psycopg.connect() as conn:
        with conn.cursor() as cur:
            cur.executemany(UPSERT_SQL, rows)
    return len(rows)


if __name__ == "__main__":
    from ml.predict import next_game_features

    models = {t: lgb.Booster(model_file=str(MODEL_DIR / f"{t}.txt")) for t in LIVE_TARGETS}
    alphas = json.loads(ALPHAS_FILE.read_text())
    print(f"{log_predictions(next_game_features()[0], models, alphas)} predictions logged")
